"""整机迁移包：数据库 + 主密钥 + 快照/拓扑等文件的一键导出与导入。

导出内容：
- db/netpivot.db      在线热备得到的完整数据库
- secret/.master.key  凭据/企微/TOTP 等敏感字段的加密主密钥（缺失会导致凭据无法解密）
- files/<目录>/...     快照、拓扑、报告、导出文件等运行数据
- manifest.json       来源路径、版本、数据量与校验信息

导入时先自动备份当前数据库，再依次恢复数据库、主密钥与文件，并按新机器路径修正快照目录。
"""
from __future__ import annotations

import datetime
import json
import platform
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from .. import config, db
from . import system as system_svc

PACKAGE_VERSION = 1
MAX_PACKAGE_MB = 800
# 需要随迁移包携带的运行数据目录（日志与备份文件体积大且可再生成，不携带）
FILE_DIRS = ("snapshots", "topo", "reports", "exports", "legacy", "lldp_fetched")


def _ts() -> str:
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def _app_version() -> str:
    from .. import __version__

    return __version__


def _counts() -> dict[str, int]:
    out: dict[str, int] = {}
    for table in ("users", "networks", "devices", "device_assets", "alerts", "ip_addresses"):
        try:
            out[table] = db.query_one(f"SELECT COUNT(*) AS c FROM {table}")["c"]
        except Exception:  # noqa: BLE001
            out[table] = 0
    return out


def export_package(include_files: bool = True) -> dict[str, Any]:
    """生成迁移包（zip），返回文件路径与清单信息。"""
    config.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    name = f"netpivot-migration-{_ts()}.zip"
    path = config.EXPORT_DIR / name
    file_stats: dict[str, int] = {}
    with tempfile.TemporaryDirectory() as tmp:
        db_tmp = Path(tmp) / "netpivot.db"
        src = sqlite3.connect(str(config.DB_PATH))
        dst = sqlite3.connect(str(db_tmp))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        key_file = config.DATA_DIR / ".master.key"
        manifest = {
            "package_version": PACKAGE_VERSION,
            "app_version": _app_version(),
            "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "source_base_dir": str(config.BASE_DIR),
            "source_data_dir": str(config.DATA_DIR),
            "source_snapshot_root": db.get_setting("snapshot_root", ""),
            "python": platform.python_version(),
            "has_master_key": key_file.exists(),
            "include_files": bool(include_files),
            "counts": _counts(),
        }
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(db_tmp, "db/netpivot.db")
            if key_file.exists():
                zf.write(key_file, "secret/.master.key")
            if include_files:
                for d in FILE_DIRS:
                    root = config.DATA_DIR / d
                    if not root.is_dir():
                        continue
                    count = 0
                    for p in root.rglob("*"):
                        if not p.is_file():
                            continue
                        # 跳过历史迁移包，避免“包中包”导致体积膨胀
                        if p.name.startswith("netpivot-migration-") and p.suffix == ".zip":
                            continue
                        zf.write(p, f"files/{d}/{p.relative_to(root).as_posix()}")
                        count += 1
                    if count:
                        file_stats[d] = count
            manifest["files"] = file_stats
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return {"ok": True, "name": name, "path": str(path), "size": path.stat().st_size, "manifest": manifest}


def _safe_dest(rel: str) -> Path | None:
    """把包内相对路径映射到数据目录，拒绝目录穿越。"""
    parts = Path(rel).parts
    if not parts or parts[0] not in FILE_DIRS or any(x in ("..", "") for x in parts):
        return None
    base = config.DATA_DIR.resolve()
    dest = (config.DATA_DIR / rel).resolve()
    if base != dest and base not in dest.parents:
        return None
    return dest


def import_package(blob: bytes, *, keep_existing_key: bool = False) -> dict[str, Any]:
    """导入迁移包：自动备份当前库 → 恢复数据库 → 还原主密钥 → 解压文件 → 修正快照目录。"""
    if not blob or len(blob) < 512:
        raise ValueError("迁移包内容为空或无效")
    if len(blob) > MAX_PACKAGE_MB * 1024 * 1024:
        raise ValueError(f"迁移包过大（最大 {MAX_PACKAGE_MB}MB）")
    with tempfile.TemporaryDirectory() as tmp:
        pkg = Path(tmp) / "package.zip"
        pkg.write_bytes(blob)
        try:
            zf = zipfile.ZipFile(pkg)
        except zipfile.BadZipFile as exc:
            raise ValueError("不是有效的迁移包（zip 文件）") from exc
        with zf:
            names = set(zf.namelist())
            if "manifest.json" not in names or "db/netpivot.db" not in names:
                raise ValueError("迁移包缺少 manifest.json 或 db/netpivot.db")
            try:
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError("迁移包清单格式不正确") from exc

            # 1) 恢复数据库（内部会先自动备份当前库，并校验完整性与必需表）
            restored = system_svc.restore_backup(zf.read("db/netpivot.db"))

            # 2) 还原主密钥：缺失时凭据等敏感字段无法解密
            key_restored = False
            if "secret/.master.key" in names and not keep_existing_key:
                key_path = config.DATA_DIR / ".master.key"
                if key_path.exists():
                    shutil.copy2(key_path, config.DATA_DIR / f".master.key.bak_{_ts()}")
                key_path.write_bytes(zf.read("secret/.master.key"))
                key_restored = True
                from . import crypto

                crypto._KEY = None  # 让后续解密重新加载主密钥

            # 3) 解压运行数据文件
            extracted: dict[str, int] = {}
            for name in sorted(names):
                if not name.startswith("files/") or name.endswith("/"):
                    continue
                dest = _safe_dest(name[len("files/"):])
                if dest is None:
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(name) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
                top = dest.relative_to(config.DATA_DIR).parts[0]
                extracted[top] = extracted.get(top, 0) + 1

    # 4) 按新机器路径修正快照目录（原路径不存在或与默认目录不一致时改用当前数据目录）
    snapshot_root_from = db.get_setting("snapshot_root", "")
    snapshot_root_to = ""
    if extracted.get("snapshots"):
        target = config.SNAPSHOT_ROOT_DEFAULT
        old = Path(snapshot_root_from) if snapshot_root_from else None
        if not old or not old.exists() or old.resolve() != target.resolve():
            db.set_setting("snapshot_root", str(target))
            snapshot_root_to = str(target)

    return {
        "ok": True,
        "message": "迁移包已导入并完成结构升级",
        "manifest": manifest,
        "pre_backup": restored.get("pre_backup", ""),
        "counts": restored.get("counts", {}),
        "master_key_restored": key_restored,
        "files": extracted,
        "snapshot_root_from": snapshot_root_from,
        "snapshot_root_to": snapshot_root_to,
    }

"""NetPivot 托盘启动器（供开机自启动或双击启动使用）。

等价于：python -m netpivot.tray
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from netpivot.tray import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())

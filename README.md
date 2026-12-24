# NetPivot — 网络拓扑与运维管理平台

NetPivot 是原 **TopoNet** 桌面程序（Python + PySide6）的 Web 化完全重写版本，保留原有核心目标与数据能力，并补充了拓扑体检、现代化交互拓扑图等能力。

> 仓库已脱敏：不包含任何真实设备地址、快照、数据库、凭据、密钥或日志；内置演示数据为完全虚构的 `192.168.100.0/24` 示例。首次使用请按「新手管理员引导」初始化。

- **技术栈**：Python 3.11+ / FastAPI / SQLite（WAL）+ Vue 3 / Vite / Element Plus / Cytoscape.js / Mermaid
- **运行形态**：单进程 Web 服务，浏览器访问；无需安装桌面客户端
- **数据存储**：单个 SQLite 文件 `data/netpivot.db`（按网络隔离快照解析数据），快照原文与导出产物均为文件

## 功能一览

| 模块 | 能力 |
| --- | --- |
| 拓扑视图 | 基于 LLDP 自动合并双向链路、角色配色与分层布局（纵向/横向/力导向/同心圆/环形/网格）、节点/链路详情、搜索定位、导出 PNG / SVG、下载 Mermaid 与 GraphML（yEd）、大模型生成 Mermaid、企业微信推送、远程服务器上传 |
| 快照管理 | 扫描快照目录（`<根目录>/<网络>/<批次>/<IP>.txt`）、按最新/全部批次解析入库、实时任务日志、在线查看与编辑快照文件 |
| 采集中心 | 基于 netmiko 的并发 SSH/Telnet 采集；命令模板（全面快照 / 配置 / LLDP / 二层 / 路由 / STP）；手动、每日定时、周期任务；采集日志 |
| 网络与设备 | 网络分组、设备台账（厂商/角色/凭证/多网络/锁定）、凭证（Telnet/SSH、密码与 Secret）完整增删改查 |
| 资产盘点 | 设备型号、软件版本、序列号、运行时间统计与 CSV 导出 |
| 终端追踪 | IP / MAC 查询终端接入交换机端口（ARP → MAC 表），无二层位置时回退三层网关 |
| 网络分析 | 路径追踪（L2 源侧链路 + L2 桥接/本地交换 + L3 路由桥接）、VLAN 分布、STP 阻塞端口、拓扑体检（环路 / 单链路单点故障 / 割点 / 冗余链路 / 孤立设备） |
| 系统设置 | 快照根目录、大模型配置与测试、企业微信配置与测试推送（含回调服务）、远程服务器 SFTP 上传、TopoNet 旧配置导入、数据清理与重置 |
| 健康驾驶舱 | 首页健康分拆解（设备覆盖、数据新鲜度、拓扑健康、生成树、IP 地址、采集成功率、告警）、红黄绿状态、钻取入口、IP 使用率/设备数/健康分趋势曲线、最新告警与变更 |
| 端口面板 | 交换机端口墙与设备前面板视图：真实端口排布、状态/速率/利用率/错包/STP/LLDP 邻居/接入终端聚合，点击端口查看详情与终端列表，可直接跳转排障/追踪/IP 台账；支持按状态与关键字筛选 |
| 排障向导 | 输入 IP / MAC / 设备名，一键执行目标识别 → IPAM 台账 → ARP → 接入端口定位 → 端口状态 → STP → 网关路径 → MAC 漂移检查，输出带证据的检查清单、结论、建议与快捷操作 |
| 故障影响模拟 | What-if 分析：模拟任意节点宕机或链路断开，计算受影响节点/纳管设备/链路/终端估算并高亮拓扑；关键节点排行（最不能宕机的设备） |
| 变更与漂移中心 | 解析批次时间线、每次解析自动记录设备/链路/端口/IP-MAC/终端迁移/配置 diff 变更事件，按类型/级别/关键字筛选，配置差异红绿高亮；拓扑时间线支持回放历史批次并叠加差异高亮 |
| 拓扑工作台 | 手工拖拽布局并按网络保存/重置、按主机名楼层自动分组、节点详情快捷操作、路径流动动画、历史快照对比、故障影响模拟 |
| 告警中心 | 规则告警（链路消失、设备离线、STP 阻塞、IP 冲突、新增未登记占用、采集失败、IP 使用率过高）自动去重/恢复，严重/告警分级，确认/关闭，可选企业微信推送，侧边栏消息铃铛与站内通知 |
| 操作审计 | 登录、改密、用户审批、IPAM 变更、网络申请审批、配置修改、告警处理、系统维护留痕，支持按动作/操作人/日期/关键字检索与 CSV 导出（仅管理员） |
| 系统维护 | 运行自检（数据库完整性、目录可写、磁盘、任务、集成配置）、数据库备份下载/上传恢复/服务器备份恢复、巡检报告生成与预览/下载、自动巡检与告警通知设置（仅管理员） |
| 大屏 / 暗色主题 | 全屏 NOC 大屏自动轮播（总览驾驶舱 / 网络拓扑 / 运行态势 / 告警与待办），支持全屏切换；全局暗色主题切换并记忆；Ctrl+K 全局命令面板搜索 IP/MAC/设备/端口/告警/变更并执行快捷动作 |
| 设备命令终端 | 通过已登记设备的加密凭证 SSH/Telnet 执行单条命令（自动处理分页与交互提示）；WebSSH 交互式终端（xterm.js + WebSocket 行模式），支持维护人员只读查询、管理员只读/完整模式切换、高危命令统一拦截、交互历史、会话全文录制与审计；同一账号并发会话限制与空闲/总时长超时 |

多厂商支持：华为、H3C/HP、思科、中兴、TP-Link、Linux；厂商识别优先基于 `display version` 特征，其次命令组合与提示符。接口解析额外采集华为系接口概览的入/出方向利用率与错包计数，用于端口面板与巡检风险识别。

## 目录结构

```
netpivot/
├── netpivot/                 # Python 后端包
│   ├── __main__.py           # 启动入口：python -m netpivot
│   ├── app.py                # FastAPI 装配、静态资源托管、调度器生命周期
│   ├── config.py             # 路径与默认设置
│   ├── db.py                 # SQLite 连接与建表（WAL、外键）
│   ├── core/
│   │   ├── vendor.py         # 厂商/命令模板/角色规则/厂商识别
│   │   ├── normalizer.py     # 设备名、接口名、MAC 归一化
│   │   ├── parser.py         # 快照分段与多厂商结构化解析
│   │   ├── sync.py           # 快照扫描、解析入库、同步编排
│   │   ├── topology.py       # 拓扑构建、Mermaid / GraphML / LLM 生成
│   │   └── analysis.py       # 路径追踪、终端、VLAN/STP、拓扑体检
│   ├── services/
│   │   ├── tasks.py          # 后台任务与日志/进度
│   │   ├── collector.py      # netmiko 并发采集
│   │   ├── scheduler.py      # 定时采集与自动巡检调度
│   │   ├── wecom.py          # 企业微信消息推送（token 缓存）
│   │   ├── remote.py         # 远程服务器 SFTP 上传
│   │   ├── health.py         # 健康分计算、指标采样、规则告警评估
│   │   ├── changes.py        # 解析变更记录、解析批次与拓扑时间线
│   │   ├── ports.py          # 端口面板/端口墙与异常端口聚合
│   │   ├── diagnose.py       # 一键排障诊断引擎
│   │   ├── impact.py         # 故障影响模拟与关键节点排行
│   │   ├── alerts.py         # 告警中心
│   │   ├── notify.py         # 站内通知与审批结果下发
│   │   ├── reports.py        # 巡检报告生成与定时巡检
│   │   ├── search.py         # 全局搜索
│   │   ├── audit.py          # 操作审计
│   │   ├── crypto.py         # 敏感配置 AES-GCM 静态加密
│   │   ├── guard.py          # 公网暴露安全网关（白名单/限流/响应头）
│   │   ├── onboarding.py     # 新手管理员初始化向导与脱敏演示数据
│   │   └── system.py         # 备份/恢复与运行自检
│   ├── api/
│   │   ├── routes.py         # 主要 REST 接口
│   │   ├── integrations.py   # 企业微信/远程配置 + 回调服务
│   │   ├── auth_api.py / requests_api.py / ipam_api.py
│   │   └── ops_api.py        # 健康/端口/排障/影响/变更/告警/审计/报告/系统维护
│   └── web/                  # 前端构建产物（由 frontend 构建生成）
├── frontend/                 # Vue 3 + Vite 前端源码
├── tests/test_core.py        # 后端单元测试与 API 冒烟测试
├── requirements.txt
└── data/                     # 运行时数据（自动创建，不入库）
    ├── netpivot.db
    ├── snapshots/            # 默认快照目录（可在设置中修改）
    ├── topo/                 # Mermaid 等拓扑产物
    ├── exports/              # 导出的 PNG / SVG / GraphML
    ├── reports/              # 自动/手动生成的巡检报告 HTML
    ├── backups/              # 数据库备份（手动与恢复前自动备份）
    └── .master.key           # 本机主密钥（敏感配置加密，请勿泄露）
```

## 快速开始

### 1. 获取代码并安装后端依赖

```powershell
git clone https://github.com/duran4000/netpivot.git
cd netpivot
python -m pip install -r requirements.txt
```

> 说明：`netmiko` 仅"采集中心"需要；`pycryptodome` 仅企业微信回调加解密需要。其余核心功能即使缺少这两个包也可运行。

### 2. 启动服务

```powershell
python -m netpivot --host 127.0.0.1 --port 8800
```

浏览器访问 <http://127.0.0.1:8800>。前端已随仓库构建在 `netpivot/web/`，直接可用。

如需重新构建前端：

```powershell
cd frontend
npm install
npm run build
```

### 3. 新手管理员引导（空项目首次使用）

首次启动后数据库为空，使用默认管理员 `admin / netpivot` 登录会被强制要求修改密码；改密重新登录后，系统会自动跳转到 **「新手引导」** 页面（也可从左侧菜单「服务与管理 → 新手引导」进入，管理员首页也会显示初始化进度提示）：

1. **修改默认管理员密码**：必须完成，内置 `admin` 使用默认口令时无法调用业务接口。
2. **创建一个网络**：网络是拓扑、快照、IPAM 与设备归属的逻辑分组（如 `办公网`、`生产网`）。
3. **准备设备快照**：三种方式任选——
   - 在「网络与设备」录入凭证/设备后，到「采集中心」SSH/Telnet 自动采集；
   - 手工将快照放入快照根目录：`快照根目录/网络名/批次目录/设备IP.txt`；
   - 在新手引导页点击 **「一键加载演示数据」**，自动创建 `DEMO` 网络、两台模拟华为交换机（含 LLDP/ARP/MAC/端口/STP）和演示网段 `192.168.100.0/24`，不会影响真实数据。
4. **解析快照**：进入「快照管理 → 解析全部最新快照」，随后自动生成拓扑、端口、终端、资产、变更与健康指标。
5. **开始使用**：打开拓扑视图、端口面板、终端追踪、排障向导、IP 地址管理、告警中心等；是否继续配置 **设备凭证/设备台账（自动采集）** 与 **IPAM 网段** 为推荐步骤。
6. **可选**：在「系统维护 → 安全加固」配置 IP 白名单、限流、HTTPS 与公网模式。

> 仓库不包含任何真实生产数据、快照、数据库、密钥或日志：`data/`、`.env`、`*.log` 等均已加入 `.gitignore`。首次启动会自动创建 `data/netpivot.db` 与目录结构。

### 4. 接入已有快照

1. 打开「系统设置 → 通用设置」，把**快照根目录**改为已有 `snapshots` 目录（目录结构为 `快照根目录/网络名/批次目录/设备IP.txt`，默认是项目下的 `data/snapshots`）。
2. 进入「快照管理」，点击「解析全部最新快照」，等待任务完成后在「拓扑视图」选择网络查看。快照支持单个删除、勾选批量删除、按批次删除、按网络清空与一键清空全部（删除前会自动移入 `data/backups/snapshot_trash/` 备份，已解析入库的数据不受影响）。
3. 如需导入旧版 TopoNet 的设备/网络/凭证台账，可在「系统设置 → 数据维护 → 从 TopoNet 导入配置」填写旧版项目目录导入。

## 界面布局与使用流程

- **分组导航与全局能力**：左侧按「监控与排障 / 运维作业 / 服务与管理」分组，按角色自动裁剪；侧边栏顶部提供全局网络切换器（自动同步页面 URL `?network=`，链接可分享）、`Ctrl+K` 全局命令面板（搜索 IP/MAC/设备/端口/告警/变更并执行「排障诊断 / 终端追踪 / 查看台账 / 搜索变更」等快捷动作）、消息铃铛（告警/站内通知）、暗色主题切换与大屏模式入口。
- **新页面导航**：总览（健康驾驶舱）、拓扑视图（工作台）、端口面板、终端追踪、排障向导、IP 地址管理、网络分析（含故障影响）、告警中心、变更中心、资产盘点；运维作业：快照管理、采集中心、网络与设备；服务与管理：网络申请、用户管理、操作审计、系统维护、系统设置。
- **角色首页与待办**：管理员/维护人员首页为总览，管理员首页展示待注册审批与网络申请待办卡片，侧边栏「用户管理 / 网络申请」带待办角标；网络申请人员登录后直接进入网络申请页。
- **配置流程引导**：网络与设备页提供「① 凭证 → ② 网络 → ③ 设备 → ④ 采集快照」步骤条；无数据时总览页给出初始化三步指引。
- **采集 → 解析 → 查看闭环**：任务执行抽屉在采集完成后提供「解析本次快照」一键入口，解析完成后可直接跳转拓扑视图；快照管理默认仅显示最新批次，可按需展开历史批次。
- **终端追踪（拓扑定位）**：输入 IP 或 MAC 后，结合 ARP / MAC 地址表 / LLDP 定位接入设备与端口，自动区分「末端接入端口」与「上联 / 互联端口」（存在 LLDP 邻居或聚合口视为上联，非末端）；同时在拓扑图上高亮网关到接入交换机的 LLDP 路径、接入交换机、合成终端节点及「交换机端口 → 终端」连线（带端口标签），无二层命中时回退三层网关；支持最近查询历史与 IP 台账跳转。
- **排障便捷性**：拓扑节点详情可一键跳转终端追踪或该 IP 台账；网络分析页四大分析共用联动拓扑（切换标签自动适配画布尺寸），路径追踪支持一键交换源/目的 IP。
- **申请流程**：网络申请人员提交页支持按网段查询空闲 IP 并点击填入期望 IP；管理员审批弹窗同样可查询空闲 IP 并点击填入分配 IP；三角色均可在左下角用户菜单修改密码或退出登录。

## 用户、角色与审批

### 角色与权限（RBAC）

| 角色 | 权限范围 |
| --- | --- |
| **管理员 `admin`** | 全部权限：数据/配置管理、采集执行、快照解析、系统设置、用户与注册审批、网络申请审批、全部查看与排障查询。内置 `admin` 账号固定为管理员；**除内置 admin 外最多只能有 1 名管理员**（创建/提升/降级时服务端强制校验）。 |
| **维护人员 `maintainer`** | 仅**只读查看与排障查询**：总览、拓扑视图（含导出 PNG/SVG/Mermaid/GraphML）、快照查看、资产盘点、IP 地址台账查看/导出、终端追踪、网络分析（路径追踪/VLAN/STP/拓扑体检）、采集日志查看。不可新增/修改/删除配置、不可解析/采集执行、不可修改 IP 台账、不可查看凭证与系统设置、不可进入用户管理与网络申请。 |
| **网络申请人员 `requester`** | 仅「网络申请」：提交并查看自己的申请 —— 申请分配空闲 IP（支持按网段查询空闲 IP 推荐）、申请绑定 IP-MAC、申请解绑 IP-MAC；不可访问拓扑、设置、用户管理等其它模块。 |

权限在**服务端中间件 + 接口依赖**双层强制校验（前端菜单/路由隐藏仅用于体验，越权直连 API 返回 403）。

### 注册与审批流程

1. 登录页「注册申请」填写：登录用户名、真实姓名、手机号、单位、申请角色（维护人员 / 网络申请人员）、企业微信账号（可选）、申请说明，提交后进入**待审批**状态，不会直接创建账号。
2. 管理员在「用户管理 → 注册审批」中审批：
   - **通过**：系统自动创建账号并生成符合安全规范的 12 位随机密码，按选择的方式（自动 / 短信 / 企业微信）发送给申请人；
   - **驳回**：填写驳回原因，不创建账号。
3. 下发失败或未配置通道时，审批结果页会一次性展示随机密码，供管理员手动告知申请人。
4. 管理员也可在「用户列表」直接创建用户（初始密码留空则自动生成随机密码并展示一次）。
5. 密码下发通道配置：**系统设置 → 短信网关**（通用 HTTP 网关 URL/请求头/请求体模板，占位符 `{phone}` `{content}`，可测试发送）与 **系统设置 → 企业微信**（应用消息）。

### 网络申请（IP / MAC）

- 网络申请人员可提交三类申请：`申请分配空闲 IP`（可按网段查询空闲 IP 推荐，自动排除 ARP/资产/LLDP 中已使用地址）、`申请绑定 IP-MAC`、`申请解绑 IP-MAC`。
- 「我的申请」仅显示本人记录；管理员在「网络申请 → 申请审批」查看全部、填写分配 IP 与处理意见后通过/驳回；申请人不可查看他人申请、不可自行审批。

### IP 地址管理（IPAM）

- **网段管理**：按网络维护 CIDR（/20 ~ /30）、VLAN、网关（自动保留）、保留地址范围、用途与启停状态；同网络内网段不可重叠。
- **IP 台账**：记录每个 IP 的状态（空闲 / 已分配 / 保留 / 已观测未登记）、登记 MAC 与主机名、使用人 / 单位 / 电话、用途、来源（手工登记 / 网络申请 / 批量导入 / 网段保留）、关联申请单与备注，并保留完整操作历史（分配、保留、释放、绑定/解绑 MAC、修改）。
- **快照自动对账**：解析快照完成后（以及服务启动时）自动从 ARP / 设备资产 / LLDP 提取落在已配置网段内的观测 MAC / 主机名并写入台账；也可在页面点击「与快照对账」手动同步。
- **冲突与异常中心**：自动检测 MAC 不一致（登记 MAC 与快照观测不符）、同一 IP 绑定多个 MAC、网关地址被占用、IP 不在网段内、未登记占用、空闲但仍观测到在用，并支持一键登记归属；多个 IP 共用同一 MAC（如多子网网关接口）属正常情况不告警，绑定到 1111-1111-1111 视为网络侧禁用。
- **审批联动**：分配空闲 IP 申请审批通过后自动从台账选取/校验空闲 IP 并写入分配记录（支持按数量自动分配）；绑定 IP-MAC 审批通过后写入绑定关系；解绑审批通过后清除登记 MAC；空闲 IP 推荐自动排除网关、保留地址、已分配与快照观测在用的地址。
- **页面能力**：网段利用率卡片 + **C 段（/24）方块视图**：以 C 段为单位分组，每个受管 IP 显示为一个小方块，颜色直接表示真实状态——浅灰=空闲、绿色=已分配（占用）、橙色=已观测未登记（占用）、紫色=保留/网关（带白色内圈）、红色=冲突/异常；方块右上角/顶部图例可对照，鼠标悬停显示详情，点击方块在信息条中查看信息并执行分配、保留、登记归属、编辑、释放、详情、复制 IP 等操作（维护人员只读）；支持按网络/网段筛选与关键字高亮查找（输入完整 IP 精确匹配）；CSV 导入导出、IP 详情抽屉（关联申请与历史）；终端追踪、拓扑节点详情、网络申请审批结果均可一键跳转 IP 台账。
- **权限**：管理员可维护网段与 IP（分配、保留、释放、编辑、导入）；维护人员只读查看、搜索与导出；网络申请人员不可访问 IPAM 页面。

### 安全措施

- 密码使用 PBKDF2-HMAC-SHA256 加盐存储；生成密码保证四类字符齐全。
- **密码安全规范**：至少 8 位，包含大写字母、小写字母、数字、特殊符号中的至少 3 类，不能包含用户名，禁止常见弱口令与高重复度密码；修改密码需校验原密码，改密后所有旧会话立即失效。
- 登录失败锁定：同一用户名 + 来源 IP 在 10 分钟内连续失败 5 次将被临时锁定（防暴力破解）。
- 会话令牌只保存 SHA-256 摘要（数据库泄露也无法直接冒用），有效期 7 天；禁用用户/重置密码立即吊销其全部会话；内置 `admin` 不可删除/禁用/降级；不能删除当前登录账号。
- **敏感配置静态加密**：设备凭证密码/Secret、企业微信应用 Secret、远程服务器密码使用本机主密钥 + AES-GCM 加密存储（`enc:v1:` 前缀，可通过环境变量 `NETPIVOT_SECRET_KEY` 指定主密钥），凭据接口仅返回掩码 `******`；历史明文数据在启动时自动迁移加密。
- **操作审计**：关键操作写入 `audit_logs` 并在「操作审计」页可按动作/操作人/日期/关键字检索与导出。
- 越权防护：用户管理、注册审批、系统设置、凭证、维护操作仅管理员可用；告警确认/关闭、IPAM 变更、拓扑布局保存等写操作需管理员；普通角色越权访问页面会被路由拦截，直连 API 被服务端中间件拒绝（403）。

### 公网暴露安全加固（防入侵）

服务默认同时监听 `127.0.0.1` 与本机 Tailscale 地址（自动探测位于 `100.64.0.0/28` 网段内的本机地址）；可通过 `--no-auto-tailscale`（或环境变量 `NETPIVOT_NO_AUTO_TAILSCALE=1`）关闭，或用 `--extra-host` / `NETPIVOT_EXTRA_HOSTS` 追加其他监听地址；`--host 0.0.0.0` 时监听全部网卡。IP 白名单默认包含 `100.64.0.0/28`，便于仅通过 Tailscale 内网访问，可在「系统维护 → 安全加固」中修改。如需对外开放，系统内置了多层防护，可在「系统维护 → 安全加固」中统一配置并查看安全事件：

- **公网模式**：开启后关闭 `/docs`、`/redoc`、`/openapi.json`；拒绝跨域请求（仅允许同源或 `sec_cors_origins` 白名单）；高危接口（数据库恢复 `/api/system/restore`、远程上传 `/api/settings/remote/upload`、`/api/maintenance/*`）仅允许本机回环地址调用；若内置管理员仍使用默认密码 `netpivot`，除登录/改密外的所有 API 都会被拒绝，直到完成改密。
- **IP 白名单**：`sec_ip_allowlist` 支持 CIDR/单 IP，默认值为 `100.64.0.0/28`（本机 Tailscale 网段）；仅允许白名单来源访问（本机回环始终放行，保证托盘 Watchdog 可用；如其他 Tailscale 客户端不在该 /28 内，请在安全加固页追加其网段）。
- **真实客户端 IP 识别**：仅当直连来源位于 `sec_trusted_proxies` 时才采信 `X-Forwarded-For`，防止伪造来源头绕过限流/白名单；支持 `sec_allowed_hosts` 校验 Host 头防 Host 注入。
- **限流与封禁**：普通 API 与登录/注册接口分级限流（默认 600 次/分、登录 60 次/分），持续超限自动临时封禁；同一来源 IP 10 分钟内登录失败达到阈值（默认 20 次）自动封禁（默认 30 分钟），可在安全加固页查看并一键解除；封禁/限流/白名单拦截/跨域拦截等均记录为「安全事件:…」写入操作审计。
- **请求体限制**：普通请求默认上限 8MB（可调），防止超大请求耗尽资源；数据库恢复接口单独放宽至 350MB 且公网模式下仅本机可调用。
- **安全响应头**：全局下发 `X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy`、`Permissions-Policy`、`Cross-Site-Opener-Policy` 与严格 CSP（仅允许同源脚本/样式，禁止 object/embed），API 响应 `Cache-Control: no-store`；HTTPS 访问时自动下发 HSTS。
- **初始密码强制修改**：管理员创建/重置用户密码后，用户首次登录必须先修改密码并重新登录，未改密前仅允许访问改密/退出/健康检查接口。
- **HTTPS（TLS）**：可直接启用内置 TLS：`python -m netpivot --host 0.0.0.0 --port 8800 --ssl-certfile cert.pem --ssl-keyfile key.pem`（或环境变量 `NETPIVOT_SSL_CERT` / `NETPIVOT_SSL_KEY`）；生产环境更推荐前置 Nginx/Caddy 反向代理并设置 `--forwarded-allow-ips 127.0.0.1` 与「受信任反向代理」为本机地址。注意：多地址监听（127.0.0.1 + Tailscale）与 `--reload` 互斥，reload 模式仅监听主地址。
- **一键公网加固**：安全加固页提供一键开启公网模式并收紧限流阈值，建议同时配置 IP 白名单、Host 白名单与 HTTPS，并在首次上线后立即修改 `admin` 默认密码。

### 设备命令执行与 WebSSH 交互式终端

「运维作业 → 命令终端」提供两种设备交互能力，二者均只允许操作设备台账中的已登记设备（使用设备绑定的加密凭证，未绑定则回退 `default` 凭证；设备锁定或未配置凭证时拒绝执行）：

- **单次命令执行**：选择设备、输入单条命令、设置超时（5–120 秒）后执行，独立连接自动断开；提供按厂商区分的常用查询快捷命令、命令历史、输出复制。
- **交互式终端（WebSSH）**：基于 xterm.js 的页面终端，通过一次性短线票据（60 秒有效、用后即毁）建立同源 WebSocket 行模式会话；支持回车执行、Tab 补全（按厂商命令/子命令/设备接口名离线补全）、退格、↑/↓ 命令历史、Ctrl+C 清空输入；持久 netmiko 连接自动处理 `--More--` 分页提示；`/exit` 或断开按钮结束会话。
- **权限与安全策略**：
  - 维护人员仅允许只读查询命令（`display/show/ping/tracert/dir/...`，兼容常见缩写 `disp/dis/display`、`sho/sh/show`、`ver`、`scr` 等），服务端强制校验并强制只读模式；
  - 管理员可切换「只读模式 / 完整模式」，完整模式可进入配置视图，但所有角色统一禁止 `reboot/reset/reload/shutdown/erase/format/delete/save/write/undo`、本地用户/AAA/SNMP 团体修改等高风险命令，且禁止分号拼接与换行注入；
  - 被拦截命令与执行失败/成功均写入操作审计（`执行设备命令` / `设备命令被拦截` / `交互式终端会话`）；
  - 交互会话全文（命令、输出摘要、耗时、状态、来源 IP）录制到数据库 `device_exec_sessions` 表；终端页支持一键「复制日志 / 导出日志」，会话记录页可「查看日志 / 复制」历史会话（仅管理员或会话所属用户可查看他人无关会话）；
  - 单账号最多 3 个并发交互会话；10 分钟无操作自动断开，单会话最长 1 小时；单命令输出上限 10 万字符；WebSocket 连接同样校验 IP 白名单。
  - 终端页面通过 keep-alive 缓存：在内网页面间切换菜单时会话保持连接、输出不丢失，返回即可继续操作；退出登录、关闭浏览器、切到全屏大屏或空闲/超时后断开。
- **相关接口**：`POST /api/device-exec/run`、`POST /api/device-exec/session`（签发一次性 WS 票据）、`GET /api/device-exec/sessions`、`WS /api/device-exec/ws?ticket=...`。

## 系统托盘、Watchdog 与开机自启动

推荐使用托盘模式启动（无需手动开控制台，服务崩溃或假死会被自动拉起）：

```powershell
cd netpivot
python -m netpivot.tray
# 或双击 / 使用无控制台窗口的 pythonw：
pythonw netpivot_tray.py
```

- **托盘图标**：蓝色圆角方块 + 白色字母 **N**（运行时自动生成 `data/netpivot.ico`）
- **托盘菜单**：打开 NetPivot 界面、采集快照（全部网络或单个网络）、打开采集中心、重启服务、监听地址（新增 / 移除，保存后重启服务生效）、打开数据目录、打开日志目录、开机自启动（勾选切换）、退出；悬停可见服务状态与 PID
- **监听地址**：托盘「监听地址 → 新增监听 IP…」可把局域网地址（如 `10.29.219.207`）加入监听，配置保存在 `data/tray_config.json`，点击「重启服务」即生效；服务同时保留 `127.0.0.1` 与本机 Tailscale 地址
- **托盘采集**：托盘通过本机回环接口触发采集，接口校验数据目录下的 `tray.token`，不对外暴露免认证采集入口
- **Watchdog**：托盘进程会拉起 FastAPI 服务子进程（默认 `127.0.0.1:8800`），每 8 秒检查一次：
  - 子进程退出 → 自动重新拉起（连续崩溃时自动退避，避免重启风暴）；
  - `/api/health` 连续 3 次无响应 → 判定假死并重启子进程；
  - 服务日志写入 `data/logs/server.log`，守护日志写入 `data/logs/tray.log`；
  - 单实例互斥：重复启动会提示已在托盘运行。
- **开机自启动**（写入 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`）：
  - 托盘菜单勾选「开机自启动」即可开关；
  - 或命令行：
    ```powershell
    python netpivot_tray.py --install-autostart     # 开启
    python netpivot_tray.py --uninstall-autostart   # 关闭
    python netpivot_tray.py --status                # 查看状态
    ```
  - 自启动命令使用 `pythonw.exe` 运行 `netpivot_tray.py --autostart`，开机后静默驻留托盘并启动服务；
  - 可为自启动指定监听地址与端口：`python netpivot_tray.py --install-autostart --host 127.0.0.1 --port 8800`。

可选参数：`--host`、`--port`、`--interval`（健康检查间隔秒数，默认 8）、`--verbose`。

## 一键部署（新电脑）

仓库提供 `deploy/install.ps1`，一条命令完成依赖安装、数据目录初始化、开机自启动注册与托盘启动：

```powershell
cd netpivot
powershell -ExecutionPolicy Bypass -File .\deploy\install.ps1
# 常用参数：-Port 8800   -SkipDeps（已装依赖）   -NoAutostart   -NoStart
```

部署后的运行形态与当前机器一致：

- **托盘常驻**：打开界面、采集快照（全部/单个网络）、重启服务、打开数据与日志目录、开机自启动开关、退出
- **服务常驻**：Watchdog 每 8 秒检查一次，服务进程退出或健康检查连续失败会自动重启，日志见 `data/logs/`
- **开机自启动**：写入 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`，登录后静默拉起托盘并启动服务

停止与卸载：

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\uninstall.ps1             # 移除自启动并停止进程，保留数据
powershell -ExecutionPolicy Bypass -File .\deploy\uninstall.ps1 -PurgeData  # 额外删除 data 目录（需输入 YES 确认）
```

## 换机迁移（整机迁移包）

「系统维护 → 备份与恢复 → 整机迁移」支持一键导出/导入迁移包（zip）：

- **导出**：在线热备数据库 + `data/.master.key`（凭据 / 企微 / TOTP 的加密主密钥）+ 快照、拓扑、报告等运行文件 + `manifest.json`（版本、来源路径、数据量）
- **导入**：新电脑完成基础部署后上传迁移包即可——系统会先自动备份当前数据库，再恢复数据库、主密钥与文件，并把快照目录自动修正为新机器路径，完成后需重新登录
- 迁移包保存在 `data/exports/`，默认不包含日志与历史备份，单包上限 800MB

> 若手工拷贝而非使用迁移包，务必同时拷贝 `data/.master.key`，否则凭据、企微密钥、TOTP 等加密字段会静默解密为空。

## 快照文件格式

采集端与解析端共用如下落盘约定（兼容原 TopoNet 快照）：

- 路径：`<快照根目录>/<网络名>/<YYYYMMDD_HHMMSS>_<profile>/<设备IP>.txt`
- 每条命令输出以 `<提示符><命令>` 行开头，例如：

```
[SW-CORE]display version
...
[SW-CORE]display lldp neighbor brief
...
```

解析器按已知命令回显行切段（详细 LLDP 输出优先，简表兜底），容错处理分页符、ANSI 控制符、错误回显、多行 System description 等。

## 常用 API（前缀 `/api`）

- `GET /overview`、`GET /settings`、`PUT /settings`
- `GET/POST/PUT/DELETE /networks`、`/devices`、`/credentials`
- `GET /snapshots/tree`、`GET/PUT/DELETE /snapshots/file`、`POST /snapshots/parse`
- `GET /topology/{network}`、`GET /topology/{network}/mermaid`、`GET /topology/{network}/graphml`、`POST /topology/{network}/llm`、`POST /topology/{network}/export`
- `GET /analysis/inventory`、`GET /analysis/terminal`、`GET /analysis/{network}/ips|trace|vlan|stp|audit`
- `GET/POST/PUT/DELETE /backups/tasks`、`POST /backups/tasks/{id}/run`、`POST /backups/run`、`GET /backups/logs`、`GET /backups/profiles`
- `GET /tasks`、`GET /tasks/{id}`
- `GET/PUT /settings/wecom`、`POST /settings/wecom/test`、`POST /settings/wecom/send-topo`
- `GET/PUT /settings/remote`、`POST /settings/remote/test`、`POST /settings/remote/upload`
- `GET/POST /wecom/callback`（企业微信回调，需配置回调 Token 与 EncodingAESKey）
- `GET /health/overview`（健康驾驶舱）、`GET /ops/search`（全局搜索）、`GET /ops/diagnose`（排障向导）
- `GET /ops/ports/wall`、`GET /ops/ports/panel`（端口墙 / 端口面板）
- `GET /analysis/{network}/impact?node=&edge=`（故障影响模拟与关键节点排行）
- `GET /changes`、`GET /changes/runs`、`GET /changes/runs/{id}`、`GET /topology/{network}/timeline`、`GET /topology/{network}/timeline/{run_id}`
- `GET/PUT/DELETE /topology/{network}/layout`（拓扑布局持久化）
- `GET /alerts`、`GET /alerts/summary`、`POST /alerts/{id}/ack`、`POST /alerts/{id}/close`
- `GET /notifications`、`POST /notifications/read`、`POST /notifications/read-all`
- `GET /audit`、`GET /reports`、`POST /reports/generate`、`GET /reports/{name}`、`GET/PUT /settings/ops`
- `GET /system/diagnostics`、`GET /system/backup`、`GET /system/backups`、`POST /system/restore`
- `GET /requests/grid`（申请/审批弹窗用精简 C 段方块状态接口）
- `GET/PUT /settings/security`、`POST /security/unblock`、`GET /security/events`（公网安全策略、封禁解除与安全事件）
- `POST /device-exec/run`、`POST /device-exec/session`、`GET /device-exec/sessions`、`GET /device-exec/sessions/{id}`、`WS /device-exec/ws`（设备命令执行、交互式终端票据/会话/录制与日志查看）

## 相对原 TopoNet 的主要改进

- **架构**：桌面 GUI → Web 前后端分离；解析、存储、并发采集、调度、通知解耦为独立模块。
- **数据模型**：解析数据按 `(network_name, device_ip)` 隔离，修复原项目同 IP 跨网络互相覆盖的问题；增加索引与外键级联。
- **解析健壮性**：修复原 Cisco 正则缺列、H3C 详细头端口前缀、华为多邻居只取首个、ARP/MAC 多列变体、接口描述折行、VLAN 范围等已知问题；保留 `remote_vendor_hint` / `remote_model_hint` 提升未纳管节点可读性。
- **拓扑合并**：双向 LLDP 按两端接口归一化匹配合并为一条链路，识别并行链路（链路聚合/冗余），支持交互式拓扑与多格式导出。
- **新增分析**：拓扑体检（环路、单点故障、割点、孤立设备）、更完整的 VLAN 范围解析、MAC 归一化终端追踪。
- **安全**：移除源码中硬编码的企业微信 Secret、回调 AES Key 与 LLM API Key；配置统一在界面维护。
- **依赖精简**：移除 PySide6 / N2G / networkx 等桌面与绘图依赖，GraphML 与 Mermaid 均原生生成。

## 测试

```powershell
cd netpivot
python -m unittest discover -s tests -v
```

如设置环境变量 `NETPIVOT_REAL_SNAPSHOTS` 指向本机已有快照目录（目录结构 `该目录/网络名/批次目录/*.txt`），测试会自动追加真实快照解析验证（默认跳过，不影响普通测试）。

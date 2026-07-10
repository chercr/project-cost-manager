# 📊 AI 项目人力成本管理工具

> **Version 1.0** — 基于角色费率的项目人力成本核算与利润监控看板

---

## 项目简介

本项目是一套轻量级的**项目人力成本管理工具**，打通 PingCode 工时数据与自定义费率体系，自动计算每个项目的人力成本，并通过设置项目预算来实现**利润实时监控**。

### 核心能力

- 🔌 **可配置数据源** — 通过连接器模式对接 PingCode 等系统，支持多数据源管理
- 💰 **角色费率模型** — 按角色（架构师/高级/中级/初级）设定小时费率，人员只需分配角色，全局生效
- 📈 **成本看板** — KPI 概览、项目成本总览、成员成本明细、30 天趋势图
- 🧮 **利润计算** — `利润 = 预算 - 人力成本`，支持手动设置项目预算
- 🎯 **三 Tab 结构** — 成本看板 / 人员费率 / 系统配置，一页完成所有操作

### 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python 3.11 + Flask |
| 数据库 | SQLite（零配置，开箱即用） |
| 前端 | 单文件 HTML/CSS/JS（内嵌式 SPA） |
| 数据源 | PingCode REST API（支持 OAuth2 / API Key） |
| 架构 | 连接器模式（Connector Pattern），易于扩展新系统 |

---

## 项目结构

```
成本管理/
├── app.py                  # Flask 主程序（API 路由 + 前端 SPA）
├── config.py               # 全局配置（数据库路径、默认费率）
├── database.py             # 数据库初始化、表结构、CRUD 操作
├── calculate.py            # 成本计算引擎（项目汇总/成员明细/趋势）
├── sync_data.py            # 同步引擎 + 演示数据
├── connectors/
│   ├── __init__.py          # 连接器注册表
│   └── pingcode.py          # PingCode 连接器实现
├── cost_manager.db          # SQLite 数据库文件
├── pingcode.md              # PingCode API 参考文档
├── requirements.txt         # Python 依赖
└── README.md                # 本文件
```

### 数据库表

| 表名 | 用途 |
|------|------|
| `data_source_config` | 通用数据源配置（支持多种认证方式） |
| `dim_pingcode_project` | PingCode 项目信息（含预算字段） |
| `fact_worklog` | 工时记录（按项目+人员+日期去重） |
| `dim_role_rate` | 角色费率表（架构师/高级/中级...） |
| `dim_user_rate` | 人员 → 角色映射表 |

### 成本计算链路

```
fact_worklog.user_id → dim_user_rate.user_id → dim_user_rate.role
    → dim_role_rate.role → dim_role_rate.hourly_rate

人力成本 = Σ(工时 × 角色费率)
利    润 = 预算 − 人力成本
```

---

## 快速开始

### 环境要求

- Python 3.10+
- pip

### 安装依赖

```bash
pip install -r requirements.txt
```

### 演示模式（推荐首次体验）

无需配置任何数据源，直接使用内置演示数据：

```bash
# 1. 灌入演示数据（4 个项目 + 6 名成员 + 30 天工时）
python sync_data.py --demo

# 2. 启动服务
python app.py
```

浏览器打开 **http://127.0.0.1:5000** 即可看到完整的成本看板。

### 正式使用（连接真实 PingCode 数据源）

```bash
# 1. 启动服务
python app.py

# 2. 浏览器打开 http://127.0.0.1:5000
# 3. 进入 ⚙️ 系统配置 Tab → 添加 PingCode 数据源
# 4. 回到 📊 成本看板 → 点击同步
```

---

## 操作指南

系统采用**三 Tab 结构**，通过顶部导航栏切换：

### 📊 Tab 1 — 成本看板

主工作区，展示所有项目的成本与利润。

#### 功能区域

**① KPI 概览卡片（顶部四宫格）**
- 项目数、总人力成本、总利润、总投入工时
- 随筛选条件（进行中/已结束/全部）动态变化
- 利润为绿色表示盈利，橙色表示亏损

**② 状态筛选条**
- 🟢 **进行中** — 只看活跃项目
- ⚫ **已结束** — 只看结项项目
- 📋 **全部** — 查看所有项目

**③ 项目成本总览表**
- 展示每个项目的预算、人数、总工时、人力成本、利润
- **点击预算列** → 直接编辑项目预算
- **点击项目行** → 下方自动显示成员明细和成本趋势

**④ 成员成本明细**
- 点击项目后展示该项目每个成员的：角色、费率、工时、成本
- 成本按从高到低排序

**⑤ 近 30 天成本趋势**
- 柱状图展示项目每日人力成本
- 悬停可查看具体日期和金额

#### 设置项目预算

在项目表中，点击任意项目的「预算」列，输入金额即可。

```
利润 = 预算 − 人力成本  （自动实时计算）
```

---

### 👥 Tab 2 — 人员费率

管理角色费率体系和人员角色分配。

#### 功能区域

**① 角色费率卡片**
- 预设五个角色：架构师(600)、高级工程师(450)、中级工程师(300)、初级工程师(180)、测试工程师(200)
- 每个角色显示当前小时费率（元/小时）
- 支持新增、编辑、删除角色（删除前检查是否有人员引用）

**② 人员角色分配**
- 输入用户 ID、姓名，选择对应角色
- 分配后该人员的工时将按对应角色费率计算成本
- 展示所有已分配人员及其对应费率

> 💡 **费率策略**：角色费率修改后，全局即时生效，无需逐个调整人员。

---

### ⚙️ Tab 3 — 系统配置

管理数据源连接，支持 PingCode 等多种系统。

#### 功能区域

**① 数据源列表**
- 展示所有已配置的数据源
- 显示：名称、类型、API 地址、启用状态、上次同步时间
- 支持：同步、编辑、删除、测试连接

**② 添加/编辑数据源（弹窗）**

| 字段 | 说明 |
|------|------|
| 数据源类型 | 选择 PingCode（未来可扩展 CRM、Jira 等） |
| 名称 | 自定义名称，如「PingCode 生产环境」 |
| API 地址 | PingCode API 地址（公有云：`https://open.pingcode.com`） |
| 认证方式 | OAuth2（Client ID + Secret）或 API Key（直接填 Token） |
| 启用 | 开关控制是否参与同步 |

**③ 同步全部**
- 一键同步所有已启用的数据源
- 自动拉取项目和最近 90 天的工时数据

---

## 认证方式

PingCode 支持两种认证方式：

### 方式一：OAuth2（推荐）

1. 登录 PingCode → 企业后台 → 应用 → 凭据管理
2. 创建应用，获取 `Client ID` 和 `Client Secret`
3. 在本工具系统配置中添加数据源，选择 **OAuth2** 认证
4. 系统自动通过 `client_credentials` 换取访问令牌

### 方式二：API Key

1. 在 PingCode 后台生成 API Key（Bearer Token）
2. 在本工具系统配置中添加数据源，选择 **API Key** 认证
3. 直接粘贴 Token 即可

---

## 扩展新数据源

本工具采用**连接器模式**，新增数据源只需三步：

1. 在 `connectors/` 目录下新建模块（如 `crm.py`）
2. 实现以下接口：
   - `get_token(config)` — 认证获取令牌
   - `fetch_projects(config, token)` — 拉取项目
   - `fetch_worklogs(config, token, project_id, start, end)` — 拉取工时
   - `save_projects(source_id, projects)` — 写入数据库
   - `save_worklogs(source_id, project_id, logs)` — 写入数据库
3. 在 `connectors/__init__.py` 注册新类型：
   ```python
   REGISTRY = {"pingcode": pingcode, "crm": crm}
   TYPE_META = [..., {"type": "crm", "label": "CRM", "description": "CRM 系统"}]
   ```

---

## 命令行工具

### 灌入演示数据
```bash
python sync_data.py --demo
```
生成 4 个项目、6 名成员、30 天模拟工时数据，供演示使用。

### 手动全量同步
```bash
python sync_data.py
```
同步所有已启用的数据源（不含 `--demo` 时）。

### 删除数据库重新开始
```bash
# Windows
del cost_manager.db

# Linux / macOS
rm cost_manager.db
```
再次启动 `python app.py` 会自动重建数据库。

---

## 环境变量（可选）

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `PINGCODE_BASE_URL` | `https://open.pingcode.com` | PingCode API 地址 |
| `PINGCODE_CLIENT_ID` | (空) | PingCode OAuth2 Client ID |
| `PINGCODE_CLIENT_SECRET` | (空) | PingCode OAuth2 Client Secret |

也可在系统配置界面中手动添加，无需设置环境变量。

---

## 下一步计划

- [ ] 前后端分离 — 将前端 SPA 从 `app.py` 拆出为独立文件
- [ ] Docker 化 — Dockerfile + docker-compose，方便部署
- [ ] 配置外置 — `.env` 文件统一管理敏感凭据
- [ ] 接入 CRM 数据源 — 自动获取合同收入，实现收入/成本完整闭环
- [ ] 报表导出 — 支持 Excel/PDF 导出成本报表

---

## License

MIT License

---

*Made with ❤️ by chercr | Version 1.0 — 2026-07-10*

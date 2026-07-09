# 项目人力成本管理工具

## 当前状态

Phase 1 MVP — 功能完整，可本地运行。三 Tab 结构（成本看板 / 人员费率 / 系统配置）。

## 启动方式

```bash
cd D:\成本管理

# 演示模式（1条模拟数据，快速看效果）
python sync_data.py --demo
python app.py
# → http://127.0.0.1:5000

# 生产模式（不需要模拟数据时）
python app.py
# → 先到 ⚙️ 系统配置 添加 PingCode 数据源
# → 回到 📊 成本看板 点同步

# 删除数据库重新开始
rm cost_manager.db
```

## 技术栈

- Python 3.11 + Flask + SQLite
- 前端：单文件 HTML/CSS/JS（内嵌在 app.py 的 DASHBOARD_HTML 字符串中）
- PingCode REST API（open.pingcode.com）

## 项目结构

```
D:\成本管理\
├── app.py              # Flask 主程序（API + 前端 HTML）
├── config.py           # 全局配置
├── database.py         # 数据库初始化、表结构、CRUD
├── calculate.py        # 成本计算逻辑
├── sync_data.py        # 同步引擎 + 演示数据
├── connectors/
│   ├── __init__.py     # 连接器注册表
│   └── pingcode.py     # PingCode 连接器
├── cost_manager.db     # SQLite 数据库
├── pingcode.md         # PingCode API 参考
└── 新建文本文档.md      # 原始需求文档
```

## 数据库表

| 表 | 用途 |
|----|------|
| `data_source_config` | 通用数据源配置（PingCode/CRM/...） |
| `dim_pingcode_project` | PingCode 项目（含 budget 预算字段） |
| `fact_worklog` | 工时记录 |
| `dim_role_rate` | 角色费率（架构师 600, 高级 450...） |
| `dim_user_rate` | 人员→角色映射 |

## 成本计算链路

```
fact_worklog.user_id → dim_user_rate.user_id → dim_user_rate.role
    → dim_role_rate.role → dim_role_rate.hourly_rate
人力成本 = Σ(工时 × 角色费率)
利润 = 预算 − 人力成本
```

## 认证方式

PingCode 支持两种（默认 OAuth2）：
- **OAuth2**: Client ID + Client Secret → 换取 token
- **API Key**: 直接粘贴 Bearer Token

凭据在 ⚙️ 系统配置 Tab → 添加/编辑数据源。

## 下一步计划

1. **前后端分离** —— 前端 HTML/JS/CSS 从 app.py 拆出到独立文件
2. **Docker 化** —— Dockerfile + docker-compose，方便客户部署
3. **配置外置** —— .env 文件管理凭据

## 已知问题

- PingCode 认证目前未调通（凭据被服务器拒绝，需确认私有部署地址）
- 前端 CSS 略显粗糙，产品化后可美化

---

*最后更新: 2026-07-09*

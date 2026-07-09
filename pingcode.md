---
name: pingcode
description: 调用 PingCode REST API 进行各类系统对接操作
---

# PingCode API 集成技能

通过 PingCode REST API (open.pingcode.com) 完成项目管理、工作项、成员、工时等各类操作。

## 前置条件

使用前需要知道以下信息（请向用户确认）：

1. **API 地址** — 公有云: `https://open.pingcode.com`，私有部署: `https://{域名}/open`
2. **认证凭据** — `client_id` + `client_secret`（在企业后台 > 应用 > 凭据管理中创建）
3. **Token** — 如果用户已有 token，直接使用；否则先获取

## 通用规则

- 所有请求 Header: `Authorization: Bearer {token}`, `Content-Type: application/json`
- 时间: 10位 Unix 时间戳
- 分页: `page_size`(默认30,最大100) + `page_index`(从0开始)，响应含 `total`
- 频率限制: 200次/分钟，超限等 `x-pc-retry-after` 秒后重试
- 所有接口完整文档在: `D:/pingcode/api_data.js`

## 认证

### 获取企业令牌（最常用，管理员权限）
```
GET /v1/auth/token?grant_type=client_credentials&client_id={CLIENT_ID}&client_secret={SECRET}
```
响应: `{"access_token": "...", "token_type": "Bearer", "expires_in": 2592000}`

### 获取用户令牌（以特定用户身份操作）
```
# Step 1: 用户打开这个链接授权
GET {oauth2_root}/authorize?client_id={CLIENT_ID}&response_type=code&redirect_uri={REDIRECT_URI}

# Step 2: 用 code 换 token
GET /v1/auth/token?grant_type=authorization_code&client_id={CLIENT_ID}&client_secret={SECRET}&code={CODE}&redirect_uri={REDIRECT_URI}
```

## API 模块速查

完整的 API 定义在 `D:/pingcode/api_data.js`，以下是主要模块：

### 项目管理 (`/v1/pjm`)
| 操作 | 方法 | 路径 |
|------|------|------|
| 项目列表 | GET | `/v1/pjm/projects` |
| 创建项目 | POST | `/v1/pjm/projects` |
| 获取项目 | GET | `/v1/pjm/projects/{id}` |
| 更新项目 | PATCH | `/v1/pjm/projects/{id}` |
| 项目成员 | GET | `/v1/pjm/projects/{id}/members` |

### 工作项 (`/v1/pjm/work_items`) — 最核心
| 操作 | 方法 | 路径 |
|------|------|------|
| 工作项列表 | GET | `/v1/pjm/work_items` |
| 创建 | POST | `/v1/pjm/work_items` |
| 获取单个 | GET | `/v1/pjm/work_items/{id}` |
| 部分更新 | PATCH | `/v1/pjm/work_items/{id}` |
| 批量更新 | PATCH | `/v1/pjm/work_items/batch` |
| 删除 | DELETE | `/v1/pjm/work_items/{id}` |

创建工作项必填: `project_id`, `type_id`, `title`
可选: `description`, `state_id`, `priority_id`, `assignee_id`, `parent_id`, `sprint_id`, `start_at`, `end_at`, `story_points`, `properties`, `participant_ids`

工作项系统类型: epic, feature, story, phase, milestone, requirement, task, bug, issue

查询工作项支持的过滤参数（全部可选）:
`project_ids`, `type_ids`, `parent_ids`, `assignee_ids`, `state_ids`, `priority_ids`, `sprint_ids`, `board_ids`, `version_ids`, `tag_ids`, `identifier`, `keywords`, `start_between`, `end_between`, `created_between`, `updated_between`, `phase_ids`

### 迭代 (`/v1/pjm/projects/{id}/sprints`)
### 工时 (`/v1/workloads`)
### 评论 (`/v1/comments`)
### 附件 (`/v1/attachments`)
### 成员 (`/v1/directory/users`)
### 部门 (`/v1/directory/departments`)
### 团队 (`/v1/directory/groups`)
### 日志 (`/v1/logs`)

## 可用工具

项目中已有 Python 客户端库 `D:/pingcode/pingcode_api.py`，可以用它快速调用。但大多数操作直接用 curl 调用 API 即可。

## 工作流程

1. **先确认** — 用户有没有 token？没有就先获取企业令牌
2. **查文档** — 不确定 endpoint 参数时，读 `D:/pingcode/api_data.js` 查具体参数
3. **执行** — 用 curl 调用 API，返回结果给用户
4. **错误处理** — 401=认证失败，429=频率限制(等xx秒重试)，400=参数错误

## 示例对话

用户: "帮我创建一个工作项"
→ 先问: 在哪个项目？什么类型？标题是什么？
→ 然后 POST `/v1/pjm/work_items`

用户: "查一下 SCR-1 这个工作项"
→ GET `/v1/pjm/work_items?identifier=SCR-1`

用户: "把 SCR-1 分配给张三"
→ 先查 SCR-1 的 id，再查张三的 user_id，然后 PATCH 更新 assignee_id

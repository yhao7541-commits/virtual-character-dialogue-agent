# 多角色聊天 Web MVP 产品与技术方案

## 1. 当前判断

现有项目已经具备角色提示词、LangGraph 对话、长期记忆、RAG、语音和评测雏形，但仍是本地开发原型。最影响真实用户使用的不是继续增加模型能力，而是身份、数据归属、稳定会话和可恢复性。

## 2. 优先级

### P0：必须先完成

1. 服务端返回并持有唯一 `conversation_id`。
2. 邮箱密码注册登录与 HttpOnly 会话 Cookie。
3. 会话、记忆和私有角色的数据所有权校验。
4. 会话列表、历史消息恢复和删除。
5. 私有角色创建、编辑和删除。
6. 将确定性安全节点接入默认聊天图。

### P1：形成可用产品

1. 普通用户界面与开发调试界面分离。
2. 登录、角色管理、会话切换和空状态。
3. 后台记忆写入后的刷新提示与重新加载。
4. PWA 元数据、部署环境变量和运行文档。

### P2：验证后再做

1. 公开角色广场、分享和审核。
2. 支付、订阅和配额。
3. 原生 App、消息推送和多端同步。
4. 微服务、消息队列和独立向量服务。

## 3. 架构选择

继续使用模块化单体：

```text
React/PWA
   │  same-origin JSON + HttpOnly Cookie
FastAPI /api/v1
   ├── AuthStore (SQLite)
   ├── CharacterManager (预设 JSON + 私有角色 SQLite)
   ├── ConversationStore (现有 JSON，补所有权与历史 API)
   ├── AgentOrchestrator (LangGraph + Safety)
   ├── Memory (现有 user/character 文件隔离)
   ├── RAG / Voice
   └── Harness
```

第一轮不迁移现有消息和记忆文件。身份、会话令牌和私有角色使用 SQLite；现有会话 JSON 增加时间戳和严格所有权校验。这样既能完成多用户闭环，也不会破坏已有本地数据。

## 4. 数据模型

### users

- `id`：服务端 UUID。
- `email`：规范化后唯一。
- `password_hash`：`scrypt` 参数、盐和摘要组合。
- `created_at`。

### sessions

- `token_hash`：只保存随机令牌的 SHA-256 摘要。
- `user_id`。
- `expires_at`、`created_at`。

Cookie 使用 `HttpOnly`、`SameSite=Lax`，生产环境启用 `Secure`。

### private_characters

- `id`、`owner_id`。
- `name`、`profile`、`personality`、`speaking_style`、`boundaries`。
- `welcome_description`。
- `created_at`、`updated_at`。

系统预设角色仍来自版本控制内的 JSON，并标记为只读。私有角色只能由创建者读取和修改。

### conversations

沿用 `data/conversations/{id}.json`，新增 `created_at`、`updated_at` 和消息 `created_at`。消费者接口只允许当前登录用户访问匹配 `user_id` 的会话；已有会话的角色不可被覆盖。

## 5. 消费者 API

- `POST /api/v1/auth/register`
- `POST /api/v1/auth/login`
- `POST /api/v1/auth/logout`
- `GET /api/v1/auth/me`
- `GET/POST /api/v1/characters`
- `GET/PATCH/DELETE /api/v1/characters/{id}`
- `POST /api/v1/chat`
- `GET /api/v1/conversations`
- `GET/DELETE /api/v1/conversations/{id}`
- `GET /api/v1/memory?character_id=...`
- `DELETE /api/v1/memory/topics/{path}?character_id=...`

旧 `/api` 暂时保留为开发兼容接口；新版前端只调用 `/api/v1`。

## 6. 关键契约

- 新聊天请求不接受 `user_id`，身份只能从 Cookie 得到。
- `ChatResponse` 必须返回真实 `conversation_id`。
- 客户端继续会话时，服务端验证会话存在、属于当前用户并绑定当前角色。
- 私有角色 ID 由服务端生成，不能覆盖系统角色。
- 一个用户的会话、私有角色或记忆对另一个用户统一返回 404，避免暴露资源是否存在。
- 模型输出在持久化之前经过确定性安全节点。

## 7. 前端信息架构

- 未登录：登录/注册页。
- 已登录：左侧角色与会话，中间聊天，右侧记忆。
- 私有角色：同一弹窗完成创建和编辑；系统角色只读。
- 调试模式：显式开关后才显示 RAG、Trace 和 Harness。
- 移动端：角色/会话抽屉化，聊天保持主任务优先。

## 8. 验收标准

- 两个账号无法互相读取会话、私有角色和记忆。
- 首条消息响应中的会话 ID 与服务端落盘 ID 完全一致。
- 刷新页面、重新登录和切换角色后可恢复历史。
- 系统角色不可修改，私有角色 CRUD 完整。
- 安全检查出现在每次默认聊天 Trace 中，并在违规时替换输出。
- 旧的 290 项测试不回退，新消费者接口增加覆盖，前端生产构建成功。

# 商业 AI 陪伴核心（Phase 10）实施计划

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有账户与多用户会话基础上，交付可供受控封闭试点的中文文字陪伴闭环：三种陪伴方式、正式产品聊天、确认式记忆、一次性站内回访和可恢复的幂等请求。

**Architecture:** 保留旧 `/api` 与 LangGraph 开发路径不变，在 `/api/v1` 下增加职责单一的陪伴服务。产品服务只从 SQL 数据库读取有界历史、已批准记忆和合法回访，通过 `AgentOrchestrator` 的纯 LLM 生成方法产生回复，再以短事务原子写入一轮消息、提案和请求结果。记忆必须由用户批准；前端只服务固定角色 `character_001`（云翎）。

**Tech Stack:** Python 3.11+、FastAPI、Pydantic、SQLAlchemy 2.x、Alembic、LangChain message types、Pytest、React 19、TypeScript、Vite。

---

## 范围和约束

- 正式角色固定为 `character_001`，展示名固定为“云翎”，不增加角色选择器。
- 产品聊天不运行旧 LangGraph，不读写旧文件会话/记忆，不调用旧 RAG 或后台任务。
- 本阶段不实现支付、语音、角色市场、分析 SDK 和 Phase 11 完整安全产品化；只能用于本地验证和受控封闭试点。
- 所有 V1 接口从认证依赖获取用户身份；跨用户记录统一按不存在处理。
- 任何模型失败、提取失败或持久化失败都不能留下孤立的用户消息。
- 不修改无关旧开发页面与旧接口语义。

## 预计文件

### 新增

- `app/companion/__init__.py`
- `app/companion/constants.py`
- `app/companion/modes.py`
- `app/companion/prompts.py`
- `app/companion/memory_service.py`
- `app/companion/follow_up_service.py`
- `app/companion/chat_service.py`
- `app/api/v1/chat.py`
- `app/api/v1/memories.py`
- `app/api/v1/follow_ups.py`
- `alembic/versions/20260719_0002_companion_core.py`
- `tests/unit/test_companion_models.py`
- `tests/unit/test_companion_modes.py`
- `tests/unit/test_companion_prompts.py`
- `tests/unit/test_orchestrator_product_generation.py`
- `tests/unit/test_companion_memory_service.py`
- `tests/unit/test_follow_up_service.py`
- `tests/unit/test_chat_service.py`
- `tests/integration/test_v1_companion_chat_api.py`
- `tests/integration/test_v1_memory_api.py`
- `tests/integration/test_v1_follow_up_api.py`
- `tests/integration/test_v1_companion_flow.py`
- `web/src/api/companionApi.ts`
- `web/src/stores/productChatStore.ts`

### 修改

- `app/core/config.py`
- `.env.example`
- `app/db/models.py`
- `app/agent/orchestrator.py`
- `app/conversations/service.py`
- `app/api/v1/schemas.py`
- `app/api/v1/conversations.py`
- `app/api/v1/router.py`
- `app/main.py`
- `tests/integration/test_database_migration.py`
- `tests/unit/test_conversation_service.py`
- `tests/unit/test_product_frontend_contract.py`
- `web/src/types.ts`
- `web/src/pages/ProductHomePage.tsx`
- `web/src/App.tsx`
- `web/src/stores/authStore.ts`
- `web/src/styles.css`
- `README.md`

---

### Task 0：确认隔离基线

**Files:** 无应用代码修改。

- [x] **Step 1：确认分支和工作树干净**

运行：

```powershell
git branch --show-current
git status --short
git check-ignore .worktrees
```

预期：分支为 `codex/companion-core`，状态为空，`.worktrees` 被忽略。

- [x] **Step 2：初始化独立依赖**

运行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
npm ci --prefix web
```

- [x] **Step 3：运行基线验证**

运行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests
.\.venv\Scripts\python.exe -m ruff check app harness tests
npm run build --prefix web
```

预期：Pytest 404 项通过，Ruff 和前端构建退出码为 0。随后串行运行：

```powershell
.\.venv\Scripts\python.exe -m harness.runners.run_all
```

预期：命令退出码为 0；已知基线分数为 `0.16666666666666666`，失败用例仅为
`memory:memory_001`、`rag:rag_001`、`skill_routing:skill_001`、
`skill_routing:skill_002`。出现新增失败时停止实施并定位。

---

### Task 1：增加配置、数据模型和迁移

**Files:**

- Create: `tests/unit/test_companion_models.py`
- Modify: `tests/unit/test_product_config.py`
- Modify: `tests/integration/test_database_migration.py`
- Modify: `app/core/config.py`
- Modify: `.env.example`
- Modify: `app/db/models.py`
- Create: `alembic/versions/20260719_0002_companion_core.py`

- [x] **Step 1：先写配置和模型失败测试**

覆盖：

```python
assert settings.product_timezone == "Asia/Shanghai"
assert settings.chat_request_timeout_seconds == 300
assert settings.support_mode_confidence_threshold == 0.65
assert ChatRequest.__table__.c.request_id is not None
assert MemoryProposal.__table__.c.reason_code is not None
assert CompanionMemory.__table__.c.follow_up_status is not None
```

并断言：

- `chat_requests` 有 `(user_id, request_id)` 唯一约束；
- `companion_memories.proposal_id` 唯一；
- 状态、种类、来源和敏感等级都有数据库检查约束；
- 消息有 `(conversation_id, created_at, id)` 索引；
- 记忆有 `(user_id, companion_id, updated_at, id)` 索引。

- [x] **Step 2：运行定向测试并确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_product_config.py tests/unit/test_companion_models.py tests/integration/test_database_migration.py -q
```

- [x] **Step 3：实现最小配置和模型**

增加配置字段：

```python
product_timezone: str = "Asia/Shanghai"
chat_request_timeout_seconds: int = 300
support_mode_confidence_threshold: float = 0.65
```

新增 `ChatRequest`、`MemoryProposal`、`CompanionMemory`，严格使用规格中的字段、
检查约束、唯一约束和 UTC 时间。不要添加关系层或通用仓储抽象。

- [x] **Step 4：编写可升级、可降级迁移**

迁移 revision 固定为 `20260719_0002_companion_core`，down revision 使用现有迁移
脚本内的真实 revision `20260717_0001`（该脚本文件名为
`20260717_0001_product_foundation.py`）。创建三张表和两类查询索引，降级按依赖逆序删除。

- [x] **Step 5：验证并提交**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_product_config.py tests/unit/test_companion_models.py tests/integration/test_database_migration.py -q
.\.venv\Scripts\python.exe -m ruff check app tests/unit/test_companion_models.py tests/unit/test_product_config.py tests/integration/test_database_migration.py
git add app/core/config.py app/db/models.py .env.example alembic/versions/20260719_0002_companion_core.py tests/unit/test_product_config.py tests/unit/test_companion_models.py tests/integration/test_database_migration.py
git commit -m "feat: add companion core data model"
```

---

### Task 2：增加稳定游标和有界消息历史

**Files:**

- Modify: `app/conversations/service.py`
- Modify: `app/api/v1/schemas.py`
- Modify: `app/api/v1/conversations.py`
- Modify: `tests/unit/test_conversation_service.py`
- Modify: `tests/integration/test_v1_conversations_api.py`

- [x] **Step 1：写失败测试**

测试默认 `limit=50`、范围 `1..100`、最新页选择、页内升序、下一页无重复，
以及格式错误或结构不合法的游标返回 `422 invalid_cursor`。游标编码 `(created_at, id)`，
但对客户端保持不透明。

- [x] **Step 2：确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_conversation_service.py tests/integration/test_v1_conversations_api.py -q
```

- [x] **Step 3：实现最小分页**

让消息响应变为：

```json
{"items": [], "next_cursor": null}
```

服务按 `(created_at, id)` 倒序取 `limit + 1`，截断后反转为升序返回；游标使用
URL-safe Base64 编码的版本化 JSON，并严格校验形状和时间。

- [x] **Step 4：验证并提交**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_conversation_service.py tests/integration/test_v1_conversations_api.py -q
git add app/conversations/service.py app/api/v1/schemas.py app/api/v1/conversations.py tests/unit/test_conversation_service.py tests/integration/test_v1_conversations_api.py
git commit -m "feat: paginate product message history"
```

---

### Task 3：实现陪伴方式和提示词构建

**Files:**

- Create: `app/companion/__init__.py`
- Create: `app/companion/constants.py`
- Create: `app/companion/modes.py`
- Create: `app/companion/prompts.py`
- Create: `tests/unit/test_companion_modes.py`
- Create: `tests/unit/test_companion_prompts.py`

- [x] **Step 1：写方式选择失败测试**

测试优先级：

1. 请求覆盖：`request_override/1.0`；
2. 分类器 `explicit_text`；
3. 高置信 `inferred`；
4. 低于阈值用账户偏好：`preference_fallback`；
5. 分类器异常用 `listen/error_fallback`。

请求只允许 `listen`、`comfort`、`problem_solve`；内部额外允许 `neutral`。
为自动路径新增 `LLMSupportModeClassifier`：使用已配置的记忆/分类 LLM 输出严格 JSON，
校验 `mode/emotion/confidence/source`，无效输出抛出分类错误并由选择层回退。

- [x] **Step 2：写提示词失败测试**

构造纯数据 `CompanionTurnContext`，断言：

- 角色配置来自 `app/characters/profiles/character_001.json`，缺失时给出不泄露路径的配置错误；
- 最近 16 条完成消息保持升序；
- 最近 8 条已批准、未删除、同角色记忆保持用于阅读的升序；
- 可选回访独立加入；
- 当前输入只出现一次且是最后一个 `HumanMessage`；
- `listen`、`comfort`、`problem_solve`、`neutral` 四种内部方式行为契约、
  AI 身份边界和禁止操控性话术进入系统提示词；`neutral` 保持普通对话，
  不把一般话题强行解释为情绪问题。

- [x] **Step 3：运行并确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_companion_modes.py tests/unit/test_companion_prompts.py -q
```

- [x] **Step 4：实现纯函数和窄协议**

`SupportModeClassifier` 只分类，不访问数据库、不做安全判断、不生成回复；
`LLMSupportModeClassifier` 是正式运行实现，通过注入的分类 LLM 返回严格 JSON。
`build_companion_messages(context)` 只返回 LangChain 消息，不接受 Session 或 ORM 对象。

- [x] **Step 5：验证并提交**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_companion_modes.py tests/unit/test_companion_prompts.py -q
.\.venv\Scripts\python.exe -m ruff check app/companion tests/unit/test_companion_modes.py tests/unit/test_companion_prompts.py
git add app/companion tests/unit/test_companion_modes.py tests/unit/test_companion_prompts.py
git commit -m "feat: build companion mode and prompt context"
```

---

### Task 4：增加 AgentOrchestrator 纯生成入口

**Files:**

- Modify: `app/agent/orchestrator.py`
- Create: `tests/unit/test_orchestrator_product_generation.py`
- Modify: `tests/unit/test_orchestrator_reply_flow.py`

- [x] **Step 1：写失败测试**

注入记录型 `BaseLLMClient` 和会抛错的旧 graph，调用新方法并断言：

- 只调用 `llm_client.generate(messages)`；
- 不调用 graph、RAG、旧文件持久化、旧记忆提取或后台调度；
- 返回去空白的文本、耗时以及可持久化的 provider/model；
- 空回复报稳定错误；
- 旧 `chat()` 行为测试保持通过。

- [x] **Step 2：确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_orchestrator_product_generation.py tests/unit/test_orchestrator_reply_flow.py -q
```

- [x] **Step 3：实现最小纯生成方法**

新增不可变结果对象和异步方法，例如：

```python
@dataclass(frozen=True)
class ProductGeneration:
    text: str
    latency_ms: int
    provider: str | None
    model: str | None

async def generate_product_reply(
    self, messages: list[BaseMessage]
) -> ProductGeneration:
    ...
```

若底层 `generate` 为同步调用，用 `asyncio.to_thread`，不要复用 `chat()`。

- [x] **Step 4：验证并提交**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_orchestrator_product_generation.py tests/unit/test_orchestrator_reply_flow.py -q
git add app/agent/orchestrator.py tests/unit/test_orchestrator_product_generation.py tests/unit/test_orchestrator_reply_flow.py
git commit -m "feat: add pure product reply generation"
```

---

### Task 5：实现确认式记忆服务和 API

**Files:**

- Create: `app/companion/memory_service.py`
- Create: `app/api/v1/memories.py`
- Modify: `app/api/v1/schemas.py`
- Modify: `app/api/v1/router.py`
- Create: `tests/unit/test_companion_memory_service.py`
- Create: `tests/integration/test_v1_memory_api.py`

- [x] **Step 1：写提取和敏感性失败测试**

覆盖严格 JSON、未知枚举、超长内容、调用失败均降级为零提案；同一来源消息按
`(kind, NFKC+折叠空白内容, follow_up_at UTC)` 精确去重。只允许原因码
`future_event`、`stated_preference`、`explicit_follow_up`、`emotion_context`。

敏感性策略必须阻止认证凭据、政府证件号、健康诊断/治疗/用药/危机细节、性经历、
精确地址、直接联系方式、银行/支付/债务/详细财务信息；同一策略必须用于提取、
编辑提案和修改记忆。

- [x] **Step 2：写状态机/API 失败测试**

覆盖：

- 提案列表和记忆列表的所有权、过滤、稳定游标；
- approve、reject、edit-and-approve 的事务一致性；
- 相同终态动作幂等，不同终态或不同编辑内容 `409 proposal_resolved`；
- `proposal_id` 唯一约束收敛并发批准；
- 编辑内容长度 `1..500`，无时区时间 `422`，非空 `follow_up_at` 必须是未来时间；
- 记忆修改、显式 `follow_up_at: null`、软删除和重复删除 `404`；
- `dismissed/completed` 不可由普通编辑重新激活。

- [x] **Step 3：确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_companion_memory_service.py tests/integration/test_v1_memory_api.py -q
```

- [x] **Step 4：实现服务和接口**

接口：

```text
GET    /api/v1/memory-proposals
POST   /api/v1/memory-proposals/{id}/approve
PATCH  /api/v1/memory-proposals/{id}
POST   /api/v1/memory-proposals/{id}/reject
GET    /api/v1/memories
PATCH  /api/v1/memories/{id}
DELETE /api/v1/memories/{id}
```

Pydantic 请求模型使用 `extra="forbid"`；响应不暴露 `user_id`、`proposal_id`
或提取器内部字段。

- [x] **Step 5：验证并提交**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_companion_memory_service.py tests/integration/test_v1_memory_api.py -q
.\.venv\Scripts\python.exe -m ruff check app/companion/memory_service.py app/api/v1/memories.py tests/unit/test_companion_memory_service.py tests/integration/test_v1_memory_api.py
git add app/companion/memory_service.py app/api/v1/memories.py app/api/v1/schemas.py app/api/v1/router.py tests/unit/test_companion_memory_service.py tests/integration/test_v1_memory_api.py
git commit -m "feat: add user-approved companion memories"
```

---

### Task 6：实现一次性到期回访

**Files:**

- Create: `app/companion/follow_up_service.py`
- Create: `app/api/v1/follow_ups.py`
- Modify: `app/api/v1/router.py`
- Create: `tests/unit/test_follow_up_service.py`
- Create: `tests/integration/test_v1_follow_up_api.py`

- [x] **Step 1：写失败测试**

覆盖：

- due 只返回当前用户、`character_001`、未删除、到期、`pending` 的记忆；
- 按 `(follow_up_at, id)` 升序，默认 1、范围 `1..10`；
- 查询不改状态；
- `show: pending -> shown`，重复 show 幂等；
- `dismiss: pending|shown -> dismissed`，重复 dismiss 幂等；
- 跨用户/跨角色为 `404`，相反终态动作 `409 follow_up_resolved`。

- [x] **Step 2：确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_follow_up_service.py tests/integration/test_v1_follow_up_api.py -q
```

- [x] **Step 3：实现服务和三个接口**

```text
GET  /api/v1/follow-ups/due?limit=1
POST /api/v1/follow-ups/{memory_id}/show
POST /api/v1/follow-ups/{memory_id}/dismiss
```

继续回访不增加独立接口，只由聊天请求携带 `follow_up_memory_id`。

- [x] **Step 4：验证并提交**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_follow_up_service.py tests/integration/test_v1_follow_up_api.py -q
git add app/companion/follow_up_service.py app/api/v1/follow_ups.py app/api/v1/router.py tests/unit/test_follow_up_service.py tests/integration/test_v1_follow_up_api.py
git commit -m "feat: add due companion follow ups"
```

---

### Task 7：实现幂等产品聊天服务和 API

**Files:**

- Create: `app/companion/chat_service.py`
- Create: `app/api/v1/chat.py`
- Modify: `app/api/v1/schemas.py`
- Modify: `app/api/v1/router.py`
- Modify: `app/main.py`
- Create: `tests/unit/test_chat_service.py`
- Create: `tests/integration/test_v1_companion_chat_api.py`

- [x] **Step 1：写请求校验和上下文失败测试**

覆盖已认证且完成引导、固定角色活跃会话、消息去首尾空白后 `1..4000`、UUID
`request_id`、显式方式枚举、回访所有权/角色/到期/状态。断言提示词只读取最近
16 条完成消息和最近 8 条已批准记忆，当前输入只出现一次。

- [x] **Step 2：写幂等和事务失败测试**

覆盖：

- 指纹由规范化 `conversation_id/message/support_mode/follow_up_memory_id` 计算；
- 第一短事务只创建 `in_progress` 请求，不创建消息；
- 相同成功请求从数据库重建原响应，模型只调用一次；
- 相同 ID 不同指纹为 `409 request_id_conflict`；
- 300 秒内相同处理中请求为 `409 request_in_progress`；
- 遗留请求原子改为 `failed/request_abandoned` 并返回稳定终态；
- provider 失败为 `failed/reply_provider_failed`，零消息、零提案；
- 第二事务原子写两条消息、安全提案、会话时间和可选 `completed` 回访；
- 持久化失败不返回模型文本，并尽力记录 `failed/persistence_failed`；
- 并发相同请求由唯一约束收敛。

- [x] **Step 3：确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_chat_service.py tests/integration/test_v1_companion_chat_api.py -q
```

- [x] **Step 4：实现服务协议和错误映射**

`ChatService` 依赖 Session factory、分类器、纯回复生成器、提案提取器和 clock，
不直接构造具体模型。在 `app/main.py` 的组合根创建 `LLMSupportModeClassifier`，
使用已注入的记忆/分类 LLM，并把同一实例注入 V1 chat service；没有
`support_mode` 的正式请求必须经过这条自动分类路径。实现：

```text
POST /api/v1/chat
```

成功响应包含 request/conversation ID、最终方式与来源、两条消息和安全提案。
明确错误使用稳定 detail code；所有权错误统一 `404`。

- [x] **Step 5：验证旧路径未回归**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_chat_service.py tests/integration/test_v1_companion_chat_api.py tests/integration/test_chat_api.py tests/integration/test_chat_persistence.py tests/unit/test_orchestrator_basic_chat.py -q
```

- [x] **Step 6：提交**

```powershell
git add app/companion/chat_service.py app/api/v1/chat.py app/api/v1/schemas.py app/api/v1/router.py app/main.py tests/unit/test_chat_service.py tests/integration/test_v1_companion_chat_api.py
git commit -m "feat: add idempotent companion chat"
```

---

### Task 8：实现中文消费端陪伴聊天页

**Files:**

- Create: `web/src/api/companionApi.ts`
- Create: `web/src/stores/productChatStore.ts`
- Modify: `web/src/types.ts`
- Modify: `web/src/pages/ProductHomePage.tsx`
- Modify: `web/src/App.tsx`
- Modify: `web/src/stores/authStore.ts`
- Modify: `web/src/styles.css`
- Modify: `tests/unit/test_product_frontend_contract.py`

- [x] **Step 1：先写静态前端契约失败测试**

断言：

- 固定 `COMPANION_ID = "character_001"` 和展示名“云翎”；
- 正式页面提供“听我说说 / 安慰我一下 / 陪我理一理”三种单轮快捷方式；
- 调用当前会话、分页消息、聊天、提案批准/修改/拒绝、到期回访 show/dismiss；
- 回访卡只在 show 成功后渲染；
- 待发送轮次以账户+会话作用域存入 `sessionStorage`；
- 网络未知结果保留原 `request_id`，明确终态才换 ID；
- logout、401、账户切换、会话失效时清除待发送轮次；
- 页面明确“AI 陪伴，不是真人”，不声称心理治疗。

- [x] **Step 2：确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_product_frontend_contract.py -q
```

- [x] **Step 3：实现类型、API 和请求恢复状态**

`companionApi.ts` 只包装 V1 接口。`productChatStore.ts` 只管理一个待发送轮次，
键必须包含当前用户 ID 与会话 ID。将清理函数接入 `clearAuth()`；不要把消息内容写入
`localStorage`。

- [x] **Step 4：将占位首页替换为正式聊天 UI**

页面至少包含：

- 云翎标题、AI 身份提示和退出；
- 有界历史消息区与“加载更早消息”；
- 三种方式按钮、输入框、发送中/重试状态；
- 内联记忆确认卡（记住、修改后记住、不记）；
- 单个到期回访卡（继续聊、先忽略）；
- 空状态、网络错误和可重试提示。

保持既有认证、新用户引导和开发页面开关不变。

- [x] **Step 5：验证并提交**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_product_frontend_contract.py -q
npm run build --prefix web
git add web/src/api/companionApi.ts web/src/stores/productChatStore.ts web/src/types.ts web/src/pages/ProductHomePage.tsx web/src/App.tsx web/src/stores/authStore.ts web/src/styles.css tests/unit/test_product_frontend_contract.py
git commit -m "feat: add Chinese companion chat experience"
```

---

### Task 9：端到端回归、文档和交付

**Files:**

- Modify: `README.md`
- Modify: `docs/superpowers/plans/2026-07-19-commercial-ai-companion-core.md`
- Create: `tests/integration/test_v1_companion_flow.py`

- [x] **Step 1：新建端到端集成场景**

新建 `tests/integration/test_v1_companion_flow.py`，完成：

1. 注册并完成引导；
2. 创建/获取 `character_001` 活跃会话；
3. 发送聊天并得到两条持久化消息；
4. 批准或编辑一条提案；
5. 将回访时间推进为到期，show 后继续聊天；
6. 验证回访变为 completed；
7. 使用第二个账户验证会话、消息、提案、记忆和回访均不可见。

- [x] **Step 2：更新 README**

写清：

- 迁移命令和新增环境变量；
- 正式产品入口与固定角色；
- mock LLM 本地演示步骤；
- Phase 10 仅限受控试点，支付与完整危机安全能力尚未交付；
- 旧开发接口仍存在但不是产品数据源。

- [x] **Step 3：运行迁移往返验证**

对临时 SQLite 数据库运行：

```powershell
$env:DATABASE_URL = "sqlite:///data/phase10-verification.db"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe downgrade 20260717_0001
.\.venv\Scripts\alembic.exe upgrade head
Remove-Item -LiteralPath 'data/phase10-verification.db'
Remove-Item Env:DATABASE_URL
```

- [x] **Step 4：串行运行最终验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests
.\.venv\Scripts\python.exe -m ruff check app harness tests
npm run build --prefix web
.\.venv\Scripts\python.exe -m harness.runners.run_all
git diff --check
git status --short
```

预期：

- 全量 Pytest、Ruff、前端构建退出码为 0；
- Harness 无新增失败，已知失败仍仅为四个基线用例；
- 无未提交的应用代码；
- 不声称支付、公开上线或 Phase 11 安全能力已完成。

- [x] **Step 5：记录真实结果并提交**

只把真实测试数量和 Harness 结果写入 README/计划，不编造业务或留存指标。

2026-07-20 实际结果：

- 临时 SQLite 已完成 `upgrade head → downgrade 20260717_0001 → upgrade head`，随后删除临时数据库；
- Pytest：`652 passed, 1 warning`；
- Ruff：`All checks passed!`；
- Vite：构建通过，`59 modules transformed`；
- Harness：总分 `0.16666666666666666`，失败仍仅为 `memory:memory_001`、`rag:rag_001`、`skill_routing:skill_001`、`skill_routing:skill_002`，相对基线无新增失败；
- `git diff --check` 通过；交付范围仍是受控试点，不含支付、公开上线或 Phase 11 完整危机安全能力。

```powershell
git add README.md docs/superpowers/plans/2026-07-19-commercial-ai-companion-core.md tests/integration/test_v1_companion_flow.py
git commit -m "test: verify companion core delivery"
```

---

## 完成定义

- `POST /api/v1/chat` 可从数据库重建成功响应，并满足请求幂等与无孤立消息约束。
- 三种陪伴方式按明确优先级选择，提示词只含有界、同所有者、已批准上下文。
- 产品回复复用注入的 LLM，但绝不运行旧 LangGraph/文件记忆/RAG 路径。
- 提案只有批准或修改后批准才形成记忆；敏感内容不能通过任何编辑入口绕过。
- 到期回访只展示一次，状态流转和继续聊天具有所有权与事务保护。
- 中文正式页面能完成聊天、重试、记忆确认和回访，并正确清理账户作用域的待处理请求。
- 数据库迁移可往返，全量自动化验证通过，Harness 相对既有基线无新增失败。

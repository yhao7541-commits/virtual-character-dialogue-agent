# 商业 AI 陪伴核心（Phase 10）设计规格

**日期：** 2026-07-19
**状态：** 规格审查已通过，待用户书面确认

## 1. 目标

在已经完成的账户、成年确认、新用户引导和多用户会话隔离之上，交付一条可供封闭试点使用的文字陪伴闭环：

1. 已完成引导的成年用户进入单一陪伴角色聊天页；
2. 每轮消息进入“倾听、安慰、一起理清问题”之一；
3. 助手回复通过现有 `AgentOrchestrator` 的纯 LLM 生成边界产生，但产品数据只写入产品数据库；
4. 系统只能提出记忆建议，用户明确批准或编辑后才形成长期记忆；
5. 带日期的已批准记忆可以在用户下次打开聊天时进行一次站内回访。

本阶段的工程验收目标是：`POST /api/v1/chat`、记忆提案接口、记忆接口、回访接口和中文消费端聊天页形成可验证闭环。

## 2. 本阶段边界

### 包含

- 已认证、已完成新用户引导的正式聊天接口；
- 单一正式陪伴角色；
- 三种用户可见陪伴方式和内部 `neutral` 兜底；
- 消息级显式方式覆盖、自动分类和用户偏好回退；
- 产品数据库中的聊天请求、消息、记忆提案和已批准记忆；
- 记忆批准、拒绝、编辑、查看、修改和软删除；
- 一次性到期回访的查看、忽略和继续；
- 中文聊天页、方式快捷选项、内联记忆确认卡和一个到期回访卡；
- 请求幂等、用户隔离、状态转换和回归测试。

### 不包含

- 支付渠道、套餐、扣费和成本统计；
- 邮件、短信、系统推送或主动外呼；
- 语音输入、音色克隆、角色市场和多角色选择；
- 第三方分析 SDK、公开运营后台或调试面板；
- 医疗或心理治疗能力；
- Phase 11 的完整风险分类、危机资源运营数据和输出安全替换。

因此，本阶段完成后只能用于本地验证和受控封闭测试，不能单独视为满足公开上线安全要求。

## 3. 方案选择

### 方案 A：产品层薄服务复用现有 LLM 接入（采用）

新增职责单一的陪伴分类、聊天、记忆和回访服务。产品服务校验账户和数据所有权、读取数据库上下文，通过 `AgentOrchestrator` 新增的纯生成方法调用已经注入的回复 LLM，再原子写入产品消息和提案。Phase 10 的产品路径不运行旧 LangGraph；旧 Agent 图继续服务开发接口。

优点是复用现有模型供应商、配置和测试注入边界，同时避免旧文件会话、自动记忆写入、RAG 工具和开发接口成为产品数据源。现有开发聊天接口和旧 LangGraph 行为保持不变。

### 方案 B：直接把产品逻辑写入旧 Agent 图（不采用）

改动入口看似较少，但会把认证、SQL 数据、旧文件存储、后台记忆任务和产品幂等耦合在同一图中，跨用户隔离和失败回滚更难证明。

### 方案 C：先做纯规则回复（不采用）

可以最快得到页面，但无法验证真实陪伴质量和付费意愿。规则只适合分类回退、敏感记忆阻止和状态机，不作为用户可见回复的主实现。

## 4. 组件边界

### `app/companion/modes.py`

- 定义 `SupportModeClassifier` 协议；
- 返回 `mode`、可选 `emotion`、`confidence` 和 `source`；
- 处理显式方式、置信度阈值和失败回退；
- 不判断安全风险，不访问数据库，不生成回复。

`source` 只允许 `explicit_text` 或 `inferred`。请求字段产生的
`request_override` 由聊天服务直接记录，不调用分类器。

优先级如下：

1. 请求中的单轮显式方式，结果来源是 `request_override`，置信度为 `1.0`；
2. 分类器识别出用户消息中明确表达的需要，来源是 `explicit_text`；
3. 分类器推断，来源是 `inferred`；
4. 分类置信度低于 `0.65` 时使用用户保存的偏好，来源是
   `preference_fallback`；
5. 分类器失败时使用 `listen`，来源是 `error_fallback`。

允许的内部结果是 `listen`、`comfort`、`problem_solve` 和 `neutral`。请求中的显式方式只允许前三种。

### `app/companion/prompts.py`

构建不含数据库对象的 `CompanionTurnContext`，内容仅包括：

- 已选择的陪伴方式及相应行为约束；
- 最近 16 条已经完成的产品消息，按 `(created_at, id)` 升序排列；
- 当前用户已批准、未删除且同属正式陪伴角色的最近 8 条记忆，按
  `(updated_at, id)` 倒序选取后以升序放入提示词；
- 用户主动继续的一个到期回访；
- 单一陪伴角色的公开人设和 AI 身份边界。

Phase 10 不做向量化或语义记忆检索。用户主动继续的回访即使不在最近
8 条记忆中，也作为单独的回访上下文加入。

当前请求中去除首尾空白后的用户消息始终作为最后一条 `HumanMessage` 加入提示词，
不计入前述 16 条已完成历史消息，也不会因为请求尚未落库而缺失或重复。

各方式的行为契约如下：

- `listen`：复述并回应用户感受，最多提出一个温和追问，不主动给出成列建议；
- `comfort`：承认和接纳情绪，但不声称 AI 具有人类感情或确定知道用户感受；
- `problem_solve`：先确认用户希望解决的问题，再给出不超过三个具体选择；
- `neutral`：保持陪伴角色身份，继续普通对话，不强行把普通话题解释为情绪问题。

所有方式都禁止医疗权威表述、排他性要求、抛弃威胁、利用内疚提高留存，以及声称陪伴角色是真人。

提示词不包含调试轨迹、隐藏推理、其他用户数据或待批准记忆。

### `AgentOrchestrator` 的纯生成入口

在不改变现有开发接口语义的前提下，为 `AgentOrchestrator` 增加一个纯生成入口：

- 只接收产品层已经准备好的 LangChain 消息列表，不接收
  `user_id`、`conversation_id` 或旧文件路径；
- 直接调用已注入的回复 LLM，不运行旧 LangGraph，返回回复文本、耗时和可公开持久化的
  `provider`、`model` 元数据；
- 不写旧文件会话；
- 不触发旧的自动记忆写入；
- 不读取旧文件会话、旧文件记忆或旧会话摘要；
- Phase 10 不调用旧记忆/RAG 工具，也不把旧 RAG 片段加入产品提示词。

现有 `chat()` 继续运行原 LangGraph、旧持久化和旧后台任务，保证开发演示和既有测试不回归；它不改为调用新的纯生成方法。产品聊天只调用纯生成入口，产品数据库是该路径的唯一事实来源。两条路径只共享同一个已注入回复 LLM，不共享上下文加载或持久化流程。

### `app/companion/chat_service.py`

负责单轮产品聊天编排：

- 验证账户未删除且已完成新用户引导；
- 验证会话属于当前用户并且仍为 `active`；
- 以 `(user_id, request_id)` 建立幂等请求；
- 可选 `follow_up_memory_id` 必须属于当前用户和 `character_001`、未删除、
  `follow_up_at <= now`，且状态为 `pending` 或 `shown`；
- 分类陪伴方式并构建产品上下文；
- 调用纯生成入口；
- 持久化用户消息、助手消息、请求结果和安全通过的记忆提案；
- 成功继续回访时把回访状态改为 `completed`；
- 返回可从数据库重建的公开响应。

服务依赖协议而不是具体模型实现，使单元测试不需要联网。

### `app/companion/memory_service.py`

包含三个独立职责：

1. `MemoryProposalExtractor`：从成功对话中返回结构化候选；
2. `MemorySensitivityPolicy`：确定性阻止敏感候选；
3. `MemoryService`：执行所有者过滤和状态转换。

初始提取器使用已配置的记忆 LLM 输出严格 JSON；无效 JSON、超长内容、未知枚举或调用失败都视为“本轮无提案”，不影响聊天成功。测试通过协议注入确定性结果。

`MemorySensitivityPolicy` 同时检查模型提取结果、用户编辑后的提案内容和用户修改后的已批准记忆。任何路径都不能绕过同一套敏感性规则。

### `app/companion/follow_up_service.py`

- 只查询当前用户已批准、未删除、已经到期且状态为 `pending` 的记忆；
- 查询不修改状态；
- `show` 把 `pending` 改为 `shown`；
- `dismiss` 把 `pending` 或 `shown` 改为 `dismissed`；
- 成功聊天携带合法 `follow_up_memory_id` 时改为 `completed`；
- `dismissed` 和 `completed` 不能再次进入待回访列表。

### 正式陪伴角色与时间

Phase 10 的唯一正式角色固定为现有原创角色：

- `companion_id`：`character_001`
- 展示名：`云翎`
- 人设来源：`app/characters/profiles/character_001.json`

产品会话创建、查询、聊天和记忆接口只接受该角色。前端把 ID 和展示名放在一个产品常量模块中，不提供角色选择器。服务启动或首次使用产品聊天时若找不到该角色配置，应失败并给出不含文件路径的配置错误。

相对日期按配置项 `PRODUCT_TIMEZONE` 解释，封闭中文试点默认
`Asia/Shanghai`，保存前转换为 UTC。API 直接接收的时间必须包含时区偏移；
无偏移时间返回 `422`。

## 5. 数据模型与迁移

新增 Alembic 迁移 `20260719_0002_companion_core`。

### `chat_requests`

- `id`
- `user_id`
- `request_id`
- `request_fingerprint`：请求关键字段规范化后计算的 SHA-256
- `conversation_id`
- `support_mode_source`
- `user_message_id`
- `assistant_message_id`
- `status`：`in_progress`、`succeeded` 或 `failed`
- `failure_code`
- `created_at`
- `resolved_at`

约束：

- `(user_id, request_id)` 唯一；
- 同一 `request_id` 携带不同指纹时返回 `409 request_id_conflict`；
- 请求关联的会话和消息必须可以按所有者重新校验；
- `succeeded` 请求必须同时关联用户消息和助手消息，`failed` 请求不关联消息。

`in_progress` 请求超过配置项 `CHAT_REQUEST_TIMEOUT_SECONDS` 后视为遗留请求，
默认阈值为 300 秒。相同请求再次到达时延迟清理：服务原子地把遗留请求改为
`failed/request_abandoned`，返回终态错误，并要求客户端使用新的
`request_id` 重试。本阶段不增加后台清理进程。

### `memory_proposals`

- `id`
- `user_id`
- `companion_id`
- `source_message_id`
- `kind`：`event`、`emotion`、`preference` 或 `follow_up`
- `content`
- `reason_code`：`future_event`、`stated_preference`、`explicit_follow_up`
  或 `emotion_context`
- `follow_up_at`
- `sensitivity`：首版只允许 `normal`
- `status`：`pending`、`approved`、`rejected` 或 `edited`
- `created_at`
- `resolved_at`

敏感内容不创建数据行。提案内容设置长度上限。同一来源消息内，服务对
`content` 执行 Unicode NFKC、去除首尾空白并折叠连续空白，然后以
`(kind, normalized_content, follow_up_at_utc_or_none)` 做精确去重。Phase 10
不使用向量、语义相似度或第二次 LLM 调用判断重复。

### `companion_memories`

- `id`
- `user_id`
- `companion_id`
- `proposal_id`
- `kind`
- `content`
- `follow_up_at`
- `follow_up_status`：`none`、`pending`、`shown`、`dismissed` 或 `completed`
- `follow_up_shown_at`
- `follow_up_resolved_at`
- `created_at`
- `updated_at`
- `deleted_at`

批准无回访时间的提案时使用 `none`；批准未来回访时使用 `pending`。删除采用软删除，已删除记忆不能参与提示词和回访。

`proposal_id` 非空且唯一，保证一个提案最多形成一条有效记忆。提案状态更新和记忆创建在同一事务中执行；服务使用条件更新并依赖该唯一约束收敛并发批准。

### 现有表调整

- 为消息增加 `(conversation_id, created_at, id)` 索引；
- 为有效记忆增加 `(user_id, companion_id, updated_at, id)` 查询索引；
- 消息列表接口增加有界 `limit` 和稳定游标，聊天页不再无界读取全部历史；
- 现有 `messages.support_mode` 保存最终采用的方式；
- 用户消息和助手消息都保存同一轮的最终方式，方便重建响应和后续评估。

## 6. API 契约

所有 ID 字段使用 UUID 字符串，时间使用带时区的 ISO 8601 字符串并在响应中统一为 UTC。所有写请求拒绝未知字段。读取非当前用户记录与记录不存在统一返回 `404`，不泄露所有者信息。

所有有界列表使用：

```json
{
  "items": [],
  "next_cursor": "opaque-or-null"
}
```

游标是不透明的 URL-safe 字符串，由服务端编码排序键；客户端不能自行构造。无效游标返回 `422 invalid_cursor`。

### 聊天

`POST /api/v1/chat`

请求：

```json
{
  "conversation_id": "uuid",
  "request_id": "client-generated-uuid",
  "message": "今天开会被批评了，我现在只想说一说。",
  "support_mode": "listen",
  "follow_up_memory_id": null
}
```

`support_mode` 和 `follow_up_memory_id` 均可省略。响应结构如下：

```json
{
  "request_id": "uuid",
  "conversation_id": "uuid",
  "support_mode": "listen",
  "support_mode_source": "request_override",
  "user_message": {
    "id": "uuid",
    "conversation_id": "uuid",
    "role": "user",
    "content": "今天开会被批评了，我现在只想说一说。",
    "support_mode": "listen",
    "risk_level": null,
    "response_source": null,
    "created_at": "2026-07-19T12:00:00Z"
  },
  "assistant_message": {
    "id": "uuid",
    "conversation_id": "uuid",
    "role": "assistant",
    "content": "听起来那一刻让你很难受。你愿意从会议里最刺痛你的那句话说起吗？",
    "support_mode": "listen",
    "risk_level": null,
    "response_source": "model",
    "created_at": "2026-07-19T12:00:01Z"
  },
  "memory_proposals": []
}
```

`message` 去除首尾空白后长度为 1～4000 个字符。`request_id` 必须是 UUID。
`support_mode_source` 允许 `request_override`、`explicit_text`、`inferred`、
`preference_fallback` 或 `error_fallback`。

`follow_up_memory_id` 必须指向当前用户和 `character_001` 的未删除记忆，
`follow_up_at <= now`，且状态为 `pending` 或 `shown`。记录不存在、非所有者或
角色不匹配返回 `404`；尚未到期或已经 `dismissed`/`completed` 返回
`409 follow_up_unavailable`。只有本轮回复与消息事务成功后才改为
`completed`。

重复的已成功请求直接返回原响应，不重复调用模型或创建记录。相同
`request_id` 携带不同关键字段返回 `409 request_id_conflict`。仍在有效处理
窗口内的相同请求返回 `409 request_in_progress`；客户端在网络超时或结果未知时
必须保留原 `request_id` 并用相同请求重试。只有收到明确的终态失败，或收到
`request_abandoned` 后，客户端才为同一用户输入生成新的 `request_id`。

`GET /api/v1/conversations/{conversation_id}/messages?limit=50&before={cursor}`
初次返回最新一页，`items` 在页内按 `(created_at, id)` 升序排列。
`limit` 默认 50，范围 1～100；`next_cursor` 指向更早一页，没有更早消息时为
`null`。

### 记忆提案

- `GET /api/v1/memory-proposals?status=pending&limit=50&before={cursor}`
  按 `(created_at, id)` 倒序选择，返回 `MemoryProposalResponse` 列表；
  `status` 可选 `pending`、`approved`、`rejected` 或 `edited`，默认
  `pending`；
- `POST /api/v1/memory-proposals/{id}/approve` 无请求体，把 `pending`
  提案改为 `approved` 并创建记忆，响应为 `MemoryResponse`；
- `PATCH /api/v1/memory-proposals/{id}` 表示“修改后立即批准”，请求体为可选
  `content` 和可选 `follow_up_at`，至少提供一个字段；同一事务把 `pending`
  提案的内容和时间更新为用户最终确认值，状态改为 `edited`，并创建使用该最终值的
  记忆，响应为 `MemoryResponse`；Phase 10 不另存模型最初提取值；
- `POST /api/v1/memory-proposals/{id}/reject` 无请求体，响应为终态
  `MemoryProposalResponse`。

`MemoryProposalResponse` 包含 `id`、`companion_id`、`kind`、`content`、
`reason_code`、`follow_up_at`、`status`、`created_at` 和 `resolved_at`，
不返回 `user_id`。

Phase 10 不保存待处理提案的独立草稿：普通“记住”调用 `approve`，“修改后记住”
调用 `PATCH`。对同一提案重复执行相同终态动作是幂等的：重复批准返回已有记忆，
重复拒绝返回已拒绝提案，重复 `PATCH` 仅在修改内容和时间完全相同时返回已有记忆。
任何不同终态动作或不同编辑内容返回 `409 proposal_resolved`。`content`
去除首尾空白后长度为 1～500 个字符。所有修改内容都先经过敏感性校验；被阻止时
返回 `422 sensitive_memory_content`，数据库不保存被阻止的新内容。

### 已批准记忆

- `GET /api/v1/memories?limit=50&before={cursor}` 按
  `(updated_at, id)` 倒序返回未删除的 `MemoryResponse`；
- `PATCH /api/v1/memories/{id}` 请求体为可选 `content` 和可选
  `follow_up_at`，至少提供一个字段；
- `DELETE /api/v1/memories/{id}` 返回 `204`，重复删除或非所有者统一返回
  `404`。

`MemoryResponse` 包含 `id`、`companion_id`、`kind`、`content`、
`follow_up_at`、`follow_up_status`、`follow_up_shown_at`、
`follow_up_resolved_at`、`created_at` 和 `updated_at`，不返回 `user_id`
或提取器内部字段。

`PATCH` 使用显式 `follow_up_at: null` 移除时间；未提供该字段表示不修改。移除时间
会把未解决回访改为 `none`；设置未来时间会把 `none`、`pending` 或 `shown`
改为 `pending` 并清空旧展示时间。`dismissed` 或 `completed` 的回访不能通过
普通修改重新激活，返回 `409 follow_up_resolved`。修改内容同样执行敏感性校验。

### 回访

- `GET /api/v1/follow-ups/due?limit=1` 按 `(follow_up_at, id)` 升序返回
  已到期的 `pending` `MemoryResponse`；`limit` 默认 1，范围 1～10；
- `POST /api/v1/follow-ups/{memory_id}/show` 无请求体，
  `pending -> shown`，重复 `show` 返回当前记忆；
- `POST /api/v1/follow-ups/{memory_id}/dismiss` 无请求体，
  `pending|shown -> dismissed`，重复 `dismiss` 返回当前记忆；
- 对已经 `dismissed` 或 `completed` 的相反动作返回
  `409 follow_up_resolved`。

继续回访不单独提供状态接口，而是在下一次聊天请求中携带 `follow_up_memory_id`；只有回复成功并持久化后才改为 `completed`。

## 7. 单轮数据流与事务

1. API 从认证依赖获得当前账户，不接受请求体 `user_id`；
2. 校验请求字段、账户引导状态、活跃会话和可选回访所有权；
3. 对规范化后的 `conversation_id`、去除首尾空白的 `message`、可选
   `support_mode` 和可选 `follow_up_memory_id` 计算请求指纹；
4. 在第一个短事务中创建只含请求元数据的 `in_progress` `chat_request`，
   此时不创建用户消息；
5. 若唯一约束发现重复请求，先校验指纹：成功请求从关联记录重建响应；有效窗口内的
   处理中请求返回 `request_in_progress`；遗留请求原子标记为
   `failed/request_abandoned`；已失败请求重放其稳定终态错误；
6. 提交事务后分类陪伴方式、读取有界 SQL 上下文并调用纯生成入口，避免长时间占用
   数据库事务；
7. 生成成功后运行记忆候选提取和确定性敏感性过滤；提取失败只产生零个提案；
8. 在第二个短事务中重新校验请求仍为 `in_progress`，原子写入用户消息、助手消息和
   安全提案，更新会话时间及可选回访状态，再把请求改为 `succeeded`；
9. 若模型调用失败，在独立短事务中把请求改为
   `failed/reply_provider_failed`，不创建任何消息或提案；
10. 若最终持久化事务失败，不返回未持久化的模型回复；服务尝试在新事务中把请求标记为
    `failed/persistence_failed`。如果数据库仍不可用，记录保持
    `in_progress`，之后由遗留请求规则收敛。

因此，失败或遗留请求不会在消息历史或后续提示词中留下没有助手回复的孤立用户消息；
用户在收到明确终态失败后使用新 `request_id` 重试，也不会产生重复历史。并发相同请求
由数据库唯一约束收敛，响应只引用已提交的数据。

## 8. 记忆规则

只有成功的正常产品回复才执行提取。候选必须满足：

- 来源是当前用户刚发送的消息；
- 内容是用户明确陈述的事实、偏好、普通情绪背景或后续意愿；
- 不把助手猜测、建议或角色设定写成用户记忆；
- `follow_up_at` 必须是可解析的未来 UTC 时间；
- 无法判断是否敏感时默认阻止。

以下类别确定性阻止并且不写提案：

- 健康诊断、治疗、用药和危机细节；
- 性经历；
- 证件、账户凭证、密钥；
- 精确地址、直接联系方式；
- 银行、支付、债务和详细财务信息。

普通的“焦虑”“难过”、关系事件、工作/学习事件和沟通偏好可以提出，但仍需用户批准。

同一规则也作用于修改后批准和已批准记忆修改。校验在任何数据库更新
之前执行；失败响应只返回公开原因代码，不把被阻止的新内容写入提案、记忆、分析事件
或应用日志。

## 9. 中文消费端体验

`ProductHomePage` 替换为单角色聊天体验：

- 页面持续显示“这是 AI，不是真人或专业心理服务”；
- 首次进入时只使用 `character_001` 加载或创建当前活跃会话；
- 顶部只显示“云翎”，人设文案来自与
  `app/characters/profiles/character_001.json` 对齐的产品常量；
- 输入区提供“听我说说”“安慰我一下”“陪我理一理”三个单轮快捷方式；
- 未点击快捷方式时自动分类并按用户偏好回退；
- 助手回复后在消息下方展示待确认记忆卡；
- 卡片支持“记住”“修改后记住”“不要记住”；
- 打开聊天时先查询一个到期回访，再调用 `/show`；只有 `/show` 成功后才渲染
  回访卡，因此该项之后不再被 `due` 查询返回。`/show` 失败时本次不展示卡片，
  显示非阻塞同步提示，用户下次进入时可以再次尝试；
- 已展示的回访卡支持继续或忽略；
- 开发调试轨迹、RAG 片段、音色克隆和本地文件路径不出现在产品页面。

发送前，前端生成 `request_id`，并把规范化请求暂存在当前浏览器标签页的
`sessionStorage`，键为
`companion.pendingTurn:{account_id}:{conversation_id}`。收到成功或明确终态失败后
删除该待处理记录。网络超时、连接中断或 `request_in_progress` 都属于结果未知：
页面保留输入和同一个 `request_id`，重试同一请求；同一账户和会话刷新页面后也先恢复
该请求。退出登录、收到 `401`、认证账户 ID 变化、会话被归档或当前会话失效时，
必须清除相关待处理记录，绝不把上一账户的本地消息恢复给下一账户。只有服务端明确
返回终态失败或 `request_abandoned` 时，用户再次点击重试才生成新
`request_id`。发送期间禁用重复提交。

## 10. 错误处理

本阶段新增接口的错误体统一为：

```json
{
  "detail": {
    "code": "request_in_progress",
    "message": "请求仍在处理中。",
    "terminal": false
  }
}
```

`terminal` 只表示客户端是否必须结束当前 `request_id`，不表示错误是否适合重试。

- `401`：未登录或会话失效，前端清理本地认证状态；
- `403 onboarding_required`：尚未完成 AI 披露确认或陪伴偏好；
- `404 conversation_not_found`：会话不存在或不属于当前用户，不泄露真实原因；
- `409 conversation_archived`：拒绝向已归档会话发送消息；
- `409 request_in_progress`：相同请求仍在执行，`terminal=false`；
- `409 request_id_conflict`：相同 ID 的请求指纹不同，`terminal=true`；
- `409 request_abandoned`：处理中请求超过阈值，`terminal=true`；
- `409 proposal_resolved` 或 `follow_up_resolved`：终态转换冲突；
- `409 follow_up_unavailable`：聊天请求引用尚未到期或已经解决的回访；
- `422 invalid_cursor`、`sensitive_memory_content` 或字段校验错误；
- `500 persistence_failed`：回复没有完整持久化，`terminal=true`；
- `502 reply_provider_failed`：回复模型调用失败，`terminal=true`；
- `503 companion_configuration_error`：正式角色配置缺失。

公开错误不包含 SQL、供应商原始响应、提示词或其他用户数据。

## 11. 测试与验证

### 单元测试

- 显式方式优先、分类来源、`0.65` 阈值、偏好回退和异常回退；
- 各方式提示词约束；
- 最近 16 条消息、最近 8 条记忆的选择和稳定排序；
- 当前用户消息只作为最后一条 `HumanMessage` 加入一次；
- 提案枚举校验和 NFKC/空白规范化后的精确去重；
- 敏感候选、敏感提案编辑和敏感记忆修改都不落库；
- 提案批准、编辑批准、拒绝、幂等重复和冲突操作；
- 记忆修改、软删除和回访状态转换；
- 纯生成入口不运行旧 LangGraph、不读写旧文件状态、不调用旧 RAG/记忆工具、
  不启动旧记忆任务；
- 请求指纹、幂等成功重建、处理中冲突、遗留请求和失败重放。

### 集成测试

- 未登录或未完成引导不能聊天；
- 正常聊天持久化两条消息和最终方式；
- 生成失败、持久化失败和遗留请求不产生孤立消息；
- 归档会话、跨用户会话和跨用户回访统一拒绝；
- 相同请求指纹和 `request_id` 不重复调用模型、不重复写消息和提案；
- 相同 `request_id` 的不同指纹被拒绝；
- 提案只能由所有者批准、编辑或拒绝；
- 并发批准最多创建一条 `proposal_id` 唯一的有效记忆；
- 已批准记忆才能进入提示词；
- 聊天只能继续同一所有者、同一角色、已到期且为 `pending|shown` 的回访；
- 到期回访只展示一次，忽略或完成后不再返回；
- 模型或数据库失败时不返回未持久化回复；
- 消息、提案和记忆分页的响应结构、顺序、上限和无效游标；
- 产品会话和聊天拒绝 `character_001` 以外的角色；
- 相对时间按 `PRODUCT_TIMEZONE` 解析，API 无时区时间被拒绝。

### 前端验证

- 中文产品聊天页契约测试；
- 快捷方式、记忆卡、回访卡和错误重试交互测试；
- 回访卡只有 `/show` 成功后才渲染；
- 结果未知时复用原 `request_id`，明确终态失败后才生成新 ID；
- 刷新页面后只恢复同一账户和会话的待处理请求，退出、`401` 或账户切换时清理；
- TypeScript/Vite 生产构建；
- 开发功能关闭时产品页面不暴露旧工具。

### 最终命令

按顺序运行，避免文件型旧状态相互干扰：

```powershell
python -m pytest tests -q
python -m ruff check app harness tests
npm run build --prefix web
python -m harness.runners.run_all
alembic upgrade head
alembic current
```

Harness 仍用于旧 Agent 的确定性回归，不把其当前已知业务失败伪装为通过。Phase 10 另有产品聊天、确认式记忆和回访的专门测试集。

## 12. 完成标准

- 正式 `/api/v1/chat` 只允许已认证、已完成引导的账户使用；
- 三种陪伴方式按确定优先级生效并写入消息；
- 同一聊天请求不会重复生成或重复写入；
- 未经批准的提案绝不进入长期记忆或提示词；
- 敏感候选不创建提案数据行；
- 回访只对所有者展示一次，并可忽略或在成功聊天后完成；
- 中文消费端可以从登录后完成连续聊天、确认记忆和处理回访；
- 新迁移可从空数据库升级到 head；
- 后端测试、Ruff、前端构建和产品回归测试通过；
- 本阶段不改变既有开发聊天接口和旧 Harness 的公开行为。

# 角色回声

一个支持多个虚拟角色、一对一长期对话的 Web/PWA。用户可以注册账号、使用系统角色、创建仅自己可见的私人角色，并在重新登录后恢复会话和角色独立记忆。

## 当前能力

- 邮箱密码注册、登录、退出，HttpOnly 会话 Cookie。
- 5 个系统预设角色，以及私人角色创建、编辑、删除。
- 服务端统一会话 ID、历史列表、消息恢复和会话删除。
- 会话、私人角色、记忆按用户隔离；角色之间的长期记忆也彼此隔离。
- LangGraph 对话、可选 MCP RAG、文件型长期记忆和后台摘要。
- 默认聊天链路执行确定性安全检查。
- 记忆提取和会话摘要使用可恢复、可重试的 SQLite 后台任务。
- 普通用户模式隐藏 RAG、Trace 和 Harness；开发模式可显式开启。
- 响应式中文界面、PWA 清单、同源生产构建和 Docker 部署。
- 可选 ASR/TTS 与用户授权音色管理；首版仍以文本对话为主。

## 产品主流程

```text
注册/登录
  → 选择系统角色或创建私人角色
  → 开始一对一聊天
  → 恢复历史会话
  → 使用当前用户与角色之间的独立记忆
  → 查看、编辑或删除记忆
```

不在首版范围：多角色群聊、公开角色广场、支付订阅、原生 App 和多实例部署。

## 技术结构

```text
React / Vite / PWA
        │ same-origin + HttpOnly Cookie
FastAPI /api/v1
  ├─ SQLite：用户、会话令牌、私人角色
  ├─ JSON：对话消息与摘要
  ├─ Markdown：用户—角色长期记忆
  ├─ LangGraph：上下文、LLM、工具、安全节点
  ├─ MCP RAG
  └─ ASR / TTS / Harness
```

采用模块化单体。当前文件会话和记忆适合单实例小范围测试；多实例前需要迁移到共享持久化。

## 本地启动

### 1. 后端

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

默认使用 Mock LLM，无需 API Key。健康检查和接口文档：

```text
http://127.0.0.1:8000/health
http://127.0.0.1:8000/docs
```

### 2. 前端开发

```powershell
Set-Location web
npm ci
npm run dev
```

打开 `http://127.0.0.1:5173`。Vite 会把 `/api` 代理到 8000 端口。

### 3. 同源生产构建

```powershell
Set-Location web
npm run build
Set-Location ..
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

构建存在时，FastAPI 会在根路径提供 PWA。

## 真实模型、RAG 与语音

在 `.env` 中配置实际 Provider。示例：

```text
LLM_PROVIDER=dashscope
LLM_API_KEY=...
LLM_MODEL=qwen-plus
EMBEDDING_PROVIDER=openai-compatible
DASHSCOPE_API_KEY=...

RAG_PROVIDER=mcp
RAG_MCP_CWD=D:\Dev\RAG\MODULAR-RAG-MCP-SERVER

VOICE_ENABLED=true
ASR_PROVIDER=dashscope
TTS_PROVIDER=dashscope
VOICE_CLONE_PROVIDER=dashscope
```

前端语音控件由构建变量控制：

```powershell
$env:VITE_VOICE_ENABLED="true"
npm run dev
```

## 消费者 API

```text
POST /api/v1/auth/register
POST /api/v1/auth/login
POST /api/v1/auth/logout
GET  /api/v1/auth/me

POST   /api/v1/account/password
GET    /api/v1/account/export
DELETE /api/v1/account

GET/POST          /api/v1/characters
GET/PATCH/DELETE  /api/v1/characters/{id}
POST              /api/v1/chat
GET               /api/v1/conversations
GET/DELETE        /api/v1/conversations/{id}
GET               /api/v1/memory
GET/PATCH/DELETE  /api/v1/memory/topics/{path}
```

修改密码会撤销该账户的其他登录会话；数据导出和账户删除始终使用服务端 Cookie 身份，不接受客户端传入用户 ID。删除账户会一并清理私有角色、对话、记忆和待处理后台任务。

旧 `/api` 仅用于本地开发兼容。生产环境必须设置 `LEGACY_API_ENABLED=false`，防止绕过 Cookie 身份边界。

## 验证

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Set-Location web
npm run build
```

Harness：

```powershell
.\.venv\Scripts\python.exe -m harness.runners.run_all
```

该命令默认执行隔离的离线契约评测，覆盖记忆、RAG、技能路由、角色一致性和安全，不联网也不读取真实用户数据。离线全绿只证明控制流和基础契约成立；真实模型质量、真实知识库召回率和专业内容安全仍需另做在线评测。

运维备份：

```powershell
python -m app.product.backup create
python -m app.product.backup verify .\data\backups\<backup>.zip
python -m app.product.backup restore <backup>.zip --target <empty-data-dir>
```

备份包含数据库、对话、记忆和音色等私人数据，并带逐文件 SHA-256 校验。恢复只允许写入空目录，详细切换步骤见 `docs/DEPLOYMENT.md`。

## 部署

Docker、持久化卷、HTTPS 和生产环境变量见 [部署说明](docs/DEPLOYMENT.md)。

## 已知限制

- 没有邮箱验证、找回密码和管理后台；当前登录限流为单实例内存实现。
- 安全检查是确定性底线，不替代专业内容审核或模型安全服务。
- 后台记忆提取是异步的，前端会即时和延迟各刷新一次。
- SQLite、JSON 会话和 Markdown 记忆当前仅支持单实例可靠运行。
- 生产环境写接口要求同源或 `TRUSTED_ORIGINS` 白名单中的 `Origin`；非浏览器调用方也需要显式携带该请求头。

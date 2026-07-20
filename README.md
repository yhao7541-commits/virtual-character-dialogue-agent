# Local Character Voice Agent

本项目是一个本地运行的虚拟角色对话 Agent，后端使用 FastAPI，前端使用 React。当前能力包括角色 Profile、真实 LLM 接入、MCP RAG 接入、文件型长期记忆、Skill Trace、Harness 回归评测、可选语音对话、本地授权音色管理，以及面向产品的账户、引导、陪伴聊天、确认式记忆和一次性回访。

## 后端

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.lock
Copy-Item .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

`alembic/env.py` 不会加载 `.env`。运行迁移时，它只读取当前 shell 中的 `DATABASE_URL`；如果该变量未导出，则使用 `alembic.ini` 中的默认地址 `sqlite:///data/app.db`。迁移自定义数据库前需要先显式导出地址：

```powershell
$env:DATABASE_URL="sqlite:///data/custom.db"
alembic upgrade head
```

应用启动时仍会读取 `.env`，但仅编辑 `.env` 不会改变 Alembic 的迁移目标。不要把本地数据库当作可提交的项目文件。

依赖文件的定位如下：

- `requirements.txt`：项目直接运行时依赖的版本范围，适合维护依赖意图。
- `requirements-dev.lock`：当前验证环境的完整开发依赖锁，包含测试和代码检查工具，本地开发与验收应优先使用它。
- `uv.lock`：当前不能视为本项目已验证、有效的依赖锁，也不应据此宣称环境可复现。

健康检查和接口文档：

```text
http://127.0.0.1:8000/health
http://127.0.0.1:8000/docs
```

## 前端

```powershell
cd web
npm install
npm run dev
```

Vite 默认地址：

```text
http://127.0.0.1:5173
```

默认前端展示产品账户和陪伴聊天流程：

1. 新用户注册，确认已成年并同意当前服务条款与隐私版本。
2. 使用邮箱和密码登录；访问令牌只保存在当前浏览器会话中。
3. 首次登录完成新用户引导，确认正在与 AI 互动，并选择“倾听”“安慰”或“解决问题”偏好。
4. 引导完成后进入正式聊天页，与固定角色 `character_001` 对话。
5. 用户可逐条批准、编辑或拒绝记忆提案；到期回访只展示一次，继续对话后标记为完成。

正式产品入口使用 `/api/v1` 数据，包括 `/api/v1/chat`、产品会话、记忆提案、已批准记忆和回访。固定角色为 `character_001`。现有 `/api/chat`、文件型记忆、RAG、Harness 和语音接口属于旧开发链路；它们仍可用于本地调试，但不是正式聊天页的数据源。

需要在本地前端显示旧的开发对话和 Harness 页面时：

```powershell
$env:VITE_DEVELOPER_UI_ENABLED="true"
npm run dev
```

语音控件默认隐藏。需要显示本地语音上传和播放控件时：

```powershell
$env:VITE_DEVELOPER_UI_ENABLED="true"
$env:VITE_VOICE_ENABLED="true"
npm run dev
```

## 产品接口与开发接口

产品接口始终挂载在 `/api/v1`，当前包括注册、登录、退出、账户、新用户引导、偏好、账户隔离的会话与消息、陪伴聊天、确认式记忆和一次性回访。

陪伴核心新增配置：

```text
PRODUCT_TIMEZONE=Asia/Shanghai
CHAT_REQUEST_TIMEOUT_SECONDS=300
SUPPORT_MODE_CONFIDENCE_THRESHOLD=0.65
```

`PRODUCT_TIMEZONE` 用于产品时间语义，`CHAT_REQUEST_TIMEOUT_SECONDS` 控制幂等聊天请求的超时回收，`SUPPORT_MODE_CONFIDENCE_THRESHOLD` 控制模型分类结果是否采用；未达到阈值时使用用户偏好或安全回退。

本地开发配置默认使用：

```text
APP_ENV=local
DEVELOPER_ROUTES_ENABLED=true
```

因此旧的对话、角色、记忆、Harness 和语音开发接口仍可用于本地调试。生产环境应显式设置：

```text
APP_ENV=production
DEVELOPER_ROUTES_ENABLED=false
```

生产环境关闭旧开发路由后，业务接口只保留健康检查和产品接口。应用会拒绝在生产环境中以默认安全配置启用旧开发路由；`ALLOW_UNSAFE_DEVELOPER_ROUTES=true` 只是显式的危险旁路，不是推荐的生产配置。

### mock LLM 本地演示

不需要外部 API Key 即可演示账户、引导、聊天持久化和账户隔离：

```powershell
Copy-Item .env.example .env
$env:LLM_PROVIDER="mock"
$env:DEVELOPER_ROUTES_ENABLED="false"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

另开一个 PowerShell：

```powershell
$env:VITE_DEVELOPER_UI_ENABLED="false"
npm run dev --prefix web
```

打开 `http://127.0.0.1:5173`，注册、完成引导后即可进入 `character_001` 的正式聊天页。mock 回复只用于离线演示，不代表真实模型质量；mock 提取器不会生成可批准的记忆提案。

复制 `.env.example` 到 `.env` 并填入 DashScope API Key 后，可启用真实链路：

```text
LLM_PROVIDER=dashscope
LLM_MODEL=deepseek-v3.2
RAG_PROVIDER=mcp
RAG_MCP_CWD=D:\Dev\RAG\MODULAR-RAG-MCP-SERVER
ASR_PROVIDER=dashscope
ASR_MODEL=qwen3-asr-flash
TTS_PROVIDER=dashscope
TTS_MODEL=qwen3-tts-flash
TTS_VOICE=Cherry
VOICE_CLONE_PROVIDER=dashscope
```

真实 RAG 通过 MCP stdio 启动 `python -m src.mcp_server.server`，调用工具 `query_knowledge_hub`，默认 collection 为 `knowledge_hub`。

语音链路启用后，ASR 使用 `qwen3-asr-flash`，TTS 使用 `qwen3-tts-flash`。生成的回复音频会下载并保存到 `data/audio_outputs`；用户授权上传的音色样本和 DashScope 克隆音色 metadata 会写入 `data/voices`。

## 语音接口

```text
POST /api/voice-chat
POST /api/voices
GET /api/voices?user_id=local_user
DELETE /api/voices/{voice_id}
GET /api/voice-audio/{file_name}
```

## 数据与提交边界

不要提交 `.env`、数据库文件或任何真实用户数据。运行时生成的账户、会话、记忆、音频和音色样本都应留在本地或受控部署环境中；仓库只保留不含凭据的 `.env.example` 和源代码。

## 交付边界

Phase 10 是面向受控用户试点的文本陪伴核心，不代表已经公开上线。当前没有支付、订阅或商业化结算，也没有交付 Phase 11 规划中的完整危机识别、升级处置和人工安全运营能力；因此不应直接面向无监督公众提供高风险心理危机场景服务。

## Harness

```powershell
python -m harness.runners.run_all
```

最新报告会写入：

```text
harness/reports/latest_report.json
```

## 验证命令

```powershell
python -m pytest tests
python -m ruff check app harness tests
python -m harness.runners.run_all
npm run build --prefix web
```

Phase 10 最终验收结果记录于 `docs/superpowers/plans/2026-07-19-commercial-ai-companion-core.md`；这里只记录自动化工程验证，不把测试通过解释为留存、付费或安全效果。

2026-07-20 的 Phase 10 交付验证结果：Pytest `652 passed`，Ruff 通过，Vite 构建通过（59 个模块），迁移完成 `upgrade → downgrade → upgrade` 往返。Harness 总分仍为 `0.16666666666666666`，已知失败仍仅为 `memory:memory_001`、`rag:rag_001`、`skill_routing:skill_001`、`skill_routing:skill_002`，相对实施前基线没有新增失败。

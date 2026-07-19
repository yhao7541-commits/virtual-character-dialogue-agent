# Local Character Voice Agent

本项目是一个本地运行的虚拟角色对话 Agent，后端使用 FastAPI，前端使用 React。当前能力包括角色 Profile、真实 LLM 接入、MCP RAG 接入、文件型长期记忆、Skill Trace、Harness 回归评测、可选语音对话、本地授权音色管理，以及面向产品的账户、引导和会话隔离基础。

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

默认前端展示产品账户流程：

1. 新用户注册，确认已成年并同意当前服务条款与隐私版本。
2. 使用邮箱和密码登录；访问令牌只保存在当前浏览器会话中。
3. 首次登录完成新用户引导，确认正在与 AI 互动，并选择“倾听”“安慰”或“解决问题”偏好。
4. 引导完成后进入产品首页。

当前阶段只完成账户、引导和会话隔离基础，**尚未提供 `/api/v1/chat`**。产品首页不会伪装成已可用的正式聊天；现有 `/api/chat` 属于旧开发接口，不是新的消费者聊天接口。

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

产品接口始终挂载在 `/api/v1`，当前包括注册、登录、退出、账户、新用户引导、偏好，以及账户隔离的会话创建与消息读取基础。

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

后端默认仍可使用 mock provider 离线启动。复制 `.env.example` 到 `.env` 并填入 DashScope API Key 后，可启用真实链路：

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

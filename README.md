# Local Character Voice Agent

本项目是一个本地运行的虚拟角色对话 Agent，后端使用 FastAPI，前端使用 React。当前能力包括角色 Profile、真实 LLM 接入、MCP RAG 接入、文件型长期记忆、Skill Trace、Harness 回归评测、可选语音对话，以及本地授权音色管理。

## 后端

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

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

语音控件默认隐藏。需要显示本地语音上传和播放控件时：

```powershell
$env:VITE_VOICE_ENABLED="true"
npm run dev
```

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

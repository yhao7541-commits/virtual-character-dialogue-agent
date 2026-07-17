# 真实 Provider 接入计划

## 目标

把当前 mock/占位实现升级为可通过环境变量启用的真实服务接入：

- LLM：DashScope OpenAI-compatible Chat Completions，默认模型 `deepseek-v3.2`。
- RAG：启动并调用用户提供的 MCP stdio 服务，工具名 `query_knowledge_hub`，collection `knowledge_hub`。
- ASR：DashScope `qwen3-asr-flash`，支持 `/api/voice-chat` 上传的本地音频文件。
- TTS：DashScope `qwen3-tts-flash`，默认音色 `Cherry`，输出保存到 `data/audio_outputs`。
- 音色克隆：上传授权样本后保存本地副本和 DashScope 克隆音色元数据，供 TTS 使用。

## 约束

- 默认配置继续使用 mock，避免没有密钥或没有 RAG 后端时启动失败。
- `.env.example` 不保存真实密钥，只提供占位和推荐配置。
- 单元测试不访问外网；通过 fake HTTP client/fake stdio transport 验证请求与响应处理。
- 只修改真实接入所需模块，不重构无关逻辑。

## 步骤与验证

1. 扩展配置项并写 LLM 客户端测试。
   - 验证：`tests/unit/test_config_loading.py`、`tests/unit/test_llm_client.py` 先红后绿。
2. 实现 MCP stdio client 和 RAG factory，Agent 在 `RAG_PROVIDER=mcp` 时自动装配。
   - 验证：`tests/unit/test_mcp_rag_adapter.py` 和 Agent 相关单测通过。
3. 实现 DashScope ASR/TTS 客户端与工厂。
   - 验证：`tests/unit/test_voice_clients.py` 覆盖 Base64 ASR 请求、TTS 下载到 `data/audio_outputs`。
4. 扩展音色克隆客户端保存 provider 元数据。
   - 验证：`tests/unit/test_voice_clone_client.py` 覆盖克隆音色 ID、目标模型和本地样本保存。
5. 更新 `.env.example`、中文 README/报告。
   - 验证：全量 `python -m pytest tests`、`python -m ruff check app harness tests`、`npm run build --prefix web`。

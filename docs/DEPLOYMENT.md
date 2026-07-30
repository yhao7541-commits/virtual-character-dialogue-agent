# 部署说明

## 推荐形态

首版使用单容器、单实例部署。FastAPI 同源提供 `/api/v1` 和构建后的 React/PWA，持久化卷挂载到 `/data`。

```powershell
docker build -t character-echo .
docker run --rm -p 8000:8000 `
  -v character-echo-data:/data `
  -e LLM_PROVIDER=mock `
  -e RAG_PROVIDER=existing `
  character-echo
```

打开 `http://localhost:8000`。

## 生产环境变量

- `APP_ENV=production`：启用 Secure Cookie。
- `APP_DATA_DIR=/data`：会话、记忆、语音等运行数据目录。
- `DATABASE_URL=sqlite:////data/app.db`：账号、会话令牌和私有角色数据库。
- `LEGACY_API_ENABLED=false`：关闭会信任客户端 `user_id` 的旧开发接口。
- `SESSION_TTL_HOURS=168`：默认登录有效期。
- `AUTH_ATTEMPT_LIMIT=8`、`AUTH_ATTEMPT_WINDOW_SECONDS=900`：单实例登录限流。
- `TRUSTED_ORIGINS=https://chat.example.com`：生产环境允许提交写请求的网页来源；多个来源使用英文逗号分隔。生产环境的 API 写请求必须携带匹配的 `Origin`。
- `BACKGROUND_JOBS_ENABLED=true`：使用 SQLite 持久化记忆提取和会话摘要任务。
- `BACKGROUND_JOB_MAX_ATTEMPTS=3`、`BACKGROUND_JOB_POLL_INTERVAL_MS=250`：后台任务重试次数与单实例轮询间隔。
- `BACKGROUND_JOB_RETENTION_HOURS=168`：成功或最终失败任务的保留时间。
- `LLM_PROVIDER`、`LLM_API_KEY`、`LLM_MODEL`：实际模型配置。
- `RAG_PROVIDER` 及相关 MCP 配置：需要知识库时设置。

公开测试必须使用 HTTPS，否则浏览器不会发送生产环境的 Secure Cookie。建议平台配置单实例和持久化磁盘；当前 JSON 会话与文件记忆不支持多个容器并发写入。扩展到多实例前，应将会话和记忆迁移到共享数据库或对象存储。

## 健康检查

部署平台可使用 `GET /health` 检查进程存活，使用 `GET /ready` 检查数据库、后台 worker 和任务计数。`/ready` 在数据库不可用时返回 503。

后台任务在同一 SQLite 中保存幂等键、状态、尝试次数和错误摘要。服务重启会将未完成的 `running` 任务恢复到队列；达到最大尝试次数后标记为 `failed`，不会无限重试。

上线前至少执行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Set-Location web
npm ci
npm run build
```

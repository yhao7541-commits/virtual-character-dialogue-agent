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

每个 HTTP 响应都包含 `X-Request-ID`。服务访问日志只记录请求 ID、方法、路径、状态码和耗时，不记录查询参数、Cookie 或请求体。排查用户报错时应让用户提供该请求 ID，不要索要密码或完整 Cookie。

## 数据备份与恢复

完整备份会同时保存 SQLite 一致性快照、对话、记忆、音色及 `/data` 中的其他用户文件，并在 `manifest.json` 中记录每个文件的 SHA-256。数据库通过 SQLite backup API 生成快照，不直接复制 WAL。由于对话和记忆仍是文件存储，正式备份前应暂停新请求并等待后台任务结束；当前单实例版本不保证跨多个文件的在线事务一致性。

在容器停止接收新流量、`/ready` 中没有 `queued` 或 `running` 任务后，创建并校验备份。输出路径已存在时命令会拒绝覆盖：

```powershell
docker exec <container> python -m app.product.backup create
docker exec <container> python -m app.product.backup verify /data/backups/character-echo-YYYYMMDDTHHMMSSZ.zip
```

备份归档本身包含私人数据，应放入加密存储并设置访问控制与保留期限。`/data/backups` 不会被递归打入下一份备份。

恢复命令只接受不存在或为空的目标目录，不会覆盖正在使用的数据卷：

```powershell
python -m app.product.backup restore .\character-echo-backup.zip --target .\restored-data
```

恢复后先在隔离环境运行 `verify`、启动服务并检查 `/ready`，再停止旧实例并显式切换持久化卷。不要直接对运行中的 `/data` 执行恢复。

上线前至少执行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Set-Location web
npm ci
npm run build
```

# 商业化 AI 陪伴产品基础实施计划

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**目标：** 在不重写现有 LangGraph Agent 的前提下，为商业化陪伴产品建立安全版本控制、可迁移数据库、账户认证、服务端用户身份和多用户隔离的对话持久化基础。

**架构：** 保留现有 `/api` 本地演示路径，在新增的 `/api/v1` 下建立消费端接口。使用 SQLAlchemy 2.x 和 Alembic，同一仓储层本地连接 SQLite、部署连接 PostgreSQL；认证使用 Argon2 密码哈希和仅存哈希的不透明会话令牌。第一阶段不接入陪伴分类、确认式记忆、收费扣次或真实支付，它只建立后续功能必须依赖的账户、会话和所有权边界。

**技术栈：** Python 3.11+、FastAPI、Pydantic、SQLAlchemy 2.x、Alembic、pwdlib/Argon2、Pytest、React 19、TypeScript、Vite。

---

## 范围与文件结构

### 新增后端文件

- `app/db/base.py`：SQLAlchemy Declarative Base。
- `app/db/session.py`：Engine、Session Factory 和 FastAPI 数据库依赖。
- `app/db/models.py`：本阶段的 `User`、`AuthSession`、`Conversation`、`Message` 模型。
- `app/db/__init__.py`：数据库包公开接口。
- `app/auth/passwords.py`：Argon2 哈希和校验。
- `app/auth/tokens.py`：不透明令牌生成和 SHA-256 哈希。
- `app/auth/service.py`：注册、登录、退出、新用户引导和账户删除。
- `app/auth/dependencies.py`：`require_user` FastAPI 依赖。
- `app/auth/__init__.py`：认证包公开接口。
- `app/conversations/service.py`：活跃对话、归档、消息列表和所有权校验。
- `app/conversations/__init__.py`：对话包公开接口。
- `app/api/v1/schemas.py`：消费端认证、账户、对话请求/响应结构。
- `app/api/v1/auth.py`：注册、登录和退出接口。
- `app/api/v1/me.py`：当前账户、新用户引导、偏好和删除接口。
- `app/api/v1/conversations.py`：活跃对话查询、创建和消息列表接口。
- `app/api/v1/router.py`：V1 路由聚合。
- `app/api/v1/__init__.py`：V1 API 包。
- `alembic.ini`、`alembic/env.py`、`alembic/script.py.mako`：迁移配置。
- `alembic/versions/20260717_0001_product_foundation.py`：本阶段首个迁移。

### 新增前端文件

- `web/src/api/client.ts`：统一认证请求和 `401` 处理。
- `web/src/api/authApi.ts`：注册、登录、退出、当前用户和新用户引导接口。
- `web/src/stores/authStore.ts`：会话令牌和当前用户状态。
- `web/src/pages/LoginPage.tsx`：登录页。
- `web/src/pages/RegisterPage.tsx`：注册与成年确认页。
- `web/src/pages/OnboardingPage.tsx`：AI 身份确认和陪伴偏好页。
- `web/src/pages/ProductHomePage.tsx`：第一阶段完成后的已登录占位页，明确下一阶段才接入消费端聊天。

### 修改文件

- `.gitignore`：排除密钥、用户数据、构建产物和工作树。
- `requirements.txt`：增加 SQLAlchemy、Alembic、pwdlib/Argon2。
- `requirements-dev.txt`：声明运行时依赖与直接开发工具。
- `requirements-dev.lock`：固定经 Windows/Python 3.13 基线验证的完整 Python 依赖闭包。
- `app/core/config.py`：增加认证、注册、开发路由和数据库配置。
- `app/main.py`：注入数据库 Session Factory，注册 `/api/v1`，按环境限制旧路由。
- `web/src/App.tsx`：切换到认证/新用户引导/产品首页流程。
- `web/src/types.ts`：增加消费端账户与对话类型。
- `web/src/styles.css`：只增加认证和新用户引导所需样式。
- `.env.example`：增加非敏感配置占位符。
- `README.md`：增加迁移、认证和本地启动说明。

### 新增测试

- `tests/unit/test_product_config.py`
- `tests/unit/test_passwords.py`
- `tests/unit/test_auth_tokens.py`
- `tests/unit/test_db_models.py`
- `tests/unit/test_conversation_service.py`
- `tests/integration/test_v1_auth_api.py`
- `tests/integration/test_v1_account_api.py`
- `tests/integration/test_v1_conversations_api.py`
- `tests/integration/test_product_route_gating.py`
- `tests/unit/test_product_frontend_contract.py`

## 明确不做

- 不修改现有 Agent 回复逻辑、RAG、文件记忆或语音实现。
- 不把旧本地对话或记忆自动迁入新数据库。
- 不实现 `/api/v1/chat`；下一份“陪伴核心”计划负责接入。
- 不实现权益扣次、支付回调、分析报表或安全复核。
- 不重构与产品基础无关的现有代码。

---

### Task 0：安全建立 Git 基线和隔离工作区

**文件：**

- 新建：`.gitignore`
- 修改：无应用代码

- [x] **Step 1：写入最小安全排除规则**

`.gitignore` 至少包含：

```gitignore
.env
.env.*
!.env.example
.venv/
__pycache__/
*.py[cod]
.pytest_cache/
.ruff_cache/
*.log
data/
memory/
**/audio_inputs/
**/audio_outputs/
**/voices/
*.wav
*.mp3
*.m4a
*.ogg
*.webm
*.db
*.sqlite
*.sqlite3
web/node_modules/
web/dist/
.worktrees/
```

- [x] **Step 2：初始化本地 Git 仓库**

运行：

```powershell
git init
```

预期：只创建本地 `.git`，不暂存文件。

- [x] **Step 3：检查排除规则并只查看候选文件名**

运行：

```powershell
git check-ignore .env data memory .venv web/node_modules .worktrees
git status --short --ignored
```

预期：上述已存在路径全部输出为已忽略；`.env.example` 不应被忽略。`.env`、`data/`、`.venv/`、日志、音频、音色和构建输出显示为忽略项，不得查看或打印密钥内容。

- [x] **Step 4：运行基线验证**

运行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests
.\.venv\Scripts\python.exe -m ruff check app harness tests
.\.venv\Scripts\python.exe -m harness.runners.run_all
npm run build --prefix web
```

预期：Pytest、Ruff 和前端构建以退出码 `0` 完成。Harness 命令也必须以退出码 `0` 完成。Harness 默认显式使用不读取本地 `.env` 的 `Settings()`，干净工作树实际基线分数为 `0.16666666666666666`，失败用例为 `memory:memory_001`、`rag:rag_001`、`skill_routing:skill_001`、`skill_routing:skill_002`。保存其真实分数和失败用例作为基线。只有命令非零退出、测试/构建失败，或 Harness 相比该基线出现新增失败时才停止实现。

- [x] **Step 5：创建基线提交**

先暂存候选文件，再执行只输出文件名的安全检查：

```powershell
git add .gitignore .env.example AGENTS.md README.md pyproject.toml requirements.txt uv.lock app harness tests web docs *.md
git status --short
git diff --cached --name-only | Select-String -Pattern '(^|/)(\\.env$|data/|memory/|audio_inputs/|audio_outputs/|voices/)|\\.(db|sqlite3?|log|wav|mp3|m4a|ogg|webm)$'
git grep --cached -l -I -E 'sk-[A-Za-z0-9_-]{20,}|DASHSCOPE_API_KEY=[A-Za-z0-9_-]{16,}'
git diff --cached --check
git commit -m "chore: establish local agent baseline"
```

预期：两条敏感路径/密钥检查没有可疑输出，当前实施改动的 `git diff --cached --check` 通过；提交中没有 `.env`、`data/`、根目录 `memory/`、日志、音频、音色、数据库或虚拟环境。由于这是无历史仓库的第一次提交，全量 `git diff --cached --check` 会把既有文件的尾部空行也视作新增告警；记录该基线但不为此批量改写无关源文件。若敏感检查输出任何无法确认是示例/测试占位符的文件名，先取消暂存并检查该文件，不得直接提交。

- [x] **Step 6：按 using-git-worktrees 流程创建功能工作树**

候选分支：

```text
feature/commercial-companion-foundation
```

在创建项目内 `.worktrees` 之前，必须执行：

```powershell
git check-ignore .worktrees
```

预期：`.worktrees` 已被忽略。工作树创建后，在新工作树中执行 Windows 依赖初始化：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
npm ci --prefix web
```

然后重新执行 Pytest、Ruff、Harness 和前端构建基线。新工作树不得假设根目录的 `.venv` 或 `web/node_modules` 会自动存在。

---

### Task 1：增加产品基础依赖和配置

**文件：**

- 修改：`requirements.txt`
- 修改：`requirements-dev.lock`
- 修改：`app/core/config.py`
- 修改：`.env.example`
- 新建：`tests/unit/test_product_config.py`

- [x] **Step 1：先写配置失败测试**

测试必须覆盖：

```python
def test_product_settings_have_safe_local_defaults():
    settings = get_settings(environ={})
    assert settings.database_url == "sqlite:///data/app.db"
    assert settings.session_ttl_hours == 24 * 30
    assert settings.registration_enabled is True
    assert settings.developer_routes_enabled is True


def test_production_rejects_developer_routes_without_override():
    settings = Settings(
        app_env="production",
        developer_routes_enabled=True,
        allow_unsafe_developer_routes=False,
    )
    with pytest.raises(ValueError, match="developer routes"):
        validate_settings(settings)
```

- [x] **Step 2：运行测试确认按预期失败**

运行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_product_config.py -v
```

预期：因新配置字段不存在而失败，而不是测试导入错误。

- [x] **Step 3：增加依赖和最小配置实现**

`requirements.txt` 增加：

```text
sqlalchemy>=2.0,<3
alembic>=1.13,<2
pwdlib[argon2]>=0.2,<1
```

安装直接依赖后，使用已验证环境的完整 `pip freeze` 结果同步替换 `requirements-dev.lock`；锁文件必须包含 SQLAlchemy、Alembic、pwdlib、argon2-cffi 及其确切传递依赖版本。

`Settings` 增加：

```python
session_ttl_hours: int = 720
registration_enabled: bool = True
registration_invite_code: str = ""
developer_routes_enabled: bool = True
allow_unsafe_developer_routes: bool = False
```

保留现有 `database_url: str = "sqlite:///data/app.db"` 字段并继续映射 `DATABASE_URL`。试用额度配置留到权益子项目再增加，避免本阶段出现未使用配置。生产环境若启用开发路由且没有显式不安全覆盖，`validate_settings()` 必须抛出 `ValueError`。

- [x] **Review fix：统一校验直接构造的会话 TTL**

`validate_settings()` 同样拒绝直接构造的非正 `session_ttl_hours`，避免绕过环境变量解析路径。

- [x] **Step 4：安装依赖并运行测试**

运行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest tests/unit/test_product_config.py tests/unit/test_config_loading.py -v
.\.venv\Scripts\python.exe -m ruff check app/core/config.py tests/unit/test_product_config.py
python -m venv data/lock-check-venv
.\data\lock-check-venv\Scripts\python.exe -m pip install -r requirements-dev.lock
.\data\lock-check-venv\Scripts\python.exe -c "import alembic, pwdlib, sqlalchemy"
```

预期：新增和现有配置测试全部通过；全新隔离虚拟环境能只依赖 `requirements-dev.lock` 安装并导入三个新运行时库。

`requirements.txt` 继续表达直接运行时依赖范围，`requirements-dev.lock` 是本项目当前可复现的完整开发依赖锁；现有 `uv.lock` 不包含项目依赖，不得把它宣称为有效依赖锁。README 中必须明确这一点。

- [x] **Step 5：提交**

```powershell
git add requirements.txt requirements-dev.lock app/core/config.py .env.example tests/unit/test_product_config.py
git commit -m "feat: add commercial product configuration"
```

---

### Task 2：建立 SQLAlchemy 数据库和首个迁移

**文件：**

- 新建：`app/db/__init__.py`
- 新建：`app/db/base.py`
- 新建：`app/db/session.py`
- 新建：`app/db/models.py`
- 新建：`alembic.ini`
- 新建：`alembic/env.py`
- 新建：`alembic/script.py.mako`
- 新建：`alembic/versions/20260717_0001_product_foundation.py`
- 新建：`tests/unit/test_db_models.py`
- 新建：`tests/integration/test_database_migration.py`

- [ ] **Step 1：写模型和隔离约束失败测试**

测试使用临时 SQLite 数据库，期望：

```python
def test_user_email_is_unique(session):
    session.add(User(email_normalized="a@example.com", password_hash="x"))
    session.commit()
    session.add(User(email_normalized="a@example.com", password_hash="y"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_one_user_can_own_an_active_conversation(session):
    user = make_user(session)
    conversation = Conversation(user_id=user.id, companion_id="companion_001")
    session.add(conversation)
    session.commit()
    assert conversation.status == "active"


def test_database_rejects_two_active_conversations_for_same_owner_and_companion(session):
    ...
```

同时断言所有时间字段为 UTC、ID 为字符串、外键存在。

- [ ] **Step 2：运行测试确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_db_models.py -v
```

预期：`app.db` 或模型尚不存在。

- [ ] **Step 3：实现最小 Base、Engine 和模型**

关键接口：

```python
class Base(DeclarativeBase):
    pass


def create_engine_from_url(database_url: str) -> Engine:
    ...


def create_session_factory(database_url: str) -> sessionmaker[Session]:
    ...
```

当 SQLite URL 指向文件时，`create_engine_from_url()` 在连接前创建受控数据库父目录；不能要求新工作树预先存在被忽略的 `data/`。`conversations` 使用 SQLite/PostgreSQL 都可编译的部分唯一索引，数据库层保证同一用户和陪伴角色最多一个 `active` 对话。

本阶段模型严格限制为：

```text
users
auth_sessions
conversations
messages
```

不提前创建记忆、权益或分析表。

- [ ] **Step 4：运行模型测试**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_db_models.py -v
.\.venv\Scripts\python.exe -m ruff check app/db tests/unit/test_db_models.py
```

预期：通过。

- [ ] **Step 5：写迁移失败测试**

测试通过 Alembic API 对临时 SQLite 数据库执行 `upgrade head -> downgrade base -> upgrade head`，断言四张表及关键索引存在；整个过程只操作 Pytest 临时目录。另使用 SQLAlchemy PostgreSQL Dialect 编译表和索引 DDL，验证本阶段 Schema 不包含 SQLite 专用类型或无法编译的语法，但不宣称已经完成真实 PostgreSQL 集成测试。

- [ ] **Step 6：运行迁移测试确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_database_migration.py -v
```

预期：Alembic 配置或首个 Revision 尚不存在。

- [ ] **Step 7：实现首个迁移**

迁移必须显式创建表、唯一约束和索引，不依赖运行时 `create_all()`。

- [ ] **Step 8：验证升级和降级**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_database_migration.py -v
$env:DATABASE_URL = "sqlite:///data/foundation_migration_verification.db"
.\.venv\Scripts\alembic.exe upgrade head
Remove-Item Env:DATABASE_URL
```

预期：临时测试数据库完成升级、降级和重新升级；命令行只对新建的 `data/foundation_migration_verification.db` 执行升级，不对默认本地产品数据库执行降级。

- [ ] **Step 9：提交**

```powershell
git add app/db alembic.ini alembic tests/unit/test_db_models.py tests/integration/test_database_migration.py
git commit -m "feat: add product database foundation"
```

---

### Task 3：实现密码、会话令牌和认证服务

**文件：**

- 新建：`app/auth/__init__.py`
- 新建：`app/auth/passwords.py`
- 新建：`app/auth/tokens.py`
- 新建：`app/auth/service.py`
- 新建：`tests/unit/test_passwords.py`
- 新建：`tests/unit/test_auth_tokens.py`
- 新建：`tests/unit/test_auth_service.py`

- [x] **Step 1：写密码和令牌失败测试**

覆盖：

```python
def test_password_hash_is_argon2_and_verifies():
    encoded = hash_password("correct horse battery staple")
    assert encoded.startswith("$argon2")
    assert verify_password("correct horse battery staple", encoded)
    assert not verify_password("wrong", encoded)


def test_raw_session_token_is_never_equal_to_stored_hash():
    raw = generate_session_token()
    stored = hash_session_token(raw)
    assert raw != stored
    assert stored == hashlib.sha256(raw.encode()).hexdigest()
```

- [x] **Step 2：运行并确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_passwords.py tests/unit/test_auth_tokens.py -v
```

预期：认证模块不存在。

- [x] **Step 3：实现最小密码和令牌函数**

仅实现：

```python
hash_password(password: str) -> str
verify_password(password: str, encoded: str) -> bool
generate_session_token() -> str
hash_session_token(raw_token: str) -> str
```

- [x] **Step 4：验证工具函数**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_passwords.py tests/unit/test_auth_tokens.py -v
```

- [x] **Step 5：写认证服务失败测试**

覆盖：

- 未确认成年时拒绝注册；
- 邮箱规范化和重复邮箱拒绝；
- 注册只保存密码哈希；
- 本阶段注册成功但不创建权益记录；下一份权益计划必须在启用 `/api/v1/chat` 前新增权益迁移，并为已有试点账户幂等补建一次 30 次、14 天试用，不能创建假权益或让注册失败；
- 正确密码登录创建会话；
- 错误密码不泄露账户是否存在；
- 会话超过 `expires_at` 后认证失败；
- 退出撤销当前会话；
- 新用户引导写入陪伴偏好和 AI 身份确认时间；
- 删除账户必须再次验证当前密码；密码错误时不删除；
- 密码正确时软删除账户并撤销全部会话。

- [x] **Step 6：运行认证服务测试确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_auth_service.py -v
```

- [x] **Step 7：实现最小认证服务**

公开接口：

```python
class AuthService:
    def register(...) -> tuple[User, str]: ...
    def login(...) -> tuple[User, str]: ...
    def logout(raw_token: str) -> None: ...
    def authenticate(raw_token: str) -> User | None: ...
    def complete_onboarding(...) -> User: ...
    def delete_account(raw_token: str, current_password: str) -> None: ...
```

注册和登录错误统一使用公开错误，不返回内部 SQL 或密码校验细节。

- [x] **Step 8：运行测试和 Ruff**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_auth_service.py tests/unit/test_passwords.py tests/unit/test_auth_tokens.py -v
.\.venv\Scripts\python.exe -m ruff check app/auth tests/unit/test_auth_service.py tests/unit/test_passwords.py tests/unit/test_auth_tokens.py
```

- [x] **Step 9：提交**

```powershell
git add app/auth tests/unit/test_passwords.py tests/unit/test_auth_tokens.py tests/unit/test_auth_service.py
git commit -m "feat: add account authentication service"
```

---

### Task 4：提供认证、账户和新用户引导 API

**文件：**

- 新建：`app/auth/dependencies.py`
- 新建：`app/api/v1/__init__.py`
- 新建：`app/api/v1/schemas.py`
- 新建：`app/api/v1/auth.py`
- 新建：`app/api/v1/me.py`
- 新建：`app/api/v1/router.py`
- 修改：`app/main.py`
- 新建：`tests/integration/test_v1_auth_api.py`
- 新建：`tests/integration/test_v1_account_api.py`

- [ ] **Step 1：写注册和登录 API 失败测试**

必须验证：

```text
POST /api/v1/auth/register
POST /api/v1/auth/login
POST /api/v1/auth/logout
GET  /api/v1/me
POST /api/v1/onboarding
PATCH /api/v1/me/preferences
DELETE /api/v1/me
```

以及：

- 注册缺少 `adult_confirmed=true` 返回 `400`；
- 未认证访问 `/me` 返回 `401`；
- Token 只通过 `Authorization: Bearer ...` 读取；
- 新用户引导前 `onboarding_complete=false`；
- 完成陪伴偏好和 AI 披露后为 `true`；
- 删除账户后旧 Token 立即失效。
- 过期 Token 访问 `/me` 返回 `401`；
- 删除账户请求缺少或提供错误当前密码时返回 `400`，账户和 Session 保持有效。

- [ ] **Step 2：运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_v1_auth_api.py tests/integration/test_v1_account_api.py -v
```

- [ ] **Step 3：实现 Schema、依赖和路由**

注册请求最小字段：

```python
class RegisterRequest(APIModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=128)
    adult_confirmed: Literal[True]
    terms_version: str
    privacy_version: str
    invite_code: str | None = None
```

使用 Pydantic 字符串校验器实现有限但明确的邮箱规范化，不增加 `email-validator` 依赖，也不把该校验宣称为邮箱所有权验证。

- [ ] **Step 4：通过 App State 注入 Session Factory**

`create_app()` 接受可选 `session_factory`，测试传入临时数据库；运行时根据 `Settings.database_url` 创建。

- [ ] **Step 5：运行 API 测试、现有启动测试和 Ruff**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_v1_auth_api.py tests/integration/test_v1_account_api.py tests/integration/test_app_startup.py -v
.\.venv\Scripts\python.exe -m ruff check app/api/v1 app/auth app/main.py tests/integration/test_v1_auth_api.py tests/integration/test_v1_account_api.py
```

- [ ] **Step 6：提交**

```powershell
git add app/api/v1 app/auth/dependencies.py app/main.py tests/integration/test_v1_auth_api.py tests/integration/test_v1_account_api.py
git commit -m "feat: expose authenticated product accounts"
```

---

### Task 5：实现多用户隔离的活跃对话 API

**文件：**

- 新建：`app/conversations/__init__.py`
- 新建：`app/conversations/service.py`
- 新建：`app/api/v1/conversations.py`
- 修改：`app/api/v1/schemas.py`
- 修改：`app/api/v1/router.py`
- 新建：`tests/unit/test_conversation_service.py`
- 新建：`tests/integration/test_v1_conversations_api.py`

- [ ] **Step 1：写服务失败测试**

覆盖：

```python
def test_create_conversation_archives_previous_active_for_same_companion(...):
    ...


def test_get_current_conversation_is_scoped_to_user(...):
    ...


def test_list_messages_rejects_foreign_conversation(...):
    ...
```

- [ ] **Step 2：运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_conversation_service.py -v
```

- [ ] **Step 3：实现最小对话服务**

公开接口：

```python
class ConversationService:
    def get_current(user_id: str, companion_id: str) -> Conversation | None: ...
    def create(user_id: str, companion_id: str) -> Conversation: ...
    def list_messages(user_id: str, conversation_id: str) -> list[Message]: ...
```

每个查询都同时使用记录 ID 和 `user_id`，不能先按 ID 查询后在 Python 中补做所有权判断。

- [ ] **Step 4：运行服务测试**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_conversation_service.py -v
```

- [ ] **Step 5：写 API 失败测试**

验证：

- 当前对话不存在返回 `404`；
- 创建后可以读取；
- 再次创建会归档旧对话；
- 页面刷新式查询返回相同活跃对话；
- 用户 A 不能读取用户 B 的对话或消息；
- 请求体中即使伪造 `user_id` 也不会改变所有者；消费端 Schema 应直接拒绝多余字段。

- [ ] **Step 6：实现对话路由并运行测试**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_v1_conversations_api.py tests/unit/test_conversation_service.py -v
.\.venv\Scripts\python.exe -m ruff check app/conversations app/api/v1 tests/unit/test_conversation_service.py tests/integration/test_v1_conversations_api.py
```

- [ ] **Step 7：提交**

```powershell
git add app/conversations app/api/v1 tests/unit/test_conversation_service.py tests/integration/test_v1_conversations_api.py
git commit -m "feat: isolate product conversations by account"
```

---

### Task 6：限制生产环境旧接口

**文件：**

- 修改：`app/main.py`
- 修改：`app/core/config.py`
- 新建：`tests/integration/test_product_route_gating.py`

- [ ] **Step 1：写路由门禁失败测试**

验证：

```python
def test_local_app_keeps_legacy_routes():
    ...
    assert client.post("/api/chat", json=legacy_payload).status_code != 404


def test_production_app_hides_legacy_and_voice_clone_routes():
    ...
    assert client.post("/api/chat", json=legacy_payload).status_code == 404
    assert client.post("/api/voices").status_code == 404
    assert client.get("/api/v1/me").status_code == 401
```

- [ ] **Step 2：运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_product_route_gating.py -v
```

- [ ] **Step 3：最小修改路由注册**

`register_routers()` 始终注册 `/health` 和 `/api/v1`；只有允许开发路由时才注册现有聊天、角色、记忆、Harness 和语音接口。

- [ ] **Step 4：运行受影响测试**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_product_route_gating.py tests/integration/test_app_startup.py tests/integration/test_chat_api.py tests/integration/test_voice_chat_api.py -v
```

- [ ] **Step 5：提交**

```powershell
git add app/main.py app/core/config.py tests/integration/test_product_route_gating.py
git commit -m "feat: gate developer APIs outside local mode"
```

---

### Task 7：建立消费端认证前端

**文件：**

- 新建：`web/src/api/client.ts`
- 新建：`web/src/api/authApi.ts`
- 新建：`web/src/stores/authStore.ts`
- 新建：`web/src/pages/LoginPage.tsx`
- 新建：`web/src/pages/RegisterPage.tsx`
- 新建：`web/src/pages/OnboardingPage.tsx`
- 新建：`web/src/pages/ProductHomePage.tsx`
- 修改：`web/src/App.tsx`
- 修改：`web/src/types.ts`
- 修改：`web/src/vite-env.d.ts`
- 修改：`web/src/styles.css`
- 新建：`tests/unit/test_product_frontend_contract.py`

- [ ] **Step 1：写前端契约失败测试**

通过读取源码锁定：

- `App.tsx` 默认进入消费端产品，而不是评测页面；
- 认证 API 使用统一客户端；
- 统一客户端添加 `Authorization`；
- `401` 清空认证状态；
- 注册页包含成年确认；
- 新用户引导包含 AI 身份确认和三个陪伴偏好；
- 产品首页不引用 `ChatPage`、Trace、RAG、Harness 或音色克隆组件；
- 当且仅当 `VITE_DEVELOPER_UI_ENABLED=true` 时，应用提供“开发调试”入口，并可继续访问现有 `ChatPage` 和 `HarnessPage`；
- 开发入口不改变消费端默认路径。

- [ ] **Step 2：运行确认失败**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_product_frontend_contract.py -v
```

- [ ] **Step 3：实现统一 API 客户端和认证状态**

关键接口：

```typescript
export async function apiRequest<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  // add bearer token, parse API errors, clear auth on 401
}
```

令牌在第一阶段保存在 `sessionStorage`，关闭浏览器后失效；不得使用持久化 `localStorage`。后续若改用 HttpOnly Cookie，保持 API 客户端边界不变。

- [ ] **Step 4：实现登录、注册和新用户引导页面**

页面只实现规格要求字段，不增加找回密码、第三方登录、头像或主题系统。

- [ ] **Step 5：实现产品入口状态机**

```text
未登录 -> LoginPage / RegisterPage
已登录但未完成引导 -> OnboardingPage
已登录且完成引导 -> ProductHomePage
```

`ProductHomePage` 明确显示“账户基础已就绪，消费端陪伴聊天将在下一阶段接入”，避免把旧 `local_user` 聊天误当成已隔离的产品聊天。

`App.tsx` 在 `VITE_DEVELOPER_UI_ENABLED=true` 时增加开发模式导航，复用现有 `ChatPage` 和 `HarnessPage`；生产构建默认值为 `false`。不要删除或复制现有开发页面。

- [ ] **Step 6：运行契约测试和构建**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_product_frontend_contract.py -v
npm run build --prefix web
```

预期：测试和 TypeScript/Vite 构建通过。

- [ ] **Step 7：提交**

```powershell
git add web/src tests/unit/test_product_frontend_contract.py
git commit -m "feat: add consumer account onboarding"
```

---

### Task 8：文档和完整验证

**文件：**

- 修改：`README.md`
- 修改：`progress.md`
- 修改：`task_plan.md`

- [ ] **Step 1：更新文档**

README 必须说明：

- 安装新增依赖；
- 执行 `alembic upgrade head`；
- 本地和生产的旧路由差异；
- 注册、登录和新用户引导流程；
- 本阶段尚未提供 `/api/v1/chat`；
- 不得把 `.env`、数据库或用户数据提交到 Git。

- [ ] **Step 2：运行新增聚焦测试**

```powershell
.\.venv\Scripts\python.exe -m pytest `
  tests/unit/test_product_config.py `
  tests/unit/test_db_models.py `
  tests/unit/test_passwords.py `
  tests/unit/test_auth_tokens.py `
  tests/unit/test_auth_service.py `
  tests/unit/test_conversation_service.py `
  tests/unit/test_product_frontend_contract.py `
  tests/integration/test_database_migration.py `
  tests/integration/test_v1_auth_api.py `
  tests/integration/test_v1_account_api.py `
  tests/integration/test_v1_conversations_api.py `
  tests/integration/test_product_route_gating.py -v
```

预期：全部通过。

- [ ] **Step 3：运行完整验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests
.\.venv\Scripts\python.exe -m ruff check app harness tests
.\.venv\Scripts\python.exe -m harness.runners.run_all
npm run build --prefix web
```

必须读取真实输出。Harness 若仍包含业务预期失败用例，不能宣称“全部评测通过”；需报告真实分数和失败用例。

- [ ] **Step 4：验证迁移和密钥排除**

```powershell
$env:DATABASE_URL = "sqlite:///data/final_migration_verification.db"
.\.venv\Scripts\alembic.exe upgrade head
Remove-Item Env:DATABASE_URL
git status --short
git ls-files .env data memory "*.db" "*.sqlite" "*.sqlite3" "*.log" "*.wav" "*.mp3" "*.m4a" "*.ogg" "*.webm"
```

预期：迁移只在新的验证数据库上成功，不对默认数据库降级；最后一条命令没有输出。

- [ ] **Step 5：提交文档和阶段结果**

```powershell
git add README.md progress.md task_plan.md
git commit -m "docs: document commercial product foundation"
```

- [ ] **Step 6：阶段验收**

逐项核对：

- 服务端身份来自会话，不信任消费端 `user_id`；
- 跨用户读取测试失败；
- 生产环境不注册旧聊天、Harness 和音色克隆接口；
- 数据库可以从空库迁移；
- 前端完成注册、登录和新用户引导；
- 旧 Agent 代码未被重写；
- `/api/v1/chat` 明确留给下一阶段。

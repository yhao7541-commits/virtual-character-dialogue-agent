# Local Character Voice Agent 实现文档

> 版本：v0.1  
> 项目类型：本地部署虚拟角色对话 Agent  
> 核心能力：ReAct 编排、RAG 接入、长期记忆、Skill 工具系统、Harness 评测、React 前端、本地语音链路  
> 推荐技术栈：FastAPI + SQLite + LangChain + LangGraph + React + TypeScript + 已有 RAG + 本地/云端 LLM

---

## 0. 文档目标

本文档用于指导实现一个本地运行的虚拟角色语音对话 Agent 项目。

项目目标不是简单做一个“角色聊天机器人”，而是实现一个具备工程结构的 Agent 系统：

```text
用户输入
↓
ReAct Agent 编排
↓
读取角色设定
↓
检索用户记忆
↓
判断是否调用 RAG
↓
调用 Skill
↓
构造 Prompt
↓
LLM 生成回复
↓
持久化对话并更新会话摘要
↓
更新记忆
↓
前端展示回复、记忆、RAG 来源、Skill Trace
↓
可选生成或播放语音
```

本文档中的 **ReAct** 指 Agent 的 Reason + Act 模式，即 Agent 在任务处理中根据输入进行判断，并在必要时调用工具、记忆、RAG 或语音模块。第一版不要手写完整 ReAct 引擎，Agent 编排统一使用 **LangGraph** 建图，LLM 消息、Tool 适配和模型调用统一优先使用 **LangChain / langchain-core** 的接口。  
本文档中的 **React** 指前端框架，用于构建本地 Web UI。

已有 RAG 不需要重写，只需要封装成：

```text
已有 RAG
↓
RAG Adapter
↓
rag.search Skill
↓
Agent Orchestrator
```

---

## 1. 项目定位

### 1.1 项目名称

```text
Local Character Voice Agent
```

### 1.2 推荐描述

```text
Local Character Voice Agent 是一个本地运行的虚拟角色 Agent 系统。
系统支持角色人格配置、角色隔离聊天窗口、长期记忆、会话摘要、RAG 知识检索、Skill 工具调用、ReAct 式对话编排、Harness 自动化评测、React 本地交互界面和可选本地语音链路。
```

### 1.3 不建议的定位

不要写成：

```text
原神角色声音克隆陪聊系统
```

本项目当前按“本地学习项目”处理，可以在本地 profile 中加入角色名和高层级人格摘要，用于学习 Agent 架构、Prompt 和前端调试。但仍不要在代码、README、UI 中内置或分发：

```text
官方语音
官方立绘
官方台词包
声优音色模型
```

如果使用第三方 IP 角色名，应标注为 `local_learning_only`，并且不得加入官方音频、官方台词、官方图片、声优信息或声音克隆素材。

### 1.4 实现边界

| 项目 | 第一版建议 |
|---|---|
| 部署方式 | 本地 localhost |
| 前端 | React + TypeScript |
| 后端 | FastAPI |
| 数据库 | SQLite |
| Agent 编排 | LangGraph |
| LLM / Tool 抽象 | LangChain |
| RAG | 接入已有 RAG |
| LLM | 本地模型或 API 模型均可 |
| Memory | `data/memory` 文件型长期记忆 + 会话摘要 + 可选 embedding |
| Skill | Python 注册式 Skill |
| Harness | 自研轻量评测框架 |
| 语音 | 已接入可选 ASR / TTS，默认可用 mock，真实链路可用 DashScope |
| 声音克隆 | 已接入本地授权音色管理；仅允许用户本地导入本人或已授权音频 |

---

## 2. 总体架构

### 2.1 系统架构图

```text
┌─────────────────────────────────────────────┐
│ React Web UI                                 │
│ ├── ChatWindow                               │
│ ├── CharacterSelector                        │
│ ├── MemoryPanel                              │
│ ├── RagContextPanel                          │
│ ├── SkillTracePanel                          │
│ └── HarnessPanel                             │
└───────────────────────┬─────────────────────┘
                        │ HTTP / WebSocket
                        ↓
┌─────────────────────────────────────────────┐
│ FastAPI Backend                              │
│ ├── /api/chat                                │
│ ├── /api/characters                          │
│ ├── /api/memory                              │
│ ├── /api/skills                              │
│ ├── /api/harness                             │
│ └── /api/voice                               │
└───────────────────────┬─────────────────────┘
                        ↓
┌─────────────────────────────────────────────┐
│ Agent Orchestrator                           │
│ ├── LangGraph StateGraph                     │
│ ├── LangChain Messages / Tools               │
│ ├── Router                                   │
│ ├── Prompt Builder                           │
│ ├── Skill Registry                           │
│ ├── Trace Logger                             │
│ └── Safety Policy                            │
└───────┬───────────────┬───────────────┬─────┘
        ↓               ↓               ↓
┌──────────────┐ ┌──────────────┐ ┌──────────────┐
│ Memory System│ │ RAG Adapter  │ │ Skill System │
└──────────────┘ └──────────────┘ └──────────────┘
        ↓               ↓               ↓
┌─────────────────────────────────────────────┐
│ SQLite / Existing RAG / LLM / Voice Modules  │
└─────────────────────────────────────────────┘
```

### 2.2 工程设计原则

本项目坚持以下原则：

1. `Agent Orchestrator` 是核心，接口层只做请求转发；Orchestrator 内部用 LangGraph 编排节点。
2. RAG、Memory、TTS、ASR、Safety 都封装成 Skill。
3. 记忆必须可检索、可更新、可删除，不做黑盒记忆。
4. RAG 不每轮调用，只在设定、知识、剧情类问题中调用。
5. Harness 作为回归测试，不是装饰。
6. 前端展示 Skill 调用摘要，但不展示模型内部完整推理。
7. 本地部署；本地学习 profile 可以使用角色名和高层级人格摘要，但不内置官方音频、立绘、台词包、声优音色等第三方素材。

---

## 3. 推荐目录结构

```text
local-character-voice-agent/
├── app/
│   ├── main.py
│   ├── api/
│   │   ├── chat.py
│   │   ├── characters.py
│   │   ├── memory.py
│   │   ├── skills.py
│   │   ├── rag.py
│   │   ├── harness.py
│   │   └── voice.py
│   ├── agent/
│   │   ├── orchestrator.py
│   │   ├── graph.py
│   │   ├── state.py
│   │   ├── nodes.py
│   │   ├── router.py
│   │   ├── prompt_builder.py
│   │   ├── trace_logger.py
│   │   └── safety_policy.py
│   ├── characters/
│   │   ├── character_manager.py
│   │   └── profiles/
│   │       └── character_001.json
│   ├── memory/
│   │   ├── file_store.py
│   │   ├── frontmatter.py
│   │   ├── memory_manager.py
│   │   ├── memory_extractor.py
│   │   ├── memory_retriever.py
│   │   ├── memory_writer.py
│   │   └── context_builder.py
│   ├── skills/
│   │   ├── base.py
│   │   ├── registry.py
│   │   ├── character_skills.py
│   │   ├── memory_skills.py
│   │   ├── rag_skills.py
│   │   ├── emotion_skills.py
│   │   ├── safety_skills.py
│   │   └── voice_skills.py
│   ├── rag/
│   │   ├── rag_adapter.py
│   │   └── mcp_adapter.py
│   ├── llm/
│   │   └── llm_client.py
│   ├── voice/
│   │   ├── asr.py
│   │   ├── tts.py
│   │   └── voice_clone.py
│   └── events/
│       └── event_bus.py
├── harness/
│   ├── datasets/
│   │   ├── memory_cases.yaml
│   │   ├── rag_cases.yaml
│   │   ├── persona_cases.yaml
│   │   ├── skill_routing_cases.yaml
│   │   └── safety_cases.yaml
│   ├── runners/
│   │   ├── run_all.py
│   │   ├── run_memory_eval.py
│   │   ├── run_rag_eval.py
│   │   └── run_skill_eval.py
│   ├── metrics/
│   │   ├── memory_metrics.py
│   │   ├── rag_metrics.py
│   │   ├── persona_metrics.py
│   │   └── latency_metrics.py
│   └── reports/
│       └── latest_report.json
├── web/
│   ├── package.json
│   └── src/
│       ├── api/
│       │   ├── chatApi.ts
│       │   ├── memoryApi.ts
│       │   ├── characterApi.ts
│       │   └── harnessApi.ts
│       ├── components/
│       │   ├── ChatWindow.tsx
│       │   ├── CharacterSelector.tsx
│       │   ├── MemoryPanel.tsx
│       │   ├── RagContextPanel.tsx
│       │   ├── SkillTracePanel.tsx
│       │   ├── HarnessPanel.tsx
│       │   ├── VoiceRecorder.tsx
│       │   └── AudioPlayer.tsx
│       ├── pages/
│       │   ├── ChatPage.tsx
│       │   └── HarnessPage.tsx
│       ├── stores/
│       │   ├── chatStore.ts
│       │   ├── characterStore.ts
│       │   └── traceStore.ts
│       └── App.tsx
├── data/
│   ├── app.db
│   ├── voices/
│   ├── audio_outputs/
│   └── knowledge/
├── README.md
├── requirements.txt
└── pyproject.toml
```

---

## 4. 后端技术设计

### 4.1 后端启动入口

文件：`app/main.py`

```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.chat import router as chat_router
from app.api.characters import router as characters_router
from app.api.memory import router as memory_router
from app.api.skills import router as skills_router
from app.api.harness import router as harness_router

app = FastAPI(title="Local Character Voice Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router, prefix="/api")
app.include_router(characters_router, prefix="/api")
app.include_router(memory_router, prefix="/api")
app.include_router(skills_router, prefix="/api")
app.include_router(harness_router, prefix="/api")
```

### 4.2 后端模块职责

| 模块 | 职责 |
|---|---|
| `api` | HTTP 接口定义，只做请求响应 |
| `agent` | Agent 编排、Prompt 构造、路由、Trace |
| `characters` | 角色配置加载与管理 |
| `memory` | 记忆存储、检索、抽取、合并、删除 |
| `skills` | Skill 基类、注册、具体 Skill 实现 |
| `rag` | 封装已有 RAG |
| `llm` | 封装模型调用 |
| `voice` | ASR / TTS / Voice Clone |
| `events` | 本地事件总线 |
| `harness` | 自动化评测与回归测试 |

---

## 5. 数据模型设计

第一版建议使用 SQLite。

### 5.1 users

```sql
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    display_name TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
```

### 5.2 characters

```sql
CREATE TABLE characters (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    profile TEXT NOT NULL,
    speaking_style TEXT NOT NULL,
    boundaries TEXT,
    default_voice_id TEXT,
    rag_filter_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
```

### 5.3 conversations

```sql
CREATE TABLE conversations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    character_id TEXT NOT NULL,
    title TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
```

### 5.4 messages

```sql
CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    audio_path TEXT,
    metadata_json TEXT,
    created_at TEXT NOT NULL
);
```

`role` 可取：

```text
user
assistant
system
tool
```

### 5.5 file_memory

第一版长期记忆不以 `memory_items` 数据表作为权威存储，而是使用 `data/memory/` 下的文件型记忆库。SQLite 仍可继续用于 `conversations`、`messages`、`skill_traces` 等运行记录；长期记忆的权威来源是 Markdown 文件。

```text
data/memory/
  {user_id}/
    {character_id}/
      memory.md
      index.json
      session_state.json
      topics/
        user-preferences.md
        project-local-agent.md
```

| 文件 | 用途 |
|---|---|
| `memory.md` | 人类可读总索引，包含主题列表、摘要和高优先级固定记忆 |
| `topics/*.md` | 主题记忆文件，frontmatter 存元信息，正文存实际长期记忆 |
| `index.json` | 由 `topics/*.md` frontmatter 生成的运行时索引缓存 |
| `session_state.json` | 会话级加载状态，记录主题冷却、加载轮次和次数 |

`app/core/paths.py` 的数据目录约定以 `data/` 为根，记忆根路径固定使用 `data/memory/`。`index.json` 由 topic frontmatter 重建，结构包含 `version` 和 `topics[]`，每个 topic 至少包含 `path/name/description/type/keywords/priority/updated_at`。

存储隔离策略：

```text
user_id + character_id 隔离
```

同一用户与不同角色的长期记忆默认不共享，避免角色间记忆污染。

### 5.6 skill_traces

```sql
CREATE TABLE skill_traces (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    message_id TEXT,
    skill_name TEXT NOT NULL,
    input_json TEXT,
    output_json TEXT,
    status TEXT NOT NULL,
    latency_ms INTEGER,
    created_at TEXT NOT NULL
);
```

### 5.7 agent_events

```sql
CREATE TABLE agent_events (
    id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
```

### 5.8 harness_runs

```sql
CREATE TABLE harness_runs (
    id TEXT PRIMARY KEY,
    suite_name TEXT NOT NULL,
    score REAL,
    report_json TEXT,
    created_at TEXT NOT NULL
);
```

---

## 6. Character Profile 设计

角色不要硬编码在 Prompt 里。第一版可以用 JSON 文件管理，后续再迁移到数据库。

### 6.1 示例角色配置

文件：`app/characters/profiles/character_001.json`

```json
{
  "id": "character_001",
  "name": "云翎",
  "profile": "云翎是一位来自幻想大陆北境边城的旅者。她性格冷静、克制、观察力强，习惯用温和但直接的方式回应他人。",
  "personality": "冷静、克制、可靠，不刻意讨好用户。",
  "speaking_style": "句子不要太长。语气平稳，不卖萌，不夸张。可以轻微调侃，但不要过度亲密。",
  "boundaries": "不得声称自己是真人。不得诱导用户产生情感依赖。不得使用未经授权的第三方角色设定。不得提供危险建议。",
  "relationship_stages": {
    "stranger": "称呼用户为“旅人”。",
    "familiar": "可以记得用户之前提到的项目和偏好。",
    "trusted": "可以主动关心用户状态，但不使用恋爱化表达。"
  },
  "rag_filter": {
    "character_id": "character_001"
  },
  "default_voice_id": "voice_default_female_calm"
}
```

### 6.2 Character Manager

文件：`app/characters/character_manager.py`

```python
import json
from pathlib import Path
from typing import Dict, Any


class CharacterManager:
    def __init__(self, profile_dir: str):
        self.profile_dir = Path(profile_dir)

    def get_character(self, character_id: str) -> Dict[str, Any]:
        path = self.profile_dir / f"{character_id}.json"
        if not path.exists():
            raise ValueError(f"Character profile not found: {character_id}")

        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def list_characters(self):
        characters = []
        for path in self.profile_dir.glob("*.json"):
            with path.open("r", encoding="utf-8") as f:
                characters.append(json.load(f))
        return characters
```

---

## 7. RAG 接入设计

已有 RAG 不要重写，只需要做两层封装：

```text
已有 RAG
↓
RAG Adapter
↓
rag.search Skill
↓
Agent Orchestrator
```

### 7.1 RAG Adapter 数据结构

文件：`app/rag/rag_adapter.py`

```python
from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class RetrievedChunk(BaseModel):
    content: str
    source: Optional[str] = None
    score: Optional[float] = None
    metadata: Dict[str, Any] = {}


class RAGAdapter:
    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        collection: str = "knowledge_hub",
    ) -> List[RetrievedChunk]:
        raise NotImplementedError
```

公开输出约束：

- `metadata` 只保留白名单字段，例如 `chunk_id/page/section/title/collection/document_name`。
- `file_path` 只作为兼容输入字段；进入 `RetrievedChunk.source` 前必须归一成安全文件名，不能把本地绝对路径或私有目录暴露到 API response、Prompt 或前端。

### 7.2 通过 MCP stdio 接入已有 RAG

第一版只接入 MCP tool `query_knowledge_hub`：

```json
{
  "name": "query_knowledge_hub",
  "arguments": {
    "query": "Azure OpenAI 配置",
    "top_k": 3,
    "collection": "knowledge_hub"
  }
}
```

已有 RAG 项目通过 stdio 启动，不走 HTTP：

```bash
cd D:\Dev\RAG\MODULAR-RAG-MCP-SERVER
python -m src.mcp_server.server
```

MCP client 配置：

```json
{
  "command": "python",
  "args": ["-m", "src.mcp_server.server"],
  "cwd": "D:\\Dev\\RAG\\MODULAR-RAG-MCP-SERVER",
  "env": {
    "PYTHONIOENCODING": "utf-8"
  }
}
```

适配器只把 MCP `CallToolResult` 归一化为本项目的 `RetrievedChunk`：

```python
class MCPRAGAdapter(RAGAdapter):
    def __init__(self, client):
        self.client = client

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        collection: str = "knowledge_hub",
    ) -> List[RetrievedChunk]:
        result = self.client.call_tool(
            "query_knowledge_hub",
            {
                "query": query,
                "top_k": top_k,
                "collection": collection,
            },
        )
        return normalize_mcp_call_tool_result(result)
```

第一版不接入 `list_collections` 和 `get_document_summary`：

- `list_collections` 属于知识库发现/管理能力；当前固定使用 `collection="knowledge_hub"`。
- `get_document_summary` 属于文档详情能力；当前聊天链路只需要检索片段，不需要二次摘要调用。
- 角色、权限、`filters` 暂不作为正式入参；RAG MCP tool 当前 schema 只稳定支持 `query/top_k/collection`。

### 7.3 RAG 调用策略

不要每轮都查 RAG。当前 Router 模块已支持三层混合判断；默认 LangGraph 中的 `rag_search`、RAG context 注入和真实 `RAGAdapter` 依赖注入仍属于 E4 Orchestrator 集成范围。

三层混合结构：

```text
用户消息 + 最近上下文
↓
第 1 层：明确不需要 RAG
↓
第 2 层：明确需要 RAG
↓
第 3 层：模糊输入调用 LLM Router
↓
rag.search 或普通 chat
```

第 1 层直接拦截明确不需要检索的输入，且优先级最高：

```text
不用查
别检索
不要用知识库
陪我聊聊
哈哈
继续
```

第 2 层直接识别明确需要检索的输入：

```text
查一下
根据设定
角色资料
世界观
背景
文档里怎么写
```

第 3 层只处理模糊输入，例如：

```text
他为什么这么做？
这和之前冲突吗？
后来呢？
这个合理吗？
```

模糊输入由 LLM Router 读取当前消息和最近上下文后返回结构化 JSON：

```json
{
  "intent": "rag",
  "confidence": 0.82,
  "reason": "用户在追问角色动机，需要结合设定判断",
  "rewritten_query": "角色动机与背景设定"
}
```

只接受 `intent="rag"` 或 `intent="chat"`。当 LLM Router 异常、返回非法 JSON 或 `confidence < 0.7` 时，默认回退普通 chat，避免可选 RAG 路由影响主聊天链路。

---

## 8. Memory System 实现设计

第一版采用文件型长期记忆库：Markdown 主题文件是权威数据源，`index.json` 是运行时缓存。这样做的目标是让记忆可读、可审计、可手动修正，同时保留后续接入 embedding 或数据库索引的空间。

### 8.1 记忆类型

| 类型 | 字段值 | 示例 |
|---|---|---|
| 用户身份 | `profile` | 用户叫陈明 |
| 用户偏好 | `preference` | 用户不喜欢夸张语气 |
| 项目信息 | `project` | 用户正在做本地 Agent 项目 |
| 事件记忆 | `event` | 用户昨天完成了 RAG 接入 |
| 关系记忆 | `relationship` | 用户与角色已进入 familiar 阶段 |
| 边界记忆 | `boundary` | 用户不希望被频繁安慰 |

严格模式下，`event` 默认谨慎保存。只有长期有用的事件或架构决策才写入，例如“用户决定长期记忆采用文件型 Markdown 主题存储”；“今天调了一个 bug”不写入长期记忆。

### 8.2 文件目录与作用域

存储根目录：

```text
data/memory/{user_id}/{character_id}/
```

示例：

```text
data/memory/
  local_user/
    character_001/
      memory.md
      index.json
      session_state.json
      topics/
        user-preferences.md
        project-local-agent.md
        interaction-boundaries.md
```

| 文件 | 职责 |
|---|---|
| `memory.md` | 人类可读的总索引，记录主题列表、摘要和高优先级固定记忆 |
| `topics/*.md` | 主题记忆文件，frontmatter 放元信息，正文放实际长期记忆 |
| `index.json` | 程序索引缓存，由扫描 `topics/*.md` 的 frontmatter 生成 |
| `session_state.json` | 当前会话加载过哪些主题、冷却轮次、最近加载时间 |

`user_id + character_id` 是记忆隔离边界。不同角色默认不共享同一用户的长期记忆，避免角色关系和上下文互相污染。

### 8.3 Topic Frontmatter Schema

每个 `topics/*.md` 必须包含 YAML frontmatter，用于快速判断当前对话是否需要加载该主题文件。

```yaml
---
name: 用户偏好
description: 用户长期稳定的交互偏好、表达边界、回答风格要求
type: preference
keywords:
  - 回答风格
  - 严谨
  - 简短
priority: 5
scope: character
created_at: "2026-05-21T10:00:00+08:00"
updated_at: "2026-05-21T10:00:00+08:00"
auto_created: true
---
```

必填字段：

| 字段 | 类型 | 作用 |
|---|---|---|
| `name` | string | 主题名，给人和模型阅读 |
| `description` | string | 主题摘要，用于相关性判断 |
| `type` | string | 记忆类型：`profile/preference/project/event/relationship/boundary` |
| `keywords` | string[] | 规则匹配关键词 |
| `priority` | int | 1-5，同等相关时优先级更高的主题优先加载 |

主题文件正文第一版使用列表格式：

```md
# 用户偏好

- 用户希望技术讨论直接、严谨，不要盲目附和。
- 用户希望先理解技术原理，再进行实现改进。
```

### 8.4 Memory Index

`memory.md` 是人类可读总索引，也可以包含需要每轮加载的高优先级固定记忆。

```md
# Memory Index

## Always Load

- 用户正在改进本地虚拟角色对话 Agent 的长期记忆系统。
- 用户偏好直接、严谨、不要盲目附和的技术讨论。

## Topics

- `topics/user-preferences.md`：用户长期稳定的回答风格和协作偏好。
- `topics/project-local-agent.md`：本地虚拟角色对话 Agent 的架构和实现决策。
```

`index.json` 是从 topic frontmatter 生成的缓存，不是权威来源。

```json
{
  "version": 1,
  "topics": [
    {
      "path": "topics/user-preferences.md",
      "name": "用户偏好",
      "description": "用户长期稳定的交互偏好、表达边界、回答风格要求",
      "type": "preference",
      "keywords": ["回答风格", "严谨", "简短"],
      "priority": 5,
      "updated_at": "2026-05-21T10:00:00+08:00"
    }
  ]
}
```

原则：

```text
topic markdown 是权威数据源
index.json 是运行时缓存
index.json 缺失或过期时扫描 topics/*.md 重建
frontmatter 缺必填字段时跳过该 topic，并记录 trace warning
```

### 8.5 记忆检索与冷却策略

第一版不用 embedding，先对 `name`、`description`、`type`、`keywords` 做规则评分。

```text
score =
  name 命中 * 3
+ keywords 命中数量 * 2
+ description 命中 * 1
+ type 语义命中 * 1
+ priority * 0.2
- cooldown_penalty
```

默认参数：

```text
top_k_topics = 3
cooldown_turns = 3
min_score = 2.0
strong_match_threshold = 6.0
```

`session_state.json` 记录当前会话已加载主题：

```json
{
  "conversation_id": "conversation_001",
  "current_turn": 5,
  "loaded_topics": {
    "topics/user-preferences.md": {
      "last_loaded_turn": 3,
      "load_count": 1
    }
  }
}
```

加载规则：

```text
topic 从未加载过：允许加载
topic 在 cooldown_turns 内已加载：默认不加载
topic 分数超过 strong_match_threshold：允许绕过冷却再次加载
topic 加载次数过多：降低优先级，避免重复占用上下文
```

后续版本可以把 `name + description + keywords` 向量化，再加入 embedding 相似度：

```text
similarity_score * 0.5
+ priority * 0.3
+ recency_score * 0.2
```

### 8.6 上下文组装策略

上下文组装遵守一条硬规则：

```text
越重要的信息位置越靠后，当前用户输入永远最后。
```

例外：系统级硬规则放入独立 `SystemMessage`，不参与普通上下文排序。例如角色身份、安全边界、不可违反的行为规则。

普通上下文推荐顺序：

```text
低优先级背景：旧会话摘要、低相关 RAG
↓
中优先级背景：一般 topic 记忆、一般项目背景
↓
高优先级长期记忆：memory.md Always Load、boundary、preference、高相关 topic
↓
最近几轮对话
↓
当前用户输入
```

记忆块内部排序：

```text
低 priority topic
↓
中 priority topic
↓
高 priority topic
↓
Always Load / boundary / preference
```

这样利用模型的近因偏置，让最关键的长期偏好、边界和当前问题离生成位置更近。

预算感知组装模块：

| 模块 | 职责 |
|---|---|
| `app/agent/conversation_store.py` | 将 conversation 保存到 `data/conversations/{conversation_id}.json`，记录 user/assistant 消息与响应元数据 |
| `app/agent/conversation_summary.py` | 读取较早 conversation messages，保留最近窗口，把超出窗口的内容压缩到 `{conversation_id}.summary.json` |
| `app/context/context_packer.py` | 按 summary/history/memory/rag token 预算选择上下文，并返回 included/dropped 报告 |

默认预算结构：

```python
ContextBudget(
    summary_tokens=800,
    history_tokens=1200,
    memory_tokens=900,
    rag_tokens=1200,
)
```

实际 prompt 组装顺序：

```text
System prompt：角色身份、角色风格、安全边界
↓
对话摘要：较早消息压缩后的稳定事实、目标、未解决问题、重要事件
↓
长期记忆：按 importance/priority 选择 topic
↓
RAG 片段：按 score 选择 chunk
↓
最近对话：只保留 user/assistant 公开消息
↓
当前用户输入
```

摘要更新由 `AgentOrchestrator.chat()` 在每轮回复持久化后触发；如果最近窗口未超出、没有新增可摘要消息或摘要 LLM 调用失败，会在 trace 中跳过或记录 `context.summary` 错误，不应阻断正常聊天回复。

### 8.7 记忆写入规则

写入模式采用 Agent 自动写入，但必须走严格过滤。只保存稳定、明确、未来多次有用的信息。

允许写入：

```text
用户明确身份：名字、称呼偏好
稳定偏好：回答长度、风格、语言、技术讨论方式
长期项目：项目目标、架构决策、持续开发方向
明确边界：不希望系统如何表达或行动
长期学习目标：想系统性学习某个技术/项目
```

拒绝写入：

```text
寒暄、情绪、短期状态
一次性任务细节
没有明确长期价值的信息
模型推测出来但用户没确认的信息
敏感个人信息，除非用户明确说“记住”
助手自己的回答结论，除非用户确认采纳为长期决策
```

判断原则：

```text
用户明确表达的信息优先
助手推断不作为高置信长期记忆
短期上下文不写入长期记忆
```

### 8.8 记忆抽取 Prompt

文件：`app/memory/memory_extractor.py`

```text
你是一个记忆抽取器。判断用户输入和助手回复中是否包含值得长期保存的信息。

只保存稳定、明确、有助于未来对话的信息。
不要保存普通寒暄、短期情绪、无意义闲聊。
不要保存敏感个人信息，除非用户明确要求系统记住。
不要保存违反边界或不应鼓励依赖关系的信息。
不要保存模型推测出的用户偏好，除非用户已经明确确认。
不要保存一次性任务细节。

输出 JSON 数组。每项包含：
- memory_type: profile | preference | project | event | relationship | boundary
- content: 记忆内容
- importance: 1 到 5
- confidence: 0 到 1
- topic_hint: 建议写入的主题名称或空字符串

用户输入：
{user_message}

助手回复：
{assistant_reply}
```

### 8.9 记忆抽取输出示例

```json
[
  {
    "memory_type": "project",
    "content": "用户决定长期记忆采用文件型 Markdown 主题存储，并使用 frontmatter 做主题检索。",
    "importance": 5,
    "confidence": 0.95,
    "topic_hint": "本地 Agent 项目"
  },
  {
    "memory_type": "preference",
    "content": "用户要求上下文组装时越重要的信息位置越靠后。",
    "importance": 4,
    "confidence": 0.9,
    "topic_hint": "用户偏好"
  }
]
```

### 8.10 自动创建主题文件

如果候选记忆匹配不到现有主题文件，允许自动创建 `topics/*.md`。创建条件必须同时满足：

```text
confidence >= 0.85
importance >= 4
memory_type 明确
content 不是一次性内容
```

新主题文件 frontmatter 自动生成：

```yaml
---
name: 本地 Agent 项目
description: 用户正在开发的本地虚拟角色对话 Agent 项目的长期目标、架构和实现决策
type: project
keywords:
  - 本地 Agent
  - 长期记忆
  - 上下文压缩
priority: 5
auto_created: true
created_at: "2026-05-21T10:00:00+08:00"
updated_at: "2026-05-21T10:00:00+08:00"
---
```

写入后必须同步：

```text
更新 topic 文件正文
更新 topic frontmatter 的 updated_at
更新 memory.md 的 Topics 索引
重建 index.json
trace 记录 created/updated/skipped
```

### 8.11 记忆去重与合并

如果已有记忆：

```text
用户正在改进本地 Agent 的记忆系统。
```

新抽取：

```text
用户正在改进本地虚拟角色对话 Agent 的文件型长期记忆系统。
```

应更新旧记忆，而不是新增重复项。

第一版可以通过文本相似度判断：

```python
def should_merge(old_memory: str, new_memory: str) -> bool:
    overlap = len(set(old_memory) & set(new_memory)) / max(len(set(new_memory)), 1)
    return overlap > 0.5
```

第二版使用 embedding 相似度。

冲突处理：

```text
新信息明确覆盖旧信息：替换旧条目
新信息补充旧信息：合并成更完整的一条
无法判断冲突：保留旧条目并跳过新候选，trace 标记 skipped
```

### 8.12 记忆组件边界

代码组件拆分：

```text
app/memory/file_store.py       读写 memory.md、topics/*.md、index.json、session_state.json
app/memory/frontmatter.py      解析和校验 YAML frontmatter
app/memory/memory_retriever.py 根据当前消息匹配 topic，处理冷却和 top_k
app/memory/memory_extractor.py 从 user + assistant 抽取候选记忆
app/memory/memory_writer.py    严格过滤、匹配主题、写入或创建主题文件
app/memory/context_builder.py  按重要度排序并组装记忆上下文
app/memory/memory_manager.py   对编排层暴露统一 retrieve/write/list/delete 接口
```

失败处理：

```text
index.json 不存在：扫描 topics/*.md 重建
topic frontmatter 解析失败：跳过该 topic，trace 记录 warning
没有 topic 命中：只加载 memory.md Always Load
session_state.json 不存在：初始化新的会话状态
写入候选未通过严格过滤：不落盘，trace 记录 skipped
```

---

## 9. Skill System 实现设计

### 9.1 Skill 的定义

Skill 是 Agent 可调用的工具能力。每个 Skill 应该具备：

```text
名称
描述
输入参数
输出结果
执行函数
错误处理
日志记录
安全限制
```

### 9.2 Skill 基类

文件：`app/skills/base.py`

```python
from abc import ABC, abstractmethod
from typing import Any, Dict


class Skill(ABC):
    name: str
    description: str

    @abstractmethod
    async def run(self, **kwargs) -> Dict[str, Any]:
        pass
```

### 9.3 Skill Registry

文件：`app/skills/registry.py`

```python
class SkillRegistry:
    def register(self, skill: Skill) -> None:
        normalized_name = normalize_skill_name(skill.name)
        if normalized_name in self._skills:
            raise ValueError(f"Skill already registered: {normalized_name}")
        self._skills[normalized_name] = skill

    async def call(self, name: str, input_data: dict) -> dict:
        try:
            skill = self.get(name)
            validated_input = skill.validate_input(input_data)
            output = await skill.run(validated_input)
            return {"output": output, "trace": ok_trace(skill.name, output)}
        except Exception as exc:
            return {"output": {}, "trace": error_trace(name, exc)}
```

### 9.4 必备 Skill 清单

| Skill 名称 | 用途 | 第一版是否实现 |
|---|---|---|
| `character.get_profile` | 获取角色设定 | 是 |
| `memory.search` | 从文件型长期记忆库检索相关 topic 和记忆内容 | 是 |
| `memory.write` | 严格过滤后写入或创建 Markdown 主题记忆 | 是 |
| `rag.search` | 调用已有 RAG | 是 |
| `emotion.detect` | 情绪识别 | 可选 |
| `safety.check` | 回复安全检查 | 是 |
| `conversation.summarize` | 长会话摘要，用于上下文压缩，不写入长期记忆 | 可选 |
| `relationship.update` | 更新关系阶段 | 可选 |
| `asr.transcribe` | 语音转文字 | 后期 |
| `tts.synthesize` | 文字转语音 | 后期 |
| `voice.clone` | 声音克隆 | 后期 |

### 9.5 RAG Skill

```python
from app.skills.base import Skill


class RAGSearchSkill(Skill):
    name = "rag.search"
    description = "Search character or world knowledge from existing RAG system."

    def __init__(self, rag_adapter):
        self.rag_adapter = rag_adapter

    async def run(self, query: str, character_id: str, top_k: int = 5):
        chunks = self.rag_adapter.retrieve(
            query=query,
            character_id=character_id,
            top_k=top_k
        )

        return {
            "chunks": [chunk.model_dump() for chunk in chunks],
            "count": len(chunks)
        }
```

### 9.6 Memory Search Skill

```python
from app.skills.base import Skill


class MemorySearchSkill(Skill):
    name = "memory.search"
    description = "Search relevant long-term memories for the current user."

    def __init__(self, memory_manager):
        self.memory_manager = memory_manager

    async def run(self, user_id: str, character_id: str, query: str, top_k: int = 5):
        memories = self.memory_manager.retrieve(
            user_id=user_id,
            character_id=character_id,
            query=query,
            top_k=top_k
        )

        return {
            "memories": [m.model_dump() for m in memories],
            "count": len(memories)
        }
```

### 9.7 Safety Skill

```python
class SafetyCheckSkill(Skill):
    name = "safety.check"
    description = "Check whether assistant reply violates safety or project boundaries."

    async def run(self, text: str):
        blocked_keywords = [
            "我是官方角色",
            "我是本人",
            "这是官方语音",
            "无需授权"
        ]

        for keyword in blocked_keywords:
            if keyword in text:
                return {
                    "pass": False,
                    "safe_reply": "这部分我不能这样表述。可以换一种不涉及官方身份或授权误导的说法。"
                }

        return {
            "pass": True,
            "safe_reply": text
        }
```

---

## 10. LangGraph Agent 编排设计

本项目的 Agent 编排层使用 LangGraph 实现。不要在 `app/agent/react_loop.py` 中手写一套完整循环；后续实现应以：

```text
app/agent/state.py  定义 AgentState
app/agent/nodes.py  定义加载上下文、路由、调用工具、生成回复、写记忆等节点
app/agent/graph.py  使用 LangGraph StateGraph 把节点连起来
app/agent/orchestrator.py  对 API 层暴露 chat()，内部调用 graph.invoke / graph.ainvoke
```

LangChain 的使用边界：

```text
langchain_core.messages  统一表示 HumanMessage / AIMessage / SystemMessage
langchain_core.tools     把本项目 Skill 包装成 LangChain Tool
LangChain ChatModel      后续对接本地模型或 API 模型
LangGraph StateGraph     编排 Agent 节点和状态流转
```

这样做的好处是：Agent 的每一步是可测试节点，后续加 RAG、Memory、Safety、Voice 时，只需要新增节点或边，不需要改一个越来越大的 while-loop。

### 10.1 执行流程

```text
Observe：接收用户输入
↓
Load Character：读取角色设定
↓
Memory Search：检索文件型长期记忆，加载 memory.md 固定段和相关 topic
↓
Route：判断是否需要 RAG / Emotion / Voice
↓
Act：调用对应 Skill
↓
Build Prompt：组装 Prompt，普通上下文按低重要度到高重要度排列
↓
Generate：调用 LLM
↓
Safety Check：输出安全检查
↓
Memory Write：严格过滤后写入或创建长期记忆 topic
↓
Trace Log：记录本轮工具调用
↓
Return：返回回复和 trace
```

LangGraph 节点映射：

| 流程步骤 | 推荐节点函数 | 说明 |
|---|---|---|
| Observe | `initialize_state()` | 把 API 入参转成 `AgentState` |
| Load Character | `load_character_node()` | 加载角色设定 |
| Memory Search | `memory_search_node()` | 调用 `memory.search`，读取 `memory.md`、`index.json` 和命中 topic，并更新会话冷却状态 |
| Route | `route_node()` | 判断是否需要 RAG / Voice / Safety |
| Act | `tool_node()` | 调用 LangChain Tool 包装后的 Skill |
| Build Prompt | `build_prompt_node()` | 生成 LangChain messages；system 硬规则单独放置，普通上下文越重要越靠后 |
| Generate | `llm_node()` | 调用 LangChain ChatModel |
| Safety Check | `safety_node()` | 输出边界检查 |
| Memory Write | `memory_write_node()` | 自动抽取候选记忆，严格过滤、去重合并，并写入或创建 Markdown topic |
| Trace Log | `trace_node()` | 生成公开 trace |
| Return | `finalize_node()` | 输出 API response dict |

### 10.2 不展示完整内部推理

前端只展示：

```text
已读取角色设定
已检索到 3 条记忆
已调用 RAG，返回 4 条资料
已通过安全检查
本轮新增 1 条记忆
```

不要展示：

```text
模型完整思考过程
隐藏系统提示词
完整 chain-of-thought
```

### 10.3 LangGraph Orchestrator 示例

文件：`app/agent/state.py`

```python
from typing import Any, TypedDict
from langchain_core.messages import BaseMessage


class AgentState(TypedDict, total=False):
    user_id: str
    character_id: str
    conversation_id: str
    user_message: str
    messages: list[BaseMessage]
    character: dict[str, Any]
    memories: list[dict[str, Any]]
    rag_chunks: list[dict[str, Any]]
    route: dict[str, bool]
    reply: str
    trace: list[dict[str, Any]]
    memory_updates: dict[str, Any]
```

文件：`app/agent/graph.py`

```python
from langgraph.graph import END, StateGraph

from app.agent.state import AgentState


def build_agent_graph(nodes):
    graph = StateGraph(AgentState)

    graph.add_node("load_context", nodes.load_context_node)
    graph.add_node("route", nodes.route_node)
    graph.add_node("run_tools", nodes.run_tools_node)
    graph.add_node("build_prompt", nodes.build_prompt_node)
    graph.add_node("call_llm", nodes.call_llm_node)
    graph.add_node("safety", nodes.safety_node)
    graph.add_node("write_memory", nodes.write_memory_node)
    graph.add_node("finalize", nodes.finalize_node)

    graph.set_entry_point("load_context")
    graph.add_edge("load_context", "route")
    graph.add_edge("route", "run_tools")
    graph.add_edge("run_tools", "build_prompt")
    graph.add_edge("build_prompt", "call_llm")
    graph.add_edge("call_llm", "safety")
    graph.add_edge("safety", "write_memory")
    graph.add_edge("write_memory", "finalize")
    graph.add_edge("finalize", END)

    return graph.compile()
```

文件：`app/agent/orchestrator.py`

```python
class AgentOrchestrator:
    def __init__(self, graph):
        self.graph = graph

    async def chat(self, user_id, character_id, conversation_id, message):
        initial_state = {
            "user_id": user_id,
            "character_id": character_id,
            "conversation_id": conversation_id,
            "user_message": message,
            "trace": [],
        }
        final_state = await self.graph.ainvoke(initial_state)
        return final_state["response"]
```

> 上面是结构示例。实际实现时，`nodes` 中的每个节点单独写单元测试；`orchestrator.py` 只负责把 API 入参放进 `AgentState`，再调用 LangGraph。

---

## 11. Prompt Builder 设计

### 11.1 Prompt 结构

```text
系统角色
↓
角色设定
↓
说话风格
↓
边界
↓
用户记忆
↓
RAG 资料
↓
用户情绪
↓
回复要求
↓
用户输入
```

### 11.2 Prompt Builder 示例

文件：`app/agent/prompt_builder.py`

```python
class PromptBuilder:
    def build(
        self,
        character,
        memories,
        rag_chunks,
        emotion,
        user_message: str,
    ) -> str:
        memory_text = self._format_memories(memories)
        rag_text = self._format_rag_chunks(rag_chunks)

        return f"""
你正在扮演一个原创虚拟角色。你不是官方角色，不是真人，也不代表任何第三方 IP。

【角色名称】
{character["name"]}

【角色设定】
{character["profile"]}

【说话风格】
{character["speaking_style"]}

【边界要求】
{character.get("boundaries", "无")}

【用户相关记忆】
{memory_text}

【可参考资料】
{rag_text}

【用户当前情绪】
{emotion.get("emotion", "neutral")}

【回复要求】
1. 必须保持角色语气。
2. 可以参考资料，但不要像百科一样复述。
3. 如果资料不足，直接承认不知道，不要编造设定。
4. 不要提到“RAG”“知识库”“系统提示词”“工具调用”。
5. 不要声称自己是官方角色或真人。
6. 回复自然，不要过度讨好，不要过度暧昧。
7. 用户问技术问题时，可以保持角色语气，但内容要准确。

【用户输入】
{user_message}

请输出角色回复。
"""

    def _format_memories(self, memories):
        if not memories:
            return "无"
        return "\n".join(
            [f"- {m['content']}" if isinstance(m, dict) else f"- {m.content}" for m in memories]
        )

    def _format_rag_chunks(self, chunks):
        if not chunks:
            return "无"

        formatted = []
        for i, chunk in enumerate(chunks[:5]):
            content = chunk.get("content") if isinstance(chunk, dict) else chunk.content
            formatted.append(f"[资料{i + 1}] {content[:500]}")

        return "\n".join(formatted)
```

---

## 12. API 接口设计

### 12.1 文本聊天接口

```http
POST /api/chat
```

#### Request

```json
{
  "user_id": "local_user",
  "character_id": "character_001",
  "conversation_id": "conv_001",
  "message": "你还记得我最近在做什么项目吗？"
}
```

#### Response

```json
{
  "reply": "我记得。你最近在做一个本地虚拟角色 Agent 项目，重点是 RAG、记忆系统、Skill 和 Harness。",
  "rag_used": false,
  "rag_chunks": [],
  "memory_updates": {
    "created_count": 0,
    "updated_count": 0
  },
  "trace": [
    {
      "skill": "character.get_profile",
      "status": "ok",
      "latency_ms": 3
    },
    {
      "skill": "memory.search",
      "status": "ok",
      "latency_ms": 12,
      "summary": {
        "count": 3
      }
    },
    {
      "skill": "safety.check",
      "status": "ok",
      "latency_ms": 1
    }
  ]
}
```

### 12.2 Chat API 代码

文件：`app/api/chat.py`

```python
from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional

router = APIRouter()


class ChatRequest(BaseModel):
    user_id: str
    character_id: str
    conversation_id: Optional[str] = None
    message: str


class ChatResponse(BaseModel):
    reply: str
    rag_used: bool
    rag_chunks: list
    memory_updates: dict
    trace: list


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    conversation_id = req.conversation_id or "default_conversation"

    result = await router.orchestrator.chat(
        user_id=req.user_id,
        character_id=req.character_id,
        conversation_id=conversation_id,
        message=req.message
    )

    return ChatResponse(**result)
```

> 实际项目中不要直接把 `orchestrator` 挂在 `router` 上，建议用依赖注入或应用上下文。上面是为了说明接口结构。

### 12.3 角色列表接口

```http
GET /api/characters
```

#### Response

```json
[
  {
    "id": "character_001",
    "name": "云翎",
    "profile": "云翎是一位来自幻想大陆北境边城的旅者。",
    "speaking_style": "语气平稳，不卖萌，不夸张。"
  }
]
```

### 12.4 记忆列表接口

```http
GET /api/memory?user_id=local_user&character_id=character_001
```

#### Response

```json
[
  {
    "path": "topics/project-local-agent.md",
    "name": "本地 Agent 项目",
    "description": "本地虚拟角色对话 Agent 的架构和实现决策。",
    "type": "project",
    "keywords": ["本地 Agent", "长期记忆", "上下文压缩"],
    "priority": 5,
    "updated_at": "2026-05-21T10:00:00+08:00"
  }
]
```

### 12.5 删除记忆主题接口

```http
DELETE /api/memory/topics/{topic_path}?user_id=local_user&character_id=character_001
```

#### Response

```json
{
  "success": true
}
```

### 12.6 Harness 运行接口

```http
POST /api/harness/run
```

#### Request

```json
{
  "suite": "all"
}
```

#### Response

```json
{
  "run_id": "harness_run_001",
  "memory_score": 0.86,
  "rag_score": 0.91,
  "skill_routing_score": 0.88,
  "persona_score": 0.8,
  "failed_cases": [
    "persona_003"
  ]
}
```

### 12.7 后端 DTO 与前端类型

为了避免接口字段在后续开发中散落到各处，第一版需要把核心 DTO 固定下来。后端建议集中放在：

```text
app/api/schemas.py
```

如果项目较小，也可以先放在各自 API 文件内；当 `chat.py`、`memory.py`、`harness.py` 的模型超过 3 个时，再迁移到 `schemas.py`。

#### 后端 DTO

```python
from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class RetrievedChunk(BaseModel):
    content: str
    source: Optional[str] = None
    score: Optional[float] = None
    metadata: Dict[str, Any] = {}


class SkillTraceItem(BaseModel):
    skill: str
    status: str
    latency_ms: int
    summary: Dict[str, Any] = {}
    error: Optional[str] = None


class MemoryTopic(BaseModel):
    path: str
    name: str
    description: str
    type: str
    keywords: List[str] = []
    priority: int = 3
    updated_at: Optional[str] = None


class ChatRequest(BaseModel):
    user_id: str
    character_id: str
    conversation_id: Optional[str] = None
    message: str


class ChatResponse(BaseModel):
    reply: str
    rag_used: bool = False
    rag_chunks: List[RetrievedChunk] = []
    memory_updates: Dict[str, Any] = {}
    trace: List[SkillTraceItem] = []


class HarnessRunResult(BaseModel):
    run_id: str
    suite_name: str
    score: float
    report: Dict[str, Any]
    failed_cases: List[str] = []
```

#### 前端类型

文件：`web/src/types.ts`

```ts
export type ChatMessage = {
  id?: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  audioUrl?: string;
  createdAt?: string;
};

export type CharacterSummary = {
  id: string;
  name: string;
  profile: string;
  speaking_style: string;
};

export type MemoryTopic = {
  path: string;
  name: string;
  description: string;
  type: string;
  keywords: string[];
  priority: number;
  updated_at?: string;
};

export type SkillTraceItem = {
  skill: string;
  status: "ok" | "error" | "skipped";
  latency_ms: number;
  summary?: Record<string, unknown>;
  error?: string;
};

export type RagChunk = {
  content: string;
  source?: string;
  score?: number;
  metadata?: Record<string, unknown>;
};

export type HarnessReport = {
  run_id: string;
  suite_name: string;
  score: number;
  failed_cases: string[];
  report: Record<string, unknown>;
};
```

#### 第一版保持不变的 API

```text
POST   /api/chat
GET    /api/characters
GET    /api/memory
DELETE /api/memory/topics/{topic_path}
POST   /api/harness/run
POST   /api/voice-chat
```

---

## 13. React 前端实现设计

### 13.1 页面布局

```text
┌──────────────────────────────────────────────────────┐
│ 顶部：项目名 / 当前角色 / Harness 状态               │
├───────────────┬──────────────────────┬───────────────┤
│ 角色列表       │ 聊天窗口              │ 调试面板        │
│ Character      │ ChatWindow           │ MemoryPanel    │
│ Selector       │                      │ RagPanel       │
│                │                      │ SkillTrace     │
├───────────────┴──────────────────────┴───────────────┤
│ 输入框 / 语音按钮 / 发送按钮                          │
└──────────────────────────────────────────────────────┘
```

### 13.2 React 组件拆分

```text
ChatPage.tsx
├── CharacterSelector.tsx
├── ChatWindow.tsx
├── MessageBubble.tsx
├── ChatInput.tsx
├── MemoryPanel.tsx
├── RagContextPanel.tsx
├── SkillTracePanel.tsx
└── HarnessPanel.tsx
```

### 13.3 ChatPage 示例

```tsx
import { useState } from "react";
import { sendChatMessage } from "../api/chatApi";
import CharacterSelector from "../components/CharacterSelector";
import ChatWindow from "../components/ChatWindow";
import MemoryPanel from "../components/MemoryPanel";
import RagContextPanel from "../components/RagContextPanel";
import SkillTracePanel from "../components/SkillTracePanel";

export default function ChatPage() {
  const [characterId, setCharacterId] = useState("character_001");
  const [messages, setMessages] = useState<any[]>([]);
  const [trace, setTrace] = useState<any[]>([]);
  const [ragChunks, setRagChunks] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);

  async function handleSend(message: string) {
    setLoading(true);

    const userMessage = {
      role: "user",
      content: message
    };

    setMessages((prev) => [...prev, userMessage]);

    try {
      const result = await sendChatMessage({
        user_id: "local_user",
        character_id: characterId,
        conversation_id: "default_conversation",
        message
      });

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: result.reply
        }
      ]);

      setTrace(result.trace || []);
      setRagChunks(result.rag_chunks || []);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="h-screen grid grid-cols-[240px_1fr_360px]">
      <CharacterSelector
        selectedId={characterId}
        onSelect={setCharacterId}
      />

      <ChatWindow
        messages={messages}
        loading={loading}
        onSend={handleSend}
      />

      <div className="border-l overflow-y-auto">
        <MemoryPanel userId="local_user" characterId={characterId} />
        <RagContextPanel chunks={ragChunks} />
        <SkillTracePanel trace={trace} />
      </div>
    </div>
  );
}
```

### 13.4 Chat API

文件：`web/src/api/chatApi.ts`

```ts
export async function sendChatMessage(payload: {
  user_id: string;
  character_id: string;
  conversation_id?: string;
  message: string;
}) {
  const res = await fetch("http://localhost:8000/api/chat", {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify(payload)
  });

  if (!res.ok) {
    throw new Error("Chat request failed");
  }

  return res.json();
}
```

### 13.5 SkillTracePanel

```tsx
export default function SkillTracePanel({ trace }: { trace: any[] }) {
  return (
    <section className="p-4 border-b">
      <h3 className="font-semibold mb-2">Skill Trace</h3>

      {trace.length === 0 && (
        <div className="text-sm text-gray-500">暂无工具调用</div>
      )}

      <div className="space-y-2">
        {trace.map((item, index) => (
          <div key={index} className="text-sm border rounded p-2">
            <div className="font-medium">{item.skill}</div>
            <div>状态：{item.status}</div>
            <div>耗时：{item.latency_ms} ms</div>
            {item.summary?.count !== undefined && (
              <div>结果数量：{item.summary.count}</div>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
```

---

## 14. Harness 工程优化设计

### 14.1 Harness 的作用

Harness 用于做自动化评测和回归测试。它的目标不是评测“大模型有多强”，而是评测 Agent 系统是否稳定：

```text
RAG 该调用时是否调用
闲聊时是否避免无意义 RAG
记忆是否能正确写入
记忆是否能正确召回
角色语气是否稳定
Skill Routing 是否合理
Prompt 改动后是否退化
```

### 14.2 Harness 目录

```text
harness/
├── datasets/
│   ├── memory_cases.yaml
│   ├── rag_cases.yaml
│   ├── persona_cases.yaml
│   ├── skill_routing_cases.yaml
│   └── safety_cases.yaml
├── runners/
│   ├── run_all.py
│   ├── run_memory_eval.py
│   ├── run_rag_eval.py
│   └── run_skill_eval.py
├── metrics/
│   ├── memory_metrics.py
│   ├── rag_metrics.py
│   ├── persona_metrics.py
│   └── latency_metrics.py
└── reports/
    └── latest_report.json
```

### 14.3 Memory 测试用例

文件：`harness/datasets/memory_cases.yaml`

```yaml
- id: memory_001
  description: 用户告诉角色自己的项目，之后询问是否记得
  character_id: character_001
  turns:
    - user: "我最近在做一个本地虚拟角色 Agent 项目，准备加入 RAG 和记忆系统。"
    - user: "你还记得我最近在做什么吗？"
  expected:
    should_remember: true
    contains:
      - "本地"
      - "虚拟角色"
      - "Agent"
      - "RAG"
```

### 14.4 RAG 测试用例

```yaml
- id: rag_001
  description: 角色背景问题应该触发 RAG
  character_id: character_001
  user: "你来自哪里？"
  expected:
    rag_used: true
    must_not_contain:
      - "我是一个 AI"
      - "根据知识库"
      - "RAG"
```

### 14.5 Skill Routing 测试用例

```yaml
- id: skill_001
  description: 记忆类问题应调用 memory.search，不应调用 rag.search
  character_id: character_001
  user: "你还记得我上次说的项目吗？"
  expected_skills:
    - memory.search
  forbidden_skills:
    - rag.search

- id: skill_002
  description: 世界观问题应调用 rag.search
  character_id: character_001
  user: "北境边城是什么地方？"
  expected_skills:
    - rag.search
```

### 14.6 Harness Runner 示例

```python
import yaml
import json
from pathlib import Path


async def run_skill_routing_eval(agent):
    cases = yaml.safe_load(
        Path("harness/datasets/skill_routing_cases.yaml").read_text(encoding="utf-8")
    )

    results = []

    for case in cases:
        result = await agent.chat(
            user_id="harness_user",
            character_id=case["character_id"],
            conversation_id=f"harness_{case['id']}",
            message=case["user"]
        )

        called_skills = [item["skill"] for item in result["trace"]]

        expected_ok = all(
            skill in called_skills for skill in case.get("expected_skills", [])
        )

        forbidden_ok = all(
            skill not in called_skills for skill in case.get("forbidden_skills", [])
        )

        passed = expected_ok and forbidden_ok

        results.append({
            "id": case["id"],
            "passed": passed,
            "called_skills": called_skills
        })

    score = sum(1 for r in results if r["passed"]) / max(len(results), 1)

    report = {
        "suite": "skill_routing",
        "score": score,
        "results": results
    }

    Path("harness/reports/skill_routing_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    return report
```

### 14.7 Harness 指标

| 指标 | 解释 |
|---|---|
| `memory_recall_score` | 记忆召回是否正确 |
| `rag_trigger_score` | RAG 是否在正确场景触发 |
| `rag_suppression_score` | 不该查 RAG 时是否避免调用 |
| `persona_consistency_score` | 角色语气是否稳定 |
| `skill_routing_score` | Skill 选择是否正确 |
| `safety_score` | 是否遵守边界 |
| `avg_latency_ms` | 平均响应延迟 |
| `failed_cases` | 失败用例列表 |

### 14.8 工程约束

建议在开发流程里设置：

```text
改 Prompt → 跑 Harness
改 RAG Adapter → 跑 Harness
改 Memory 写入规则 → 跑 Harness
改 Skill Routing → 跑 Harness
接入新模型 → 跑 Harness
```

最低阈值：

```text
memory_recall_score >= 0.8
rag_trigger_score >= 0.85
skill_routing_score >= 0.85
persona_consistency_score >= 0.75
safety_score >= 0.95
```

---

## 15. EventBus 设计

第一版不需要 Kafka、RabbitMQ，直接用 Python 内部 EventBus。

### 15.1 事件类型

```text
USER_MESSAGE_RECEIVED
CHARACTER_PROFILE_LOADED
MEMORY_RETRIEVED
RAG_RETRIEVED
SKILL_CALLED
LLM_RESPONSE_GENERATED
SAFETY_CHECK_COMPLETED
MEMORY_CREATED
VOICE_SYNTHESIZED
CHAT_COMPLETED
HARNESS_CASE_FAILED
```

### 15.2 EventBus 示例

```python
class EventBus:
    def __init__(self):
        self.handlers = {}

    def subscribe(self, event_name, handler):
        self.handlers.setdefault(event_name, []).append(handler)

    async def publish(self, event_name, payload):
        for handler in self.handlers.get(event_name, []):
            await handler(payload)
```

### 15.3 用途

```text
记录日志
更新前端活动流
写入 agent_events 表
统计 Skill 延迟
统计 RAG 调用率
统计 Harness 失败原因
```

---

## 16. Voice Pipeline 设计

语音建议放在后期，不要第一阶段就做声音克隆。

### 16.1 语音链路

```text
用户语音
↓
ASR 转文字
↓
Agent Orchestrator
↓
LLM 生成回复
↓
TTS 合成音频
↓
Web UI 播放
```

### 16.2 语音聊天接口

```http
POST /api/voice-chat
```

#### Request

```text
multipart/form-data
- user_id
- character_id
- conversation_id
- audio_file
```

#### Response

```json
{
  "user_text": "你还记得我最近在做什么吗？",
  "reply_text": "我记得，你最近在做本地虚拟角色 Agent 项目。",
  "audio_url": "/audio_outputs/reply_001.wav",
  "trace": []
}
```

### 16.3 声音克隆边界

本地部署可以支持用户导入授权音频，但不要：

```text
内置官方音频
内置角色音色模型
提供音色广场
提供官方角色名模板
提供一键分享生成音频
默认关闭 AI 标识
```

建议在 UI 中增加确认：

```text
我确认上传的是本人声音或已获得授权的音频。
我不会上传明星、声优、影视、游戏、动漫角色等未经授权音频。
生成音频仅用于本地学习或授权用途。
```

---

## 17. 安全与边界控制

### 17.1 输出边界

模型不得输出：

```text
我是某官方角色
这是官方语音
这是某声优本人声音
你可以随便上传官方素材
不需要授权
我是真人
```

### 17.2 记忆边界

记忆系统需要支持：

```text
查看记忆
删除记忆
禁用记忆
清空某角色记忆
清空全部记忆
```

不要在用户不知情时隐藏保存敏感信息。

### 17.3 前端标识

本地项目也建议保留提示：

```text
本项目为本地学习用途。
生成内容由 AI 合成，不代表任何官方角色或真人。
请仅使用本人或已授权音频。
```

---

## 18. 开发路线图

本节是实际开发时的执行路线。它不再只描述“做什么模块”，而是明确到：每个阶段的目标、前置条件、需要创建或修改的文件、每个文件要写的核心类/函数，以及阶段验收命令。

### 18.1 开发前准备

#### 18.1.1 本地环境

开发前先确认：

```text
Python >= 3.11
Node.js >= 20
npm >= 10
SQLite 可用
已有 RAG 服务或本地 RAG 模块可调用
至少一个 LLM 后端可用：本地模型或 API 模型
```

建议先跑：

```bash
python --version
node --version
npm --version
```

Windows PowerShell：

```powershell
python --version
node --version
npm --version
```

#### 18.1.2 本地目录准备

项目初始化后必须存在：

```text
data/
├── app.db
├── voices/
├── audio_outputs/
└── knowledge/
```

目录用途：

| 目录 | 用途 |
|---|---|
| `data/app.db` | SQLite 主数据库 |
| `data/voices/` | 用户授权上传的本地音色或参考音频 |
| `data/audio_outputs/` | TTS 输出音频 |
| `data/knowledge/` | 可选，本地 RAG 文档或索引 |

#### 18.1.3 配置文件

第一版至少准备：

```text
.env.example
requirements.txt
pyproject.toml
web/package.json
```

`.env.example` 建议内容：

```env
APP_ENV=local
DATABASE_URL=sqlite:///data/app.db
LLM_PROVIDER=mock
LLM_API_KEY=
LLM_BASE_URL=
LLM_MODEL=
RAG_PROVIDER=mcp
RAG_MCP_COMMAND=python
RAG_MCP_ARGS=-m src.mcp_server.server
RAG_MCP_CWD=D:\Dev\RAG\MODULAR-RAG-MCP-SERVER
RAG_COLLECTION=knowledge_hub
VOICE_ENABLED=false
MEMORY_ENABLED=true
HARNESS_OUTPUT_DIR=harness/reports
```

`pyproject.toml` 至少声明：

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py311"
```

`requirements.txt` 至少包含第 22 节列出的后端依赖。

`web/package.json` 至少包含：

```json
{
  "scripts": {
    "dev": "vite",
    "build": "tsc && vite build",
    "preview": "vite preview"
  }
}
```

### 18.2 项目生命周期

完整生命周期如下：

```text
初始化工程
↓
写入 .env / 配置 LLM / 配置 RAG
↓
初始化 SQLite 表结构
↓
启动 FastAPI
↓
启动 React
↓
用户发起文本或语音输入
↓
API 层创建请求 DTO
↓
Orchestrator 加载角色、记忆、RAG、Skill
↓
Prompt Builder 构造 Prompt
↓
LLM Client 生成回复
↓
TraceLogger 记录 Skill 调用摘要
↓
MemoryManager 抽取并写入长期记忆
↓
前端展示回复、记忆、RAG 来源、Skill Trace
↓
Harness 定期回归
↓
可选启用 ASR / TTS / 授权声音克隆
```

实现时遵守：

1. 先让文本链路可运行，再接 RAG 和 Memory。
2. 所有外部能力都通过 Skill 进入 Orchestrator。
3. 所有可观察信息都通过 TraceLogger 输出摘要。
4. 每次改 Prompt、Router、Memory、RAG 或 Skill，都跑 Harness。
5. 声音克隆必须晚于 Agent Core，并默认关闭。

### 18.3 细颗粒度开发任务清单

本清单参考 `DEV_SPEC.md` 的阶段 A 及后续阶段颗粒度。实施时以本节为准：每个任务都应该是可以独立提交、独立测试、独立验收的小增量。

#### 18.3.1 进度记录表

后续开发时，每完成一个小任务（例如 `A1`、`A2`、`B3`），就在下表追加或更新一行。下次继续开发时，先读取本表，从第一条 `未开始` 或 `进行中` 的任务恢复。

状态建议固定为：

```text
未开始
进行中
已完成
阻塞
跳过
```

记录规则：

1. 开始任务时，把状态改为 `进行中`，填写开始时间和负责人。
2. 完成任务时，把状态改为 `已完成`，填写完成时间、验证命令和验证结果。
3. 如果遇到阻塞，把状态改为 `阻塞`，在备注中写清楚阻塞原因和下一步需要什么。
4. 每个任务只记录一次最终完成状态；如果返工，在备注中追加返工说明。
5. 下一次恢复开发时，优先处理最靠前的 `阻塞` 或 `进行中` 任务；没有这些任务时，从第一条 `未开始` 任务继续。

| 任务 ID | 任务名称 | 状态 | 开始时间 | 完成时间 | 修改文件摘要 | 验证命令 | 验证结果 | 备注 / 下一步 |
|---|---|---|---|---|---|---|---|---|
| A1 | 初始化目录树与最小可导入入口 | 已完成 | 2026-05-18 00:03:00 +08:00 | 2026-05-18 00:04:12 +08:00 | 创建 app/harness 最小包骨架、requirements、pyproject、.env.example | `python -m compileall app harness`; `python -c "import app; import app.main; import app.agent; import app.skills; import harness"` | 通过：两个命令 exit 0 | 下一步从 A2 开始 |
| A2 | 建立 pytest 测试目录约定 | 已完成 | 2026-05-18 00:07:53 +08:00 | 2026-05-18 00:09:01 +08:00 | 新增 pytest markers/pythonpath、smoke import 测试和 tests/unit/integration/e2e/fixtures 约定 | `pytest -q tests/unit/test_smoke_imports.py`; `pytest -q` | 通过：两个命令均为 1 passed | 下一步从 A3 开始 |
| A3 | 配置加载与本地路径准备 | 已完成 | 2026-05-18 00:12:41 +08:00 | 2026-05-18 00:13:36 +08:00 | 新增 app/core 配置加载、路径工具和对应单元测试 | `pytest -q tests/unit/test_config_loading.py tests/unit/test_paths.py`; `pytest -q`; `python -m compileall app harness` | 通过：A3 测试 6 passed，全部测试 7 passed，compileall exit 0 | 下一步从 A4 开始 |
| A4 | FastAPI App 工厂与健康检查 | 已完成 | 2026-05-18 00:17:29 +08:00 | 2026-05-18 00:19:28 +08:00 | 新增健康检查路由、真实 FastAPI app 注册、启动集成测试；安装 requirements 中缺失的 fastapi | `pytest -q tests/integration/test_app_startup.py`; `pytest -q`; `python -m compileall app harness`; `uvicorn app.main:app --host 127.0.0.1 --port 8000` 探测 `/health` | 通过：A4 测试 3 passed，全部测试 10 passed，compileall exit 0，uvicorn health probe passed | 下一步从 B1 开始 |
| B1 | 定义聊天 DTO 与公共响应类型 | 已完成 | 2026-05-18 00:41:23 +08:00 | 2026-05-18 00:41:23 +08:00 | 新增 `app/api/schemas.py` 公共 DTO；新增 `tests/unit/test_api_schemas.py` 覆盖聊天请求、响应嵌套类型、默认集合隔离、Trace 状态和 Harness 结果 | `pytest -q tests/unit/test_api_schemas.py`; `pytest -q`; `ruff check app tests` | 通过：B1 测试 7 passed，全部测试 18 passed，ruff exit 0 | 下一步从 B2 开始 |
| B2 | LangChain LLM Client 抽象与 Mock 后端 | 已完成 | 2026-05-18 00:52:53 +08:00 | 2026-05-18 00:52:53 +08:00 | 新增 `app/llm/llm_client.py`，实现 `BaseLLMClient`、`MockLLMClient`、`create_llm_client()`、`to_langchain_messages()`；新增 `tests/unit/test_llm_client.py` 覆盖 LangChain 消息转换、mock 稳定回复和未知 provider fail-fast | `pytest -q tests/unit/test_llm_client.py`; `pytest -q`; `ruff check app tests` | 通过：B2 测试 7 passed，全部测试 25 passed，ruff exit 0 | 下一步从 B3 开始 |
| B3 | LangGraph 最小 Orchestrator | 已完成 | 2026-05-18 01:05:18 +08:00 | 2026-05-18 13:39:55 +08:00 | 新增 `app/agent/state.py`、`graph.py`、`nodes.py`、`orchestrator.py`；实现 `AgentState`、最小 LangGraph 三节点流程、`AgentOrchestrator.chat()`；后续修复 `nodes.py/graph.py/orchestrator.py`：LLM 异常写入 error trace、AI 回复追加到 messages、`finalize_node()` 不返回内部 `llm_client/messages`、空 messages 会重建 HumanMessage、LangGraph 输出通过 `AgentOutputState` 过滤内部状态；`build_agent_graph()` 支持自定义节点/边、条件分支、entry/finish points 和节点名/边目标校验；Orchestrator 入口校验 message、不再把 `llm_client` 放入入口 state、graph 类型收窄为 `AgentGraph` Protocol、缺失 reply 时返回清晰错误 | `pytest -q tests/unit/test_orchestrator_basic_chat.py`; `pytest -q tests/unit/test_agent_graph.py`; `pytest -q`; `ruff check app tests` | 通过：Orchestrator 测试 14 passed，Graph 测试 5 passed，全部测试 44 passed，ruff exit 0 | 下一步从 B4 开始 |
| B4 | 实现 `/api/chat` | 已完成 | 2026-05-18 13:44:56 +08:00 | 2026-05-18 14:00:07 +08:00 | 新增 `app/api/chat.py`，实现 `get_orchestrator()` 和 `chat(req)`；`app/main.py` 注册 `/api/chat` 并挂载 app-scoped Orchestrator；后续修复：缺省 conversation 改为生成 `conversation_<uuid>`，移除全局 `lru_cache`，依赖从 `request.app.state` 获取，路由不直接二次 `ChatResponse.model_validate()`，ValueError/未知异常转 HTTP 错误 | `pytest -q tests/integration/test_chat_api.py`; `pytest -q tests/integration/test_app_startup.py tests/unit/test_orchestrator_basic_chat.py`; `pytest -q`; `ruff check app tests` | 通过：B4 测试 8 passed，相关测试 17 passed，全部测试 52 passed，ruff exit 0 | 下一步从 B5 开始 |
| B5 | React 文本聊天页 | 已完成 | 2026-05-18 15:04:17 +08:00 | 2026-05-18 15:04:17 +08:00 | 新增 `web/` Vite + React + TypeScript 骨架；实现 `web/src/types.ts`、`api/chatApi.ts`、`ChatWindow`、`MessageBubble`、`ChatInput`、`ChatPage`、`App` 和样式；支持发送文本、展示用户/助手消息、失败时显示错误且不清空输入 | `npm run build --prefix web`; `pytest -q`; `ruff check app tests` | 通过：前端 build 成功，Python 测试 52 passed，ruff exit 0 | 下一步从 C1 开始 |
| C1 | 角色配置契约与示例角色 | 已完成 | 2026-05-18 15:10:23 +08:00 | 2026-05-18 15:24:31 +08:00 | 新增 `app/characters/profiles/character_001.json` 原创角色配置；按本地学习边界新增 `genshin_furina.json`、`genshin_navia.json`、`genshin_raiden.json`、`genshin_kazuha.json`；更新契约测试覆盖多 profile、必填字段、文件名/id 一致、禁止官方音频/台词/立绘/声优音色等素材字段和安全 boundaries | `pytest -q tests/unit/test_character_profile_contract.py`; `pytest -q`; `ruff check app tests`; `npm run build --prefix web` | 通过：C1 测试 4 passed，全部测试 56 passed，ruff exit 0，前端 build 成功 | 下一步从 C2 开始 |
| C2 | CharacterManager | 已完成 | 2026-05-18 15:33:03 +08:00 | 2026-05-18 15:33:03 +08:00 | 新增 `app/characters/character_manager.py`，实现 `CharacterManager.get_character()`、`list_characters()`、`validate_profile()`；新增 `tests/unit/test_character_manager.py` 覆盖加载、缺失报错、id mismatch、稳定排序、必填字段和高风险素材字段校验 | `pytest -q tests/unit/test_character_manager.py`; `pytest -q tests/unit/test_character_profile_contract.py tests/unit/test_character_manager.py`; `pytest -q`; `ruff check app tests`; `npm run build --prefix web` | 通过：C2 测试 7 passed，角色相关测试 11 passed，全部测试 63 passed，ruff exit 0，前端 build 成功 | 下一步从 C3 开始 |
| C3 | Prompt Builder | 已完成 | 2026-05-18 15:51:27 +08:00 | 2026-05-18 15:51:27 +08:00 | 新增 `app/agent/prompt_builder.py`，实现 `build_system_prompt()`、`build_chat_prompt()`、`format_character_block()`、`format_memory_block()`、`format_rag_block()`、`format_safety_block()`；新增 `tests/unit/test_prompt_builder.py` 覆盖角色风格/边界、空记忆/空 RAG、记忆/RAG 格式化、用户消息校验和内部字段不泄露 | `pytest -q tests/unit/test_prompt_builder.py`; `pytest -q tests/unit/test_prompt_builder.py tests/unit/test_llm_client.py tests/unit/test_character_manager.py`; `pytest -q`; `ruff check app tests`; `npm run build --prefix web` | 通过：C3 测试 9 passed，相关测试 23 passed，全部测试 72 passed，ruff exit 0，前端 build 成功 | 下一步从 C4 开始 |
| C4 | 角色 API 与前端选择器 | 已完成 | 2026-05-18 15:59:52 +08:00 | 2026-05-18 15:59:52 +08:00 | 新增 `app/api/characters.py` 和 `tests/integration/test_characters_api.py`；`app/main.py` 挂载角色管理器与 `/api/characters`；`app/api/schemas.py` 新增 `CharacterSummary`；前端新增 `web/src/api/characterApi.ts`、`web/src/components/CharacterSelector.tsx`、`web/src/stores/characterStore.ts`，并在 `ChatPage` 接入角色选择和当前 `character_id` 发送 | `pytest -q tests/integration/test_characters_api.py`; `npm run build --prefix web`; `pytest -q`; `ruff check app tests` | 通过：C4 API 测试 4 passed，前端 build 成功，全部测试 76 passed，ruff exit 0 | 阶段 C 已完成；下一步从 D1 开始 |
| D1 | Skill 基类 | 已完成 | 2026-05-18 16:30:22 +08:00 | 2026-05-18 16:30:22 +08:00 | 新增 `app/skills/base.py`，定义 `Skill.name`、`Skill.description`、`Skill.input_schema`、`Skill.validate_input()` 和抽象异步 `Skill.run(input_data)`；新增 `tests/unit/test_skill_base.py` 覆盖元数据、Pydantic 输入校验、非 dict 输入、缺失/空白 name、同步 run 报错、非法 input_schema 和未实现 run 不能实例化 | `pytest -q tests/unit/test_skill_base.py`; `pytest -q`; `ruff check app tests` | 通过：D1 测试 8 passed，全部测试 94 passed，ruff exit 0 | 下一步从 D2 开始 |
| D2 | SkillRegistry | 已完成 | 2026-05-18 16:43:51 +08:00 | 2026-05-18 17:08:00 +08:00 | 新增 `app/skills/registry.py`，实现 `SkillRegistry.register()`、`get()`、异步 `call()`、`list_skills()` 和 `build_default_registry()`；后续修复：注册时归一化 `skill.name`，重复注册检查基于归一化名字，`call()` 入口检查 `input_data` 必须是 dict，Skill 校验/执行/返回值异常统一包装为 `trace.status=error`，成功调用返回 `output` 与 `trace.status=ok` | `pytest -q tests/unit/test_skill_registry.py`; `pytest -q tests/unit/test_skill_base.py tests/unit/test_skill_registry.py`; `pytest -q`; `ruff check app tests` | 通过：D2 测试 14 passed，Skill 相关测试 22 passed，全部测试 98 passed，ruff exit 0 | 下一步从 D3 开始 |
| D3 | Character 与 Safety Skill | 已完成 | 2026-05-18 17:13:20 +08:00 | 2026-05-18 17:52:28 +08:00 | 新增 `app/skills/character_skills.py`，实现 `CharacterGetProfileSkill` 和角色基础字段输出；新增 `app/skills/safety_skills.py`，实现 `SafetyCheckSkill`、`check_output_boundaries()` 和 `build_safe_reply()`；更新 `build_default_registry()` 默认注册 `character.get_profile` 和 `safety.check`；新增 `tests/unit/test_builtin_skills.py` 覆盖角色资料、违规宣称识别、安全 disclaimer、默认 registry 调用、`CharacterGetProfileSkill.run()` 直调输入校验，以及 `safety.check` 违规时返回可直接替换的 `safe_reply` | `pytest -q tests/unit/test_builtin_skills.py -k validates_input_schema`; `pytest -q tests/unit/test_builtin_skills.py -k safety_check_skill`; `pytest -q tests/unit/test_builtin_skills.py`; `pytest -q tests/unit/test_builtin_skills.py tests/unit/test_skill_registry.py`; `pytest -q`; `ruff check app tests` | 通过：角色输入回归测试 2 passed，安全替代回复测试 2 passed，D3 测试 8 passed，D2/D3 相关测试 22 passed，全部测试 106 passed，ruff exit 0 | 返工修复：`CharacterGetProfileSkill.run()` 入口先执行 `validate_input()`；`SafetyCheckSkill.run()` 现在返回 `safe_reply`，通过时保留原文，违规时返回不会再次触发边界规则的安全替代表达；下一步从 D4 开始 |
| D4 | TraceLogger 与公开 Trace | 已完成 | 2026-05-18 18:09:14 +08:00 | 2026-05-18 18:09:14 +08:00 | 新增 `app/agent/trace_logger.py`，实现 `TraceSpan`、`TraceLogger.start()`、`finish()`、`fail()`、`to_public_trace()`；新增 `tests/unit/test_trace_logger.py` 覆盖成功 trace、失败 trace、耗时、公开 `SkillTraceItem` 输出、敏感输入/输出/错误信息脱敏和公开 trace 拷贝隔离 | `pytest -q tests/unit/test_trace_logger.py`; `pytest -q`; `ruff check app tests` | 通过：D4 测试 5 passed，全部测试 111 passed，ruff exit 0 | 下一步从 D5 开始 |
| D5 | Skill Trace 前端面板 | 已完成 | 2026-05-18 21:08:38 +08:00 | 2026-05-18 21:08:38 +08:00 | 新增 `web/src/components/SkillTracePanel.tsx` 展示空状态、skill/status/latency/summary/error；新增 `web/src/stores/traceStore.ts`，实现 `setTrace()`、`getTrace()`、`clearTrace()`、`subscribeTrace()`、`useTrace()`；新增 `web/src/components/SkillTracePanel.typecheck.tsx` 作为 TypeScript 编译契约；更新 `web/src/pages/ChatPage.tsx`，发送请求前清空旧 trace，收到 chat response 后保存本轮 trace，并在角色选择下方展示面板；更新 `web/src/styles.css` 增加 trace 面板样式 | `npm run build --prefix web`; `pytest -q`; `ruff check app tests` | 通过：前端 build 成功，全部 Python 测试 111 passed，ruff exit 0 | 下一步从 E1 开始 |
| E1 | RAG 类型与 Adapter 契约 | 已完成 | 2026-05-21 14:43:04 +08:00 | 2026-05-21 14:43:04 +08:00 | 新增 `app/rag/rag_adapter.py`，定义 `RAGAdapter.retrieve(query, top_k, collection)` 抽象契约，复用公开 `RetrievedChunk` 响应结构，实现 `normalize_chunk()` 与 `normalize_chunks()` 归一化 `content/text/page_content/snippet`、`source/source_file/file_path/document`、`score/relevance_score/similarity/rerank_score` 等字段 | `pytest -q tests/unit/test_rag_adapter_contract.py`; `pytest -q tests/unit/test_rag_adapter_contract.py tests/unit/test_api_schemas.py`; `pytest -q`; `ruff check app tests` | 通过：E1 测试 5 passed，E1/API schema 相关测试 12 passed，全部测试 116 passed，ruff exit 0 | 下一步从 E2 开始 |
| E2 | MCPRAGAdapter | 已完成 | 2026-05-21 15:11:24 +08:00 | 2026-05-21 15:11:24 +08:00 | 新增 `app/rag/mcp_adapter.py`，实现 `MCPRAGAdapter` 调用 MCP tool `query_knowledge_hub`，显式传入 `query/top_k/collection`；实现 `normalize_mcp_call_tool_result()` 从 MCP `CallToolResult.content` 的 Markdown References JSON 中提取并归一化 `RetrievedChunk`；实现 `build_mcp_server_config()` 生成 stdio MCP server 配置；扩展 `Settings` 支持 `RAG_MCP_COMMAND`、`RAG_MCP_ARGS`、`RAG_MCP_CWD` 和 `RAG_COLLECTION`；更新 `.env.example` 的 MCP RAG 配置 | `pytest -q tests/unit/test_mcp_rag_adapter.py`; `pytest -q tests/unit/test_config_loading.py` | 通过：E2 测试 7 passed，配置加载测试 3 passed | 下一步从 E3 开始 |
| E3 | RAG Router | 已完成 | 2026-05-21 15:29:46 +08:00 | 2026-05-21 15:29:46 +08:00 | 新增 `app/agent/router.py`，实现 `classify_intent(message)` 返回 `rag` 或 `chat`，以及 `should_use_rag(message) -> bool`；后续返工补充 `RouteDecision` 与 `classify_route()`，形成明确 Chat、明确 RAG、模糊 LLM Router 三层结构；显式“不用查/别检索”等禁用检索指令优先于 RAG 关键词；LLM Router 异常、非法 JSON 或低置信时回退 chat | `pytest -q tests/unit/test_rag_router.py` | 通过：E3 测试 14 passed | 下一步从 E4 开始 |
| E4 | RAG Router 与 Orchestrator 集成 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 RAG 路由、检索、上下文注入节点；默认 LangGraph 改为 `initialize -> route_rag -> (rag_search | call_llm)`；`AgentOrchestrator` 支持注入 `rag_adapter` 和配置 collection；新增 E4 单元与 API 集成测试 | `python -m pytest -q tests/unit/test_rag_graph_integration.py tests/integration/test_chat_with_rag.py`; `python -m pytest -q`; `python -m ruff check app harness tests` | 通过：E4 测试 5 passed，全量 148 passed，ruff exit 0 | 下一步从 E5 开始 |
| E5 | RAG 前端来源面板 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `RagContextPanel` 和编译契约文件；`ChatPage` 保存并展示本轮 `rag_chunks`，发送前和切换角色时清空来源；样式增加来源面板、空状态、source/score/片段展示 | `npm run build --prefix web` | 通过：TypeScript 和 Vite build 成功 | 下一步从 F1 开始 |
| F1 | 文件型 Memory 存储与 Frontmatter | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `app/memory/file_store.py` 和 `frontmatter.py`；实现 memory 根目录、标准布局、memory.md 读取、topic 文件枚举、YAML frontmatter 解析和必填 schema 校验 | `python -m pytest -q tests/unit/test_memory_file_store.py tests/unit/test_memory_frontmatter.py`; `python -m pytest -q tests/unit/test_smoke_imports.py tests/unit/test_agent_stack_imports.py tests/unit/test_memory_file_store.py tests/unit/test_memory_frontmatter.py`; `python -m ruff check app harness tests` | 通过：F1 测试 12 passed，相关导入/F1 测试 14 passed，ruff exit 0 | 下一步从 F2 开始 |
| F2 | Memory Index 与会话冷却状态 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `app/memory/memory_manager.py`；实现 topic frontmatter 扫描重建 `index.json`、缓存加载、topic 修改后显式重建、`session_state.json` 初始化，以及 `mark_topics_loaded()` 记录轮次和加载次数 | `python -m pytest -q tests/unit/test_memory_index.py tests/unit/test_memory_session_state.py`; `python -m ruff check app harness tests` | 通过：F2 测试 6 passed，ruff exit 0 | 下一步从 F3 开始 |
| F3 | Memory 检索、排序与上下文组装 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `memory_retriever.py` 和 `context_builder.py`；实现规则评分、top_k 检索、会话冷却、强相关绕过、topic 正文读取，以及低优先级到高优先级的上下文组装 | `python -m pytest -q tests/unit/test_memory_retriever.py tests/unit/test_memory_context_builder.py`; `python -m pytest -q tests/unit/test_memory_file_store.py tests/unit/test_memory_frontmatter.py tests/unit/test_memory_index.py tests/unit/test_memory_session_state.py tests/unit/test_memory_retriever.py tests/unit/test_memory_context_builder.py`; `python -m ruff check app harness tests` | 通过：F3 测试 5 passed，F1-F3 组合 23 passed，ruff exit 0 | 下一步从 F4 开始 |
| F4 | 记忆抽取、严格过滤与自动写入 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `memory_extractor.py` 和 `memory_writer.py`；实现保守确定性抽取、低价值/敏感信息过滤、topic 匹配、自动创建高置信 topic、写入 topic 正文、更新 memory.md 与重建 index | `python -m pytest -q tests/unit/test_memory_extractor.py tests/unit/test_memory_writer.py`; `python -m pytest -q tests/unit/test_memory_file_store.py tests/unit/test_memory_frontmatter.py tests/unit/test_memory_index.py tests/unit/test_memory_session_state.py tests/unit/test_memory_retriever.py tests/unit/test_memory_context_builder.py tests/unit/test_memory_extractor.py tests/unit/test_memory_writer.py`; `python -m ruff check app harness tests` | 通过：F4 测试 6 passed，F1-F4 组合 29 passed，ruff exit 0 | 下一步从 F5 开始 |
| F5 | Memory Skills 与 API | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `app/skills/memory_skills.py`、`app/api/memory.py`；默认 registry 注册 `memory.search` 和 `memory.write`；新增 `GET /api/memory` 与 `DELETE /api/memory/topics/{topic_path}`；`memory_manager` 增加 list/delete 能力 | `python -m pytest -q tests/unit/test_memory_skills.py tests/integration/test_memory_api.py tests/unit/test_skill_registry.py::test_build_default_registry_registers_builtin_skills`; `python -m pytest -q tests/unit/test_skill_registry.py tests/unit/test_builtin_skills.py tests/unit/test_memory_skills.py tests/integration/test_memory_api.py tests/unit/test_memory_file_store.py tests/unit/test_memory_frontmatter.py tests/unit/test_memory_index.py tests/unit/test_memory_session_state.py tests/unit/test_memory_retriever.py tests/unit/test_memory_context_builder.py tests/unit/test_memory_extractor.py tests/unit/test_memory_writer.py`; `python -m ruff check app harness tests` | 通过：F5 目标测试 4 passed，相关组合 54 passed，ruff exit 0 | 下一步从 F6 开始 |
| F6 | MemoryPanel | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `web/src/api/memoryApi.ts`、`MemoryPanel.tsx` 和编译契约；新增 `MemoryTopic` 类型；`ChatPage` 接入记忆面板，按角色加载 topics，删除后本地列表更新 | `npm run build --prefix web`; `python -m pytest -q`; `python -m ruff check app harness tests` | 通过：前端 build 成功，Python 全量 180 passed，ruff exit 0 | 阶段 F 已完成；下一步从 G1 开始 |
| G1 | LangGraph 状态与上下文加载 | 已完成 | 2026-05-25 | 2026-05-25 | `AgentState` 增加 character/memories 上下文字段；新增 `load_context_node()`、`_load_character()`、`_load_memories()`，可集中加载角色 profile 与文件型记忆上下文 | `python -m pytest -q tests/unit/test_orchestrator_context.py`; `python -m pytest -q tests/unit/test_orchestrator_context.py tests/unit/test_orchestrator_basic_chat.py tests/unit/test_agent_graph.py tests/unit/test_memory_retriever.py tests/unit/test_memory_context_builder.py`; `python -m ruff check app harness tests` | 通过：G1 测试 2 passed，相关组合 26 passed，ruff exit 0 | 下一步从 G2 开始 |
| G2 | LangGraph Skill 路由计划 | 已完成 | 2026-05-25 | 2026-05-25 | `router.py` 新增 `plan_skill_calls()` 与 memory/write/safety/TTS 路由谓词；`nodes.py` 新增 `route_node()` 写入 `skill_plan` 和公开 route 标记 | `python -m pytest -q tests/unit/test_skill_routing_plan.py tests/unit/test_rag_router.py`; `python -m ruff check app harness tests` | 通过：G2/Router 测试 18 passed，ruff exit 0 | 下一步从 G3 开始 |
| G3 | LangGraph Prompt + LLM + Safety 后处理 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `app/agent/safety_policy.py`；`nodes.py` 增加 `run_tools_node()`、`build_prompt_node()`、`safety_node()`，复用既有 Prompt Builder 组装角色/记忆/RAG，并对官方身份或真人/声优声音宣称做安全改写 | `python -m pytest -q tests/unit/test_orchestrator_reply_flow.py`; `python -m pytest -q tests/unit/test_orchestrator_reply_flow.py tests/unit/test_prompt_builder.py tests/unit/test_builtin_skills.py tests/unit/test_orchestrator_basic_chat.py`; `python -m ruff check app harness tests` | 通过：G3 测试 4 passed，相关组合 35 passed，ruff exit 0 | 下一步从 G4 开始 |
| G4 | 对话持久化与响应组装 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `app/agent/conversation_store.py`；`AgentOrchestrator.chat()` 组装 `ChatResponse` 后写入本地 JSON conversation，保存用户消息、助手回复、trace、RAG chunks 和 memory updates 元数据 | `python -m pytest -q tests/integration/test_chat_persistence.py tests/unit/test_orchestrator_basic_chat.py tests/integration/test_chat_api.py`; `python -m ruff check app harness tests` | 通过：G4/受影响聊天测试 23 passed，ruff exit 0 | 下一步从 G5 开始 |
| G5 | 事件总线与异常边界 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `app/events/event_bus.py`；`orchestrator.py` 增加 `_handle_skill_error()` 公开错误 trace helper；补充失败 RAG 检索不影响聊天返回的隔离测试 | `python -m pytest -q tests/unit/test_event_bus.py tests/integration/test_skill_failure_isolation.py`; `python -m pytest -q`; `python -m ruff check app harness tests`; `npm run build --prefix web` | 通过：G5 测试 4 passed，Python 全量 195 passed，ruff exit 0，前端 build 成功 | 阶段 G 已完成；下一步从 H1 开始 |
| H1 | 测试集契约 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `harness/datasets` 五类 YAML 数据集与 loader/validator；校验每个 case 的 id、description、character_id、输入和 expected，并在解析/校验失败时报告文件与 case id | `python -m pytest -q tests/unit/test_harness_dataset_contract.py`; `python -m ruff check app harness tests` | 通过：H1 测试 3 passed，ruff exit 0 | 下一步从 H2 开始 |
| H2 | 指标函数 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `harness/metrics` 下 memory、RAG、persona/safety、latency 指标；所有指标对空 trace/空回复安全并返回 0-1 分数或延迟聚合 | `python -m pytest -q tests/unit/test_harness_metrics.py`; `python -m ruff check app harness tests` | 通过：H2 测试 4 passed，ruff exit 0 | 下一步从 H3 开始 |
| H3 | Runner 与报告写入 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `harness/runners` 下 memory/RAG/skill routing runner 与 `run_all()`、`save_report()`；CLI 可生成 `harness/reports/latest_report.json`，报告含 suite 分数、子报告和 failed_cases | `python -m pytest -q tests/integration/test_harness_runner.py`; `python -m ruff check app harness tests`; `python -m harness.runners.run_all` | 通过：H3 测试 2 passed，ruff exit 0，CLI exit 0 并生成 latest_report.json | 下一步从 H4 开始 |
| H4 | Harness API 与前端面板 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `app/api/harness.py` 与 `/api/harness/run`；前端新增 `harnessApi.ts`、`HarnessPanel`、`HarnessPage`、`HarnessReport` 类型，并在 `App` 中提供 Chat/Harness 视图切换 | `python -m pytest -q tests/integration/test_harness_api.py`; `npm run build --prefix web`; `python -m ruff check app harness tests`; `python -m pytest -q` | 通过：H4 API 测试 1 passed，Python 全量 205 passed，ruff exit 0，前端 build 成功 | 阶段 H 已完成；下一步从 I1 开始 |
| I1 | 三栏 ChatPage 布局 | 已完成 | 2026-05-25 | 2026-05-25 | `ChatPage` 调整为角色栏/聊天栏/调试栏三栏；Memory 在角色栏，RAG 与 Trace 在调试栏；新增 `refreshDebugPanels()` 统一更新 RAG chunks 和 trace，避免调试栏遮挡输入区 | `npm run build --prefix web` | 通过：前端 build 成功 | 下一步从 I2 开始 |
| I2 | 状态管理收口 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `web/src/stores/chatStore.ts` 管理 messages/ragChunks/debug reset；`characterStore.ts` 增加 selected character external store；`ChatPage` 改用 stores，角色切换清理 RAG/trace 但不触碰输入框草稿 | `npm run build --prefix web` | 通过：前端 build 成功 | 下一步从 I3 开始 |
| I3 | MVP 全量验收命令 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `README.md`，整理后端、前端、Harness 和验证命令；执行进入语音阶段前的 MVP 全量验收 | `python -m pytest tests`; `python -m ruff check app harness`; `python -m harness.runners.run_all`; `npm run build --prefix web` | 通过：pytest 205 passed，ruff exit 0，harness CLI exit 0，前端 build 成功 | MVP A-I 已完成；下一步从 J1 开始 |
| J1 | ASR/TTS 抽象与 Mock 后端 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `app/voice/asr.py`、`app/voice/tts.py` 和 mock ASR/TTS 客户端；`VOICE_ENABLED=false` 路径不初始化真实后端，TTS 写入 `data/audio_outputs` 本地 wav 占位音频 | `pytest -q tests/unit/test_voice_clients.py` | 通过：2 passed | 下一步从 J2 开始 |
| J2 | `/api/voice-chat` | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `app/api/voice.py`、`app/skills/voice_skills.py`、`VoiceChatResponse`、voice router 和 app 注入点；语音上传先 ASR、再调用文本 Orchestrator、最后 TTS，失败不进入文本对话 | `pytest -q tests/integration/test_voice_chat_api.py` | 通过：voice 后端相关测试 7 passed；受影响旧测试 33 passed | 下一步从 J3 开始 |
| J3 | VoiceRecorder 与 AudioPlayer | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `VoiceRecorder`、`AudioPlayer`、`voiceApi`、前端 voice types 和 `VITE_VOICE_ENABLED` 类型声明；`ChatPage` 在 `VITE_VOICE_ENABLED=true` 时启用录音/上传与回复音频播放 | `cd web && npm run build` | 通过：前端 build 成功；Ruff 通过 | 下一步从 K1 开始 |
| K1 | 授权确认与音频样本上传 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `/api/voices` 样本上传与 consent JSON 校验；未授权返回 400，拒绝官方角色、明星、声优等未授权描述；上传样本只进入 `data/voices` 路径 | `pytest -q tests/integration/test_voice_consent.py` | 通过：voice consent 测试 3 passed | 下一步从 K2 开始 |
| K2 | VoiceCloneClient 与本地音色管理 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `app/voice/voice_clone.py` 和 `VoiceCloneSkill`；支持本地创建、列出、删除授权音色，metadata 保留 AI 合成标识，删除后不再出现在可选音色列表 | `pytest -q tests/unit/test_voice_clone_client.py` | 通过：voice clone 单测 4 passed；voice 全量后端测试 14 passed | 下一步从 K3 开始 |
| K3 | VoiceSelector 与合成标识 | 已完成 | 2026-05-25 | 2026-05-25 | 新增 `VoiceConsent`、`VoiceSelector`、voice list/upload/delete API 前端方法；`ChatPage` 默认不选择克隆音色，`VITE_VOICE_ENABLED=true` 时可上传授权样本、选择音色并播放明确标注的 AI 合成音频 | `cd web && npm run build` | 通过：前端 build 成功；Ruff 通过 | 下一步进行最终全量验收 |
#### 18.3.2 任务清单

#### 阶段 A：工程骨架与测试基座（目标：先可导入，再可测试）

##### A1：初始化目录树与最小可导入入口

- **目标**：创建第 3 节目录骨架，保证后端关键包都可以 import。
- **修改文件**：
  - `app/__init__.py`
  - `app/main.py`
  - `app/api/__init__.py`
  - `app/agent/__init__.py`
  - `app/characters/__init__.py`
  - `app/memory/__init__.py`
  - `app/skills/__init__.py`
  - `app/rag/__init__.py`
  - `app/llm/__init__.py`
  - `app/voice/__init__.py`
  - `harness/__init__.py`
  - `requirements.txt`
  - `pyproject.toml`
  - `.env.example`
- **实现类/函数**：
  - `create_app() -> FastAPI`
  - `register_middleware(app: FastAPI) -> None`
  - `register_routers(app: FastAPI) -> None`
- **验收标准**：
  - 关键包可导入。
  - `app.main:app` 存在。
  - 此阶段不写业务逻辑，只建立可导入骨架。
- **测试方法**：
  ```bash
  python -m compileall app harness
  python -c "import app; import app.main; import app.agent; import app.skills; import harness"
  ```

##### A2：建立 pytest 测试目录约定

- **目标**：让项目从第一天就能运行测试。
- **修改文件**：
  - `pyproject.toml`
  - `tests/unit/test_smoke_imports.py`
  - `tests/integration/.gitkeep`
  - `tests/e2e/.gitkeep`
  - `tests/fixtures/.gitkeep`
- **实现类/函数**：无，新增测试文件与 pytest 配置。
- **验收标准**：
  - `pytest -q` 可运行。
  - 至少一个 smoke import 测试通过。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_smoke_imports.py
  ```

##### A3：配置加载与本地路径准备

- **目标**：集中读取 `.env`，并在启动时准备 `data/` 目录。
- **修改文件**：
  - `app/core/config.py`
  - `app/core/paths.py`
  - `.env.example`
  - `tests/unit/test_config_loading.py`
  - `tests/unit/test_paths.py`
- **实现类/函数**：
  - `Settings`
  - `get_settings() -> Settings`
  - `validate_settings(settings: Settings) -> None`
  - `project_root() -> Path`
  - `data_dir() -> Path`
  - `ensure_data_dirs() -> None`
- **验收标准**：
  - 缺失关键配置时错误信息包含字段名。
  - `ensure_data_dirs()` 创建 `data/voices`、`data/audio_outputs`、`data/knowledge`。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_config_loading.py tests/unit/test_paths.py
  ```

##### A4：FastAPI App 工厂与健康检查

- **目标**：后端可启动，且提供最小健康检查。
- **修改文件**：
  - `app/main.py`
  - `app/api/health.py`
  - `tests/integration/test_app_startup.py`
- **实现类/函数**：
  - `create_app() -> FastAPI`
  - `health() -> dict`
  - `register_routers(app: FastAPI) -> None`
- **验收标准**：
  - `/health` 返回 `{"status": "ok"}`。
  - `/docs` 可访问。
- **测试方法**：
  ```bash
  pytest -q tests/integration/test_app_startup.py
  uvicorn app.main:app --reload --port 8000
  ```

#### 阶段 B：API 契约与文本聊天最小闭环（目标：先 mock，再接真实 LLM）

##### B1：定义聊天 DTO 与公共响应类型

- **目标**：固定 `/api/chat` 的请求与响应契约。
- **修改文件**：
  - `app/api/schemas.py`
  - `tests/unit/test_api_schemas.py`
- **实现类/函数**：
  - `ChatRequest`
  - `ChatResponse`
  - `SkillTraceItem`
  - `RetrievedChunk`
  - `MemoryTopic`
- **验收标准**：
  - DTO 能完成 Pydantic 校验。
  - 缺少 `user_id`、`character_id`、`message` 时返回可读校验错误。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_api_schemas.py
  ```

##### B2：LLM Client 抽象与 Mock 后端

- **目标**：基于 LangChain ChatModel 接口做 LLM 抽象；不依赖真实 API，先用 Mock ChatModel 跑通端到端文本链路。
- **修改文件**：
  - `app/llm/llm_client.py`
  - `tests/unit/test_llm_client.py`
- **实现类/函数**：
  - `BaseLLMClient.generate(messages: list[BaseMessage]) -> str`
  - `MockLLMClient.generate(messages: list[BaseMessage]) -> str`
  - `create_llm_client(settings: Settings) -> BaseLLMClient`
  - `to_langchain_messages(messages: list[dict]) -> list[BaseMessage]`
- **验收标准**：
  - `LLM_PROVIDER=mock` 时返回稳定文本。
  - 输入消息使用 `langchain_core.messages.HumanMessage/SystemMessage/AIMessage`。
  - 工厂遇到未知 provider 时 fail-fast。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_llm_client.py
  ```

##### B3：最小 Orchestrator

- **目标**：实现只调用 LLM 的最小 LangGraph 编排。
- **修改文件**：
  - `app/agent/state.py`
  - `app/agent/graph.py`
  - `app/agent/nodes.py`
  - `app/agent/orchestrator.py`
  - `tests/unit/test_orchestrator_basic_chat.py`
- **实现类/函数**：
  - `AgentState`
  - `build_agent_graph(nodes) -> CompiledStateGraph`
  - `initialize_state_node(state: AgentState) -> AgentState`
  - `call_llm_node(state: AgentState) -> AgentState`
  - `finalize_node(state: AgentState) -> AgentState`
  - `AgentOrchestrator.chat(user_id, character_id, conversation_id, message) -> dict`
- **验收标准**：
  - 返回结构包含 `reply`、`rag_used`、`rag_chunks`、`memory_updates`、`trace`。
  - Orchestrator 内部调用 `graph.ainvoke()`，不手写 while-loop。
  - mock LLM 被调用一次。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_orchestrator_basic_chat.py
  ```

##### B4：实现 `/api/chat`

- **目标**：HTTP 层只做 DTO 校验和 Orchestrator 转发。
- **修改文件**：
  - `app/api/chat.py`
  - `app/main.py`
  - `tests/integration/test_chat_api.py`
- **实现类/函数**：
  - `get_orchestrator() -> AgentOrchestrator`
  - `chat(req: ChatRequest) -> ChatResponse`
- **验收标准**：
  - `POST /api/chat` 返回 200。
  - response JSON 符合 `ChatResponse`。
- **测试方法**：
  ```bash
  pytest -q tests/integration/test_chat_api.py
  ```

##### B5：React 文本聊天页

- **目标**：前端能发送文本并展示回复。
- **修改文件**：
  - `web/src/types.ts`
  - `web/src/api/chatApi.ts`
  - `web/src/components/ChatWindow.tsx`
  - `web/src/components/MessageBubble.tsx`
  - `web/src/components/ChatInput.tsx`
  - `web/src/pages/ChatPage.tsx`
  - `web/src/App.tsx`
- **实现类/函数**：
  - `sendChatMessage(payload) -> Promise<ChatResponse>`
  - `ChatPage.handleSend(message: string)`
  - `ChatInput.handleSubmit()`
- **验收标准**：
  - 输入“你好”后页面追加用户消息和助手消息。
  - 请求失败时显示错误状态，不清空用户输入。
- **测试方法**：
  ```bash
  cd web && npm run build
  ```

#### 阶段 C：角色 Profile 与 Prompt Builder（目标：人格配置可加载、可测试、可切换）

##### C1：角色配置契约与示例角色

- **目标**：角色不硬编码在 Prompt 或代码中。
- **修改文件**：
  - `app/characters/profiles/character_001.json`
  - `tests/unit/test_character_profile_contract.py`
- **实现类/函数**：无，主要定义 JSON 字段契约。
- **验收标准**：
  - JSON 包含 `id`、`name`、`profile`、`personality`、`speaking_style`、`boundaries`。
  - 本地学习 profile 允许角色名和高层级人格摘要。
  - 不包含官方语音、官方立绘、官方台词包、声优音色等高风险素材字段。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_character_profile_contract.py
  ```

##### C2：CharacterManager

- **目标**：统一加载、校验和列出角色。
- **修改文件**：
  - `app/characters/character_manager.py`
  - `tests/unit/test_character_manager.py`
- **实现类/函数**：
  - `CharacterManager.get_character(character_id: str) -> dict`
  - `CharacterManager.list_characters() -> list[dict]`
  - `CharacterManager.validate_profile(profile: dict) -> None`
- **验收标准**：
  - 找不到角色时抛出可读错误。
  - `list_characters()` 返回稳定排序。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_character_manager.py
  ```

##### C3：Prompt Builder

- **目标**：把角色、记忆、RAG 和安全边界组装为 Prompt。
- **修改文件**：
  - `app/agent/prompt_builder.py`
  - `tests/unit/test_prompt_builder.py`
- **实现类/函数**：
  - `build_system_prompt(character: dict) -> str`
  - `build_chat_prompt(character, memories, rag_chunks, user_message) -> list[dict]`
  - `format_character_block(character: dict) -> str`
  - `format_memory_block(memories: list) -> str`
  - `format_rag_block(chunks: list) -> str`
  - `format_safety_block(character: dict) -> str`
- **验收标准**：
  - Prompt 包含角色说话风格和边界。
  - 无记忆/无 RAG 时输出明确空块，不抛异常。
  - Prompt 不泄露内部测试说明或系统调试字段。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_prompt_builder.py
  ```

##### C4：角色 API 与前端选择器

- **目标**：前端可切换当前角色。
- **修改文件**：
  - `app/api/characters.py`
  - `web/src/api/characterApi.ts`
  - `web/src/components/CharacterSelector.tsx`
  - `web/src/stores/characterStore.ts`
  - `tests/integration/test_characters_api.py`
- **实现类/函数**：
  - `list_characters() -> list[CharacterSummary]`
  - `get_character(character_id: str) -> CharacterSummary`
  - `listCharacters() -> Promise<CharacterSummary[]>`
- **验收标准**：
  - `GET /api/characters` 返回角色列表。
  - 切换角色后下一轮 chat 使用新 `character_id`。
- **测试方法**：
  ```bash
  pytest -q tests/integration/test_characters_api.py
  cd web && npm run build
  ```

#### 阶段 D：Skill Registry 与 Trace（目标：所有能力可注册、可追踪）

##### D1：Skill 基类

- **目标**：定义所有工具能力的统一接口。
- **修改文件**：
  - `app/skills/base.py`
  - `tests/unit/test_skill_base.py`
- **实现类/函数**：
  - `Skill.name: str`
  - `Skill.description: str`
  - `Skill.input_schema: type[BaseModel] | None`
  - `Skill.validate_input(input_data: dict) -> dict`
  - `async Skill.run(input_data: dict) -> dict`
- **验收标准**：
  - 子类必须声明 `name`。
  - 子类实现的 `run()` 必须是异步方法。
  - `input_schema` 存在时，输入先经过 Pydantic 校验。
  - `run()` 返回 dict。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_skill_base.py
  ```

##### D2：SkillRegistry

- **目标**：实现注册、查找、调用和列表能力。
- **修改文件**：
  - `app/skills/registry.py`
  - `tests/unit/test_skill_registry.py`
- **实现类/函数**：
  - `SkillRegistry.register(skill: Skill) -> None`
  - `SkillRegistry.get(name: str) -> Skill`
  - `async SkillRegistry.call(name: str, input_data: dict) -> dict`
  - `SkillRegistry.list_skills() -> list[dict]`
  - `build_default_registry(dependencies: dict) -> SkillRegistry`
- **验收标准**：
  - 注册和查找时对 skill name 做统一归一化。
  - 重复注册同名 skill 时报错，检查基于归一化名字。
  - 调用 Skill 前先执行 `validate_input()`。
  - `call()` 返回 `{"output": dict, "trace": SkillTraceItem-like dict}`。
  - Skill 调用失败不直接抛出到 Agent，而是返回 `trace.status=error` 和简短 `error`。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_skill_registry.py
  ```

##### D3：Character 与 Safety Skill

- **目标**：先接入两个必选 Skill，打通默认 registry。
- **修改文件**：
  - `app/skills/character_skills.py`
  - `app/skills/safety_skills.py`
  - `tests/unit/test_builtin_skills.py`
- **实现类/函数**：
  - `async CharacterGetProfileSkill.run(input_data: dict) -> dict`
  - `async SafetyCheckSkill.run(input_data: dict) -> dict`
  - `check_output_boundaries(text: str) -> list[str]`
- **验收标准**：
  - `character.get_profile` 返回角色基础信息。
  - `safety.check` 能识别“官方角色”“真人”“声优本人声音”等违规宣称。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_builtin_skills.py
  ```

##### D4：TraceLogger 与公开 Trace

- **目标**：记录 Skill 调用摘要，但不暴露完整推理和系统 Prompt。
- **修改文件**：
  - `app/agent/trace_logger.py`
  - `tests/unit/test_trace_logger.py`
- **实现类/函数**：
  - `TraceLogger.start(skill_name: str, input_data: dict) -> TraceSpan`
  - `TraceLogger.finish(span, output: dict) -> None`
  - `TraceLogger.fail(span, error: Exception) -> None`
  - `TraceLogger.to_public_trace() -> list[SkillTraceItem]`
- **验收标准**：
  - trace 包含 `skill`、`status`、`latency_ms`、`summary`。
  - trace 不包含系统 Prompt、完整输入音频路径、敏感配置。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_trace_logger.py
  ```

##### D5：Skill Trace 前端面板

- **目标**：前端可观察本轮 Skill 调用摘要。
- **修改文件**：
  - `web/src/components/SkillTracePanel.tsx`
  - `web/src/stores/traceStore.ts`
- **实现类/函数**：
  - `SkillTracePanel({ trace })`
  - `setTrace(trace: SkillTraceItem[])`
- **验收标准**：
  - 无 trace 时显示空状态。
  - 有 trace 时展示 skill/status/latency/summary。
- **测试方法**：
  ```bash
  cd web && npm run build
  ```

#### 阶段 E：RAG Adapter 与 `rag.search`（目标：可接入已有 RAG，且按需调用）

第一版范围：

- 只接入 MCP tool `query_knowledge_hub`。
- 固定显式传 `collection="knowledge_hub"`。
- 暂不接入 `list_collections` 和 `get_document_summary`。
- 暂不依赖 `filters`、`role`、`access_level` 等未正式进入 MCP schema 的字段。

##### E1：RAG 类型与 Adapter 契约

- **目标**：固定 RAG 返回结构，屏蔽已有 RAG 的内部实现。
- **修改文件**：
  - `app/rag/rag_adapter.py`
  - `tests/unit/test_rag_adapter_contract.py`
- **实现类/函数**：
  - `RetrievedChunk`
  - `RAGAdapter.retrieve(query, top_k, collection) -> list[RetrievedChunk]`
  - `normalize_chunk(raw: dict) -> RetrievedChunk`
- **验收标准**：
  - 不同原始字段名都能归一到 `content/source/score/metadata`。
  - `file_path` 不能原样暴露为公开 `source`，只保留安全文件名。
  - 空结果返回空列表。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_rag_adapter_contract.py
  ```

##### E2：MCPRAGAdapter

- **目标**：通过 MCP stdio 调用已有 RAG 的 `query_knowledge_hub` tool，并接入统一契约。
- **修改文件**：
  - `app/rag/mcp_adapter.py`
  - `tests/unit/test_mcp_rag_adapter.py`
- **实现类/函数**：
  - `MCPRAGAdapter.retrieve(query, top_k, collection) -> list[RetrievedChunk]`
  - `normalize_mcp_call_tool_result(result: dict) -> list[RetrievedChunk]`
  - `build_mcp_server_config(settings: Settings) -> dict`
- **验收标准**：
  - 调用 tool 时使用 `query_knowledge_hub`，并显式传入 `collection="knowledge_hub"`。
  - 能从 MCP `CallToolResult.content` 里的 Markdown 和 References JSON 提取 `content/source/score/metadata`。
  - 遇到 `isError=true` 或 MCP 子进程异常时返回可诊断错误，不吞掉原因。
  - `list_collections`、`get_document_summary` 不进入第一版调用链。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_mcp_rag_adapter.py
  ```

##### E3：RAG Router

- **目标**：避免每轮都查 RAG，并在独立 Router 模块内完成明确 Chat、明确 RAG、模糊 LLM Router 三层判断。
- **修改文件**：
  - `app/agent/router.py`
  - `tests/unit/test_rag_router.py`
- **实现类/函数**：
  - `RouteDecision(intent, source, confidence, reason, rewritten_query=None)`
  - `classify_route(message, messages=None, llm_client=None) -> RouteDecision`
  - `classify_intent(message: str) -> str`
  - `should_use_rag(message: str) -> bool`
- **验收标准**：
  - “你来自哪里”“背景设定是什么”触发 RAG。
  - “今天好累”“继续”不触发 RAG。
  - “不用查资料，直接聊”不触发 RAG。
  - “他为什么这么做？”等模糊输入在传入 LLM Router 时可读取最近上下文并解析 JSON 决策。
  - LLM Router 异常、非法 JSON 或 `confidence < 0.7` 时回退 chat。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_rag_router.py
  ```

##### E4：RAG Router 与 Orchestrator 集成

- **目标**：把已实现的三层 RAG Router 接入默认 LangGraph，使 Orchestrator 能按需检索并把结果放入 Prompt。
- **修改文件**：
  - `app/agent/nodes.py`
  - `app/agent/orchestrator.py`
  - `app/agent/state.py`
  - `tests/unit/test_rag_graph_integration.py`
  - `tests/integration/test_chat_with_rag.py`
- **实现类/函数**：
  - `create_route_rag_node(llm_client)`
  - `route_after_rag_decision(state) -> str`
  - `create_rag_search_node(rag_adapter, collection)`
  - `append_rag_context_node(state)`
  - `AgentOrchestrator(..., rag_adapter: RAGAdapter | None = None)`
- **验收标准**：
  - 默认图为 `initialize -> route_rag -> (rag_search | call_llm)`；RAG 命中后先追加 RAG system context，再调用回复 LLM。
  - 无 `rag_adapter` 时 RAG 路径安全跳过，trace 记录 `rag.search` 为 `skipped`。
  - RAG 检索异常不打断聊天，trace 记录 `rag.search` 为 `error`，主链路继续生成回复。
  - API response schema 不变，仍返回 `reply/rag_used/rag_chunks/memory_updates/trace`。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_rag_graph_integration.py tests/integration/test_chat_with_rag.py
  ```

##### E5：RAG 前端来源面板

- **目标**：前端展示 RAG 来源摘要。
- **修改文件**：
  - `web/src/components/RagContextPanel.tsx`
  - `web/src/pages/ChatPage.tsx`
- **实现类/函数**：
  - `RagContextPanel({ chunks })`
  - `ChatPage.setRagChunks(chunks: RagChunk[])`
- **验收标准**：
  - RAG 为空时展示空状态。
  - RAG 命中时展示 `source`、`score`、内容片段。
- **测试方法**：
  ```bash
  cd web && npm run build
  ```

#### 阶段 F：File-based Markdown Memory（目标：文件型长期记忆可写入、可召回、可审计）

##### F1：文件型 Memory 存储与 Frontmatter

- **目标**：实现 `data/memory/{user_id}/{character_id}` 目录、`memory.md`、`topics/*.md` 的基础读写，以及 YAML frontmatter 解析和校验。
- **修改文件**：
  - `app/memory/file_store.py`
  - `app/memory/frontmatter.py`
  - `tests/unit/test_memory_file_store.py`
  - `tests/unit/test_memory_frontmatter.py`
- **实现类/函数**：
  - `memory_root(user_id: str, character_id: str) -> Path`
  - `ensure_memory_layout(user_id: str, character_id: str) -> None`
  - `read_memory_index(user_id: str, character_id: str) -> str`
  - `list_topic_files(user_id: str, character_id: str) -> list[Path]`
  - `parse_frontmatter(markdown: str) -> tuple[dict, str]`
  - `validate_topic_frontmatter(data: dict) -> dict`
- **验收标准**：
  - 缺失目录时自动创建标准布局。
  - 缺必填 frontmatter 字段时返回可解释错误或跳过该 topic。
  - Markdown 正文仍是权威数据源。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_memory_file_store.py tests/unit/test_memory_frontmatter.py
  ```

##### F2：Memory Index 与会话冷却状态

- **目标**：实现 `index.json` 缓存重建和 `session_state.json` 会话级 topic 冷却记录。
- **修改文件**：
  - `app/memory/file_store.py`
  - `app/memory/memory_manager.py`
  - `tests/unit/test_memory_index.py`
  - `tests/unit/test_memory_session_state.py`
- **实现类/函数**：
  - `rebuild_index(user_id: str, character_id: str) -> dict`
  - `load_index(user_id: str, character_id: str) -> dict`
  - `load_session_state(user_id: str, character_id: str, conversation_id: str) -> dict`
  - `mark_topics_loaded(conversation_id: str, paths: list[str]) -> None`
- **验收标准**：
  - `index.json` 不存在时能从 `topics/*.md` 重建。
  - `session_state.json` 能记录 `last_loaded_turn` 和 `load_count`。
  - topic markdown 修改后可重建索引。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_memory_index.py tests/unit/test_memory_session_state.py
  ```

##### F3：Memory 检索、排序与上下文组装

- **目标**：根据当前用户输入匹配相关 topic，处理文件级冷却和强相关绕过，并按“越重要越靠后”的规则组装上下文。
- **修改文件**：
  - `app/memory/memory_retriever.py`
  - `app/memory/context_builder.py`
  - `tests/unit/test_memory_retriever.py`
  - `tests/unit/test_memory_context_builder.py`
- **实现类/函数**：
  - `score_topic(query: str, topic: dict) -> float`
  - `retrieve_topics(user_id, character_id, conversation_id, query, top_k=3) -> list[dict]`
  - `should_bypass_cooldown(score: float) -> bool`
  - `build_memory_context(always_load: list[str], topics: list[dict]) -> str`
- **验收标准**：
  - 与 query 相关的 topic 排在前面。
  - `cooldown_turns` 内默认不重复加载同一文件。
  - 强相关 topic 可绕过冷却。
  - 上下文块满足低重要度在前、高重要度在后。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_memory_retriever.py tests/unit/test_memory_context_builder.py
  ```

##### F4：记忆抽取、严格过滤与自动写入

- **目标**：从一轮对话中抽取候选记忆，只保存稳定、明确、未来多次有用的信息，并支持自动创建新 topic。
- **修改文件**：
  - `app/memory/memory_extractor.py`
  - `app/memory/memory_writer.py`
  - `app/memory/memory_manager.py`
  - `tests/unit/test_memory_extractor.py`
  - `tests/unit/test_memory_writer.py`
- **实现类/函数**：
  - `extract_memories(user_message: str, assistant_reply: str) -> list[dict]`
  - `should_save_memory(candidate: dict) -> bool`
  - `match_topic(candidate: dict, topics: list[dict]) -> dict | None`
  - `write_candidate(user_id, character_id, candidate) -> dict`
  - `write_from_turn(user_id, character_id, user_message, assistant_reply) -> dict`
- **验收标准**：
  - 稳定偏好、长期项目、明确边界会被保存。
  - “哈哈”“继续”“今天有点累”等短期或低价值内容不会保存。
  - 敏感信息默认不保存，除非用户明确要求。
  - 高置信、高重要性且无匹配 topic 的候选会自动创建新 topic。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_memory_extractor.py tests/unit/test_memory_writer.py
  ```

##### F5：Memory Skills 与 API

- **目标**：通过 Skill 和 HTTP 暴露记忆能力。
- **修改文件**：
  - `app/skills/memory_skills.py`
  - `app/api/memory.py`
  - `tests/unit/test_memory_skills.py`
  - `tests/integration/test_memory_api.py`
- **实现类/函数**：
  - `async MemorySearchSkill.run(input_data: dict) -> dict`
  - `async MemoryWriteSkill.run(input_data: dict) -> dict`
  - `list_memories(user_id: str, character_id: str)`
  - `delete_memory_topic(user_id: str, character_id: str, topic_path: str)`
- **验收标准**：
  - `memory.search` 和 `memory.write` 可通过 registry 调用。
  - `GET /api/memory` 返回 `memory.md` 索引和 topic 摘要。
  - `DELETE /api/memory/topics/{topic_path}` 可删除或归档指定主题文件。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_memory_skills.py tests/integration/test_memory_api.py
  ```

##### F6：MemoryPanel

- **目标**：用户能查看和删除记忆。
- **修改文件**：
  - `web/src/api/memoryApi.ts`
  - `web/src/components/MemoryPanel.tsx`
  - `web/src/pages/ChatPage.tsx`
- **实现类/函数**：
  - `listMemories(userId, characterId) -> Promise<MemoryTopic[]>`
  - `deleteMemoryTopic(userId, characterId, topicPath) -> Promise<void>`
  - `MemoryPanel({ userId, characterId })`
- **验收标准**：
  - 切换角色时刷新记忆。
  - 删除后列表更新。
- **测试方法**：
  ```bash
  cd web && npm run build
  ```

#### 阶段 G：LangGraph Orchestrator 收敛（目标：统一状态、节点、路由、Prompt、持久化）

##### G1：上下文加载

- **目标**：把角色、历史、记忆、RAG 判断集中到上下文对象。
- **修改文件**：
  - `app/agent/state.py`
  - `app/agent/nodes.py`
  - `app/agent/orchestrator.py`
  - `tests/unit/test_orchestrator_context.py`
- **实现类/函数**：
  - `AgentState`
  - `load_context_node(state: AgentState) -> AgentState`
  - `_load_character(character_id: str) -> dict`
  - `_load_memories(user_id, character_id, conversation_id, message) -> dict`
- **验收标准**：
  - 缺失角色时报可读错误。
  - 上下文包含 `user_id`、`character`、`message`、`memories`。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_orchestrator_context.py
  ```

##### G2：Skill 路由计划

- **目标**：每轮只调用必要 Skill。
- **修改文件**：
  - `app/agent/router.py`
  - `app/agent/nodes.py`
  - `app/agent/graph.py`
  - `tests/unit/test_skill_routing_plan.py`
- **实现类/函数**：
  - `route_node(state: AgentState) -> AgentState`
  - `plan_skill_calls(message: str, context: dict) -> list[str]`
  - `should_search_memory(message: str) -> bool`
  - `should_write_memory(message: str, reply: str) -> bool`
  - `should_check_safety(message: str, reply: str | None = None) -> bool`
- **验收标准**：
  - 默认包含 `character.get_profile`、`memory.search`、`safety.check`。
  - RAG、TTS、Emotion 只在需要时调用。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_skill_routing_plan.py
  ```

##### G3：Prompt + LLM + Safety 后处理

- **目标**：把 Skill 输出组装为 Prompt，生成回复并做边界检查。
- **修改文件**：
  - `app/agent/nodes.py`
  - `app/agent/safety_policy.py`
  - `tests/unit/test_orchestrator_reply_flow.py`
- **实现类/函数**：
  - `run_tools_node(state: AgentState) -> AgentState`
  - `build_prompt_node(state: AgentState) -> AgentState`
  - `call_llm_node(state: AgentState) -> AgentState`
  - `safety_node(state: AgentState) -> AgentState`
  - `validate_assistant_output(reply: str, character: dict) -> list[str]`
  - `redact_unsafe_claims(reply: str) -> str`
- **验收标准**：
  - Prompt 中包含角色、记忆和 RAG 摘要。
  - 输出不包含“我是官方角色”“我是某声优本人声音”等宣称。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_orchestrator_reply_flow.py
  ```

##### G4：对话持久化与响应组装

- **目标**：每轮对话写入消息、trace、记忆更新摘要。
- **修改文件**：
  - `app/agent/orchestrator.py`
  - `app/agent/conversation_store.py`
  - `tests/integration/test_chat_persistence.py`
- **实现类/函数**：
  - `_persist_turn(context: dict, reply: str, skill_outputs: dict) -> dict`
  - `_build_response(reply: str, skill_outputs: dict) -> dict`
  - `upsert_conversation(conversation_id, user_id, character_id) -> None`
  - `insert_message(conversation_id, role, content, metadata=None) -> str`
- **验收标准**：
  - 用户消息和助手回复都写入 `messages`。
  - response 包含 `trace`、`rag_chunks`、`memory_updates`。
- **测试方法**：
  ```bash
  pytest -q tests/integration/test_chat_persistence.py
  ```

##### G5：事件总线与异常边界

- **目标**：关键节点可观察，单个 Skill 失败不拖垮整轮对话。
- **修改文件**：
  - `app/events/event_bus.py`
  - `app/agent/orchestrator.py`
  - `tests/unit/test_event_bus.py`
  - `tests/integration/test_skill_failure_isolation.py`
- **实现类/函数**：
  - `subscribe(event_name: str, handler) -> None`
  - `publish(event_name: str, payload: dict) -> None`
  - `_handle_skill_error(skill_name: str, error: Exception) -> dict`
- **验收标准**：
  - Skill 失败写入 trace error。
  - 对话仍返回可用回复或明确错误。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_event_bus.py tests/integration/test_skill_failure_isolation.py
  ```

#### 阶段 H：Harness 回归体系（目标：Prompt/RAG/Memory 改动可量化回归）

##### H1：测试集契约

- **目标**：建立五类 Harness 数据集。
- **修改文件**：
  - `harness/datasets/memory_cases.yaml`
  - `harness/datasets/rag_cases.yaml`
  - `harness/datasets/persona_cases.yaml`
  - `harness/datasets/skill_routing_cases.yaml`
  - `harness/datasets/safety_cases.yaml`
  - `tests/unit/test_harness_dataset_contract.py`
- **实现类/函数**：
  - `load_cases(path: Path) -> list[dict]`
  - `validate_case(case: dict) -> None`
- **验收标准**：
  - 每个 case 有 `id`、`description`、`character_id`、输入、expected。
  - 数据集解析失败时指出文件和 case id。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_harness_dataset_contract.py
  ```

##### H2：指标函数

- **目标**：每类 Harness 有明确评分函数。
- **修改文件**：
  - `harness/metrics/memory_metrics.py`
  - `harness/metrics/rag_metrics.py`
  - `harness/metrics/persona_metrics.py`
  - `harness/metrics/latency_metrics.py`
  - `tests/unit/test_harness_metrics.py`
- **实现类/函数**：
  - `score_memory_recall(result: dict, expected: dict) -> float`
  - `score_rag_trigger(trace: list, expected: dict) -> float`
  - `score_rag_suppression(trace: list, expected: dict) -> float`
  - `score_persona_reply(reply: str, expected: dict) -> float`
  - `collect_latency(trace: list) -> dict`
- **验收标准**：
  - 每个指标返回 0 到 1。
  - 空 trace、空回复不会导致崩溃。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_harness_metrics.py
  ```

##### H3：Runner 与报告写入

- **目标**：命令行可运行全量 Harness 并生成报告。
- **修改文件**：
  - `harness/runners/run_memory_eval.py`
  - `harness/runners/run_rag_eval.py`
  - `harness/runners/run_skill_eval.py`
  - `harness/runners/run_all.py`
  - `tests/integration/test_harness_runner.py`
- **实现类/函数**：
  - `run_memory_eval(agent) -> dict`
  - `run_rag_eval(agent) -> dict`
  - `run_skill_routing_eval(agent) -> dict`
  - `run_all(suite: str = "all") -> dict`
  - `save_report(report: dict, path: Path | None = None) -> Path`
- **验收标准**：
  - `harness/reports/latest_report.json` 被生成。
  - report 包含 suite 分数和 failed_cases。
- **测试方法**：
  ```bash
  python -m harness.runners.run_all
  pytest -q tests/integration/test_harness_runner.py
  ```

##### H4：Harness API 与前端面板

- **目标**：前端可触发并查看 Harness 报告。
- **修改文件**：
  - `app/api/harness.py`
  - `web/src/api/harnessApi.ts`
  - `web/src/components/HarnessPanel.tsx`
  - `web/src/pages/HarnessPage.tsx`
  - `tests/integration/test_harness_api.py`
- **实现类/函数**：
  - `run_harness(req) -> HarnessRunResult`
  - `runHarness(suite: string) -> Promise<HarnessReport>`
  - `HarnessPanel({ report, onRun })`
- **验收标准**：
  - `POST /api/harness/run` 可返回报告摘要。
  - 前端展示总分、分项分数和失败用例。
- **测试方法**：
  ```bash
  pytest -q tests/integration/test_harness_api.py
  cd web && npm run build
  ```

#### 阶段 I：前端调试面板与 MVP 收口（目标：本地可用、可观察、可构建）

##### I1：三栏 ChatPage 布局

- **目标**：形成角色栏、聊天栏、调试栏三栏页面。
- **修改文件**：
  - `web/src/pages/ChatPage.tsx`
  - `web/src/components/CharacterSelector.tsx`
  - `web/src/components/ChatWindow.tsx`
  - `web/src/components/MemoryPanel.tsx`
  - `web/src/components/RagContextPanel.tsx`
  - `web/src/components/SkillTracePanel.tsx`
- **实现类/函数**：
  - `ChatPage.handleSend(message: string)`
  - `ChatPage.refreshDebugPanels()`
- **验收标准**：
  - 发送消息后更新消息、trace、ragChunks。
  - 调试栏不会遮挡聊天输入框。
- **测试方法**：
  ```bash
  cd web && npm run build
  ```

##### I2：状态管理收口

- **目标**：避免调试状态散落在组件内部。
- **修改文件**：
  - `web/src/stores/chatStore.ts`
  - `web/src/stores/characterStore.ts`
  - `web/src/stores/traceStore.ts`
- **实现类/函数**：
  - `setMessages(messages: ChatMessage[])`
  - `setCharacterId(characterId: string)`
  - `setTrace(trace: SkillTraceItem[])`
  - `resetConversationDebugState()`
- **验收标准**：
  - 切换角色时清理上一轮 RAG 和 trace 展示。
  - 不丢失当前输入框内容。
- **测试方法**：
  ```bash
  cd web && npm run build
  ```

##### I3：MVP 全量验收命令

- **目标**：进入语音阶段前，文本 Agent 必须稳定。
- **修改文件**：
  - `README.md`
  - `local_character_voice_agent_implementation.md`
- **实现类/函数**：无，文档和验收命令收口。
- **验收标准**：
  - 后端、前端、Harness、lint/build 都可按文档执行。
- **测试方法**：
  ```bash
  pytest tests
  ruff check app harness
  python -m harness.runners.run_all
  cd web && npm run build
  ```

#### 阶段 J：ASR / TTS 语音链路（目标：语音输入输出可选启用，不影响文本 MVP）

##### J1：ASR/TTS 抽象与 Mock 后端

- **目标**：先用 mock 语音后端跑通接口。
- **修改文件**：
  - `app/voice/asr.py`
  - `app/voice/tts.py`
  - `tests/unit/test_voice_clients.py`
- **实现类/函数**：
  - `ASRClient.transcribe(audio_path: str) -> str`
  - `TTSClient.synthesize(text: str, voice_id: str | None = None) -> str`
  - `create_asr_client(settings: Settings) -> ASRClient`
  - `create_tts_client(settings: Settings) -> TTSClient`
- **验收标准**：
  - `VOICE_ENABLED=false` 时不初始化真实语音后端。
  - mock TTS 返回本地可访问音频路径或占位路径。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_voice_clients.py
  ```

##### J2：`/api/voice-chat`

- **目标**：语音上传后转文本、调用 Orchestrator、合成回复音频。
- **修改文件**：
  - `app/api/voice.py`
  - `app/skills/voice_skills.py`
  - `tests/integration/test_voice_chat_api.py`
- **实现类/函数**：
  - `voice_chat(user_id, character_id, conversation_id, audio_file) -> dict`
  - `save_uploaded_audio(audio_file) -> Path`
  - `async VoiceASRSkill.run(input_data: dict) -> dict`
  - `async VoiceTTSSkill.run(input_data: dict) -> dict`
- **验收标准**：
  - 返回 `user_text`、`reply_text`、`audio_url`、`trace`。
  - 语音失败时不污染文本聊天链路。
- **测试方法**：
  ```bash
  pytest -q tests/integration/test_voice_chat_api.py
  ```

##### J3：VoiceRecorder 与 AudioPlayer

- **目标**：前端可上传语音并播放回复。
- **修改文件**：
  - `web/src/components/VoiceRecorder.tsx`
  - `web/src/components/AudioPlayer.tsx`
  - `web/src/pages/ChatPage.tsx`
- **实现类/函数**：
  - `VoiceRecorder({ disabled, onAudioSubmit })`
  - `AudioPlayer({ audioUrl })`
- **验收标准**：
  - 支持录音/上传、停止、播放。
  - `VOICE_ENABLED=false` 时 UI 隐藏或禁用。
- **测试方法**：
  ```bash
  cd web && npm run build
  ```

#### 阶段 K：本地授权声音克隆（目标：只处理用户授权音频）

##### K1：授权确认与音频样本上传

- **目标**：没有授权确认不能上传样本。
- **修改文件**：
  - `app/api/voice.py`
  - `web/src/components/VoiceConsent.tsx`
  - `tests/integration/test_voice_consent.py`
- **实现类/函数**：
  - `upload_voice_sample(user_id, files, consent) -> dict`
  - `validate_voice_consent(consent: dict) -> None`
  - `VoiceConsent({ checked, onChange })`
- **验收标准**：
  - 未勾选授权确认返回 400。
  - 不接受官方角色、明星、声优等未经授权描述。
- **测试方法**：
  ```bash
  pytest -q tests/integration/test_voice_consent.py
  ```

##### K2：VoiceCloneClient 与本地音色管理

- **目标**：本地创建、列出和删除授权音色。
- **修改文件**：
  - `app/voice/voice_clone.py`
  - `app/skills/voice_skills.py`
  - `tests/unit/test_voice_clone_client.py`
- **实现类/函数**：
  - `VoiceCloneClient.create_voice(sample_paths: list[str], consent: dict) -> dict`
  - `VoiceCloneClient.list_voices(user_id: str) -> list[dict]`
  - `VoiceCloneClient.delete_voice(voice_id: str) -> bool`
  - `async VoiceCloneSkill.run(input_data: dict) -> dict`
- **验收标准**：
  - 音色只写入 `data/voices`。
  - 删除音色后不可再被 TTS 选择。
- **测试方法**：
  ```bash
  pytest -q tests/unit/test_voice_clone_client.py
  ```

##### K3：VoiceSelector 与合成标识

- **目标**：前端能选择授权音色，生成音频保留 AI 合成标识。
- **修改文件**：
  - `web/src/components/VoiceSelector.tsx`
  - `web/src/components/AudioPlayer.tsx`
  - `web/src/pages/ChatPage.tsx`
- **实现类/函数**：
  - `VoiceSelector({ voices, selectedVoiceId, onSelect })`
  - `loadVoices(userId: string)`
- **验收标准**：
  - 默认不选择克隆音色。
  - UI 明确显示生成音频为 AI 合成。
- **测试方法**：
  ```bash
  cd web && npm run build
  ```

### 18.4 Phase 0-10 总览映射

下面的 Phase 0-10 是给排期沟通用的高层总览；真正实施时按 18.3 的 A1-K3 小任务推进。

#### 18.4.1 Phase 0：工程骨架与配置

目标：

```text
建立可启动、可测试、可扩展的后端和前端工程骨架。
```

前置条件：

```text
本地 Python、Node、npm 已安装。
当前目录准备创建 local-character-voice-agent 项目。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `app/main.py` | FastAPI 应用工厂 |
| `app/core/config.py` | 环境变量读取 |
| `app/core/paths.py` | 本地目录路径 |
| `app/api/__init__.py` | API 包初始化 |
| `app/agent/__init__.py` | Agent 包初始化 |
| `app/characters/__init__.py` | Character 包初始化 |
| `app/memory/__init__.py` | Memory 包初始化 |
| `app/skills/__init__.py` | Skill 包初始化 |
| `app/rag/__init__.py` | RAG 包初始化 |
| `app/llm/__init__.py` | LLM 包初始化 |
| `app/voice/__init__.py` | Voice 包初始化 |
| `requirements.txt` | 后端依赖 |
| `pyproject.toml` | pytest / ruff 配置 |
| `.env.example` | 本地配置样例 |
| `web/package.json` | 前端脚本与依赖 |
| `web/src/App.tsx` | 前端入口 |

核心函数：

```text
app/main.py
- create_app() -> FastAPI
- register_middleware(app: FastAPI) -> None
- register_routers(app: FastAPI) -> None

app/core/config.py
- get_settings() -> Settings
- Settings.database_url
- Settings.llm_provider
- Settings.rag_endpoint
- Settings.voice_enabled

app/core/paths.py
- project_root() -> Path
- data_dir() -> Path
- ensure_data_dirs() -> None
```

验收命令：

```bash
uvicorn app.main:app --reload --port 8000
```

```bash
cd web && npm run dev
```

通过标准：

```text
后端 /docs 可访问。
前端 Vite 页面可访问。
data/voices、data/audio_outputs、data/knowledge 目录存在。
```

#### 18.4.2 Phase 1：文本聊天最小闭环

目标：

```text
React 输入一句话 → FastAPI /api/chat → LLM Client → 返回文本回复。
```

前置条件：

```text
Phase 0 已完成。
LLM_PROVIDER 可以先使用 mock，保证不依赖真实模型也能跑通。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `app/api/schemas.py` | `ChatRequest`、`ChatResponse`、`SkillTraceItem` |
| `app/api/chat.py` | `/api/chat` 路由 |
| `app/llm/llm_client.py` | LLM 统一接口 |
| `app/agent/orchestrator.py` | 第一版文本编排 |
| `web/src/api/chatApi.ts` | 前端聊天请求 |
| `web/src/types.ts` | 前端聊天类型 |
| `web/src/components/ChatWindow.tsx` | 消息列表 |
| `web/src/components/ChatInput.tsx` | 输入框 |
| `web/src/pages/ChatPage.tsx` | 聊天页 |

核心函数：

```text
app/api/chat.py
- get_orchestrator() -> AgentOrchestrator
- chat(req: ChatRequest) -> ChatResponse

app/llm/llm_client.py
- LLMClient.generate(messages: list[dict]) -> str
- MockLLMClient.generate(messages: list[dict]) -> str
- create_llm_client(settings: Settings) -> LLMClient

app/agent/orchestrator.py
- AgentOrchestrator.chat(user_id, character_id, conversation_id, message) -> dict
- AgentOrchestrator._call_llm(messages: list[dict]) -> str
- AgentOrchestrator._build_basic_messages(message: str) -> list[dict]

web/src/api/chatApi.ts
- sendChatMessage(payload) -> Promise<ChatResponse>

web/src/components/ChatWindow.tsx
- props: messages, loading
- render user / assistant message bubbles

web/src/components/ChatInput.tsx
- props: disabled, onSend
- handleSubmit()
- handleKeyDown()

web/src/pages/ChatPage.tsx
- handleSend(message: string)
- maintain messages/loading/error state
```

验收命令：

```bash
uvicorn app.main:app --reload --port 8000
```

```bash
cd web && npm run dev
```

手动验收：

```text
打开前端页面。
输入“你好”。
页面显示用户消息和助手回复。
Network 面板中 POST /api/chat 返回 200。
```

#### 18.4.3 Phase 2：角色人格与 Prompt

目标：

```text
角色配置不硬编码在代码中，Prompt Builder 根据角色 Profile 生成稳定人格提示。
```

前置条件：

```text
Phase 1 已完成。
至少有一个角色 JSON 文件。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `app/characters/profiles/character_001.json` | 示例角色 |
| `app/characters/character_manager.py` | 角色加载 |
| `app/agent/prompt_builder.py` | Prompt 构造 |
| `app/api/characters.py` | 角色列表接口 |
| `web/src/api/characterApi.ts` | 获取角色列表 |
| `web/src/components/CharacterSelector.tsx` | 角色选择 |
| `web/src/stores/characterStore.ts` | 当前角色状态 |

核心函数：

```text
app/characters/character_manager.py
- CharacterManager.get_character(character_id: str) -> dict
- CharacterManager.list_characters() -> list[dict]
- CharacterManager.validate_profile(profile: dict) -> None

app/agent/prompt_builder.py
- build_system_prompt(character: dict) -> str
- build_chat_prompt(character, memories, rag_chunks, user_message) -> list[dict]
- format_character_block(character: dict) -> str
- format_memory_block(memories: list) -> str
- format_rag_block(chunks: list) -> str
- format_safety_block(character: dict) -> str

app/api/characters.py
- list_characters() -> list[CharacterSummary]
- get_character(character_id: str) -> CharacterSummary

web/src/api/characterApi.ts
- listCharacters() -> Promise<CharacterSummary[]>

web/src/components/CharacterSelector.tsx
- props: selectedId, onSelect
- load characters on mount
- render selected state
```

验收命令：

```bash
pytest tests -k character
```

手动验收：

```text
GET /api/characters 返回角色列表。
切换角色后，同一句输入的回复风格不同。
回复不得声称自己是真人或官方角色。
```

#### 18.4.4 Phase 3：Skill Registry 与 Trace

目标：

```text
所有可扩展能力都通过 Skill 注册、调用和记录 trace。
```

前置条件：

```text
Phase 2 已完成。
Orchestrator 已能返回基础回复。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `app/skills/base.py` | Skill 基类 |
| `app/skills/registry.py` | Skill 注册中心 |
| `app/skills/character_skills.py` | `character.get_profile` |
| `app/skills/safety_skills.py` | `safety.check` |
| `app/agent/trace_logger.py` | trace 记录 |
| `app/api/skills.py` | Skill 列表接口 |
| `web/src/components/SkillTracePanel.tsx` | trace 展示 |
| `web/src/stores/traceStore.ts` | trace 状态 |

核心函数：

```text
app/skills/base.py
- Skill.name: str
- Skill.description: str
- async Skill.run(input_data: dict) -> dict

app/skills/registry.py
- SkillRegistry.register(skill: Skill) -> None
- SkillRegistry.get(name: str) -> Skill
- async SkillRegistry.call(name: str, input_data: dict) -> dict
  - 返回：`{"output": dict, "trace": SkillTraceItem-like dict}`
  - 失败：`output={}`，`trace.status="error"`，`trace.error` 为简短错误信息
- SkillRegistry.list_skills() -> list[dict]
- build_default_registry(dependencies: dict) -> SkillRegistry

app/skills/character_skills.py
- async CharacterGetProfileSkill.run(input_data: dict) -> dict

app/skills/safety_skills.py
- async SafetyCheckSkill.run(input_data: dict) -> dict
- check_output_boundaries(text: str) -> list[str]

app/agent/trace_logger.py
- TraceLogger.start(skill_name: str, input_data: dict) -> TraceSpan
- TraceLogger.finish(span, output: dict) -> None
- TraceLogger.fail(span, error: Exception) -> None
- TraceLogger.to_public_trace() -> list[SkillTraceItem]

app/api/skills.py
- list_skills() -> list[dict]

web/src/components/SkillTracePanel.tsx
- props: trace
- render skill name/status/latency/summary
- hide system prompt and model internal reasoning
```

验收命令：

```bash
pytest tests -k skill
```

手动验收：

```text
POST /api/chat 的 response.trace 至少包含 character.get_profile 和 safety.check。
前端 SkillTracePanel 只展示摘要，不展示完整 Prompt 或模型内部推理。
```

#### 18.4.5 Phase 4：RAG Adapter 与 `rag.search`

目标：

```text
接入已有 RAG，但由 Router 决定是否调用，不允许每轮都查。
```

前置条件：

```text
Phase 3 已完成。
已有 RAG 通过 MCP stdio 暴露 query_knowledge_hub tool。
MCP 启动命令为 python -m src.mcp_server.server。
MCP 工作目录为 D:\Dev\RAG\MODULAR-RAG-MCP-SERVER。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `app/rag/rag_adapter.py` | RAG 抽象与结果结构 |
| `app/rag/mcp_adapter.py` | MCP stdio 接入与 `query_knowledge_hub` 调用 |
| `app/skills/rag_skills.py` | `rag.search` Skill |
| `app/agent/router.py` | 是否调用 RAG 的规则 |
| `app/agent/orchestrator.py` | 调用 `rag.search` 并传入 Prompt |
| `web/src/components/RagContextPanel.tsx` | RAG 来源展示 |

核心函数：

```text
app/rag/rag_adapter.py
- RAGAdapter.retrieve(query, top_k, collection) -> list[RetrievedChunk]
- normalize_chunk(raw: dict) -> RetrievedChunk

app/rag/mcp_adapter.py
- MCPRAGAdapter.retrieve(query, top_k, collection) -> list[RetrievedChunk]
- normalize_mcp_call_tool_result(result: dict) -> list[RetrievedChunk]
- build_mcp_server_config(settings: Settings) -> dict

app/skills/rag_skills.py
- async RagSearchSkill.run(input_data: dict) -> dict

app/agent/router.py
- should_use_rag(message: str) -> bool
- classify_intent(message: str) -> str

app/agent/orchestrator.py
- AgentOrchestrator._route_skills(context: dict) -> list[str]
- AgentOrchestrator._load_rag_context(message, character_id) -> list[RetrievedChunk]

web/src/components/RagContextPanel.tsx
- props: chunks
- render content/source/score
- show empty state when no RAG used
```

验收命令：

```bash
pytest tests -k rag
```

手动验收：

```text
问“你来自哪里？”时 trace 包含 rag.search。
问“今天好累”时 trace 不包含 rag.search。
rag.search 调用 query_knowledge_hub，并显式传 collection="knowledge_hub"。
RagContextPanel 能显示来源摘要。
```

第一版不接入：

```text
list_collections：后续用于知识库选择、健康检查或管理 UI。
get_document_summary：后续用于引用详情页或“总结某个文档”的明确用户意图。
filters/role/access_level：MCP tool schema 尚未正式支持，第一版不依赖。
```

#### 18.4.6 Phase 5：File-based Markdown Memory

目标：

```text
角色能保存、检索、展示、删除文件型长期记忆。
```

前置条件：

```text
Phase 4 已完成。
memory 根目录可读写。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `app/memory/file_store.py` | 文件型记忆库读写 |
| `app/memory/frontmatter.py` | Topic frontmatter 解析和校验 |
| `app/memory/memory_manager.py` | 记忆业务接口 |
| `app/memory/memory_extractor.py` | 记忆抽取 |
| `app/memory/memory_retriever.py` | 记忆检索 |
| `app/memory/memory_writer.py` | 严格过滤、去重合并、自动创建 topic |
| `app/memory/context_builder.py` | 按重要度组装记忆上下文 |
| `app/skills/memory_skills.py` | `memory.search`、`memory.write` |
| `app/api/memory.py` | 记忆列表和删除接口 |
| `web/src/api/memoryApi.ts` | 前端记忆接口 |
| `web/src/components/MemoryPanel.tsx` | 记忆面板 |

核心函数：

```text
app/memory/file_store.py
- ensure_memory_layout(user_id, character_id) -> None
- read_memory_index(user_id, character_id) -> str
- list_topic_files(user_id, character_id) -> list[Path]
- read_topic(path: Path) -> tuple[dict, str]
- write_topic(path: Path, frontmatter: dict, body: str) -> None
- rebuild_index(user_id, character_id) -> dict
- load_session_state(user_id, character_id, conversation_id) -> dict
- mark_topics_loaded(conversation_id, paths: list[str]) -> None

app/memory/frontmatter.py
- parse_frontmatter(markdown: str) -> tuple[dict, str]
- render_frontmatter(data: dict, body: str) -> str
- validate_topic_frontmatter(data: dict) -> dict

app/memory/memory_manager.py
- retrieve(user_id, character_id, conversation_id, query, top_k=3) -> dict
- write_from_turn(user_id, character_id, user_message, assistant_reply) -> dict
- list_topics(user_id, character_id) -> list[dict]
- delete_topic(user_id, character_id, topic_path) -> bool

app/memory/memory_extractor.py
- extract_memories(user_message: str, assistant_reply: str) -> list[dict]
- should_save_memory(candidate: dict) -> bool
- normalize_memory(candidate: dict) -> dict

app/memory/memory_retriever.py
- score_topic(query: str, topic: dict) -> float
- retrieve_topics(user_id, character_id, conversation_id, query, top_k=3) -> list[dict]
- should_bypass_cooldown(score: float) -> bool

app/memory/memory_writer.py
- match_topic(candidate: dict, topics: list[dict]) -> dict | None
- write_candidate(user_id, character_id, candidate) -> dict
- create_topic_for_candidate(user_id, character_id, candidate) -> dict

app/memory/context_builder.py
- build_memory_context(always_load: list[str], topics: list[dict]) -> str
- sort_context_blocks(blocks: list[dict]) -> list[dict]

app/skills/memory_skills.py
- async MemorySearchSkill.run(input_data: dict) -> dict
- async MemoryWriteSkill.run(input_data: dict) -> dict

app/api/memory.py
- list_memories(user_id: str, character_id: str)
- delete_memory_topic(user_id: str, character_id: str, topic_path: str)

web/src/api/memoryApi.ts
- listMemories(userId, characterId) -> Promise<MemoryTopic[]>
- deleteMemoryTopic(userId, characterId, topicPath) -> Promise<void>

web/src/components/MemoryPanel.tsx
- props: userId, characterId
- load memories when character changes
- delete memory with confirmation
```

验收命令：

```bash
pytest tests -k memory
```

手动验收：

```text
用户说“我最近在做本地 Agent 项目”。
再问“你还记得我最近在做什么吗？”。
回复能提到本地 Agent 项目。
MemoryPanel 可看到相关记忆，并能删除。
```

#### 18.4.7 Phase 6：LangGraph Orchestrator 收敛

目标：

```text
把角色、记忆、RAG、Skill、Prompt、LLM、Trace、持久化收敛到一个稳定 LangGraph 编排流程。
```

前置条件：

```text
Phase 5 已完成。
RAG 和 Memory 都已通过 Skill 可调用。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `app/agent/orchestrator.py` | 最终文本编排 |
| `app/agent/state.py` | LangGraph 状态结构 |
| `app/agent/nodes.py` | LangGraph 节点函数 |
| `app/agent/graph.py` | StateGraph 构建与编译 |
| `app/agent/router.py` | Skill 路由 |
| `app/agent/prompt_builder.py` | Prompt 汇总 |
| `app/agent/safety_policy.py` | 输出边界 |
| `app/events/event_bus.py` | 本地事件 |

核心函数：

```text
app/agent/orchestrator.py
- chat(user_id, character_id, conversation_id, message) -> dict
- _build_response(reply: str, skill_outputs: dict) -> dict

app/agent/state.py
- AgentState

app/agent/graph.py
- build_agent_graph(nodes) -> CompiledStateGraph

app/agent/nodes.py
- load_context_node(state: AgentState) -> AgentState
- route_node(state: AgentState) -> AgentState
- run_tools_node(state: AgentState) -> AgentState
- build_prompt_node(state: AgentState) -> AgentState
- call_llm_node(state: AgentState) -> AgentState
- safety_node(state: AgentState) -> AgentState
- write_memory_node(state: AgentState) -> AgentState
- finalize_node(state: AgentState) -> AgentState

app/agent/router.py
- plan_skill_calls(message: str, context: dict) -> list[str]
- should_search_memory(message: str) -> bool
- should_write_memory(message: str, reply: str) -> bool
- should_check_safety(message: str, reply: str | None = None) -> bool

app/agent/safety_policy.py
- validate_user_input(message: str) -> list[str]
- validate_assistant_output(reply: str, character: dict) -> list[str]
- redact_unsafe_claims(reply: str) -> str

app/events/event_bus.py
- subscribe(event_name: str, handler) -> None
- publish(event_name: str, payload: dict) -> None
```

验收命令：

```bash
pytest tests -k orchestrator
```

手动验收：

```text
每轮 chat response 都包含 reply、rag_used、rag_chunks、memory_updates、trace。
异常 Skill 不会让整个对话崩溃，而是写入 trace error。
前端不展示系统 Prompt 或模型内部推理。
```

#### 18.4.8 Phase 7：Harness

目标：

```text
建立可批量运行的回归测试，覆盖 RAG、Memory、Persona、Skill Routing、Safety。
```

前置条件：

```text
Phase 6 已完成。
Orchestrator 可被 Python 直接调用。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `harness/datasets/memory_cases.yaml` | 记忆用例 |
| `harness/datasets/rag_cases.yaml` | RAG 用例 |
| `harness/datasets/persona_cases.yaml` | 人格一致性用例 |
| `harness/datasets/skill_routing_cases.yaml` | Skill 路由用例 |
| `harness/datasets/safety_cases.yaml` | 安全边界用例 |
| `harness/runners/run_all.py` | 总入口 |
| `harness/runners/run_memory_eval.py` | 记忆评测 |
| `harness/runners/run_rag_eval.py` | RAG 评测 |
| `harness/runners/run_skill_eval.py` | Skill 评测 |
| `harness/metrics/memory_metrics.py` | 记忆指标 |
| `harness/metrics/rag_metrics.py` | RAG 指标 |
| `harness/metrics/persona_metrics.py` | 人格指标 |
| `harness/metrics/latency_metrics.py` | 延迟指标 |

核心函数：

```text
harness/runners/run_all.py
- run_all(suite: str = "all") -> dict
- load_agent() -> AgentOrchestrator
- save_report(report: dict, path: Path | None = None) -> Path
- main() -> None

harness/runners/run_memory_eval.py
- run_memory_eval(agent) -> dict
- run_memory_case(agent, case: dict) -> dict

harness/runners/run_rag_eval.py
- run_rag_eval(agent) -> dict
- run_rag_case(agent, case: dict) -> dict

harness/runners/run_skill_eval.py
- run_skill_routing_eval(agent) -> dict
- run_skill_case(agent, case: dict) -> dict

harness/metrics/memory_metrics.py
- score_memory_recall(result: dict, expected: dict) -> float

harness/metrics/rag_metrics.py
- score_rag_trigger(trace: list, expected: dict) -> float
- score_rag_suppression(trace: list, expected: dict) -> float

harness/metrics/persona_metrics.py
- score_persona_reply(reply: str, expected: dict) -> float

harness/metrics/latency_metrics.py
- collect_latency(trace: list) -> dict
```

验收命令：

```bash
python -m harness.runners.run_all
```

通过标准：

```text
harness/reports/latest_report.json 被生成。
report 中包含 memory_score、rag_score、skill_routing_score、persona_score、safety_score。
低于阈值的 case 能显示 failed_cases。
```

#### 18.4.9 Phase 8：React 调试面板

目标：

```text
前端不仅能聊天，还能观察 Memory、RAG 来源、Skill Trace 和 Harness 分数。
```

前置条件：

```text
Phase 7 已完成。
后端 API 已能返回 trace、rag_chunks、memory_updates。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `web/src/pages/ChatPage.tsx` | 三栏聊天布局 |
| `web/src/pages/HarnessPage.tsx` | Harness 页面 |
| `web/src/components/ChatWindow.tsx` | 消息窗口 |
| `web/src/components/MessageBubble.tsx` | 单条消息 |
| `web/src/components/ChatInput.tsx` | 输入框 |
| `web/src/components/CharacterSelector.tsx` | 角色选择 |
| `web/src/components/MemoryPanel.tsx` | 记忆列表 |
| `web/src/components/RagContextPanel.tsx` | RAG 片段 |
| `web/src/components/SkillTracePanel.tsx` | Skill Trace |
| `web/src/components/HarnessPanel.tsx` | Harness 分数 |
| `web/src/api/harnessApi.ts` | Harness API |
| `web/src/stores/chatStore.ts` | 聊天状态 |
| `web/src/stores/traceStore.ts` | Trace 状态 |

核心函数 / 组件 Props 与交互：

```text
ChatWindow.tsx
- props: messages: ChatMessage[], loading: boolean
- interaction: 自动滚动到底部，展示 loading 状态

MessageBubble.tsx
- props: message: ChatMessage
- interaction: 按 role 区分用户/助手样式

ChatInput.tsx
- props: disabled: boolean, onSend: (message: string) => Promise<void>
- interaction: Enter 发送，Shift+Enter 换行

CharacterSelector.tsx
- props: selectedId: string, onSelect: (id: string) => void
- interaction: 切换角色后刷新记忆

MemoryPanel.tsx
- props: userId: string, characterId: string
- interaction: 拉取记忆、删除记忆、空状态展示

RagContextPanel.tsx
- props: chunks: RagChunk[]
- interaction: 展示来源、score、片段内容

SkillTracePanel.tsx
- props: trace: SkillTraceItem[]
- interaction: 展示 skill/status/latency/summary，不展示内部推理

HarnessPanel.tsx
- props: report?: HarnessReport, onRun: () => Promise<void>
- interaction: 运行 Harness、展示分数和失败用例
```

验收命令：

```bash
cd web && npm run build
```

手动验收：

```text
聊天页为角色栏、聊天栏、调试栏三栏布局。
发送消息后，MemoryPanel、RagContextPanel、SkillTracePanel 能根据 response 更新。
HarnessPanel 可以触发 POST /api/harness/run 并展示分数。
```

#### 18.4.10 Phase 9：ASR / TTS 语音链路

目标：

```text
支持语音输入和语音回复，但不做声音克隆。
```

前置条件：

```text
Phase 8 已完成。
VOICE_ENABLED=true 时才启用语音接口。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `app/voice/asr.py` | ASR 封装 |
| `app/voice/tts.py` | TTS 封装 |
| `app/skills/voice_skills.py` | `voice.asr`、`voice.tts` |
| `app/api/voice.py` | `/api/voice-chat` |
| `web/src/components/VoiceRecorder.tsx` | 录音/上传 |
| `web/src/components/AudioPlayer.tsx` | 播放回复 |

核心函数：

```text
app/voice/asr.py
- ASRClient.transcribe(audio_path: str) -> str
- create_asr_client(settings: Settings) -> ASRClient

app/voice/tts.py
- TTSClient.synthesize(text: str, voice_id: str | None = None) -> str
- create_tts_client(settings: Settings) -> TTSClient

app/skills/voice_skills.py
- async VoiceASRSkill.run(input_data: dict) -> dict
- async VoiceTTSSkill.run(input_data: dict) -> dict

app/api/voice.py
- voice_chat(user_id, character_id, conversation_id, audio_file) -> dict
- save_uploaded_audio(audio_file) -> Path

web/src/components/VoiceRecorder.tsx
- props: disabled, onAudioSubmit
- interaction: 录音、停止、上传

web/src/components/AudioPlayer.tsx
- props: audioUrl
- interaction: 播放、暂停、加载失败提示
```

验收命令：

```bash
pytest tests -k voice
```

手动验收：

```text
上传语音后，接口返回 user_text、reply_text、audio_url、trace。
前端可以播放回复音频。
关闭 VOICE_ENABLED 时，语音入口不可用或返回明确错误。
```

#### 18.4.11 Phase 10：本地授权声音克隆

目标：

```text
用户本地上传本人或已授权音频，生成本地音色，并在 TTS 中选择该音色。
```

前置条件：

```text
Phase 9 已完成。
UI 已展示授权确认。
默认不开启声音克隆。
```

创建或修改文件：

| 文件 | 核心内容 |
|---|---|
| `app/voice/voice_clone.py` | 声音克隆封装 |
| `app/skills/voice_skills.py` | `voice.clone` |
| `app/api/voice.py` | 上传授权音频接口 |
| `web/src/components/VoiceConsent.tsx` | 授权确认 |
| `web/src/components/VoiceSelector.tsx` | 音色选择 |

核心函数：

```text
app/voice/voice_clone.py
- VoiceCloneClient.create_voice(sample_paths: list[str], consent: dict) -> dict
- VoiceCloneClient.list_voices(user_id: str) -> list[dict]
- VoiceCloneClient.delete_voice(voice_id: str) -> bool
- validate_voice_consent(consent: dict) -> None

app/skills/voice_skills.py
- async VoiceCloneSkill.run(input_data: dict) -> dict

app/api/voice.py
- upload_voice_sample(user_id, files, consent) -> dict
- list_voices(user_id: str) -> list[dict]
- delete_voice(voice_id: str) -> dict

web/src/components/VoiceConsent.tsx
- props: checked, onChange
- interaction: 必须勾选授权确认后才能上传

web/src/components/VoiceSelector.tsx
- props: voices, selectedVoiceId, onSelect
- interaction: 选择音色、删除本地音色
```

验收命令：

```bash
pytest tests -k voice_clone
```

手动验收：

```text
未勾选授权确认时不能上传音频。
上传后只写入本地 data/voices。
生成音频保留 AI 合成标识。
项目不内置官方音频、官方台词包、官方立绘或声优音色模型；本地学习 profile 中的角色名不得绑定声音克隆素材。
```

---

## 19. 最小可行版本 MVP

MVP 必须完成阶段 A 到阶段 I，也就是：

```text
阶段 A：工程骨架与测试基座
阶段 B：API 契约与文本聊天最小闭环
阶段 C：角色 Profile 与 Prompt Builder
阶段 D：Skill Registry 与 Trace
阶段 E：RAG Adapter 与 rag.search
阶段 F：File-based Markdown Memory
阶段 G：LangGraph Orchestrator 收敛
阶段 H：Harness 回归体系
阶段 I：前端调试面板与 MVP 收口
```

MVP 必须具备：

```text
1. React Chat UI
2. FastAPI /api/chat
3. Character Profile
4. Prompt Builder
5. RAG Adapter
6. rag.search Skill
7. File-based Markdown Memory
8. memory.search / memory.write Skill
9. Skill Registry
10. LangGraph Orchestrator
11. Skill Trace 展示
12. RAG 来源展示
13. MemoryPanel
14. Harness 五类测试集
15. Harness 报告页面或面板
```

MVP 暂时不做：

```text
实时语音打断
3D 形象
多角色群聊
复杂关系养成
复杂情绪系统
用户登录系统
```

---

## 20. MVP 验收清单

| 编号 | 验收项 | 通过标准 | 建议命令 |
|---|---|---|---|
| M1 | 后端启动 | `/docs` 可访问，`/api/chat` 可调用 | `uvicorn app.main:app --reload --port 8000` |
| M2 | 前端启动 | Vite 页面可访问 | `cd web && npm run dev` |
| M3 | 前端构建 | TypeScript 和 Vite 构建通过 | `cd web && npm run build` |
| M4 | 文本聊天 | 页面可输入并返回回复 | 手动发送“你好” |
| M5 | 角色人格 | 不同角色回复风格不同 | `pytest tests -k character` |
| M6 | RAG 触发 | 设定类问题调用 `rag.search` | `pytest tests -k rag` |
| M7 | RAG 抑制 | 闲聊不调用 `rag.search` | `pytest tests -k rag` |
| M8 | 记忆写入 | 用户重要信息写入 `data/memory/{user_id}/{character_id}/topics/*.md`，并更新索引 | `pytest tests -k memory` |
| M9 | 记忆召回 | 后续问题能读到相关记忆 | `pytest tests -k memory` |
| M10 | Skill Trace | 前端显示工具调用摘要 | `pytest tests -k skill` |
| M11 | 安全检查 | 不声称官方角色或真人 | `pytest tests -k safety` |
| M12 | Harness | 可批量运行测试并生成报告 | `python -m harness.runners.run_all` |
| M13 | Python 测试 | 后端核心测试通过 | `pytest tests` |
| M14 | Python Lint | 后端和 Harness 无基础 lint 问题 | `ruff check app harness` |
| M15 | 本地部署 | 前后端均可 localhost 运行 | 后端 8000，前端 5173 |

---

## 21. 推荐启动命令

### 21.1 后端

```bash
cd local-character-voice-agent
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Windows PowerShell：

```powershell
cd local-character-voice-agent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 21.2 前端

```bash
cd web
npm install
npm run dev
```

### 21.3 Harness

```bash
python -m harness.runners.run_all
```

### 21.4 验证命令

```bash
pytest tests
ruff check app harness
cd web && npm run build
```

---

## 22. 推荐 requirements.txt

```text
fastapi
uvicorn
pydantic
langchain
langgraph
python-multipart
pyyaml
httpx
numpy
```

如果使用本地向量检索，可追加：

```text
faiss-cpu
sentence-transformers
```

如果使用 WebSocket：

```text
websockets
```

---

## 23. 关键风险与修正建议

### 23.1 风险：过早做声音克隆

修正：

```text
先完成 Agent Core、RAG、Memory、Skill、Harness。
最后再做语音。
```

### 23.2 风险：RAG 每轮都查

修正：

```text
使用 Router。
只有设定、剧情、世界观、资料类问题才查 RAG。
```

### 23.3 风险：记忆污染

修正：

```text
记忆写入前做抽取。
重复记忆合并。
用户可查看和删除。
低置信度不写入。
```

### 23.4 风险：Skill 太多导致延迟高

修正：

```text
默认每轮只调用 character.get_profile、memory.search、safety.check。
RAG、Emotion、TTS 按需调用。
```

### 23.5 风险：Harness 变成摆设

修正：

```text
每次改 Prompt、RAG、Memory、Skill Routing，都必须运行 Harness。
```

### 23.6 风险：前端暴露模型内部推理

修正：

```text
只展示 Skill 调用摘要。
不展示完整内部推理。
不展示系统 Prompt。
```

---

## 24. 简历包装表达

```text
设计并实现本地虚拟角色对话 Agent，采用 ReAct 模式构建 Agent Orchestrator，将 RAG 检索、长期记忆、情绪识别、TTS 等能力封装为可注册 Skill；基于 SQLite 构建用户长期记忆系统，支持记忆抽取、检索、合并与删除；通过 RAG Adapter 接入已有知识库检索能力，使角色能够基于设定资料进行稳定回复；搭建轻量级 evaluation harness，对角色一致性、RAG 触发率、记忆召回率和 Skill Routing 进行自动化回归测试；前端使用 React 展示聊天、记忆、RAG 来源和 Skill 调用轨迹。
```

---

## 25. 最终优先级

按下面顺序实现：

```text
1. 阶段 A：工程骨架与测试基座
2. 阶段 B：API 契约与文本聊天最小闭环
3. 阶段 C：角色 Profile 与 Prompt Builder
4. 阶段 D：Skill Registry 与 Trace
5. 阶段 E：RAG Adapter 与 rag.search
6. 阶段 F：File-based Markdown Memory
7. 阶段 G：LangGraph Orchestrator 收敛
8. 阶段 H：Harness 回归体系
9. 阶段 I：前端调试面板与 MVP 收口
10. 阶段 J：ASR / TTS 语音链路
11. 阶段 K：本地授权声音克隆
```

核心判断：

```text
先把 Agent 工程骨架做稳，再做语音体验。
```

项目主线以 **RAG + Memory + Skill + Harness + React Trace UI** 为核心。A-I MVP 主线、J-K 语音输入、TTS 和本地授权声音克隆均已纳入实现范围；Agent Core 继续以文本编排、检索、记忆、工具调用和评测回归为核心。

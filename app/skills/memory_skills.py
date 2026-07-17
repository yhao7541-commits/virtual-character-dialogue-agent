"""Memory skill implementations."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.llm.llm_client import BaseLLMClient
from app.memory.context_builder import build_memory_context
from app.memory.memory_retriever import retrieve_topics
from app.memory.memory_writer import write_from_turn
from app.skills.base import Skill


class MemorySearchInput(BaseModel):
    user_id: str = Field(..., min_length=1)
    character_id: str = Field(..., min_length=1)
    conversation_id: str = Field(..., min_length=1)
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=3, ge=1, le=10)


class MemoryWriteInput(BaseModel):
    user_id: str = Field(..., min_length=1)
    character_id: str = Field(..., min_length=1)
    user_message: str = Field(..., min_length=1)
    assistant_reply: str = Field(default="")


class MemorySearchSkill(Skill):
    name = "memory.search"
    description = "Search file-backed long-term memory topics."
    input_schema = MemorySearchInput

    async def run(self, input_data: dict) -> dict:
        topics = retrieve_topics(
            input_data["user_id"],
            input_data["character_id"],
            input_data["conversation_id"],
            input_data["query"],
            top_k=input_data["top_k"],
        )
        return {
            "topics": topics,
            "context": build_memory_context(always_load=[], topics=topics),
        }


class MemoryWriteSkill(Skill):
    name = "memory.write"
    description = "Extract and write long-term memories from a chat turn."
    input_schema = MemoryWriteInput

    def __init__(self, llm_client: BaseLLMClient | None = None) -> None:
        self.llm_client = llm_client

    async def run(self, input_data: dict) -> dict:
        return write_from_turn(
            input_data["user_id"],
            input_data["character_id"],
            input_data["user_message"],
            input_data.get("assistant_reply", ""),
            llm_client=self.llm_client,
        )

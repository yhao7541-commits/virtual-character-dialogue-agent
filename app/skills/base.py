"""Base interface for callable agent skills."""

from __future__ import annotations

from abc import ABC, abstractmethod
from inspect import iscoroutinefunction
from typing import Any, ClassVar

from pydantic import BaseModel


class Skill(ABC):
    name: ClassVar[str]
    description: ClassVar[str] = ""
    input_schema: ClassVar[type[BaseModel] | None] = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        name = cls.__dict__.get("name")
        if not isinstance(name, str) or not name.strip():
            raise TypeError("Skill subclasses must declare a non-empty name")

        description = getattr(cls, "description", "")
        if not isinstance(description, str):
            raise TypeError("Skill description must be a string")

        input_schema = getattr(cls, "input_schema", None)
        if input_schema is not None and (
            not isinstance(input_schema, type) or not issubclass(input_schema, BaseModel)
        ):
            raise TypeError("Skill input_schema must be a pydantic BaseModel class")

        run_method = cls.__dict__.get("run")
        if run_method is not None and not iscoroutinefunction(run_method):
            raise TypeError("Skill run() must be async")

    def validate_input(self, input_data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(input_data, dict):
            raise TypeError("Skill input_data must be a dict")

        if self.input_schema is None:
            return dict(input_data)

        return self.input_schema.model_validate(input_data).model_dump()

    @abstractmethod
    async def run(self, input_data: dict[str, Any]) -> dict[str, Any]:
        """Execute the skill with validated input data."""

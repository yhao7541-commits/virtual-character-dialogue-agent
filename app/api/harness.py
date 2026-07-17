"""Harness API endpoints."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.schemas import HarnessRunResult
from harness.runners.run_all import run_all

router = APIRouter()


class HarnessRunRequest(BaseModel):
    suite: str = Field(default="all", min_length=1)


@router.post("/harness/run", response_model=HarnessRunResult)
def run_harness(req: HarnessRunRequest) -> dict:
    report = run_all(req.suite)
    return HarnessRunResult(
        run_id=f"harness_{uuid4().hex}",
        suite_name=req.suite,
        score=report["score"],
        report=report,
        failed_cases=report.get("failed_cases", []),
    ).model_dump()


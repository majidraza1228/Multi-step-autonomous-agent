"""Eval routes: GET /evals/{task_id}/pass_k"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from agent.evals import compute_pass_k, task_exists
from agent.models import EvalResult

router = APIRouter()


@router.get("/evals/{task_id}/pass_k", status_code=200)
async def get_pass_k(
    task_id: str,
    k: Annotated[int, Query(ge=1, le=20)] = 3,
) -> EvalResult:
    if not task_exists(task_id):
        raise HTTPException(status_code=404, detail="task not found")
    return compute_pass_k(task_id, k)

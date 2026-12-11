"""
AC8 — pass^k eval returns required metrics

GET /evals/{task_id}/pass_k?k=N must return 200 with four float keys:
  pass_k, task_success_rate, tool_accuracy, escalation_rate — all present and non-null.

The endpoint consumes pre-seeded fixture samples; no real LLM calls are made.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient

TASK_ID = "retail-001"  # matches the task_id in fixtures/retail_task.json


@pytest.mark.asyncio
async def test_AC8_pass_k_returns_all_four_metrics_non_null(
    async_client: AsyncClient,
) -> None:
    """
    AC8: Given 3 runs of the same tau2-bench task, when GET /evals/{task_id}/pass_k?k=3
    is called, then the response is 200 with keys pass_k, task_success_rate,
    tool_accuracy, and escalation_rate — all present and non-null float values in [0, 1].
    """
    resp = await async_client.get(f"/evals/{TASK_ID}/pass_k", params={"k": 3})
    assert resp.status_code == 200, resp.text
    body = resp.json()

    required_keys = {"pass_k", "task_success_rate", "tool_accuracy", "escalation_rate"}
    missing = required_keys - set(body.keys())
    assert not missing, f"Response missing keys: {missing}. Got: {body}"

    for key in required_keys:
        value = body[key]
        assert value is not None, f"Key '{key}' is null"
        assert isinstance(value, (int, float)), f"Key '{key}' is not a number: {value}"
        assert 0.0 <= float(value) <= 1.0, (
            f"Key '{key}' out of range [0, 1]: {value}"
        )


@pytest.mark.asyncio
async def test_AC8_pass_k_returns_task_id_and_k_in_response(
    async_client: AsyncClient,
) -> None:
    """
    AC8 (shape): The response must also include task_id and k echoed back,
    matching the EvalResult schema.
    """
    resp = await async_client.get(f"/evals/{TASK_ID}/pass_k", params={"k": 3})
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body.get("task_id") == TASK_ID, (
        f"Expected task_id='{TASK_ID}', got '{body.get('task_id')}'"
    )
    assert body.get("k") == 3, f"Expected k=3, got '{body.get('k')}'"


@pytest.mark.asyncio
async def test_AC8_pass_k_unknown_task_returns_404(
    async_client: AsyncClient,
) -> None:
    """
    AC8 (error): GET /evals/nonexistent/pass_k returns 404 with detail='task not found'.
    """
    resp = await async_client.get("/evals/nonexistent-task-id/pass_k", params={"k": 3})
    assert resp.status_code == 404, resp.text
    body = resp.json()
    assert "task not found" in (body.get("detail") or "").lower(), (
        f"Expected 'task not found' in detail, got: {body}"
    )


@pytest.mark.asyncio
async def test_AC8_pass_k_invalid_k_returns_422(
    async_client: AsyncClient,
) -> None:
    """
    AC8 (validation): k must be in [1, 20]; k=0 and k=21 must return 422.
    """
    for bad_k in [0, 21]:
        resp = await async_client.get(
            f"/evals/{TASK_ID}/pass_k", params={"k": bad_k}
        )
        assert resp.status_code == 422, (
            f"Expected 422 for k={bad_k}, got {resp.status_code}: {resp.text}"
        )

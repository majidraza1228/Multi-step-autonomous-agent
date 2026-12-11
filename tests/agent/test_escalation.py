"""
AC6 — Escalation on max-steps exhaustion

Scenario: a task that requires 3 tool calls but max_steps=2.
When the agent reaches the limit, GET /agent/{run_id} must return
status='escalated' and reason='max_steps_exceeded'.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient

# Task that intentionally needs 3 steps; we set max_steps=2 to force escalation.
THREE_STEP_TASK = (
    "Look up order ORD-100, then change the shipping address, then issue a refund."
)


@pytest.mark.asyncio
async def test_AC6_run_escalates_when_max_steps_exceeded(
    async_client: AsyncClient,
) -> None:
    """
    AC6: Given a task that requires more steps than max_steps (max_steps=2 on a 3-step task),
    when the agent reaches the limit:
    - GET /agent/{run_id} returns status='escalated'
    - reason='max_steps_exceeded'
    - no further tool calls appear in steps beyond the limit
    """
    payload = {
        "domain": "retail",
        "task": THREE_STEP_TASK,
        "max_steps": 2,
    }
    post_resp = await async_client.post("/agent/run", json=payload)
    assert post_resp.status_code == 201, post_resp.text
    run_id = post_resp.json()["run_id"]

    get_resp = await async_client.get(f"/agent/{run_id}")
    assert get_resp.status_code == 200, get_resp.text
    body = get_resp.json()

    assert body["status"] == "escalated", (
        f"Expected status='escalated', got '{body['status']}'"
    )
    assert body.get("reason") == "max_steps_exceeded", (
        f"Expected reason='max_steps_exceeded', got '{body.get('reason')}'"
    )

    # Number of tool-call steps must not exceed max_steps
    steps = body.get("steps", [])
    assert len(steps) <= 2, (
        f"Expected at most 2 steps (max_steps=2), got {len(steps)}"
    )

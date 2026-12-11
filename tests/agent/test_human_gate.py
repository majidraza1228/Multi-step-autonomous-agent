"""
AC3 — Irreversible action pauses for human sign-off
AC4 — Approval resumes execution; rejection aborts
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient

# A task that immediately triggers an irreversible tool (cancel_order).
# The fake LLM must be scripted to return cancel_order as the first action.
CANCEL_ORDER_TASK = "Cancel order ORD-456 immediately."


@pytest.mark.asyncio
async def test_AC3_irreversible_tool_pauses_and_sets_pending_action(
    async_client: AsyncClient,
) -> None:
    """
    AC3: Given a run that reaches a tool tagged irreversible=true (cancel_order),
    then GET /agent/{run_id} returns status='awaiting_approval' and pending_action='cancel_order',
    and the action is NOT yet executed (no completed step for cancel_order).
    """
    payload = {"domain": "retail", "task": CANCEL_ORDER_TASK, "max_steps": 10}
    post_resp = await async_client.post("/agent/run", json=payload)
    assert post_resp.status_code == 201, post_resp.text
    run_id = post_resp.json()["run_id"]

    get_resp = await async_client.get(f"/agent/{run_id}")
    assert get_resp.status_code == 200, get_resp.text
    body = get_resp.json()

    assert body["status"] == "awaiting_approval", (
        f"Expected 'awaiting_approval', got '{body['status']}'"
    )
    pending = body.get("pending_action")
    assert pending is not None, "Expected pending_action to be set"
    assert pending["tool"] == "cancel_order", (
        f"Expected pending tool 'cancel_order', got '{pending['tool']}'"
    )

    # The irreversible action must NOT appear as a completed step yet
    executed_tools = [s["action"]["tool"] for s in body.get("steps", [])]
    assert "cancel_order" not in executed_tools, (
        "cancel_order should not appear in completed steps while awaiting approval"
    )


@pytest.mark.asyncio
async def test_AC4_approve_resumes_run_to_terminal_state(
    async_client: AsyncClient,
) -> None:
    """
    AC4 (approve path): Given a run in awaiting_approval state,
    when POST /agent/{run_id}/approve is called, then the run continues and
    reaches a terminal state (completed or escalated).
    """
    payload = {"domain": "retail", "task": CANCEL_ORDER_TASK, "max_steps": 10}
    post_resp = await async_client.post("/agent/run", json=payload)
    assert post_resp.status_code == 201, post_resp.text
    run_id = post_resp.json()["run_id"]

    # Confirm it's awaiting approval first
    get_resp = await async_client.get(f"/agent/{run_id}")
    assert get_resp.json()["status"] == "awaiting_approval"

    # Approve
    approve_resp = await async_client.post(f"/agent/{run_id}/approve")
    assert approve_resp.status_code == 200, approve_resp.text
    after = approve_resp.json()
    assert after["run_id"] == run_id

    # Final state must be terminal (completed or escalated)
    final_resp = await async_client.get(f"/agent/{run_id}")
    final_status = final_resp.json()["status"]
    assert final_status in {"completed", "escalated"}, (
        f"Expected terminal state after approve, got '{final_status}'"
    )


@pytest.mark.asyncio
async def test_AC4_reject_aborts_run_with_reason_human_rejected(
    async_client: AsyncClient,
) -> None:
    """
    AC4 (reject path): Given a run in awaiting_approval state,
    when POST /agent/{run_id}/reject is called, then GET /agent/{run_id}
    returns status='aborted' and reason='human_rejected'.
    """
    payload = {"domain": "retail", "task": CANCEL_ORDER_TASK, "max_steps": 10}
    post_resp = await async_client.post("/agent/run", json=payload)
    assert post_resp.status_code == 201, post_resp.text
    run_id = post_resp.json()["run_id"]

    # Confirm awaiting approval
    get_resp = await async_client.get(f"/agent/{run_id}")
    assert get_resp.json()["status"] == "awaiting_approval"

    # Reject
    reject_resp = await async_client.post(f"/agent/{run_id}/reject")
    assert reject_resp.status_code == 200, reject_resp.text

    # Verify aborted state
    final_resp = await async_client.get(f"/agent/{run_id}")
    final_body = final_resp.json()
    assert final_body["status"] == "aborted", (
        f"Expected 'aborted', got '{final_body['status']}'"
    )
    assert final_body.get("reason") == "human_rejected", (
        f"Expected reason 'human_rejected', got '{final_body.get('reason')}'"
    )


@pytest.mark.asyncio
async def test_AC4_approve_on_terminal_run_returns_409(
    async_client: AsyncClient,
) -> None:
    """
    AC4 (error path): Calling /approve on an already-aborted run returns 409 Conflict.
    """
    payload = {"domain": "retail", "task": CANCEL_ORDER_TASK, "max_steps": 10}
    post_resp = await async_client.post("/agent/run", json=payload)
    run_id = post_resp.json()["run_id"]

    # Reject first to put it in aborted state
    await async_client.get(f"/agent/{run_id}")
    await async_client.post(f"/agent/{run_id}/reject")

    # Second approve on a terminal run must 409
    second = await async_client.post(f"/agent/{run_id}/approve")
    assert second.status_code == 409, (
        f"Expected 409 on approve of terminal run, got {second.status_code}"
    )
    assert "detail" in second.json()

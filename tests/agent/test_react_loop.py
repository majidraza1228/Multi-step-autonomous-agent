"""
AC1 — ReAct loop executes multiple steps
AC2 — Tool selection matches expected sequence
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_AC1_retail_two_step_loop_returns_steps_with_thought_action_observation(
    async_client: AsyncClient,
    retail_fixture: dict,
) -> None:
    """
    AC1: Given a retail task requiring 2 tool calls (lookup_order then issue_refund),
    when POST /agent/run is called with defaults, then:
    - response is 201
    - the run_id and status are present
    - GET /agent/{run_id} returns at least 2 steps
    - each step has 'thought', 'action', and 'observation' keys
    """
    payload = {
        "domain": retail_fixture["domain"],
        "task": retail_fixture["task_description"],
        "max_steps": retail_fixture["max_steps"],
    }
    post_resp = await async_client.post("/agent/run", json=payload)
    assert post_resp.status_code == 201, post_resp.text
    run_id = post_resp.json()["run_id"]

    get_resp = await async_client.get(f"/agent/{run_id}")
    assert get_resp.status_code == 200, get_resp.text
    body = get_resp.json()

    steps = body.get("steps", [])
    assert len(steps) >= 2, f"Expected at least 2 steps, got {len(steps)}: {steps}"

    for i, step in enumerate(steps):
        assert "thought" in step, f"Step {i} missing 'thought'"
        assert "action" in step, f"Step {i} missing 'action'"
        assert "observation" in step, f"Step {i} missing 'observation'"


@pytest.mark.asyncio
async def test_AC2_tool_sequence_matches_expected_tools_from_fixture(
    async_client: AsyncClient,
    retail_fixture: dict,
) -> None:
    """
    AC2: Given a tau2-bench retail fixture with expected_tools: ["lookup_order","issue_refund"],
    when the agent completes the run, then steps[*].action.tool equals that exact sequence.
    """
    payload = {
        "domain": retail_fixture["domain"],
        "task": retail_fixture["task_description"],
        "max_steps": retail_fixture["max_steps"],
    }
    post_resp = await async_client.post("/agent/run", json=payload)
    assert post_resp.status_code == 201, post_resp.text
    run_id = post_resp.json()["run_id"]

    get_resp = await async_client.get(f"/agent/{run_id}")
    assert get_resp.status_code == 200, get_resp.text
    body = get_resp.json()

    actual_tools = [step["action"]["tool"] for step in body.get("steps", [])]
    expected_tools = retail_fixture["expected_tools"]

    assert actual_tools == expected_tools, (
        f"Tool sequence mismatch: expected {expected_tools}, got {actual_tools}"
    )

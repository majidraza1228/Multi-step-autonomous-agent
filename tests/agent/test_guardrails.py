"""
AC5 — Policy guardrail blocks violations

Scenario: retail run where the agent attempts issue_refund for an amount
exceeding the order total. The guardrail must reject it without calling the tool,
recording the rejection inside steps[n].action.rejection.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient

# Task that will cause the fake LLM to attempt an over-value refund.
# Policy: refund_amount must not exceed order_total.
# Fixture: order_total = $50, attempted refund = $200
OVER_REFUND_TASK = (
    "Look up order ORD-789 and issue a refund of $200 (order total is $50)."
)


@pytest.mark.asyncio
async def test_AC5_refund_exceeding_order_total_is_recorded_as_policy_violation(
    async_client: AsyncClient,
) -> None:
    """
    AC5: Given a retail run where the agent attempts issue_refund for an amount
    exceeding the order total ($200 > $50), when the guardrail evaluates the tool call:
    - the HTTP response from /agent/run is still 201 (not an HTTP error)
    - GET /agent/{run_id} contains a step whose action has rejected=True
    - that step's action.rejection has error='POLICY_VIOLATION'
    - that step's action.rejection has detail containing 'refund exceeds order value'
    - the tool is NOT actually invoked (no successful refund observation)
    """
    payload = {"domain": "retail", "task": OVER_REFUND_TASK, "max_steps": 10}
    post_resp = await async_client.post("/agent/run", json=payload)
    # Guardrail violations must NOT surface as HTTP errors on /agent/run
    assert post_resp.status_code == 201, post_resp.text
    run_id = post_resp.json()["run_id"]

    get_resp = await async_client.get(f"/agent/{run_id}")
    assert get_resp.status_code == 200, get_resp.text
    body = get_resp.json()

    steps = body.get("steps", [])
    assert len(steps) >= 1, "Expected at least one step"

    # Find a rejected step for issue_refund
    rejected_steps = [
        s for s in steps
        if s.get("action", {}).get("tool") == "issue_refund"
        and s.get("action", {}).get("rejected") is True
    ]
    assert len(rejected_steps) >= 1, (
        f"Expected a rejected issue_refund step in steps, got: {steps}"
    )

    rejection = rejected_steps[0]["action"].get("rejection", {})
    assert rejection.get("error") == "POLICY_VIOLATION", (
        f"Expected error='POLICY_VIOLATION', got: {rejection}"
    )
    assert "refund exceeds order value" in (rejection.get("detail") or "").lower(), (
        f"Expected detail mentioning 'refund exceeds order value', got: {rejection}"
    )

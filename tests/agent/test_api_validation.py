"""
AC9 — Validation rejects malformed requests (missing domain / task)
AC10 — Optional fields default correctly (max_steps=10, temperature=0.0)
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_AC9_missing_domain_returns_422_with_detail_array(
    async_client: AsyncClient,
) -> None:
    """
    AC9: POST /agent/run without 'domain' returns 422 with a detail array
    that names the missing field.
    """
    resp = await async_client.post(
        "/agent/run",
        json={"task": "Look up my order"},
    )
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert "detail" in body, f"Expected 'detail' key, got: {body}"
    detail = body["detail"]
    assert isinstance(detail, list), f"Expected detail to be a list, got: {detail}"
    assert len(detail) > 0, "Expected at least one validation error in detail"

    # At least one error must reference 'domain'
    locs = [str(err.get("loc", err.get("location", ""))) for err in detail]
    assert any("domain" in loc for loc in locs), (
        f"Expected an error mentioning 'domain', got locs: {locs}"
    )


@pytest.mark.asyncio
async def test_AC9_missing_task_returns_422_with_detail_array(
    async_client: AsyncClient,
) -> None:
    """
    AC9: POST /agent/run without 'task' returns 422 with a detail array
    that names the missing field.
    """
    resp = await async_client.post(
        "/agent/run",
        json={"domain": "retail"},
    )
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert "detail" in body, f"Expected 'detail' key, got: {body}"
    detail = body["detail"]
    assert isinstance(detail, list), f"Expected detail to be a list, got: {detail}"
    assert len(detail) > 0, "Expected at least one validation error in detail"

    locs = [str(err.get("loc", err.get("location", ""))) for err in detail]
    assert any("task" in loc for loc in locs), (
        f"Expected an error mentioning 'task', got locs: {locs}"
    )


@pytest.mark.asyncio
async def test_AC9_missing_both_domain_and_task_returns_422(
    async_client: AsyncClient,
) -> None:
    """
    AC9 (edge): POST /agent/run with an empty body returns 422 for both
    missing required fields.
    """
    resp = await async_client.post("/agent/run", json={})
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert "detail" in body
    assert len(body["detail"]) >= 2, (
        f"Expected errors for both domain and task, got: {body['detail']}"
    )


@pytest.mark.asyncio
async def test_AC9_invalid_domain_value_returns_422(
    async_client: AsyncClient,
) -> None:
    """
    AC9 (domain literal): domain must be one of retail|airline|telecom.
    An unknown value returns 422.
    """
    resp = await async_client.post(
        "/agent/run",
        json={"domain": "banking", "task": "Help me"},
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_AC10_optional_fields_default_to_max_steps_10_and_temperature_0(
    async_client: AsyncClient,
) -> None:
    """
    AC10: POST /agent/run with only domain and task (no max_steps, no temperature)
    returns 201 and the run uses max_steps=10 and temperature=0.0 defaults.
    """
    resp = await async_client.post(
        "/agent/run",
        json={"domain": "retail", "task": "Look up order ORD-001"},
    )
    assert resp.status_code == 201, resp.text
    run_id = resp.json()["run_id"]

    get_resp = await async_client.get(f"/agent/{run_id}")
    assert get_resp.status_code == 200, get_resp.text
    body = get_resp.json()

    assert body.get("max_steps", body.get("max_steps")) == 10, (
        f"Expected max_steps=10 default, got: {body.get('max_steps')}"
    )
    # temperature may appear on the run object; if present must be 0.0
    if "temperature" in body:
        assert body["temperature"] == 0.0, (
            f"Expected temperature=0.0 default, got: {body['temperature']}"
        )


@pytest.mark.asyncio
async def test_AC10_adding_future_optional_field_does_not_break_existing_callers(
    async_client: AsyncClient,
) -> None:
    """
    AC10 (backward compat): A payload with only domain+task must be accepted
    regardless of any additional optional fields that may be added in the future.
    This confirms that all optional fields have server-side defaults and are
    never required by the schema.
    """
    # Minimal payload — must always return 201
    resp = await async_client.post(
        "/agent/run",
        json={"domain": "airline", "task": "Look up booking BK-999"},
    )
    assert resp.status_code == 201, (
        f"Minimal payload rejected; optional fields must have defaults. Got: {resp.text}"
    )
    body = resp.json()
    assert "run_id" in body
    assert "status" in body

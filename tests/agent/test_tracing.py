"""
AC7 — Arize span is emitted for each run

Verifies that at least one span with the required attributes (run_id, domain,
step_count, outcome) is posted to the mock Arize sink before the response returns.

The mock sink is wired via the ARIZE_SINK_URL env var override that the agent's
tracing module must respect.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tests.agent.fakes.mock_arize_sink import MockArizeSink

FIXTURE_DIR = Path(__file__).parent / "fixtures"


@pytest_asyncio.fixture()
async def traced_client(
    monkeypatch: pytest.MonkeyPatch,
    arize_sink: MockArizeSink,
) -> AsyncGenerator[tuple[AsyncClient, MockArizeSink], None]:
    """
    Builds the app with a mock Arize sink wired via env override.
    Returns (client, sink) so tests can inspect captured spans.
    """
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("ARIZE_API_KEY", "test-arize-key")
    monkeypatch.setenv("ARIZE_SPACE_ID", "test-space")
    monkeypatch.setenv("ENABLE_TEMPORAL", "false")
    # The agent's tracing module must POST spans to this URL in tests
    monkeypatch.setenv("ARIZE_SINK_URL", "mock://arize-sink")

    from agent.main import build_app  # noqa: PLC0415

    app = build_app()

    # Inject the mock sink into the app so it captures span posts
    # (the builder wires this via app.state.arize_sink or a dependency override)
    if hasattr(app, "state"):
        app.state.arize_sink = arize_sink

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, arize_sink


@pytest.mark.asyncio
async def test_AC7_arize_span_emitted_with_required_attributes_on_completion(
    traced_client: tuple[AsyncClient, MockArizeSink],
) -> None:
    """
    AC7: Given a completed run, when the Arize exporter is configured with a mock
    HTTP sink, then at least one span with run_id, domain, step_count, and outcome
    attributes is posted to the sink before the response returns.
    """
    client, sink = traced_client
    fixture = json.loads((FIXTURE_DIR / "retail_task.json").read_text())

    payload = {
        "domain": fixture["domain"],
        "task": fixture["task_description"],
        "max_steps": fixture["max_steps"],
    }
    post_resp = await client.post("/agent/run", json=payload)
    assert post_resp.status_code == 201, post_resp.text
    run_id = post_resp.json()["run_id"]

    # Wait for the run to reach a terminal state
    get_resp = await client.get(f"/agent/{run_id}")
    body = get_resp.json()
    assert body["status"] in {"completed", "escalated", "aborted"}, (
        f"Run not terminal: {body['status']}"
    )

    # Assert the span was captured
    assert len(sink.spans) >= 1, "Expected at least one Arize span to be emitted"

    span = sink.spans[-1]
    attrs = span.get("attributes", span)
    assert "run_id" in attrs, f"Span missing 'run_id': {attrs}"
    assert "domain" in attrs, f"Span missing 'domain': {attrs}"
    assert "step_count" in attrs, f"Span missing 'step_count': {attrs}"
    assert "outcome" in attrs, f"Span missing 'outcome': {attrs}"
    assert str(attrs["run_id"]) == run_id, (
        f"Span run_id mismatch: expected {run_id}, got {attrs['run_id']}"
    )
    assert attrs["domain"] == fixture["domain"]

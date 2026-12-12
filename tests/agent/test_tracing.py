"""
AC7 — Arize span is emitted for each run

Verifies that at least one span with the required attributes (run_id, domain,
step_count, outcome) is posted to the mock Arize sink before the response returns.

The mock sink is wired via the ARIZE_SINK_URL env var override that the agent's
tracing module must respect.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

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
    monkeypatch.setenv("ARIZE_ENABLED", "false")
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


@pytest.mark.asyncio
async def test_rejected_run_emits_trace(
    traced_client: tuple[AsyncClient, MockArizeSink],
) -> None:
    client, sink = traced_client
    response = await client.post(
        "/agent/run", json={"domain": "retail", "task": "Cancel order ORD-456"}
    )
    run_id = response.json()["run_id"]
    response = await client.post(f"/agent/{run_id}/reject")
    assert response.json()["status"] == "aborted"
    assert sink.spans[-1]["attributes"]["outcome"] == "aborted"
    assert sink.spans[-1]["attributes"]["run_id"] == run_id


def test_otlp_export_and_shutdown_flush(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[tuple[str, dict[str, str], bytes]] = []

    class Collector(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers["Content-Length"])
            requests.append((self.path, dict(self.headers), self.rfile.read(length)))
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Collector)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        monkeypatch.setenv("ARIZE_ENABLED", "true")
        monkeypatch.setenv("ARIZE_API_KEY", "fake-api-key")
        monkeypatch.setenv("ARIZE_SPACE_ID", "fake-space-id")
        monkeypatch.setenv("ARIZE_PROJECT_NAME", "test-project")
        monkeypatch.setenv("ARIZE_COLLECTOR_ENDPOINT", f"http://127.0.0.1:{server.server_port}/v1/traces")
        monkeypatch.delenv("ARIZE_SINK_URL", raising=False)

        from agent.main import build_app

        with TestClient(build_app()) as client:
            completed = client.post(
                "/agent/run", json={"domain": "retail", "task": "Look up order ORD-123"}
            ).json()
            approved = client.post(
                "/agent/run", json={"domain": "retail", "task": "Cancel order ORD-456"}
            ).json()
            assert approved["status"] == "awaiting_approval"
            assert client.post(f"/agent/{approved['run_id']}/approve").json()["status"] == "completed"
            rejected = client.post(
                "/agent/run", json={"domain": "retail", "task": "Cancel order ORD-456"}
            ).json()
            assert client.post(f"/agent/{rejected['run_id']}/reject").json()["status"] == "aborted"

        spans = {}
        for path, headers, body in requests:
            assert path == "/v1/traces"
            assert headers["authorization"] == "fake-api-key"
            assert headers["arize-space-id"] == "fake-space-id"
            batch = ExportTraceServiceRequest.FromString(body)
            for resource_span in batch.resource_spans:
                resource = {a.key: a.value.string_value for a in resource_span.resource.attributes}
                assert resource["openinference.project.name"] == "test-project"
                for scope_span in resource_span.scope_spans:
                    for span in scope_span.spans:
                        attrs = {a.key: a.value for a in span.attributes}
                        spans[attrs["run_id"].string_value] = (
                            span.name,
                            attrs["domain"].string_value,
                            attrs["step_count"].int_value,
                            attrs["outcome"].string_value,
                            attrs["openinference.span.kind"].string_value,
                        )

        assert spans == {
            completed["run_id"]: ("agent.run", "retail", 2, "completed", "AGENT"),
            approved["run_id"]: ("agent.run", "retail", 1, "completed", "AGENT"),
            rejected["run_id"]: ("agent.run", "retail", 0, "aborted", "AGENT"),
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_enabled_tracing_requires_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    from agent.tracing import configure_tracing

    monkeypatch.setenv("ARIZE_ENABLED", "true")
    monkeypatch.delenv("ARIZE_SINK_URL", raising=False)
    monkeypatch.delenv("ARIZE_API_KEY", raising=False)
    monkeypatch.setenv("ARIZE_SPACE_ID", "fake-space-id")
    with pytest.raises(ValueError, match="ARIZE_API_KEY and ARIZE_SPACE_ID"):
        configure_tracing()

"""Export terminal run summaries to Arize AX or a mock sink."""
from __future__ import annotations

import logging
import os
from typing import Any, Optional

from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Status, StatusCode

logger = logging.getLogger(__name__)


def configure_tracing() -> Optional[TracerProvider]:
    """Create an app-local provider when Arize export is explicitly enabled."""
    enabled = os.environ.get("ARIZE_ENABLED", "false").strip().lower()
    if enabled not in ("true", "false"):
        raise ValueError("ARIZE_ENABLED must be true or false")
    if enabled == "false":
        return None
    if os.environ.get("ARIZE_SINK_URL") == "mock://arize-sink":
        logger.warning("Arize export is enabled but the mock sink is configured")
        return None

    api_key = os.environ.get("ARIZE_API_KEY", "").strip()
    space_id = os.environ.get("ARIZE_SPACE_ID", "").strip()
    if not api_key or not space_id:
        raise ValueError("ARIZE_API_KEY and ARIZE_SPACE_ID are required when ARIZE_ENABLED=true")

    project = os.environ.get("ARIZE_PROJECT_NAME", "multi-step-autonomous-agent").strip()
    if not project:
        raise ValueError("ARIZE_PROJECT_NAME must not be empty")
    endpoint = os.environ.get("ARIZE_COLLECTOR_ENDPOINT", "https://otlp.arize.com/v1/traces").strip()
    if not endpoint:
        raise ValueError("ARIZE_COLLECTOR_ENDPOINT must not be empty")

    provider = TracerProvider(
        resource=Resource.create({
            "service.name": "agent-service",
            "openinference.project.name": project,
        })
    )
    exporter = OTLPSpanExporter(
        endpoint=endpoint,
        headers={"authorization": api_key, "arize-space-id": space_id},
        timeout=5,
    )
    provider.add_span_processor(BatchSpanProcessor(exporter))
    logger.info("Arize trace export enabled for project %s", project)
    return provider


def emit_run_span(
    run_id: str,
    domain: str,
    step_count: int,
    outcome: str,
    app: Optional[Any] = None,
) -> None:
    """Emit a summary span when a run reaches a terminal state."""
    span_data = {
        "attributes": {
            "run_id": run_id,
            "domain": domain,
            "step_count": step_count,
            "outcome": outcome,
        }
    }

    sink_url = os.environ.get("ARIZE_SINK_URL", "")

    if sink_url == "mock://arize-sink":
        if app is not None and hasattr(app, "state") and hasattr(app.state, "arize_sink"):
            app.state.arize_sink.receive(span_data)
        else:
            logger.warning("Mock Arize sink is configured but not attached to the app")
        return

    provider = getattr(app.state, "tracer_provider", None) if app is not None else None
    if provider is not None:
        tracer = provider.get_tracer("agent-service")
        with tracer.start_as_current_span("agent.run") as span:
            span.set_attributes({**span_data["attributes"], "openinference.span.kind": "AGENT"})
            span.set_status(Status(StatusCode.OK))

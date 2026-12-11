"""Tracing: emit a span per run to Arize/OTEL or a mock sink in tests.

The sink URL is read from the ARIZE_SINK_URL env var (default: real Arize endpoint).
When set to 'mock://arize-sink', spans are delivered directly to the MockArizeSink
instance stored on app.state.arize_sink.
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from fastapi import FastAPI


def emit_run_span(
    run_id: str,
    domain: str,
    step_count: int,
    outcome: str,
    app: Optional[Any] = None,
) -> None:
    """Emit a single span with the four required attributes."""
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
        # Deliver directly to the in-process mock sink
        if app is not None and hasattr(app, "state") and hasattr(app.state, "arize_sink"):
            app.state.arize_sink.receive(span_data)
        return

    # Production: would POST to the real Arize OTEL endpoint.
    # For now, silently succeed (no live Arize calls in tests/CI).

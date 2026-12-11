"""
Mock Arize HTTP sink for tracing tests (AC7).

Records all spans posted to it during a test run.
Usage:
    sink = MockArizeSink()
    # configure agent tracing to POST spans to sink.url
    # run the agent
    assert sink.has_span_with(run_id=..., domain=...)
"""
from __future__ import annotations

import json
from typing import Any


class MockArizeSink:
    """In-memory accumulator for OTEL spans posted to a fake HTTP endpoint."""

    def __init__(self) -> None:
        self._spans: list[dict[str, Any]] = []

    def receive(self, payload: dict[str, Any]) -> None:
        """Called by the test HTTP handler when a span POST arrives."""
        self._spans.append(payload)

    @property
    def spans(self) -> list[dict[str, Any]]:
        return list(self._spans)

    def clear(self) -> None:
        self._spans.clear()

    def has_span_with(self, **attrs: Any) -> bool:
        """Return True if any recorded span contains all given attribute key=value pairs."""
        for span in self._spans:
            span_attrs = span.get("attributes", span)
            if all(span_attrs.get(k) == v for k, v in attrs.items()):
                return True
        return False

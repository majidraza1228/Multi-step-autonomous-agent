"""
Deterministic scripted LLM for tests.

Usage:
    llm = FakeLLM(scripted_steps=[
        {"thought": "...", "action": {"tool": "lookup_order", "args": {...}, "irreversible": False}},
        {"thought": "...", "action": {"tool": "issue_refund", "args": {...}, "irreversible": True}},
    ])
    thought, action = await llm.next_step(state)

The FakeLLM replaces the real LLM in tests so no ANTHROPIC_API_KEY is required.
It pops steps in order; raises StopIteration when the script is exhausted.
"""
from __future__ import annotations

from typing import Any


class FakeLLM:
    """Scripted LLM: returns pre-recorded (thought, action_dict) pairs in order."""

    def __init__(self, scripted_steps: list[dict[str, Any]]) -> None:
        self._steps = list(scripted_steps)
        self._index = 0

    async def next_step(self, state: Any) -> tuple[str, dict[str, Any]]:
        if self._index >= len(self._steps):
            raise StopIteration("FakeLLM script exhausted")
        step = self._steps[self._index]
        self._index += 1
        return step["thought"], step["action"]

    def reset(self) -> None:
        self._index = 0

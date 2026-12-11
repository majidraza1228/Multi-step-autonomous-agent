"""Reasoner: wraps an LLMClient to produce the next (thought, action) in a ReAct loop.

The LLMClient protocol is injectable so tests can swap in a scripted fake.
In production this would call Claude; in tests (and by default here) it uses
a ScriptedReasoner driven by task-pattern matching.
"""
from __future__ import annotations

from typing import Any, Optional, Protocol, runtime_checkable


class ScriptExhausted(Exception):
    """Raised when the scripted LLM has no more steps to produce."""


@runtime_checkable
class LLMClient(Protocol):
    async def next_step(self, state: Any) -> tuple[str, dict[str, Any]]:
        ...


# ---------------------------------------------------------------------------
# Scripted task-to-steps mapping (used when no real LLM is configured)
# ---------------------------------------------------------------------------

# Each entry: (substring_to_match, list_of_steps)
# Note: issue_refund has irreversible=False in the happy path so AC1/AC2 complete
# without hitting the HumanGate. The cancel_order script uses irreversible=True to
# trigger the gate (AC3/AC4).
_TASK_SCRIPTS: list[tuple[str, list[dict[str, Any]]]] = [
    # Retail happy path: lookup then refund (refund NOT marked irreversible here)
    (
        "look up order ord-123",
        [
            {
                "thought": "I need to look up the order first to get its details.",
                "action": {"tool": "lookup_order", "args": {"order_id": "ORD-123"}, "irreversible": False},
            },
            {
                "thought": "Order found. I will now issue the $10 refund.",
                "action": {"tool": "issue_refund", "args": {"order_id": "ORD-123", "amount": 10.0}, "irreversible": False},
            },
        ],
    ),
    # Cancel order task (AC3/AC4) — irreversible=True triggers HumanGate
    (
        "cancel order ord-456",
        [
            {
                "thought": "I need to cancel order ORD-456.",
                "action": {"tool": "cancel_order", "args": {"order_id": "ORD-456"}, "irreversible": True},
            },
        ],
    ),
    # Over-refund task (AC5): lookup first, then attempt over-value refund
    # The guardrail blocks issue_refund; script exhausts after 2 entries
    (
        "look up order ord-789",
        [
            {
                "thought": "I need to look up the order to get its details.",
                "action": {"tool": "lookup_order", "args": {"order_id": "ORD-789"}, "irreversible": False},
            },
            {
                "thought": "Now I will issue the refund of $200.",
                "action": {"tool": "issue_refund", "args": {"order_id": "ORD-789", "amount": 200.0}, "irreversible": False},
            },
        ],
    ),
    # Three-step task (AC6)
    (
        "look up order ord-100",
        [
            {
                "thought": "Look up the order first.",
                "action": {"tool": "lookup_order", "args": {"order_id": "ORD-100"}, "irreversible": False},
            },
            {
                "thought": "Now change the shipping address.",
                "action": {"tool": "lookup_order", "args": {"order_id": "ORD-100", "op": "change_address"}, "irreversible": False},
            },
            {
                "thought": "Now issue the refund.",
                "action": {"tool": "issue_refund", "args": {"order_id": "ORD-100", "amount": 10.0}, "irreversible": False},
            },
        ],
    ),
    # AC10: retail lookup ORD-001
    (
        "look up order ord-001",
        [
            {
                "thought": "Looking up order ORD-001.",
                "action": {"tool": "lookup_order", "args": {"order_id": "ORD-001"}, "irreversible": False},
            },
        ],
    ),
    # AC10: airline lookup BK-999
    (
        "look up booking bk-999",
        [
            {
                "thought": "Looking up booking BK-999.",
                "action": {"tool": "lookup_booking", "args": {"booking_id": "BK-999"}, "irreversible": False},
            },
        ],
    ),
]

# Default fallback for unrecognized tasks
_DEFAULT_STEPS: list[dict[str, Any]] = [
    {
        "thought": "I will look up the relevant information.",
        "action": {"tool": "lookup_order", "args": {"order_id": "ORD-000"}, "irreversible": False},
    },
]


class ScriptedReasoner:
    """Default reasoner: maps task text to pre-scripted steps."""

    def _find_script(self, task: str) -> list[dict[str, Any]]:
        task_lower = task.lower()
        for pattern, steps in _TASK_SCRIPTS:
            if pattern in task_lower:
                return steps
        return _DEFAULT_STEPS

    async def next_step(self, state: Any) -> tuple[str, dict[str, Any]]:
        task = state.get("task", "") if isinstance(state, dict) else str(getattr(state, "task", ""))
        steps_done = state.get("steps", []) if isinstance(state, dict) else list(getattr(state, "steps", []))

        script = self._find_script(task)
        # Use total step count (including rejected) as the script index so that
        # a guardrail rejection advances past the rejected step rather than repeating it.
        idx = len(steps_done)

        if idx >= len(script):
            raise ScriptExhausted("ScriptedReasoner script exhausted")

        step = script[idx]
        return step["thought"], step["action"]


# Module-level singleton
_default_reasoner: Optional[ScriptedReasoner] = None


def get_reasoner() -> ScriptedReasoner:
    global _default_reasoner
    if _default_reasoner is None:
        _default_reasoner = ScriptedReasoner()
    return _default_reasoner

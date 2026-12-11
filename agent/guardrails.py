"""Policy guardrail registry with per-domain rules."""
from __future__ import annotations

from typing import Any, Optional


def _get_order_total_from_steps(steps: list[Any]) -> Optional[float]:
    """Extract order total from a previous lookup_order observation."""
    for step in reversed(steps):
        action = step.get("action") if isinstance(step, dict) else getattr(step, "action", None)
        if action is None:
            continue
        tool = action.get("tool") if isinstance(action, dict) else getattr(action, "tool", None)
        if tool == "lookup_order":
            obs = step.get("observation") if isinstance(step, dict) else getattr(step, "observation", None)
            if obs is None:
                continue
            if isinstance(obs, dict):
                data = obs.get("data", obs)
                if isinstance(data, dict) and "total" in data:
                    return float(data["total"])
            else:
                data = getattr(obs, "data", None)
                if data and isinstance(data, dict) and "total" in data:
                    return float(data["total"])
    return None


def evaluate_guardrail(
    domain: str,
    tool: str,
    args: dict[str, Any],
    steps: list[Any],
) -> Optional[dict[str, str]]:
    """
    Evaluate policy rules for the given (domain, tool) pair.
    Returns a rejection dict {"error": "POLICY_VIOLATION", "detail": "..."} or None if ok.
    """
    if domain == "retail" and tool == "issue_refund":
        refund_amount = float(args.get("amount", 0.0))
        order_total = _get_order_total_from_steps(steps)
        if order_total is not None and refund_amount > order_total:
            return {
                "error": "POLICY_VIOLATION",
                "detail": f"refund exceeds order value (attempted ${refund_amount:.2f}, order total ${order_total:.2f})",
            }
    return None

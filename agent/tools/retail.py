"""Retail domain tools: lookup_order, cancel_order (irreversible), issue_refund (irreversible)."""
from __future__ import annotations

from typing import Any


class LookupOrderTool:
    name = "lookup_order"
    irreversible = False

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        order_id = args.get("order_id", "unknown")
        # Return a fake order with the order_id; total depends on id
        totals = {
            "ORD-123": 50.0,
            "ORD-456": 100.0,
            "ORD-789": 50.0,
            "ORD-100": 75.0,
            "ORD-001": 30.0,
        }
        total = totals.get(order_id, 99.0)
        return {"order_id": order_id, "total": total, "status": "delivered"}


class CancelOrderTool:
    name = "cancel_order"
    irreversible = True

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        order_id = args.get("order_id", "unknown")
        return {"order_id": order_id, "cancelled": True}


class IssueRefundTool:
    name = "issue_refund"
    irreversible = True

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        order_id = args.get("order_id", "unknown")
        amount = args.get("amount", 0.0)
        return {"refund_id": "REF-001", "order_id": order_id, "amount": amount}


RETAIL_TOOLS: dict[str, Any] = {
    "lookup_order": LookupOrderTool(),
    "cancel_order": CancelOrderTool(),
    "issue_refund": IssueRefundTool(),
}

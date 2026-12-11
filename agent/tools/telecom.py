"""Telecom domain tools."""
from __future__ import annotations

from typing import Any


class LookupAccountTool:
    name = "lookup_account"
    irreversible = False

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        account_id = args.get("account_id", "unknown")
        return {"account_id": account_id, "balance": 150.0, "plan": "premium"}


class AdjustPlanTool:
    name = "adjust_plan"
    irreversible = False

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        account_id = args.get("account_id", "unknown")
        new_plan = args.get("plan", "basic")
        return {"account_id": account_id, "new_plan": new_plan}


class WaiveFeeTool:
    name = "waive_fee"
    irreversible = True

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        account_id = args.get("account_id", "unknown")
        amount = args.get("amount", 0.0)
        return {"account_id": account_id, "waived_amount": amount}


TELECOM_TOOLS: dict[str, Any] = {
    "lookup_account": LookupAccountTool(),
    "adjust_plan": AdjustPlanTool(),
    "waive_fee": WaiveFeeTool(),
}

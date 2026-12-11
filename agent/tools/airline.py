"""Airline domain tools."""
from __future__ import annotations

from typing import Any


class LookupBookingTool:
    name = "lookup_booking"
    irreversible = False

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        booking_id = args.get("booking_id", "unknown")
        return {"booking_id": booking_id, "status": "confirmed", "seat": "14A"}


class ChangeSeatTool:
    name = "change_seat"
    irreversible = False

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        booking_id = args.get("booking_id", "unknown")
        seat = args.get("seat", "15B")
        return {"booking_id": booking_id, "new_seat": seat}


class CancelFlightTool:
    name = "cancel_flight"
    irreversible = True

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        booking_id = args.get("booking_id", "unknown")
        return {"booking_id": booking_id, "cancelled": True}


AIRLINE_TOOLS: dict[str, Any] = {
    "lookup_booking": LookupBookingTool(),
    "change_seat": ChangeSeatTool(),
    "cancel_flight": CancelFlightTool(),
}

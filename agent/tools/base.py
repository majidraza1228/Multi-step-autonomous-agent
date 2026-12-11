"""Base protocol for agent tools."""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class Tool(Protocol):
    name: str
    irreversible: bool

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        ...

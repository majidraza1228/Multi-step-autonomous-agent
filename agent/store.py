"""In-process RunStore backed by a module-level dict. Thread-safe via asyncio.Lock."""
from __future__ import annotations

import asyncio
from typing import Optional
from uuid import UUID

from agent.models import Action, AgentRun, RunStatus, Step


class RunStore:
    def __init__(self) -> None:
        self._runs: dict[str, AgentRun] = {}
        self._lock = asyncio.Lock()

    async def create(self, run: AgentRun) -> None:
        async with self._lock:
            self._runs[str(run.run_id)] = run

    async def get(self, run_id: str) -> Optional[AgentRun]:
        async with self._lock:
            return self._runs.get(run_id)

    async def set_status(
        self,
        run_id: str,
        status: RunStatus,
        reason: Optional[str] = None,
        outcome: Optional[str] = None,
    ) -> None:
        async with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return
            run.status = status
            if reason is not None:
                run.reason = reason
            if outcome is not None:
                run.outcome = outcome

    async def append_step(self, run_id: str, step: Step) -> None:
        async with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return
            run.steps.append(step)

    async def set_pending(self, run_id: str, action: Action) -> None:
        async with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return
            run.pending_action = action
            run.status = "awaiting_approval"

    async def clear_pending(self, run_id: str) -> None:
        async with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return
            run.pending_action = None


# Module-level singleton used by the app
_store: Optional[RunStore] = None


def get_store() -> RunStore:
    global _store
    if _store is None:
        _store = RunStore()
    return _store


def reset_store() -> None:
    """For testing: reset the singleton."""
    global _store
    _store = None

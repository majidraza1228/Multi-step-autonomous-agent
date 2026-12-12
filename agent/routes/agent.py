"""Agent routes: POST /agent/run, GET /agent/{run_id}, approve, reject."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from langgraph.types import Command

from agent.graph import build_graph
from agent.models import (
    Action,
    AgentRun,
    AgentRunDetail,
    AgentRunRequest,
    AgentRunResponse,
    RejectRequest,
    Step,
)
from agent.store import get_store
from agent.tracing import emit_run_span

router = APIRouter()


def _state_to_steps(state_steps: list[dict[str, Any]]) -> list[Step]:
    result = []
    for s in state_steps:
        action_dict = s.get("action", {})
        action = Action(
            tool=action_dict.get("tool", ""),
            args=action_dict.get("args", {}),
            irreversible=action_dict.get("irreversible", False),
            rejected=action_dict.get("rejected", False),
            rejection=action_dict.get("rejection"),
        )
        result.append(Step(thought=s.get("thought", ""), action=action, observation=s.get("observation", {})))
    return result


def _sync_state_to_run(run: AgentRun, final_state: dict[str, Any]) -> None:
    """Update the run Pydantic model from the graph's final state."""
    run.steps = _state_to_steps(final_state.get("steps", []))
    run.status = final_state.get("status", run.status)  # type: ignore[assignment]
    run.outcome = final_state.get("outcome") or run.outcome
    run.reason = final_state.get("reason") or run.reason

    # Handle interruption: if graph returned __interrupt__, set awaiting_approval
    if "__interrupt__" in final_state:
        interrupts = final_state["__interrupt__"]
        if interrupts:
            first = interrupts[0]
            interrupt_val = first.value if hasattr(first, "value") else first
            if isinstance(interrupt_val, dict) and "pending_action" in interrupt_val:
                pending = interrupt_val["pending_action"]
                run.pending_action = Action(
                    tool=pending.get("tool", ""),
                    args=pending.get("args", {}),
                    irreversible=pending.get("irreversible", True),
                )
                run.status = "awaiting_approval"


@router.post("/agent/run", status_code=201)
async def create_run(request: Request, body: AgentRunRequest) -> AgentRunResponse:
    store = get_store()
    run_id = uuid.uuid4()

    run = AgentRun(
        run_id=run_id,
        domain=body.domain,
        task=body.task,
        max_steps=body.max_steps,
        temperature=body.temperature,
    )
    await store.create(run)

    # Build initial graph state
    initial_state = {
        "run_id": str(run_id),
        "domain": body.domain,
        "task": body.task,
        "max_steps": body.max_steps,
        "temperature": body.temperature,
        "steps": [],
        "status": "running",
        "outcome": None,
        "reason": None,
        "current_thought": None,
        "current_action": None,
    }

    graph = build_graph()
    config = {"configurable": {"thread_id": str(run_id)}}

    final_state = await graph.ainvoke(initial_state, config)

    # Sync graph state back to store
    _sync_state_to_run(run, final_state)

    # Emit tracing span if terminal
    if run.status in ("completed", "escalated", "aborted"):
        emit_run_span(
            run_id=str(run_id),
            domain=body.domain,
            step_count=len(run.steps),
            outcome=run.status,
            app=request.app,
        )

    return AgentRunResponse(run_id=str(run_id), status=run.status)


@router.get("/agent/{run_id}", status_code=200)
async def get_run(run_id: str) -> AgentRunDetail:
    store = get_store()
    run = await store.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")

    return AgentRunDetail(
        run_id=str(run.run_id),
        status=run.status,
        domain=run.domain,
        task=run.task,
        max_steps=run.max_steps,
        temperature=run.temperature,
        steps=run.steps,
        pending_action=run.pending_action,
        outcome=run.outcome,
        reason=run.reason,
    )


@router.post("/agent/{run_id}/approve", status_code=200)
async def approve_run(run_id: str, request: Request) -> dict[str, Any]:
    store = get_store()
    run = await store.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    if run.status != "awaiting_approval":
        raise HTTPException(status_code=409, detail="run not awaiting approval")

    run.status = "running"
    run.pending_action = None

    graph = build_graph()
    config = {"configurable": {"thread_id": run_id}}
    final_state = await graph.ainvoke(Command(resume="approve"), config)

    _sync_state_to_run(run, final_state)

    # Emit tracing span if now terminal
    if run.status in ("completed", "escalated", "aborted"):
        emit_run_span(
            run_id=run_id,
            domain=run.domain,
            step_count=len(run.steps),
            outcome=run.status,
            app=request.app,
        )

    return {"run_id": run_id, "status": run.status}


@router.post("/agent/{run_id}/reject", status_code=200)
async def reject_run(run_id: str, request: Request, body: RejectRequest = RejectRequest()) -> dict[str, Any]:
    store = get_store()
    run = await store.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    if run.status != "awaiting_approval":
        raise HTTPException(status_code=409, detail="run not awaiting approval")

    run.status = "running"
    run.pending_action = None

    graph = build_graph()
    config = {"configurable": {"thread_id": run_id}}
    final_state = await graph.ainvoke(Command(resume="reject"), config)

    _sync_state_to_run(run, final_state)

    # Ensure aborted status and reason
    if run.status not in ("completed", "escalated", "aborted"):
        run.status = "aborted"
    run.reason = run.reason or body.reason or "human_rejected"

    emit_run_span(
        run_id=run_id,
        domain=run.domain,
        step_count=len(run.steps),
        outcome=run.status,
        app=request.app,
    )

    return {"run_id": run_id, "status": run.status}

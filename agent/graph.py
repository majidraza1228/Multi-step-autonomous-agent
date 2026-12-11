"""LangGraph StateGraph for the ReAct agent loop.

Nodes: Reasoner -> GuardrailChecker -> HumanGate -> ToolCaller -> (loop|Escalator|END)

Uses InMemorySaver so the HumanGate can interrupt and be resumed via /approve or /reject.
"""
from __future__ import annotations

from typing import Any, Optional, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command, interrupt

from agent.guardrails import evaluate_guardrail
from agent.reasoner import ScriptExhausted, get_reasoner


class GraphState(TypedDict):
    run_id: str
    domain: str
    task: str
    max_steps: int
    temperature: float
    steps: list[dict[str, Any]]
    status: str
    outcome: Optional[str]
    reason: Optional[str]
    # scratch fields
    current_thought: Optional[str]
    current_action: Optional[dict[str, Any]]


# ---------------------------------------------------------------------------
# Node: Reasoner
# ---------------------------------------------------------------------------

async def reasoner_node(state: GraphState) -> dict[str, Any]:
    """Get next thought + action from the LLM."""
    reasoner = get_reasoner()
    try:
        thought, action_dict = await reasoner.next_step(state)
    except ScriptExhausted:
        return {
            "status": "completed",
            "outcome": "Task completed successfully.",
            "current_thought": None,
            "current_action": None,
        }
    return {
        "current_thought": thought,
        "current_action": action_dict,
    }


def _route_after_reasoner(state: GraphState) -> str:
    if state.get("status") == "completed":
        return END
    return "guardrail"


# ---------------------------------------------------------------------------
# Node: GuardrailChecker
# ---------------------------------------------------------------------------

async def guardrail_node(state: GraphState) -> dict[str, Any]:
    """Check policy. On violation, record rejected step and clear current_action."""
    action_dict = state.get("current_action")
    if action_dict is None:
        return {}

    tool_name = action_dict.get("tool", "")
    args = action_dict.get("args", {})
    domain = state["domain"]

    rejection = evaluate_guardrail(domain, tool_name, args, state["steps"])
    if rejection is not None:
        rejected_action = {**action_dict, "rejected": True, "rejection": rejection}
        step_dict = {
            "thought": state.get("current_thought", ""),
            "action": rejected_action,
            "observation": rejection,
        }
        return {
            "steps": list(state["steps"]) + [step_dict],
            "current_thought": None,
            "current_action": None,
        }
    return {}


def _route_after_guardrail(state: GraphState) -> str:
    if state.get("current_action") is None:
        # Action was rejected; loop back
        return "reasoner"
    return "human_gate"


# ---------------------------------------------------------------------------
# Node: HumanGate
# ---------------------------------------------------------------------------

async def human_gate_node(state: GraphState) -> dict[str, Any]:
    """Pause before irreversible actions. Uses interrupt() to suspend the graph."""
    action_dict = state.get("current_action")
    if action_dict is None or not action_dict.get("irreversible", False):
        return {}

    # Suspend: return control to caller; value sent back in resume
    decision = interrupt({"pending_action": action_dict})

    if decision == "approve":
        return {}
    # Human rejected
    return {
        "status": "aborted",
        "reason": "human_rejected",
        "current_action": None,
    }


def _route_after_human_gate(state: GraphState) -> str:
    if state.get("status") == "aborted":
        return END
    return "tool_caller"


# ---------------------------------------------------------------------------
# Node: ToolCaller
# ---------------------------------------------------------------------------

async def tool_caller_node(state: GraphState) -> dict[str, Any]:
    """Invoke the tool and record the completed step."""
    action_dict = state.get("current_action")
    if action_dict is None:
        return {}

    tool_name = action_dict.get("tool", "")
    args = action_dict.get("args", {})
    domain = state["domain"]

    try:
        if domain == "retail":
            from agent.tools.retail import RETAIL_TOOLS
            tool = RETAIL_TOOLS.get(tool_name)
        elif domain == "airline":
            from agent.tools.airline import AIRLINE_TOOLS
            tool = AIRLINE_TOOLS.get(tool_name)
        elif domain == "telecom":
            from agent.tools.telecom import TELECOM_TOOLS
            tool = TELECOM_TOOLS.get(tool_name)
        else:
            tool = None

        if tool is not None:
            result = await tool.invoke(args)
            obs = {"ok": True, "data": result}
        else:
            obs = {"ok": False, "error": f"unknown tool: {tool_name}"}
    except Exception as exc:
        obs = {"ok": False, "error": str(exc)}

    step_dict = {
        "thought": state.get("current_thought", ""),
        "action": dict(action_dict),
        "observation": obs,
    }
    return {
        "steps": list(state["steps"]) + [step_dict],
        "current_thought": None,
        "current_action": None,
    }


def _route_after_tool(state: GraphState) -> str:
    steps = state.get("steps", [])
    max_steps = state.get("max_steps", 10)
    if len(steps) >= max_steps:
        return "escalator"
    return "reasoner"


# ---------------------------------------------------------------------------
# Terminal nodes
# ---------------------------------------------------------------------------

async def escalator_node(state: GraphState) -> dict[str, Any]:
    return {"status": "escalated", "reason": "max_steps_exceeded"}


# ---------------------------------------------------------------------------
# Graph builder
# ---------------------------------------------------------------------------

_checkpointer: Optional[InMemorySaver] = None
_compiled_graph: Any = None


def _get_checkpointer() -> InMemorySaver:
    global _checkpointer
    if _checkpointer is None:
        _checkpointer = InMemorySaver()
    return _checkpointer


def build_graph() -> Any:
    global _compiled_graph
    if _compiled_graph is not None:
        return _compiled_graph

    builder: StateGraph = StateGraph(GraphState)

    builder.add_node("reasoner", reasoner_node)
    builder.add_node("guardrail", guardrail_node)
    builder.add_node("human_gate", human_gate_node)
    builder.add_node("tool_caller", tool_caller_node)
    builder.add_node("escalator", escalator_node)

    builder.set_entry_point("reasoner")
    builder.add_conditional_edges(
        "reasoner",
        _route_after_reasoner,
        {"guardrail": "guardrail", END: END},
    )
    builder.add_conditional_edges(
        "guardrail",
        _route_after_guardrail,
        {"reasoner": "reasoner", "human_gate": "human_gate"},
    )
    builder.add_conditional_edges(
        "human_gate",
        _route_after_human_gate,
        {"tool_caller": "tool_caller", END: END},
    )
    builder.add_conditional_edges(
        "tool_caller",
        _route_after_tool,
        {"reasoner": "reasoner", "escalator": "escalator"},
    )
    builder.add_edge("escalator", END)

    _compiled_graph = builder.compile(checkpointer=_get_checkpointer())
    return _compiled_graph


def reset_graph() -> None:
    """Reset the compiled graph and checkpointer (for testing)."""
    global _compiled_graph, _checkpointer
    _compiled_graph = None
    _checkpointer = None

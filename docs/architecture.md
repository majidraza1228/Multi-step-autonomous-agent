# Architecture

## System overview

```
┌─────────────────────────────────────────────────────────────┐
│                        CLIENT / CLI                          │
│          curl, τ-bench harness, or any HTTP client           │
└───────────────────────────┬─────────────────────────────────┘
                            │  HTTP (port 8000)
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                     FastAPI (main.py)                        │
│                                                              │
│  POST /agent/run       GET /agent/{id}                       │
│  POST /agent/{id}/approve                                    │
│  POST /agent/{id}/reject                                     │
│  GET  /evals/{task_id}/pass_k                                │
└───────┬──────────────────────────────────────┬──────────────┘
        │                                      │
        ▼                                      ▼
┌───────────────────┐                 ┌────────────────────┐
│   RunStore        │                 │   Eval Harness     │
│   (store.py)      │                 │   (evals.py)       │
│                   │                 │                    │
│  dict[run_id →    │                 │  pass_k            │
│    AgentRun]      │                 │  task_success_rate │
│  asyncio.Lock     │                 │  tool_accuracy     │
└───────┬───────────┘                 │  escalation_rate   │
        │                             └────────────────────┘
        │  ainvoke / Command(resume)
        ▼
┌─────────────────────────────────────────────────────────────┐
│               LangGraph StateGraph  (graph.py)               │
│                                                              │
│  ┌──────────┐   ┌────────────┐   ┌───────────┐             │
│  │ Reasoner │──▶│ Guardrail  │──▶│ HumanGate │             │
│  └──────────┘   │ Checker    │   └─────┬─────┘             │
│       ▲         └─────┬──────┘         │                    │
│       │  loop         │ violation      │ approved           │
│       │               ▼                ▼                    │
│       │          back to         ┌─────────────┐           │
│       └────────── Reasoner       │ ToolCaller  │           │
│                                  └──────┬──────┘           │
│                           max_steps ▼   │ loop              │
│                        ┌───────────┐   │                    │
│                        │ Escalator │◀──┘                    │
│                        └───────────┘                        │
│                                                              │
│  Checkpointer: InMemorySaver (keyed by thread_id=run_id)    │
└───────────────────────────────┬─────────────────────────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       ▼
┌──────────────┐    ┌──────────────────┐    ┌──────────────────┐
│ Domain Tools │    │   Guardrails     │    │  Tracing         │
│ (tools/)     │    │  (guardrails.py) │    │  (tracing.py)    │
│              │    │                  │    │                  │
│  retail:     │    │  retail:         │    │  emit_run_span() │
│  lookup_order│    │  refund ≤ order  │    │  → Arize Phoenix │
│  cancel_order│    │                  │    │  (or mock sink)  │
│  issue_refund│    │  airline:        │    │                  │
│              │    │  seat change     │    │  attributes:     │
│  airline:    │    │  before check-in │    │  run_id          │
│  lookup_bk   │    │                  │    │  domain          │
│  change_seat │    │  telecom:        │    │  step_count      │
│  cancel_flt  │    │  waive fee       │    │  outcome         │
│              │    │  limits          │    └──────────────────┘
│  telecom:    │    └──────────────────┘
│  lookup_acct │
│  adjust_plan │
│  waive_fee   │
└──────────────┘
```

---

## LangGraph state machine

The agent loop is a directed graph compiled from a `StateGraph(GraphState)`. Each node is an
async function; edges are conditional functions that inspect the current state and return the
next node name.

### Mermaid diagram

```mermaid
flowchart TD
    START([Start]) --> Reasoner

    Reasoner -->|status == completed| END([End])
    Reasoner -->|otherwise| Guardrail[GuardrailChecker]

    Guardrail -->|current_action is None — rejected| Reasoner
    Guardrail -->|action ok| HumanGate

    HumanGate -->|not irreversible| ToolCaller
    HumanGate -->|irreversible — interrupt| PAUSE([awaiting_approval])
    PAUSE -->|/approve| ToolCaller
    PAUSE -->|/reject| END

    HumanGate -->|status == aborted| END

    ToolCaller -->|len steps >= max_steps| Escalator
    ToolCaller -->|otherwise| Reasoner

    Escalator --> END
```

### GraphState fields

| Field | Type | Description |
|-------|------|-------------|
| `run_id` | `str` | UUID of the run |
| `domain` | `str` | `retail` / `airline` / `telecom` |
| `task` | `str` | Natural-language task description |
| `max_steps` | `int` | Hard ceiling on tool-call steps (default 10) |
| `temperature` | `float` | LLM sampling temperature |
| `steps` | `list[dict]` | Completed `{thought, action, observation}` triples |
| `status` | `str` | `running / awaiting_approval / completed / escalated / aborted` |
| `outcome` | `str?` | Human-readable final outcome |
| `reason` | `str?` | Reason for escalation or abort |
| `current_thought` | `str?` | Scratch: thought produced by Reasoner this cycle |
| `current_action` | `dict?` | Scratch: action to execute this cycle |

### Status transitions

```
running
  │
  ├──▶ awaiting_approval  (irreversible tool reached)
  │       ├──▶ running    (/approve)
  │       └──▶ aborted    (/reject)
  │
  ├──▶ completed          (Reasoner: task done, ScriptExhausted)
  ├──▶ escalated          (max_steps reached)
  └──▶ aborted            (human rejected)
```

---

## Component responsibilities

### `graph.py` — LangGraph StateGraph
Builds and compiles the five-node graph. The compiled graph is a module-level singleton; `reset_graph()` tears it down between tests. Uses `InMemorySaver` as the checkpointer so `interrupt()` can suspend and `Command(resume=...)` can resume from the same thread.

### `models.py` — Pydantic data model
Single source of truth for all types: `AgentRun`, `Step`, `Action`, `Observation`, `EvalResult`, and the FastAPI request/response DTOs. Pydantic v2 validators enforce constraints at the boundary.

### `guardrails.py` — Policy engine
Pure function: `evaluate_guardrail(domain, tool, args, steps) → rejection | None`. Looks backwards through completed steps to extract context (e.g. the order total from a prior `lookup_order` observation) before deciding whether to reject the current action.

### `store.py` — RunStore
In-process `dict[str, AgentRun]` with an `asyncio.Lock`. Provides `create`, `get`, `update`. Designed to be replaced with a database-backed store without changing the route layer.

### `tracing.py` — Span emitter
`emit_run_span(run_id, domain, step_count, outcome, app)` posts four attributes to Arize. The sink URL is read from `ARIZE_SINK_URL`; when set to `mock://arize-sink` it delivers synchronously to `app.state.arize_sink` — this keeps tests hermetic with no network calls.

### `evals.py` — pass^k harness
`compute_pass_k(task_id, k)` selects `k` pre-seeded samples for the task and returns `EvalResult` with four metrics. Designed so the eval endpoint works without live LLM calls; replace `_FIXTURE_SAMPLES` with real run data from the store to make it production-grade.

### `tools/` — Domain tool-sets
Each domain module exports a dict of `{tool_name: ToolInstance}`. Tools implement `async invoke(args) -> dict`. The `irreversible` class attribute flags tools that require human sign-off.

---

## API reference

### `POST /agent/run`

**Request**
```json
{
  "domain": "retail",
  "task": "Customer ORD-123 wants a refund for a damaged item.",
  "max_steps": 10,
  "temperature": 0.0
}
```

**Response** `201`
```json
{ "run_id": "550e8400-e29b-41d4-a716-446655440000", "status": "running" }
```

`domain`: `retail | airline | telecom`
`max_steps`: 1–50, default 10
`temperature`: 0.0–2.0, default 0.0

---

### `GET /agent/{run_id}`

**Response** `200`
```json
{
  "run_id": "550e8400-...",
  "status": "awaiting_approval",
  "domain": "retail",
  "task": "Customer ORD-123 wants a refund...",
  "max_steps": 10,
  "temperature": 0.0,
  "steps": [
    {
      "thought": "I need to look up the order first.",
      "action": { "tool": "lookup_order", "args": { "order_id": "ORD-123" }, "irreversible": false, "rejected": false },
      "observation": { "ok": true, "data": { "order_id": "ORD-123", "total": 50.0, "status": "delivered" } }
    }
  ],
  "pending_action": { "tool": "issue_refund", "args": { "order_id": "ORD-123", "amount": 45.0 }, "irreversible": true },
  "outcome": null,
  "reason": null
}
```

**Status values**

| Status | Meaning |
|--------|---------|
| `running` | Graph is executing steps |
| `awaiting_approval` | Paused at an irreversible tool; `pending_action` is set |
| `completed` | Task resolved; `outcome` has the summary |
| `escalated` | `max_steps` reached; human follow-up needed |
| `aborted` | Human rejected the pending action |

---

### `POST /agent/{run_id}/approve`

Resumes a run in `awaiting_approval`. Returns `{ run_id, status }`.

**Error** `409` if run is not in `awaiting_approval`.

---

### `POST /agent/{run_id}/reject`

**Request** *(optional)*
```json
{ "reason": "refund amount disputed" }
```

Aborts the run. Returns `{ run_id, status: "aborted" }`.

---

### `GET /evals/{task_id}/pass_k?k=N`

**Response** `200`
```json
{
  "task_id": "retail-001",
  "k": 5,
  "pass_k": 0.8,
  "task_success_rate": 0.8,
  "tool_accuracy": 0.9,
  "escalation_rate": 0.1
}
```

**Error** `404` if `task_id` unknown. `422` if `k < 1`.

| Metric | Definition |
|--------|-----------|
| `pass_k` | Fraction of k runs that succeeded (at least one success = 1.0 by strict definition; simplified here as success rate) |
| `task_success_rate` | % of runs where the agent fully resolved the customer's issue |
| `tool_accuracy` | % of runs where every tool call matched the expected sequence |
| `escalation_rate` | % of runs that hit max_steps or a policy block |

---

## Data flow: retail refund (happy path)

```
Client                   FastAPI          LangGraph          Tool
  │                         │                │                 │
  │  POST /agent/run        │                │                 │
  │─────────────────────────▶                │                 │
  │                         │  ainvoke(state)│                 │
  │                         │───────────────▶│                 │
  │                         │                │ [Reasoner]      │
  │                         │                │ thought: "look up order"
  │                         │                │ action: lookup_order
  │                         │                │                 │
  │                         │                │ [Guardrail]     │
  │                         │                │ no violation    │
  │                         │                │                 │
  │                         │                │ [HumanGate]     │
  │                         │                │ not irreversible│
  │                         │                │                 │
  │                         │                │ [ToolCaller]    │
  │                         │                │─────────────────▶
  │                         │                │  invoke({order_id})
  │                         │                │◀─────────────────
  │                         │                │  {total: 50.0}  │
  │                         │                │                 │
  │                         │                │ [Reasoner]      │
  │                         │                │ thought: "issue refund"
  │                         │                │ action: issue_refund (irreversible)
  │                         │                │                 │
  │                         │                │ [HumanGate]     │
  │                         │                │ INTERRUPT ──────┐
  │                         │◀───────────────│                 │
  │  201 {status: "awaiting_approval"}        │                 │
  │◀─────────────────────────                │                 │
  │                                           │                 │
  │  POST /agent/{id}/approve                │                 │
  │─────────────────────────▶                │                 │
  │                         │  Command(resume="approve")       │
  │                         │───────────────▶│                 │
  │                         │                │ [ToolCaller]    │
  │                         │                │─────────────────▶
  │                         │                │  invoke({amount: 45})
  │                         │                │◀─────────────────
  │                         │                │  {refund_id: "REF-001"}
  │                         │                │                 │
  │                         │                │ [Reasoner]      │
  │                         │                │ ScriptExhausted → completed
  │                         │◀───────────────│                 │
  │  200 {status: "completed"}               │                 │
  │◀─────────────────────────                │                 │
```

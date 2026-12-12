# Multi-step Autonomous Agent

A production-grade ReAct-style agent that **reasons, calls a tool, reads the result, and decides
again** — over multiple steps — with observable traces, policy guardrails, and a mandatory human
checkpoint before irreversible actions.

Built as **Project 5** of a portfolio series demonstrating senior AI-engineering skills:
LangGraph state machines, MCP tool transport, human-in-the-loop design, Arize tracing, and
pass^k evals. Benchmarked against [τ-bench](https://github.com/SALT-NLP/tau-bench) customer-support tasks.

---

## Why this project matters

Most LLM demos answer in one shot. Real customer-support work looks like:

> "Look up order ORD-123" → *"it was delivered"* → "Issue a $45 refund" → *policy check* →
> *pause for manager approval* → *refund posted* → "Done — here's your confirmation."

That requires a **loop**, not a single call. This project implements the full loop with:

| Capability | What it means in practice |
|------------|--------------------------|
| Multi-step ReAct loop | Agent iterates until the task is resolved or it escalates |
| Domain tool-sets | Separate tools for retail, airline, and telecom — each with its own policy rules |
| Policy guardrails | Rules fire *before* a tool call, blocking violations before any side effect |
| Human sign-off gate | Irreversible actions (cancel, refund) pause and wait for explicit approval |
| Structured tracing | Optionally export a terminal-run summary to Arize AX |
| pass^k evals | Measures whether the agent succeeds across k independent runs, not just once |

For a hiring manager this answers: *where does the human sit, what guardrails did you build,
what evals did you write, and how do you debug when it goes wrong?*

---

## Technical concepts implemented

### 1. ReAct (Reason + Act) loop
The agent alternates between a **Thought** (what to do next) and an **Action** (which tool to
call), then observes the result before deciding again. This mirrors the original
[ReAct paper](https://arxiv.org/abs/2210.11610) and is the standard pattern for multi-step agents.

### 2. LangGraph state machine
The loop is modelled as a directed graph with five nodes:

```
Reasoner → GuardrailChecker → HumanGate → ToolCaller
    ↑                               │             │
    └───────────────────────────────┘             │
                                              Escalator
```

Each node is a pure async function. Edges are conditional — the graph decides which node runs next
based on the current state. Using a graph (rather than a raw `while` loop) makes the control flow
explicit, testable, and serialisable.

### 3. Interrupt / resume (LangGraph checkpointer)
LangGraph's `interrupt()` primitive **suspends** the graph mid-execution and persists its state to
an `InMemorySaver` checkpointer, keyed by `thread_id = run_id`. The `/approve` or `/reject`
endpoints then call `graph.ainvoke(Command(resume="approve"), config)` to pick up exactly where
the graph left off — no polling, no re-running steps.

### 4. MCP (Model Context Protocol) tool transport
Tools are defined using the MCP Python SDK's `Tool` interface. This decouples the agent (which
calls `tool.invoke(args)`) from the tool implementation, letting you swap in real external APIs,
MCP servers, or mock implementations without changing the graph.

### 5. Policy guardrails (pre-call validation)
Guardrails run *before* a tool is invoked. The `evaluate_guardrail(domain, tool, args, steps)`
function inspects the action and the conversation history. If the refund amount exceeds the
order total (extracted from a prior `lookup_order` observation), the action is **rejected** and
recorded as a `POLICY_VIOLATION` — the tool never fires, so no side effect occurs.

### 6. Human-in-the-loop approval gate
Any tool tagged `irreversible=True` triggers an `interrupt()`. The run transitions to
`awaiting_approval` and the agent freezes. A human (or downstream automation) calls `/approve`
or `/reject`. This models the real pattern where certain agent actions need explicit sign-off
before they reach external systems.

### 7. Observability with Arize / OpenTelemetry
When enabled, every completed, escalated, or aborted run exports an OTel summary span to Arize AX
with `run_id`, `domain`, `step_count`, and `outcome`. It does not include task text or individual
step spans. Tests use an in-process mock.

### 8. pass^k evaluation
A single run passing is a weak signal — LLMs are stochastic. pass^k measures whether the agent
solves the task in *at least one of k independent runs*. The eval harness also reports
`task_success_rate`, `tool_accuracy` (did it call the right tools?), and `escalation_rate`
(how often did it hit policy blocks or max-steps?).

### 9. Pydantic v2 data modelling
All request/response shapes and internal models (`AgentRun`, `Step`, `Action`, `EvalResult`) are
Pydantic v2 `BaseModel` classes. FastAPI uses these for automatic JSON serialisation, OpenAPI
schema generation, and request validation — a 422 with field-level errors is automatic.

---

## Architecture

See [`docs/architecture.md`](docs/architecture.md) for the full diagram and component walkthrough.

---

## Stack

| Layer | Technology | Why |
|-------|-----------|-----|
| Agent loop | [LangGraph](https://github.com/langchain-ai/langgraph) | Explicit state graph, built-in interrupt/resume, checkpointing |
| Tool transport | [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | Standard protocol; swap real tools without changing the graph |
| HTTP layer | [FastAPI](https://fastapi.tiangolo.com) | Async-native, Pydantic integration, auto OpenAPI docs |
| Tracing | [Arize AX](https://arize.com) / OpenTelemetry | Terminal-run summaries for agent workflows |
| Durable workflows | [Temporal](https://temporal.io) | Optional; gates behind `ENABLE_TEMPORAL=false` |
| Deployment | Docker + Cloud Run | Stateless container, no infra to manage |
| LLM | Claude (`claude-sonnet-4-6`) | Structured tool-call output, low hallucination rate |
| Benchmark | [τ-bench](https://github.com/SALT-NLP/tau-bench) | Customer-support tasks across retail, airline, telecom |

---

## API

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/agent/run` | Start a new run; returns `run_id` |
| `GET` | `/agent/{run_id}` | Poll status, steps, and pending action |
| `POST` | `/agent/{run_id}/approve` | Resume after human sign-off |
| `POST` | `/agent/{run_id}/reject` | Abort the run |
| `GET` | `/evals/{task_id}/pass_k?k=N` | Eval metrics for a task |
| `GET` | `/health` | Liveness check |

Full request/response shapes: [`docs/architecture.md#api-reference`](docs/architecture.md#api-reference)

---

## Quick start

```bash
# 1. Clone
git clone https://github.com/majidraza1228/Multi-step-autonomous-agent.git
cd Multi-step-autonomous-agent

# 2. Create virtual env and install
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 3. Set env vars
cp .env.example .env
# To enable Arize AX, edit .env as described in the developer guide.

# 4. Run
uvicorn agent.main:app --reload --port 8000
```

The interactive API docs are at `http://localhost:8000/docs`.

---

## Viewing agent traces in Arize AX

Arize helps you find runs by their domain and outcome, compare how many steps they took, and
correlate a trace with the full run details in the API. This is useful for identifying escalations
or reviewing workflows that required human approval.

1. In Arize AX, obtain an API key and Space ID from **Settings > API keys**.
2. Set the following in your local `.env`, using your own values. Never commit or share the key:

   ```dotenv
   ARIZE_ENABLED=true
   ARIZE_API_KEY=your-arize-api-key
   ARIZE_SPACE_ID=your-space-id
   ARIZE_PROJECT_NAME=multi-step-autonomous-agent
   ```

3. Restart the server to load the settings. Restarting clears the in-memory runs and checkpoints.
4. Open `http://localhost:8000/docs`, select `POST /agent/run`, and run a sample task:

   ```json
   {"domain": "retail", "task": "Look up order ORD-123"}
   ```

5. In Arize, open **Observability > Traces**, select the `multi-step-autonomous-agent` project,
   and click its **Traces** tab. Select a trace to inspect its span and attributes. Use the
   time-range selector if you don't see a recent run.

![Arize AX project dashboard showing two traces and two spans](docs/arize-dashboard.png)

The screenshot shows the project's **Evals & Metrics** tab; click **Traces** to view individual runs.
Each completed, escalated, or rejected run produces one `agent.run` summary span containing
`run_id`, `domain`, `step_count`, and `outcome`. Use `GET /agent/{run_id}` in the API docs to
inspect the individual steps. An approval-gated run is exported only after approval or rejection.
Spans are batched, so they may take a short time to appear.

This project currently runs a single scripted agent, not a multi-agent system. In a multi-agent
workflow, connected parent and child spans could show agent handoffs, tool calls, and their
individual timings. This implementation does **not** yet export those spans, task text, LLM
tokens, or costs. Its summary span is created at completion, so its latency is not the run duration.

If traces are missing, check the selected space, project, time range, and server logs. An HTTP 403
export error can indicate an invalid key, Space ID, permissions, or regional endpoint. See the
[developer guide](docs/developer-guide.md#connecting-a-real-arize-account) for configuration
and regional endpoint details.

---

## Tests

```bash
pytest tests/agent/ -v        # agent test suite
pytest tests/agent/ --tb=short # short traceback on failure
```

---

## Project structure

```
agent/
  main.py          FastAPI app factory (build_app)
  graph.py         LangGraph StateGraph — the agent loop
  models.py        Pydantic models: AgentRun, Step, Action, EvalResult
  guardrails.py    Policy rules (pre-call validation)
  reasoner.py      Reasoner: maps task → thought/action sequence
  store.py         In-process RunStore (async, dict-backed)
  tracing.py       Arize/OTel span emitter
  evals.py         pass^k harness
  routes/
    agent.py       /agent/* routes
    evals.py       /evals/* routes
  tools/
    base.py        Tool protocol
    retail.py      lookup_order, cancel_order, issue_refund
    airline.py     lookup_booking, change_seat, cancel_flight
    telecom.py     lookup_account, adjust_plan, waive_fee

tests/agent/
  conftest.py      Shared fixtures: mock LLM, mock Arize sink, test client
  fakes/           FakeLLM, MockArizeSink
  fixtures/        tau2-bench retail fixture JSON
  test_*.py        tests covering AC1–AC10

docs/
  architecture.md  Component diagram, state machine, API reference
  developer-guide.md  Setup, local dev, adding tools, adding domains, deployment
```

---

## Environment variables

| Variable | Required | Description |
|----------|----------|-------------|
| `ANTHROPIC_API_KEY` | No | Reserved for a future Claude integration; the current reasoner is scripted |
| `ARIZE_ENABLED` | No | Set `true` to export traces to Arize AX (default `false`) |
| `ARIZE_API_KEY` | When enabled | Arize AX API key |
| `ARIZE_SPACE_ID` | When enabled | Arize AX space identifier |
| `ARIZE_PROJECT_NAME` | No | Arize project name (default `multi-step-autonomous-agent`) |
| `ARIZE_COLLECTOR_ENDPOINT` | No | Full OTLP/HTTP traces URL (default `https://otlp.arize.com/v1/traces`) |
| `ENABLE_TEMPORAL` | No | Set `true` to enable durable workflow layer (default `false`) |
| `ARIZE_SINK_URL` | Tests only | Set to `mock://arize-sink` to redirect spans to in-process mock |

---

## Docs

- [Architecture](docs/architecture.md) — component diagram, LangGraph graph, state transitions
- [Developer Guide](docs/developer-guide.md) — local setup, adding tools, adding domains, deployment, debugging traces

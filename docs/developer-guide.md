# Developer Guide

## Prerequisites

| Tool | Version | Install |
|------|---------|---------|
| Python | 3.11+ | [python.org](https://www.python.org/downloads/) |
| pip | latest | `pip install --upgrade pip` |
| git | any | [git-scm.com](https://git-scm.com) |

---

## Local setup

```bash
# 1. Clone the repo
git clone https://github.com/majidraza1228/Multi-step-autonomous-agent.git
cd Multi-step-autonomous-agent

# 2. Create a virtual environment (keeps your system Python clean)
python3 -m venv .venv
source .venv/bin/activate        # macOS / Linux
# .venv\Scripts\activate.bat     # Windows

# 3. Install the package and dev dependencies
pip install -e ".[dev]"

# 4. Create your .env file
cp .env.example .env
# Arize AX tracing is optional; see "Connecting a real Arize account" below.
```

---

## Running the server

```bash
uvicorn agent.main:app --reload --port 8000
```

- Interactive docs (Swagger UI): `http://localhost:8000/docs`
- Alternative docs (ReDoc): `http://localhost:8000/redoc`
- Liveness check: `GET http://localhost:8000/health`

---

## Running tests

```bash
# All tests
pytest tests/agent/ -v

# Single file
pytest tests/agent/test_react_loop.py -v

# A specific test
pytest tests/agent/test_human_gate.py::test_AC3_irreversible_tool_pauses_and_sets_pending_action -v

# With coverage
pytest tests/agent/ --cov=agent --cov-report=term-missing
```

Tests use a `FakeLLM` (scripted responses, no API calls) and a `MockArizeSink` (in-process HTTP
sink, no Arize account needed). All 19 tests run in under 1 second.

---

## Making a request

### Start a run

```bash
curl -s -X POST http://localhost:8000/agent/run \
  -H "Content-Type: application/json" \
  -d '{"domain":"retail","task":"Customer ORD-123 wants a full refund for a damaged item."}' \
  | jq .
```

```json
{ "run_id": "550e8400-e29b-41d4-a716-446655440000", "status": "running" }
```

### Poll status

```bash
RUN_ID=550e8400-e29b-41d4-a716-446655440000
curl -s http://localhost:8000/agent/$RUN_ID | jq .status
```

If the run hits an irreversible tool it will return `"awaiting_approval"` with `pending_action` set.

### Approve

```bash
curl -s -X POST http://localhost:8000/agent/$RUN_ID/approve | jq .
```

### Reject

```bash
curl -s -X POST http://localhost:8000/agent/$RUN_ID/reject \
  -H "Content-Type: application/json" \
  -d '{"reason":"customer disputed the refund amount"}' | jq .
```

### Get eval metrics

```bash
curl -s "http://localhost:8000/evals/retail-001/pass_k?k=5" | jq .
```

---

## Project structure in depth

```
agent/
├── __init__.py
├── main.py          ← build_app(): wires FastAPI, routes, store, graph
├── graph.py         ← LangGraph StateGraph: 5 nodes, InMemorySaver checkpointer
├── models.py        ← Pydantic v2: AgentRun, Step, Action, EvalResult, DTOs
├── guardrails.py    ← Policy engine: evaluate_guardrail(domain, tool, args, steps)
├── reasoner.py      ← ScriptedReasoner: maps task text → (thought, action) pairs
├── store.py         ← RunStore: in-process dict + asyncio.Lock
├── tracing.py       ← emit_run_span(): Arize/OTel or mock sink
├── evals.py         ← compute_pass_k(): four metrics from pre-seeded samples
├── routes/
│   ├── agent.py     ← /agent/* endpoints
│   └── evals.py     ← /evals/* endpoints
└── tools/
    ├── base.py      ← Tool protocol (name, irreversible, invoke)
    ├── retail.py    ← lookup_order, cancel_order, issue_refund
    ├── airline.py   ← lookup_booking, change_seat, cancel_flight
    └── telecom.py   ← lookup_account, adjust_plan, waive_fee

tests/agent/
├── conftest.py           ← pytest fixtures: build_app(), async client, mock sink
├── fakes/
│   ├── fake_llm.py       ← Scripted LLM: returns pre-defined thought/action pairs
│   └── mock_arize_sink.py← In-process span collector for test assertions
├── fixtures/
│   └── retail_task.json  ← τ-bench-style task fixture
└── test_*.py             ← 19 tests, one file per concern
```

---

## Adding a new tool

1. **Add the tool class** to the relevant domain file (e.g. `agent/tools/retail.py`):

```python
class LookupReturnPolicyTool:
    name = "lookup_return_policy"
    irreversible = False          # True if the action cannot be undone

    async def invoke(self, args: dict[str, Any]) -> dict[str, Any]:
        category = args.get("category", "general")
        return {"policy": f"30-day returns for {category}"}
```

2. **Register it** in the domain's `RETAIL_TOOLS` dict:

```python
RETAIL_TOOLS: dict[str, Any] = {
    "lookup_order": LookupOrderTool(),
    "cancel_order": CancelOrderTool(),
    "issue_refund": IssueRefundTool(),
    "lookup_return_policy": LookupReturnPolicyTool(),   # ← new
}
```

3. **Add a guardrail** (optional) in `agent/guardrails.py` if the tool has a policy rule:

```python
if domain == "retail" and tool == "lookup_return_policy":
    if not args.get("category"):
        return {"error": "POLICY_VIOLATION", "detail": "category is required"}
```

4. **Write a test** in `tests/agent/test_guardrails.py` or the appropriate file.

No changes needed to `graph.py`, `store.py`, `routes/`, or `main.py`.

---

## Adding a new domain

1. Create `agent/tools/<domain>.py` following the pattern of `retail.py`:
   - Define tool classes with `name`, `irreversible`, and `async invoke()`
   - Export a `<DOMAIN>_TOOLS: dict[str, Any]` dict

2. Register the domain in `agent/models.py`:
```python
Domain = Literal["retail", "airline", "telecom", "insurance"]  # ← add here
```

3. Add the tool dispatch in `agent/graph.py` → `tool_caller_node`:
```python
elif domain == "insurance":
    from agent.tools.insurance import INSURANCE_TOOLS
    tool = INSURANCE_TOOLS.get(tool_name)
```

4. Add any domain-specific guardrail rules in `agent/guardrails.py`.

5. Add a fixture in `tests/agent/fixtures/<domain>_task.json` and write tests.

---

## Adding a guardrail rule

All rules live in `agent/guardrails.py` → `evaluate_guardrail()`. The function receives:

| Argument | Type | Description |
|----------|------|-------------|
| `domain` | `str` | The current domain |
| `tool` | `str` | Tool name about to be called |
| `args` | `dict` | Arguments the agent wants to pass |
| `steps` | `list` | All steps completed so far in this run |

Return `{"error": "POLICY_VIOLATION", "detail": "..."}` to block the action, or `None` to allow it.

The `steps` list lets you look up context from earlier in the conversation (e.g. the order total
from a prior `lookup_order` call) — see `_get_order_total_from_steps()` for an example.

---

## Connecting a real LLM

The `ScriptedReasoner` in `agent/reasoner.py` is a test stub. To use Claude in production:

1. Replace the `get_reasoner()` call in `graph.py` → `reasoner_node` with a Claude API call:

```python
import anthropic

client = anthropic.AsyncAnthropic()

async def reasoner_node(state: GraphState) -> dict[str, Any]:
    response = await client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1024,
        system=SYSTEM_PROMPT,          # describe the ReAct loop and available tools
        messages=build_messages(state), # build from state["steps"] + state["task"]
    )
    thought, action_dict = parse_react_response(response.content[0].text)
    return {"current_thought": thought, "current_action": action_dict}
```

2. Keep `ScriptedReasoner` as the test fixture — inject it via `app.state.reasoner` or a
   dependency so tests never make real API calls.

---

## Connecting a real Arize account

1. In Arize AX, obtain your API key and space ID from **Settings > API keys**.
2. Set these values in your local `.env` (do not commit it or share the key):

```dotenv
ARIZE_ENABLED=true
ARIZE_API_KEY=your-arize-api-key
ARIZE_SPACE_ID=your-space-id
ARIZE_PROJECT_NAME=multi-step-autonomous-agent
```

3. Ensure `ARIZE_SINK_URL` is unset, then restart the server. Environment variables take
   precedence over `.env`. Tracing is disabled unless `ARIZE_ENABLED=true`; enabling it without
   both credentials fails startup.
4. Start and complete a run through `/docs`, then open **Tracing Projects** in Arize AX and select
   `multi-step-autonomous-agent` (or your configured project name). For an approval-gated run,
   approve or reject it first.

The app exports one summary span per terminal run with its run ID, domain, step count, and status;
it does not export the task text or individual steps. The span is created at completion, so its
duration does not measure the full run. Spans are batched and flushed on normal server shutdown.
Exporter errors are logged by OpenTelemetry. The default OTLP/HTTP endpoint is
`https://otlp.arize.com/v1/traces`; for another Arize region set `ARIZE_COLLECTOR_ENDPOINT` to
that region's full HTTP traces URL. Only configure trusted endpoints: credentials are sent to it.

See [Arize's tracing documentation](https://arize.com/docs/ax/instrument/what-are-traces).

---

## Enabling Temporal (optional durable workflows)

Temporal adds durability: runs survive process restarts and network blips. It is off by default.

```bash
# Start Temporal dev server (requires Temporal CLI)
temporal server start-dev

# Enable in .env
ENABLE_TEMPORAL=true
```

The Temporal client and workflow are gated behind `ENABLE_TEMPORAL` in `agent/main.py`. With it
enabled, each run is wrapped in a Temporal workflow activity, giving you automatic retries,
timeouts, and a full audit trail in the Temporal UI.

---

## Deployment

### Docker

```bash
docker build -t agent-service .
docker run -p 8000:8000 --env-file .env agent-service
```

### Cloud Run (GCP)

```bash
# Build and push
gcloud builds submit --tag gcr.io/YOUR_PROJECT/agent-service

# Deploy
gcloud run deploy agent-service \
  --image gcr.io/YOUR_PROJECT/agent-service \
  --platform managed \
  --region us-central1 \
  --set-env-vars ANTHROPIC_API_KEY=...,ARIZE_API_KEY=...,ARIZE_SPACE_ID=...
```

---

## Debugging traces

### Reading spans in tests

```python
# In your test
arize_sink = app.state.arize_sink
spans = arize_sink.spans           # list of span dicts

# Each span has:
span["attributes"]["run_id"]
span["attributes"]["domain"]
span["attributes"]["step_count"]
span["attributes"]["outcome"]
```

### Common issues

| Symptom | Likely cause | Fix |
|---------|-------------|-----|
| Run stays `running` forever | Reasoner never raises `ScriptExhausted` | Check the task matches a scripted pattern in `reasoner.py` |
| Run goes straight to `escalated` | `max_steps` too low for the task | Increase `max_steps` in the request |
| Policy violation on every refund | `lookup_order` not called first | Reasoner must call `lookup_order` before `issue_refund` |
| `/approve` returns 409 | Run is not in `awaiting_approval` | Check `GET /agent/{id}` before approving |
| Arize spans not appearing | Tracing disabled, mock sink active, or wrong credentials/endpoint | Check `ARIZE_ENABLED`, unset `ARIZE_SINK_URL`, check the space, project, and server logs |

---

## Running the τ-bench evaluation

```bash
# Install tau-bench (follow their README for environment setup)
# Then point it at this service:

export AGENT_BASE_URL=http://localhost:8000
python -m tau_bench.evaluate \
  --domain retail \
  --agent-url $AGENT_BASE_URL/agent/run \
  --approve-url $AGENT_BASE_URL/agent/{run_id}/approve \
  --k 5
```

The service's `GET /evals/{task_id}/pass_k` endpoint returns aggregate metrics once runs are
registered against a task ID.

---

## Code style

- Python 3.11+, `from __future__ import annotations` on every module
- Pydantic v2 everywhere — no raw dicts in public interfaces
- Async throughout (`async def` for all route handlers and node functions)
- No `print()` in `agent/` (use the OTel span for observability)
- Tests use `pytest-asyncio` with `asyncio_mode = "auto"` (set in `pyproject.toml`)

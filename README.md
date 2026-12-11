# Multi-step Autonomous Agent

**Project 5** — ReAct-style customer-support agent with human sign-off.

## What it does

A multi-step autonomous agent that reasons, calls a tool, reads the result, and decides again — with traces visible to operators and a mandatory human checkpoint before irreversible actions.

Benchmarked against [tau2-bench](https://github.com/SALT-NLP/τ-bench) across retail, airline, and telecom domains.

## Stack

| Layer | Technology |
|-------|-----------|
| State machine | LangGraph |
| Tool transport | MCP Python SDK |
| HTTP layer | FastAPI |
| Tracing | Arize / OpenTelemetry |
| Durable workflows | Temporal (optional, off by default) |
| Deployment | Docker + Cloud Run |

## API

```
POST /agent/run              Start a run
GET  /agent/{run_id}         Poll status and steps
POST /agent/{run_id}/approve Resume after human sign-off
POST /agent/{run_id}/reject  Abort
GET  /evals/{task_id}/pass_k Eval metrics
```

## Run locally

```bash
pip install -e ".[dev]"
uvicorn agent.main:app --reload --port 8000
```

## Tests

```bash
pytest tests/agent/ -v   # 19 tests
```

## Evals

- **Task success rate** — did the agent resolve the customer's issue?
- **Tool accuracy** — did it call the right tools in the right order?
- **Escalation rate** — how often did it hit max_steps or policy guardrails?
- **pass^k** — probability at least one of k independent runs succeeds

## Environment variables

```
ANTHROPIC_API_KEY=...
ARIZE_API_KEY=...
ARIZE_SPACE_ID=...
ENABLE_TEMPORAL=false
```

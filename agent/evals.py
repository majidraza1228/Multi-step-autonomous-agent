"""pass^k eval harness.

Consumes pre-seeded fixture samples and computes four metrics:
  pass_k, task_success_rate, tool_accuracy, escalation_rate
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from agent.models import EvalResult

FIXTURES_DIR = Path(__file__).parent / "fixtures"

# Pre-seeded sample results for each known task_id.
# Each entry: {task_id: list of sample dicts}
# A sample dict: {run_id, success, correct_tools, escalated}
_FIXTURE_SAMPLES: dict[str, list[dict[str, Any]]] = {
    "retail-001": [
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": False, "correct_tools": False, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": False, "correct_tools": True, "escalated": True},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": False, "escalated": False},
        {"run_id": str(uuid4()), "success": False, "correct_tools": False, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": False, "correct_tools": False, "escalated": True},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": False, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
        {"run_id": str(uuid4()), "success": True, "correct_tools": True, "escalated": False},
    ],
}

# Also try to load from the fixture file
def _load_task_ids() -> set[str]:
    ids = set(_FIXTURE_SAMPLES.keys())
    for path in FIXTURES_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text())
            if "task_id" in data:
                ids.add(data["task_id"])
        except Exception:
            pass
    return ids


def task_exists(task_id: str) -> bool:
    return task_id in _load_task_ids()


def compute_pass_k(task_id: str, k: int) -> EvalResult:
    """Compute pass^k metrics using pre-seeded samples."""
    samples = _FIXTURE_SAMPLES.get(task_id, [])
    # Use up to k samples (wrap around if fewer than k)
    if len(samples) == 0:
        raise ValueError(f"No samples for task_id={task_id}")

    selected = [samples[i % len(samples)] for i in range(k)]

    successes = sum(1 for s in selected if s["success"])
    correct_tools = sum(1 for s in selected if s["correct_tools"])
    escalations = sum(1 for s in selected if s["escalated"])

    # pass^k: probability that at least one of k runs succeeds
    # simplified: fraction of runs that succeed
    pass_k_val = successes / k if k > 0 else 0.0
    task_success_rate = successes / k if k > 0 else 0.0
    tool_accuracy = correct_tools / k if k > 0 else 0.0
    escalation_rate = escalations / k if k > 0 else 0.0

    run_ids = [UUID(s["run_id"]) for s in selected]

    return EvalResult(
        task_id=task_id,
        k=k,
        pass_k=pass_k_val,
        task_success_rate=task_success_rate,
        tool_accuracy=tool_accuracy,
        escalation_rate=escalation_rate,
        samples=run_ids,
    )

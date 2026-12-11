"""Pydantic models for the agent service."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

Domain = Literal["retail", "airline", "telecom"]
RunStatus = Literal["running", "awaiting_approval", "completed", "escalated", "aborted"]


class Action(BaseModel):
    tool: str
    args: dict[str, Any] = {}
    irreversible: bool = False
    rejected: bool = False
    rejection: Optional[dict[str, Any]] = None


class Observation(BaseModel):
    ok: bool
    data: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    detail: Optional[str] = None


class Step(BaseModel):
    thought: str
    action: Action
    observation: Any  # Observation | dict for policy-rejection records


class AgentRun(BaseModel):
    run_id: UUID
    domain: Domain
    task: str
    max_steps: int = 10
    temperature: float = 0.0
    status: RunStatus = "running"
    steps: list[Step] = []
    pending_action: Optional[Action] = None
    outcome: Optional[str] = None
    reason: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class PolicyGuardrail(BaseModel):
    domain: Domain
    tool: str
    rule_id: str
    description: str


class EvalResult(BaseModel):
    task_id: str
    k: int
    pass_k: float
    task_success_rate: float
    tool_accuracy: float
    escalation_rate: float
    samples: list[UUID] = []


# Request/response DTOs

class AgentRunRequest(BaseModel):
    domain: Domain
    task: str = Field(min_length=1, max_length=2000)
    max_steps: int = Field(default=10, ge=1, le=50)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)

    @field_validator("task")
    @classmethod
    def task_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("task must not be blank")
        return v


class AgentRunResponse(BaseModel):
    run_id: str
    status: RunStatus


class RejectRequest(BaseModel):
    reason: Optional[str] = None


class AgentRunDetail(BaseModel):
    run_id: str
    status: RunStatus
    domain: Domain
    task: str
    max_steps: int
    temperature: float
    steps: list[Step] = []
    pending_action: Optional[Action] = None
    outcome: Optional[str] = None
    reason: Optional[str] = None

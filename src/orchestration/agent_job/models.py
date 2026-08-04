"""
Phase 2.8C1: Agent Job unified models.

AgentJobStatus, AgentStageSnapshot, AgentJobResult.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any


class AgentJobStatus(str, Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    PAUSED = "paused"
    PENDING = "pending"
    RUNNING = "running"


@dataclass
class AgentStageSnapshot:
    stage_name: str = ""
    status: str = ""
    attempt: int = 0
    exit_code: int | None = None
    last_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AgentJobResult:
    job_id: str = ""
    status: str = ""
    output_root: str = ""
    job_plan_path: str = ""
    stage_snapshots: list[dict[str, Any]] = field(default_factory=list)
    artifacts: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

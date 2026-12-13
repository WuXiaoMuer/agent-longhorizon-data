"""Layer 2 · Record

记录层职责：
- 把每一次动作落成结构化轨迹
- 强制记录副作用 diff 与状态哈希（ADR-0002）

轨迹格式见 docs/trace-format.md
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .environment import ExecResult, Workspace


@dataclass
class Turn:
    """一轮动作 + 结果 + 副作用。"""

    turn: int
    action: str
    args: dict[str, Any]
    result: dict[str, Any]
    side_effects: dict[str, Any]
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn": self.turn,
            "action": self.action,
            "args": self.args,
            "result": self.result,
            "side_effects": self.side_effects,
            "timestamp": self.timestamp,
        }


@dataclass
class Trace:
    """一次任务执行的完整轨迹。"""

    task_id: str
    scenario: str
    turns: list[Turn] = field(default_factory=list)
    verdict: str = "PENDING"  # PASS / FAIL / ENV_FAULT
    assertions: list[dict[str, Any]] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    def add(self, turn: Turn) -> None:
        self.turns.append(turn)

    def finish(self, verdict: str) -> None:
        self.verdict = verdict
        self.finished_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "scenario": self.scenario,
            "verdict": self.verdict,
            "assertions": self.assertions,
            "meta": self.meta,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "turn_count": len(self.turns),
            "turns": [t.to_dict() for t in self.turns],
        }

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path


class Recorder:
    """包装 Workspace，自动把每次 exec 记录成 Turn。"""

    def __init__(self, workspace: Workspace, trace: Trace) -> None:
        self.ws = workspace
        self.trace = trace

    def shell(self, cmd: str, timeout_s: float = 120.0) -> ExecResult:
        """执行命令并记录完整副作用。"""
        result = self.ws.exec(cmd, timeout_s=timeout_s)
        turn = Turn(
            turn=len(self.trace.turns) + 1,
            action="shell",
            args={"cmd": cmd, "timeout_s": timeout_s},
            result=result.to_dict(),
            side_effects={
                "files_changed": self.ws.changed_files(),
                "state_hash_after": self.ws.state_hash(),
                "is_pristine": self.ws.is_pristine(),
            },
        )
        self.trace.add(turn)
        return result

    def note(self, text: str, **kwargs: Any) -> None:
        """记录一条非执行动作（如 Agent 的决策说明）。"""
        turn = Turn(
            turn=len(self.trace.turns) + 1,
            action="note",
            args={"text": text, **kwargs},
            result={"ok": True},
            side_effects={
                "files_changed": [],
                "state_hash_after": self.ws.state_hash(),
                "is_pristine": self.ws.is_pristine(),
            },
        )
        self.trace.add(turn)

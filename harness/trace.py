"""Instrumentation. Every agent run produces a Trace: one Step per model turn,
recording latency, token usage, and which tools fired. This is the layer that
turns "it worked" into numbers you can profile and ablate on.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Step:
    turn: int
    latency_s: float
    prompt_tokens: int
    completion_tokens: int
    tool_calls: list[str] = field(default_factory=list)   # tool names fired this turn


@dataclass
class Trace:
    task_id: str
    steps: list[Step] = field(default_factory=list)
    success: bool | None = None
    stop_reason: str = ""        # "finished" | "max_turns" | "error"
    compactions: int = 0         # how many times context compaction fired this run

    def add(self, step: Step) -> None:
        self.steps.append(step)

    # --- derived metrics ---
    @property
    def turns(self) -> int:
        return len(self.steps)

    @property
    def prompt_tokens(self) -> int:
        return sum(s.prompt_tokens for s in self.steps)

    @property
    def completion_tokens(self) -> int:
        return sum(s.completion_tokens for s in self.steps)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def latency_s(self) -> float:
        return sum(s.latency_s for s in self.steps)

    @property
    def tool_calls(self) -> int:
        return sum(len(s.tool_calls) for s in self.steps)

    def summary(self) -> dict:
        return {
            "task_id": self.task_id,
            "success": self.success,
            "stop_reason": self.stop_reason,
            "compactions": self.compactions,
            "turns": self.turns,
            "tool_calls": self.tool_calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "latency_s": round(self.latency_s, 2),
        }

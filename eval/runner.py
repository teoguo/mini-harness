"""Drives the agent across the task suite and collects traces.

This is the profiling layer: for each task we spin up an isolated workspace,
run the agent under a named config, grade the result by running the code, and
keep the trace. Shared by run_eval.py (single config) and ablation.py (A/B).
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import Agent, LLMClient            # noqa: E402
from harness.agent import DEFAULT_SYSTEM        # noqa: E402
from harness.trace import Trace                 # noqa: E402
from eval.tasks import Task, get_tasks          # noqa: E402

# Workspaces live OUTSIDE the repo tree (red-team finding): run_bash pins cwd
# but is not an OS sandbox, so a repo-internal workspace let the evaluated agent
# read evaluator internals (mirror generators, reference solutions) via a
# `../..` path. A tempdir removes that relative-traversal escape; full process /
# container isolation for adversarial models is future work (see README).
RUNS_DIR = Path(tempfile.gettempdir()) / "mini-harness-runs"


@dataclass
class Config:
    label: str
    system_prompt: str = DEFAULT_SYSTEM
    max_turns: int = 12
    allowed_tools: list[str] | None = None      # None = all tools; subset ablates
    compact: bool = False                        # context-compaction on/off
    token_budget: int = 6000                     # history budget when compact=True
    temperature: float = 0.0
    model: str | None = None                     # None = env/default model; set to vary the model axis
    timeout: float = 120.0                       # raise for slow models (e.g. reasoner)


def run_suite(config: Config, only: list[str] | None = None, verbose: bool = False) -> list[Trace]:
    client = LLMClient(model=config.model, temperature=config.temperature, timeout=config.timeout)
    agent = Agent(
        client,
        system_prompt=config.system_prompt,
        max_turns=config.max_turns,
        verbose=verbose,
        allowed_tools=config.allowed_tools,
        compact=config.compact,
        token_budget=config.token_budget,
    )
    traces: list[Trace] = []

    for task in get_tasks(only):
        ws = RUNS_DIR / config.label / task.id
        if ws.exists():
            shutil.rmtree(ws)
        ws.mkdir(parents=True)
        task.setup(ws)

        print(f"[{config.label}] {task.id} ... ", end="", flush=True)
        try:
            result = agent.run(task.id, task.prompt, ws)
            trace = result.trace
            trace.success = bool(task.check(ws))
        except Exception as e:  # noqa: BLE001
            trace = Trace(task_id=task.id)
            trace.success = False
            trace.stop_reason = f"error:{type(e).__name__}"
        print(f"{'PASS' if trace.success else 'FAIL'}  "
              f"({trace.turns} turns, {trace.total_tokens} tok, {trace.stop_reason})")
        traces.append(trace)

    return traces


def aggregate(traces: list[Trace]) -> dict:
    n = len(traces) or 1
    passed = sum(1 for t in traces if t.success)
    return {
        "tasks": len(traces),
        "passed": passed,
        "pass_rate": round(passed / n, 3),
        "avg_turns": round(sum(t.turns for t in traces) / n, 2),
        "avg_tool_calls": round(sum(t.tool_calls for t in traces) / n, 2),
        "avg_total_tokens": round(sum(t.total_tokens for t in traces) / n, 1),
        "avg_latency_s": round(sum(t.latency_s for t in traces) / n, 2),
    }

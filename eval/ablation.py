"""Measurement-driven harness design: change ONE thing in the harness, hold the
model fixed, and measure the delta. This is the core Harness research loop in
miniature — the same instinct as inference profiling, applied to agents.

Each ablation is an A/B (or A/B/C/D) over `Config` arms that differ in exactly
one harness knob. We run the full task suite per arm and print a delta table.

    python3 eval/ablation.py tools     # headline: drop run_bash -> does pass-rate collapse?
    python3 eval/ablation.py plan      # baseline vs 'plan first' system prompt
    python3 eval/ablation.py compact   # context compaction on vs off (tokens, pass-rate)
    python3 eval/ablation.py turns     # max_turns sweep {4,8,12,16}
    python3 eval/ablation.py temp      # temperature sweep (stretch)

Add --save PATH to persist the table + per-task detail as JSON.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.agent import DEFAULT_SYSTEM           # noqa: E402
from harness.tools import REGISTRY                  # noqa: E402
from eval.runner import Config, aggregate, run_suite  # noqa: E402

PLAN_FIRST = DEFAULT_SYSTEM + (
    "\n\nBefore touching any files, write a one-line plan of the steps you will take. "
    "Then execute them, running code to verify before finishing."
)

ALL_TOOLS = list(REGISTRY.keys())
NO_BASH = [t for t in ALL_TOOLS if t != "run_bash"]

METRICS = ["pass_rate", "avg_turns", "avg_tool_calls", "avg_total_tokens", "avg_latency_s"]


def _arms(name: str) -> list[Config]:
    if name == "tools":
        # Headline ablation: remove the one tool that lets the agent run/verify.
        return [
            Config(label="all_tools", allowed_tools=None),
            Config(label="no_run_bash", allowed_tools=NO_BASH),
        ]
    if name == "plan":
        return [
            Config(label="baseline", system_prompt=DEFAULT_SYSTEM),
            Config(label="plan_first", system_prompt=PLAN_FIRST),
        ]
    if name == "compact":
        # Small token_budget so our (deliberately small) tasks actually trip it.
        return [
            Config(label="no_compact", compact=False),
            Config(label="compact", compact=True, token_budget=3000),
        ]
    if name == "turns":
        return [Config(label=f"turns_{k}", max_turns=k) for k in (4, 8, 12, 16)]
    if name == "temp":
        return [Config(label=f"temp_{t}".replace(".", "_"), temperature=t) for t in (0.0, 0.4, 0.8)]
    raise SystemExit(f"unknown ablation '{name}' (try: tools plan compact turns temp)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ablation", nargs="?", default="plan",
                    help="which ablation: tools|plan|compact|turns|temp")
    ap.add_argument("--tasks", nargs="*", help="subset of task ids")
    ap.add_argument("--save", help="write the full result to this JSON path")
    args = ap.parse_args()

    arms = _arms(args.ablation)
    results: dict[str, dict] = {}
    per_task: dict[str, list[dict]] = {}
    for arm in arms:
        traces = run_suite(arm, only=args.tasks)
        results[arm.label] = aggregate(traces)
        per_task[arm.label] = [t.summary() for t in traces]

    print(f"\n=== ablation: {args.ablation} ===")
    header = f"{'metric':<18}" + "".join(f"{lbl:>16}" for lbl in results)
    print(header)
    print("-" * len(header))
    for m in METRICS:
        row = f"{m:<18}" + "".join(f"{results[lbl][m]:>16}" for lbl in results)
        print(row)

    # Headline delta for the two-arm tool ablation.
    if args.ablation == "tools" and len(arms) == 2:
        a, b = arms[0].label, arms[1].label
        drop = results[a]["pass_rate"] - results[b]["pass_rate"]
        print(f"\npass_rate drop from removing run_bash: {drop:+.3f} "
              f"({drop * 100:+.1f} percentage points)")

    if args.save:
        out = Path(args.save)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "ablation": args.ablation,
            "arms": [a.label for a in arms],
            "aggregate": results,
            "per_task": per_task,
        }, indent=2), encoding="utf-8")
        print(f"\nsaved -> {out}")


if __name__ == "__main__":
    main()

"""Measurement-driven harness design: change ONE thing in the harness, hold the
model fixed, and measure the delta. This is the core Harness research loop in
miniature — the same instinct as the inference-profiling work, applied to agents.

Default ablation: does a 'plan first' system prompt change pass-rate / tokens /
turns vs the baseline prompt?

    python3 eval/ablation.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.agent import DEFAULT_SYSTEM           # noqa: E402
from eval.runner import Config, aggregate, run_suite  # noqa: E402

PLAN_FIRST = DEFAULT_SYSTEM + (
    "\n\nBefore touching any files, write a one-line plan of the steps you will take. "
    "Then execute them, running code to verify before finishing."
)

ARMS = [
    Config(label="baseline", system_prompt=DEFAULT_SYSTEM),
    Config(label="plan_first", system_prompt=PLAN_FIRST),
]

METRICS = ["pass_rate", "avg_turns", "avg_tool_calls", "avg_total_tokens", "avg_latency_s"]


def main() -> None:
    results = {arm.label: aggregate(run_suite(arm)) for arm in ARMS}

    print("\n=== ablation: baseline vs plan_first ===")
    header = f"{'metric':<18}" + "".join(f"{lbl:>16}" for lbl in results)
    print(header)
    print("-" * len(header))
    for m in METRICS:
        row = f"{m:<18}" + "".join(f"{results[lbl][m]:>16}" for lbl in results)
        print(row)


if __name__ == "__main__":
    main()

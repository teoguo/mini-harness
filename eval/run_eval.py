"""Run the agent over the task suite under one config and print a profile.

    python3 eval/run_eval.py
    python3 eval/run_eval.py --tasks fix_bug two_sum --max-turns 8 --verbose
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.runner import Config, aggregate, run_suite   # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="*", help="subset of task ids (default: all)")
    ap.add_argument("--max-turns", type=int, default=12)
    ap.add_argument("--label", default="run")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--save", help="write the full profile (aggregate + per-task) to this JSON path")
    args = ap.parse_args()

    cfg = Config(label=args.label, max_turns=args.max_turns)
    traces = run_suite(cfg, only=args.tasks, verbose=args.verbose)

    profile = aggregate(traces)
    per_task = [t.summary() for t in traces]

    print("\n=== profile ===")
    print(json.dumps(profile, indent=2))
    print("\n=== per-task ===")
    for row in per_task:
        print(json.dumps(row))

    if args.save:
        out = Path(args.save)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "config": {"label": cfg.label, "max_turns": cfg.max_turns},
            "profile": profile,
            "per_task": per_task,
        }, indent=2), encoding="utf-8")
        print(f"\nsaved -> {out}")


if __name__ == "__main__":
    main()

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
    if name == "model":
        # Make the *model* the axis: run the headline run_bash ablation on two
        # models, harness otherwise identical. Does the finding generalize?
        # reasoner is slow + has reasoning tokens, so give it a longer timeout.
        return [
            Config(label="chat_all_tools", model="deepseek-chat", allowed_tools=None),
            Config(label="chat_no_bash", model="deepseek-chat", allowed_tools=NO_BASH),
            Config(label="reasoner_all_tools", model="deepseek-reasoner", allowed_tools=None, timeout=300.0),
            Config(label="reasoner_no_bash", model="deepseek-reasoner", allowed_tools=NO_BASH, timeout=300.0),
        ]
    if name == "factorial":
        # 2x2: max_turns {4,8} x plan-first {off,on}. OFAT can't see interaction;
        # this can — does plan-first rescue the tight-budget cell?
        return [
            Config(label="turns4_baseline", max_turns=4, system_prompt=DEFAULT_SYSTEM),
            Config(label="turns4_plan", max_turns=4, system_prompt=PLAN_FIRST),
            Config(label="turns8_baseline", max_turns=8, system_prompt=DEFAULT_SYSTEM),
            Config(label="turns8_plan", max_turns=8, system_prompt=PLAN_FIRST),
        ]
    raise SystemExit(f"unknown ablation '{name}' (try: tools plan compact turns temp model factorial)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ablation", nargs="?", default="plan",
                    help="which ablation: tools|plan|compact|turns|temp|model|factorial")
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

    # --- post-analysis (mode-specific) ---
    analysis: dict = {}

    # Headline delta for the two-arm tool ablation.
    if args.ablation == "tools" and len(arms) == 2:
        a, b = arms[0].label, arms[1].label
        drop = results[a]["pass_rate"] - results[b]["pass_rate"]
        analysis["run_bash_drop"] = round(drop, 3)
        print(f"\npass_rate drop from removing run_bash: {drop:+.3f} "
              f"({drop * 100:+.1f} percentage points)")

    # Cross-model: each model's run_bash drop, and the interaction (drop-of-drops).
    if args.ablation == "model":
        chat_drop = results["chat_all_tools"]["pass_rate"] - results["chat_no_bash"]["pass_rate"]
        reas_drop = results["reasoner_all_tools"]["pass_rate"] - results["reasoner_no_bash"]["pass_rate"]
        interaction = chat_drop - reas_drop
        analysis = {
            "chat_baseline": results["chat_all_tools"]["pass_rate"],
            "chat_no_bash": results["chat_no_bash"]["pass_rate"],
            "chat_drop": round(chat_drop, 3),
            "reasoner_baseline": results["reasoner_all_tools"]["pass_rate"],
            "reasoner_no_bash": results["reasoner_no_bash"]["pass_rate"],
            "reasoner_drop": round(reas_drop, 3),
            "cross_model_interaction": round(interaction, 3),
        }
        print(f"\nrun_bash drop | deepseek-chat:     {chat_drop:+.3f} ({chat_drop * 100:+.1f} pp)")
        print(f"run_bash drop | deepseek-reasoner: {reas_drop:+.3f} ({reas_drop * 100:+.1f} pp)")
        print(f"cross-model interaction (chat_drop - reasoner_drop): "
              f"{interaction:+.3f} ({interaction * 100:+.1f} pp)")

    # 2x2 factorial: two main effects + interaction term.
    if args.ablation == "factorial":
        b4 = results["turns4_baseline"]["pass_rate"]
        p4 = results["turns4_plan"]["pass_rate"]
        b8 = results["turns8_baseline"]["pass_rate"]
        p8 = results["turns8_plan"]["pass_rate"]
        plan_effect = ((p4 + p8) - (b4 + b8)) / 2     # mean effect of plan-first
        turns_effect = ((b8 + p8) - (b4 + p4)) / 2     # mean effect of 4->8 turns
        interaction = (p4 - b4) - (p8 - b8)            # does plan help more at tight budget?
        analysis = {
            "cells": {"turns4_baseline": b4, "turns4_plan": p4,
                      "turns8_baseline": b8, "turns8_plan": p8},
            "main_effect_plan": round(plan_effect, 3),
            "main_effect_turns": round(turns_effect, 3),
            "interaction": round(interaction, 3),
        }
        print("\n2x2 cells (pass@1):")
        print(f"            turns=4   turns=8")
        print(f"  baseline   {b4:<8} {b8}")
        print(f"  plan       {p4:<8} {p8}")
        print(f"main effect (plan-first)   : {plan_effect:+.3f} ({plan_effect * 100:+.1f} pp)")
        print(f"main effect (turns 4->8)   : {turns_effect:+.3f} ({turns_effect * 100:+.1f} pp)")
        print(f"interaction (plan4-base4)-(plan8-base8): {interaction:+.3f} ({interaction * 100:+.1f} pp)")

    if args.save:
        out = Path(args.save)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "ablation": args.ablation,
            "arms": [a.label for a in arms],
            "aggregate": results,
            "analysis": analysis,
            "per_task": per_task,
        }, indent=2), encoding="utf-8")
        print(f"\nsaved -> {out}")


if __name__ == "__main__":
    main()

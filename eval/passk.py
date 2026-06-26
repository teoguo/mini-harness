"""pass@k: run the suite k times and report variance honestly.

A single eval run is one sample. Because decoding is stochastic (and even at
temperature 0 the endpoint is not bit-exact), one run can over- or under-state
the truth. This runs the whole suite k times and reports:

  - per-task passes out of k,
  - pass@1  = fraction of individual attempts that passed (n_tasks * k attempts),
  - pass@k  = fraction of tasks that passed at least once in k attempts,
  - the spread of per-run suite pass-rates (mean / min / max).

    python3 eval/passk.py --k 3 --temp 0.7 --save eval/results/passk.json
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.runner import Config, run_suite          # noqa: E402
from eval.tasks import get_tasks                    # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--temp", type=float, default=0.7)
    ap.add_argument("--tasks", nargs="*")
    ap.add_argument("--save")
    args = ap.parse_args()

    task_ids = [t.id for t in get_tasks(args.tasks)]
    passes: dict[str, int] = {tid: 0 for tid in task_ids}
    per_run_rates: list[float] = []

    for run_i in range(args.k):
        cfg = Config(label=f"passk_{run_i}", temperature=args.temp)
        traces = run_suite(cfg, only=args.tasks)
        run_pass = 0
        for t in traces:
            if t.success:
                passes[t.task_id] += 1
                run_pass += 1
        per_run_rates.append(round(run_pass / len(traces), 3))
        print(f"  run {run_i + 1}/{args.k}: suite pass-rate {per_run_rates[-1]}")

    n = len(task_ids)
    total_attempts = n * args.k
    total_passes = sum(passes.values())
    pass_at_1 = round(total_passes / total_attempts, 3)
    pass_at_k = round(sum(1 for v in passes.values() if v > 0) / n, 3)
    spread = {
        "mean": round(statistics.mean(per_run_rates), 3),
        "min": min(per_run_rates),
        "max": max(per_run_rates),
        "stdev": round(statistics.pstdev(per_run_rates), 3) if len(per_run_rates) > 1 else 0.0,
    }

    print(f"\n=== pass@k (k={args.k}, temp={args.temp}, n={n} tasks) ===")
    print(f"pass@1 (per-attempt) : {pass_at_1}")
    print(f"pass@{args.k} (any-of-{args.k})  : {pass_at_k}")
    print(f"per-run suite pass-rate: mean {spread['mean']} "
          f"(min {spread['min']}, max {spread['max']}, stdev {spread['stdev']})")
    print("\nper-task passes / k (flaky tasks have < k):")
    for tid in task_ids:
        flag = "" if passes[tid] == args.k else "  <-- flaky"
        print(f"  {tid:16} {passes[tid]}/{args.k}{flag}")

    if args.save:
        out = Path(args.save)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "k": args.k, "temperature": args.temp, "n_tasks": n,
            "pass_at_1": pass_at_1, f"pass_at_{args.k}": pass_at_k,
            "per_run_rates": per_run_rates, "spread": spread,
            "per_task_passes": passes,
        }, indent=2), encoding="utf-8")
        print(f"\nsaved -> {out}")


if __name__ == "__main__":
    main()

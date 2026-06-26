"""Compile the saved result JSONs into a flat CSV for spreadsheets / plotting.

    python3 eval/export_csv.py            # -> eval/results/summary.csv

Reads whatever ablation_*.json / baseline.json exist in eval/results/ and writes
one row per (experiment, arm) with the aggregate metrics.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"
METRICS = ["pass_rate", "avg_turns", "avg_tool_calls", "avg_total_tokens", "avg_latency_s"]


def main() -> None:
    rows: list[dict] = []

    base = RESULTS / "baseline.json"
    if base.exists():
        d = json.loads(base.read_text())
        rows.append({"experiment": "baseline", "arm": d["config"]["label"],
                     **{m: d["profile"][m] for m in METRICS}})

    for f in sorted(RESULTS.glob("ablation_*.json")):
        d = json.loads(f.read_text())
        for arm, agg in d["aggregate"].items():
            rows.append({"experiment": d["ablation"], "arm": arm,
                         **{m: agg[m] for m in METRICS}})

    out = RESULTS / "summary.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["experiment", "arm", *METRICS])
        w.writeheader()
        w.writerows(rows)

    print(f"wrote {len(rows)} rows -> {out}")
    for r in rows:
        print(f"  {r['experiment']:10} {r['arm']:14} pass={r['pass_rate']} tok={r['avg_total_tokens']}")


if __name__ == "__main__":
    main()

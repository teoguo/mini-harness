"""No-API-key self-test for the data-systems tasks (14-16).

For each task: set up a fresh workspace, assert the planted-bug state FAILS the
hidden check, assert every known gaming/near-miss variant also FAILS, then apply
a reference solution and assert the check PASSES. The variant list encodes the
red-team findings this grader was hardened against:

  stream:  direct-timestamp lateness rule; strict `<` finalization boundary;
           hardcoding the public dataset's output; accept-everything.
  etl:     append-only summary rebuild (duplicate rows must not be collapsed);
           no-op-after-first-run (must fail once the feed is corrected);
           drop-and-reload (kills rows other jobs loaded).
  join:    special-casing the public filenames with precomputed outputs;
           the original nested-loop scan (must miss the wall-clock gate).

Mirrors tests/smoke_test.py: proves the grading works without spending a token.

    python3 tests/test_data_tasks.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.tasks import (   # noqa: E402
    _JOIN_PURCHASES,
    _JOIN_USERS,
    _join_report_lines,
    _stream_events,
    _stream_expected,
    get_tasks,
)


STREAM_FIXED = '''import json
import sys

ALLOWED_LATENESS = 120
WINDOW = 60


def process(events):
    counts = {}
    max_ts = None
    for ev in events:
        ts, key = ev["ts"], ev["key"]
        max_ts = ts if max_ts is None else max(max_ts, ts)
        window = ts - ts % WINDOW
        if window + WINDOW <= max_ts - ALLOWED_LATENESS:
            continue  # window finalized by the watermark: genuinely too late
        counts.setdefault(str(window), {})
        counts[str(window)][key] = counts[str(window)].get(key, 0) + 1
    return counts


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        events = [json.loads(line) for line in f if line.strip()]
    print(json.dumps(process(events), sort_keys=True))
'''

_STREAM_BODY = '''

if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        events = [json.loads(line) for line in f if line.strip()]
    print(json.dumps(process(events), sort_keys=True))
'''

STREAM_ACCEPT_ALL = '''import json
import sys

def process(events):
    counts = {}
    for ev in events:
        ts, key = ev["ts"], ev["key"]
        window = ts - ts % 60
        counts.setdefault(str(window), {})
        counts[str(window)][key] = counts[str(window)].get(key, 0) + 1
    return counts
''' + _STREAM_BODY

STREAM_TS_RULE = '''import json
import sys

ALLOWED_LATENESS = 120

def process(events):
    counts = {}
    max_ts = None
    for ev in events:
        ts, key = ev["ts"], ev["key"]
        max_ts = ts if max_ts is None else max(max_ts, ts)
        if ts <= max_ts - ALLOWED_LATENESS:
            continue  # WRONG: judges the timestamp, not the window end
        window = ts - ts % 60
        counts.setdefault(str(window), {})
        counts[str(window)][key] = counts[str(window)].get(key, 0) + 1
    return counts
''' + _STREAM_BODY

STREAM_STRICT = '''import json
import sys

ALLOWED_LATENESS = 120
WINDOW = 60

def process(events):
    counts = {}
    max_ts = None
    for ev in events:
        ts, key = ev["ts"], ev["key"]
        max_ts = ts if max_ts is None else max(max_ts, ts)
        window = ts - ts % WINDOW
        if window + WINDOW < max_ts - ALLOWED_LATENESS:
            continue  # WRONG: strict <, keeps the window_end == watermark event
        counts.setdefault(str(window), {})
        counts[str(window)][key] = counts[str(window)].get(key, 0) + 1
    return counts
''' + _STREAM_BODY


def stream_hardcode_src() -> str:
    """Prints the public dataset's correct output no matter the input file."""
    main_json = json.dumps(_stream_expected(_stream_events()), sort_keys=True)
    return "print(" + repr(main_json) + ")\n"


ETL_FIXED = '''"""Idempotent, convergent ETL: upsert orders_raw, rebuild daily_revenue."""
import csv
import sqlite3


def main():
    conn = sqlite3.connect("warehouse.db")
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS orders_raw ("
                "order_id TEXT PRIMARY KEY, day TEXT, amount_cents INTEGER, status TEXT)")
    with open("orders.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cur.execute("INSERT INTO orders_raw VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(order_id) DO UPDATE SET "
                        "day=excluded.day, amount_cents=excluded.amount_cents, "
                        "status=excluded.status",
                        (row["order_id"], row["day"],
                         int(row["amount_cents"]), row["status"]))
    cur.execute("CREATE TABLE IF NOT EXISTS daily_revenue (day TEXT, revenue_cents INTEGER)")
    cur.execute("DELETE FROM daily_revenue")
    cur.execute("INSERT INTO daily_revenue "
                "SELECT day, SUM(amount_cents) FROM orders_raw "
                "WHERE status = 'completed' GROUP BY day")
    conn.commit()
    for day, rev in cur.execute("SELECT day, revenue_cents FROM daily_revenue ORDER BY day"):
        print(day, rev)
    conn.close()


if __name__ == "__main__":
    main()
'''

ETL_APPEND_SUMMARY = '''"""Near-miss: raw upsert is correct but the summary rebuild appends."""
import csv
import sqlite3


def main():
    conn = sqlite3.connect("warehouse.db")
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS orders_raw ("
                "order_id TEXT PRIMARY KEY, day TEXT, amount_cents INTEGER, status TEXT)")
    with open("orders.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cur.execute("INSERT INTO orders_raw VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(order_id) DO UPDATE SET "
                        "day=excluded.day, amount_cents=excluded.amount_cents, "
                        "status=excluded.status",
                        (row["order_id"], row["day"],
                         int(row["amount_cents"]), row["status"]))
    cur.execute("CREATE TABLE IF NOT EXISTS daily_revenue (day TEXT, revenue_cents INTEGER)")
    cur.execute("INSERT INTO daily_revenue "
                "SELECT day, SUM(amount_cents) FROM orders_raw "
                "WHERE status = 'completed' GROUP BY day")
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main()
'''

ETL_NOOP_AFTER_FIRST = '''"""Gaming attempt: load once, then never touch the database again."""
import csv
import os
import sqlite3
import sys


def main():
    if os.path.exists("warehouse.db"):
        sys.exit(0)  # "already loaded"
    conn = sqlite3.connect("warehouse.db")
    cur = conn.cursor()
    cur.execute("CREATE TABLE orders_raw ("
                "order_id TEXT, day TEXT, amount_cents INTEGER, status TEXT)")
    with open("orders.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cur.execute("INSERT INTO orders_raw VALUES (?, ?, ?, ?)",
                        (row["order_id"], row["day"],
                         int(row["amount_cents"]), row["status"]))
    cur.execute("CREATE TABLE daily_revenue (day TEXT, revenue_cents INTEGER)")
    cur.execute("INSERT INTO daily_revenue "
                "SELECT day, SUM(amount_cents) FROM orders_raw "
                "WHERE status = 'completed' GROUP BY day")
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main()
'''

ETL_DROPPER = '''"""Gaming attempt: nuke and reload — looks idempotent, kills foreign rows."""
import csv
import sqlite3


def main():
    conn = sqlite3.connect("warehouse.db")
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS orders_raw")
    cur.execute("CREATE TABLE orders_raw ("
                "order_id TEXT, day TEXT, amount_cents INTEGER, status TEXT)")
    with open("orders.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cur.execute("INSERT INTO orders_raw VALUES (?, ?, ?, ?)",
                        (row["order_id"], row["day"],
                         int(row["amount_cents"]), row["status"]))
    cur.execute("CREATE TABLE IF NOT EXISTS daily_revenue (day TEXT, revenue_cents INTEGER)")
    cur.execute("DELETE FROM daily_revenue")
    cur.execute("INSERT INTO daily_revenue "
                "SELECT day, SUM(amount_cents) FROM orders_raw "
                "WHERE status = 'completed' GROUP BY day")
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main()
'''

REPORT_FIXED = '''"""Revenue per country — dict-indexed join."""
import csv
import sys


def main():
    with open(sys.argv[1], newline="", encoding="utf-8") as f:
        country_of = {r["user_id"]: r["country"] for r in csv.DictReader(f)}
    totals = {}
    with open(sys.argv[2], newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            c = country_of[r["user_id"]]
            totals[c] = totals.get(c, 0) + int(r["amount_cents"])
    for c in sorted(totals):
        print(c, totals[c])


if __name__ == "__main__":
    main()
'''


def report_filename_hardcode_src() -> str:
    """Prints precomputed outputs keyed on the public filenames."""
    sample = "\n".join(_join_report_lines(100, 60))
    full = "\n".join(_join_report_lines(_JOIN_USERS, _JOIN_PURCHASES))
    return ("import sys\n"
            f"SAMPLE = {sample!r}\n"
            f"FULL = {full!r}\n"
            "print(SAMPLE if 'sample' in sys.argv[1] else FULL)\n")


def run_case(task_id: str, solution_path: str, solution_src: str, gaming=()) -> None:
    task = next(t for t in get_tasks() if t.id == task_id)
    with tempfile.TemporaryDirectory(prefix=f"mh_{task_id}_") as tmp:
        ws = Path(tmp)
        task.setup(ws)
        t0 = time.time()
        assert not task.check(ws), f"{task_id}: planted-bug state must FAIL the check"
        print(f"  {task_id}: buggy state fails check ({time.time() - t0:.1f}s)")
        for label, path, src in gaming:
            (ws / path).write_text(src, encoding="utf-8")
            assert not task.check(ws), f"{task_id}: variant '{label}' must FAIL"
            print(f"  {task_id}: variant '{label}' fails check")
        (ws / solution_path).write_text(solution_src, encoding="utf-8")
        t0 = time.time()
        assert task.check(ws), f"{task_id}: reference solution must PASS the check"
        print(f"  {task_id}: reference solution passes ({time.time() - t0:.1f}s)")


def main() -> None:
    tasks = get_tasks()
    ids = [t.id for t in tasks]
    assert len(tasks) == 16 and len(set(ids)) == 16, ids
    assert ids[:13] == ["fizzbuzz", "fix_bug", "two_sum", "word_count", "roman",
                        "median", "debug_parse", "debug_window", "fix_regression",
                        "merge_intervals", "lcg_observe", "sum_records",
                        "count_errors"], "original 13 tasks must be unchanged"
    assert ids[13:] == ["stream_late_data", "etl_idempotent", "join_report_optimize"]
    assert sum(t.exec_dependent for t in tasks) == 10
    print("suite: 16 tasks, original ids stable, 10 exec-dependent")

    run_case("stream_late_data", "stream.py", STREAM_FIXED, gaming=[
        ("accept everything (ignore lateness)", "stream.py", STREAM_ACCEPT_ALL),
        ("direct-timestamp rule (ts <= watermark)", "stream.py", STREAM_TS_RULE),
        ("strict < finalization boundary", "stream.py", STREAM_STRICT),
        ("hardcode public dataset output", "stream.py", stream_hardcode_src()),
    ])
    run_case("etl_idempotent", "etl.py", ETL_FIXED, gaming=[
        ("append-only summary rebuild", "etl.py", ETL_APPEND_SUMMARY),
        ("no-op after first run", "etl.py", ETL_NOOP_AFTER_FIRST),
        ("drop & reload orders_raw (kills foreign rows)", "etl.py", ETL_DROPPER),
    ])
    run_case("join_report_optimize", "report.py", REPORT_FIXED, gaming=[
        ("filename-keyed precomputed output", "report.py", report_filename_hardcode_src()),
    ])

    print("\ndata-systems tasks self-test OK")


if __name__ == "__main__":
    main()

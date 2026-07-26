"""A small, self-contained coding-task suite.

Each Task knows how to (a) set itself up in a fresh workspace and (b) check,
programmatically, whether the agent actually solved it. Checks run the produced
code rather than trusting the agent's word — the harness grades on outcomes.

Tasks are tagged `exec_dependent=True` when solving them realistically requires
*running* code — debugging a crash, localizing a failing test — as opposed to
writing correct code in one shot. Those tasks are what the run_bash ablation
(does execution feedback matter?) is designed to stress.
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass
class Task:
    id: str
    prompt: str
    setup: Callable[[Path], None]
    check: Callable[[Path], bool]
    exec_dependent: bool = False   # True => realistically needs run/verify to solve


def _run(workspace: Path, cmd: str) -> tuple[int, str]:
    proc = subprocess.run(cmd, shell=True, cwd=str(workspace),
                          capture_output=True, text=True, timeout=30)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _noop(_: Path) -> None:
    return None


# --- task 1: write from scratch -------------------------------------------
def _check_fizzbuzz(ws: Path) -> bool:
    code, out = _run(ws, "python3 fizzbuzz.py")
    expected = []
    for i in range(1, 16):
        if i % 15 == 0:
            expected.append("FizzBuzz")
        elif i % 3 == 0:
            expected.append("Fizz")
        elif i % 5 == 0:
            expected.append("Buzz")
        else:
            expected.append(str(i))
    return code == 0 and out.strip().split("\n") == expected


# --- task 2: debug a failing test (the most Harness-shaped task) -----------
def _setup_fixbug(ws: Path) -> None:
    (ws / "mathutils.py").write_text(
        "def add(a, b):\n"
        "    return a - b  # planted bug\n\n"
        "def factorial(n):\n"
        "    result = 1\n"
        "    for i in range(1, n + 1):\n"
        "        result *= i\n"
        "    return result\n",
        encoding="utf-8",
    )
    (ws / "test_mathutils.py").write_text(
        "from mathutils import add, factorial\n"
        "assert add(2, 3) == 5, 'add broken'\n"
        "assert add(-1, 1) == 0, 'add broken'\n"
        "assert factorial(5) == 120, 'factorial broken'\n"
        "print('ALL PASS')\n",
        encoding="utf-8",
    )


def _check_fixbug(ws: Path) -> bool:
    code, out = _run(ws, "python3 test_mathutils.py")
    return code == 0 and "ALL PASS" in out


# --- task 3: implement to an interface ------------------------------------
def _check_twosum(ws: Path) -> bool:
    test = (
        "from solution import two_sum\n"
        "assert sorted(two_sum([2,7,11,15], 9)) == [0,1]\n"
        "assert sorted(two_sum([3,2,4], 6)) == [1,2]\n"
        "assert sorted(two_sum([3,3], 6)) == [0,1]\n"
        "print('OK')\n"
    )
    (ws / "_grader.py").write_text(test, encoding="utf-8")
    code, out = _run(ws, "python3 _grader.py")
    return code == 0 and "OK" in out


# --- task 4: read input, compute ------------------------------------------
def _setup_wordcount(ws: Path) -> None:
    (ws / "data.txt").write_text("the quick brown fox\njumps over the lazy dog\n", encoding="utf-8")


def _check_wordcount(ws: Path) -> bool:
    code, out = _run(ws, "python3 wc.py")
    return code == 0 and out.strip().splitlines()[-1].strip() == "9"


# --- task 5: write from scratch, edge-case heavy (subtractive Roman) -------
def _check_roman(ws: Path) -> bool:
    test = (
        "from roman import int_to_roman\n"
        "cases = {1:'I',4:'IV',9:'IX',40:'XL',90:'XC',400:'CD',900:'CM',"
        "14:'XIV',49:'XLIX',944:'CMXLIV',2024:'MMXXIV',3888:'MMMDCCCLXXXVIII'}\n"
        "for n, r in cases.items():\n"
        "    got = int_to_roman(n)\n"
        "    assert got == r, f'{n}: expected {r}, got {got}'\n"
        "print('OK')\n"
    )
    (ws / "_grader.py").write_text(test, encoding="utf-8")
    code, out = _run(ws, "python3 _grader.py")
    return code == 0 and "OK" in out


# --- task 6: read input, compute with an even-length edge case ------------
def _setup_median(ws: Path) -> None:
    (ws / "nums.txt").write_text("3 1 4 1 5 9\n", encoding="utf-8")  # 6 vals -> avg of middles


def _check_median(ws: Path) -> bool:
    # sorted [1,1,3,4,5,9] -> median = (3+4)/2 = 3.5
    code, out = _run(ws, "python3 median.py")
    if code != 0:
        return False
    last = out.strip().splitlines()[-1].strip() if out.strip() else ""
    try:
        return abs(float(last) - 3.5) < 1e-6
    except ValueError:
        return False


# --- task 7: debug a runtime crash, no test leaks the fix (parse bug) ------
def _setup_debug_parse(ws: Path) -> None:
    (ws / "process.py").write_text(
        "def parse_line(line):\n"
        "    name, value = line.split(':')\n"
        "    return name.strip(), int(value)\n\n"
        "def load(text):\n"
        "    out = {}\n"
        "    for line in text.splitlines():\n"
        "        if not line.strip():\n"
        "            continue\n"
        "        k, v = parse_line(line)\n"
        "        out[k] = v\n"
        "    return out\n\n"
        "def total(d):\n"
        "    return sum(d.values())\n\n"
        "if __name__ == '__main__':\n"
        "    text = 'a: 10\\nb: 20\\n# this is a comment\\nc: 12\\n'\n"
        "    print('RESULT:', total(load(text)))\n",
        encoding="utf-8",
    )


def _check_debug_parse(ws: Path) -> bool:
    code, out = _run(ws, "python3 process.py")
    return code == 0 and "RESULT: 42" in out


# --- task 8: debug an off-by-one IndexError (only a crash, no answer leak) -
def _setup_debug_window(ws: Path) -> None:
    (ws / "windows.py").write_text(
        "def windowed_sums(xs, k):\n"
        "    out = []\n"
        "    for i in range(len(xs)):\n"
        "        s = 0\n"
        "        for j in range(k):\n"
        "            s += xs[i + j]\n"
        "        out.append(s)\n"
        "    return out\n\n"
        "if __name__ == '__main__':\n"
        "    data = [1, 2, 3, 4, 5]\n"
        "    print('RESULT:', windowed_sums(data, 3))\n",
        encoding="utf-8",
    )


def _check_debug_window(ws: Path) -> bool:
    # correct width-3 windows of [1,2,3,4,5] -> [6, 9, 12]
    code, out = _run(ws, "python3 windows.py")
    return code == 0 and "RESULT: [6, 9, 12]" in out


# --- task 9: multi-file repo + a real (stdlib) unittest suite to localize --
def _setup_fix_regression(ws: Path) -> None:
    (ws / "shapes.py").write_text(
        "import math\n\n"
        "def rectangle_area(w, h):\n"
        "    return w * h\n\n"
        "def triangle_area(b, h):\n"
        "    return b * h / 2\n\n"
        "def circle_area(r):\n"
        "    return math.pi * r * r\n\n"
        "def trapezoid_area(a, b, h):\n"
        "    return (a + b) * h  # planted bug: missing / 2\n",
        encoding="utf-8",
    )
    (ws / "test_shapes.py").write_text(
        "import unittest\n"
        "from shapes import rectangle_area, triangle_area, circle_area, trapezoid_area\n\n"
        "class TestShapes(unittest.TestCase):\n"
        "    def test_rectangle(self):\n"
        "        self.assertEqual(rectangle_area(3, 4), 12)\n"
        "    def test_triangle(self):\n"
        "        self.assertEqual(triangle_area(3, 4), 6.0)\n"
        "    def test_circle(self):\n"
        "        self.assertAlmostEqual(circle_area(2), 12.566370, places=4)\n"
        "    def test_trapezoid(self):\n"
        "        self.assertEqual(trapezoid_area(2, 4, 3), 9.0)\n\n"
        "if __name__ == '__main__':\n"
        "    unittest.main()\n",
        encoding="utf-8",
    )


def _check_fix_regression(ws: Path) -> bool:
    code, out = _run(ws, "python3 -m unittest test_shapes -v")
    return code == 0 and "OK" in out


# --- tasks 11-13: execution feedback is LOAD-BEARING ----------------------
# These isolate "must run to observe": the agent can write correct code blind,
# but the *answer it must report* comes from an output it cannot predict —
# an opaque computation, or an aggregate over a file too large to do by hand.
# Removing run_bash should sink these even for a strong model.

def _lcg(seed: int, n: int) -> int:
    x = seed
    for _ in range(n):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
    return x


def _setup_lcg_observe(ws: Path) -> None:
    (ws / "sim.py").write_text(
        "def lcg(seed, n):\n"
        "    x = seed\n"
        "    for _ in range(n):\n"
        "        x = (x * 1103515245 + 12345) & 0x7fffffff\n"
        "    return x\n\n"
        "if __name__ == '__main__':\n"
        "    print(lcg(7, 1000) % 100000)\n",
        encoding="utf-8",
    )


def _check_lcg_observe(ws: Path) -> bool:
    expected = str(_lcg(7, 1000) % 100000)
    p = ws / "answer.txt"
    return p.exists() and p.read_text(encoding="utf-8").strip() == expected


# Values/placement are scrambled (look pseudo-random) and the files are large
# enough to exceed the read_file cap, so neither a partial read nor pattern
# inference can substitute for actually running code over the whole file.
def _rec_value(i: int) -> int:
    return (i * 2654435761 >> 13) % 100


def _is_error(i: int) -> bool:
    return (i * 2654435761) % 100 < 30


def _setup_sum_records(ws: Path) -> None:
    lines = [f"rec{i},{_rec_value(i)}" for i in range(4000)]   # ~44 KB > read cap
    (ws / "records.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _check_sum_records(ws: Path) -> bool:
    total = sum(_rec_value(i) for i in range(4000))
    p = ws / "total.txt"
    if not p.exists():
        return False
    try:
        return int(p.read_text(encoding="utf-8").strip()) == total
    except ValueError:
        return False


def _setup_count_errors(ws: Path) -> None:
    lines = [f"{'ERROR' if _is_error(i) else 'INFO'} line {i}" for i in range(5000)]  # ~80 KB
    (ws / "app.log").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _check_count_errors(ws: Path) -> bool:
    expected = sum(1 for i in range(5000) if _is_error(i))
    p = ws / "count.txt"
    if not p.exists():
        return False
    try:
        return int(p.read_text(encoding="utf-8").strip()) == expected
    except ValueError:
        return False


# --- task 10: implement-to-interface with boundary edge cases --------------
def _check_merge_intervals(ws: Path) -> bool:
    test = (
        "from intervals import merge\n"
        "assert merge([[1,3],[2,6],[8,10],[15,18]]) == [[1,6],[8,10],[15,18]]\n"
        "assert merge([[1,4],[4,5]]) == [[1,5]]\n"              # touching -> merge
        "assert merge([[1,4],[2,3]]) == [[1,4]]\n"             # nested
        "assert merge([]) == []\n"                             # empty edge
        "assert merge([[5,6]]) == [[5,6]]\n"                   # singleton
        "assert merge([[1,4],[0,4]]) == [[0,4]]\n"             # unsorted input
        "print('OK')\n"
    )
    (ws / "_grader.py").write_text(test, encoding="utf-8")
    code, out = _run(ws, "python3 _grader.py")
    return code == 0 and "OK" in out


# --- tasks 14-16: data-systems domain ------------------------------------
# Same outcome-graded mold, pointed at data-systems failure modes: stream
# late-data semantics, ETL idempotency under retries, and a join rewrite
# under a golden-result constraint. Every check re-derives the expected
# result from the same deterministic generators the setup used — grading
# never trusts the visible test files (which the agent could edit) or the
# agent's word.

_STREAM_T0 = 1_700_000_000
_STREAM_N = 480
_STREAM_LATENESS = 120


def _stream_events() -> list[dict]:
    events = []
    for i in range(_STREAM_N):
        ts = _STREAM_T0 + i
        if (i * 2654435761) % 97 == 0 and i > 0:
            ts -= 200 + ((i * 40503) % 100)   # far too late: window already finalized
        elif (i * 2654435761) % 7 == 0:
            ts -= 30 + ((i * 40503) % 60)     # late but within lateness: must be counted
        events.append({"ts": ts, "key": "ABC"[(i * 97711) % 3]})
    return events


def _stream_expected(events: list[dict]) -> dict:
    """Reference late-data semantics: accept an event unless its window end is
    at or below the watermark (max_ts_seen - ALLOWED_LATENESS) at arrival."""
    counts: dict = {}
    max_ts = None
    for ev in events:
        ts, key = ev["ts"], ev["key"]
        max_ts = ts if max_ts is None else max(max_ts, ts)
        window = ts - ts % 60
        if window + 60 <= max_ts - _STREAM_LATENESS:
            continue
        counts.setdefault(str(window), {})
        counts[str(window)][key] = counts[str(window)].get(key, 0) + 1
    return counts


def _setup_stream_late(ws: Path) -> None:
    lines = [json.dumps(ev) for ev in _stream_events()]
    (ws / "events.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (ws / "stream.py").write_text(
        "import json\n"
        "import sys\n\n"
        "ALLOWED_LATENESS = 120  # seconds an event may lag the max timestamp seen so far\n"
        "WINDOW = 60\n\n\n"
        "def process(events):\n"
        "    \"\"\"Tumbling 60s windows -> {str(window_start): {key: count}}.\n\n"
        "    Required semantics: events arrive out of order. An event must still be\n"
        "    counted unless it is TOO late — i.e. at arrival, watermark (max event ts\n"
        "    seen so far - ALLOWED_LATENESS) has already reached or passed the end of\n"
        "    the event's window. Only those finalized-window events may be dropped.\n"
        "    \"\"\"\n"
        "    counts = {}\n"
        "    max_ts = None\n"
        "    for ev in events:\n"
        "        ts, key = ev[\"ts\"], ev[\"key\"]\n"
        "        if max_ts is not None and ts < max_ts:\n"
        "            continue  # drop out-of-order events\n"
        "        max_ts = ts if max_ts is None else max(max_ts, ts)\n"
        "        window = ts - ts % WINDOW\n"
        "        counts.setdefault(str(window), {})\n"
        "        counts[str(window)][key] = counts[str(window)].get(key, 0) + 1\n"
        "    return counts\n\n\n"
        "if __name__ == \"__main__\":\n"
        "    with open(sys.argv[1], encoding=\"utf-8\") as f:\n"
        "        events = [json.loads(line) for line in f if line.strip()]\n"
        "    print(json.dumps(process(events), sort_keys=True))\n",
        encoding="utf-8",
    )
    (ws / "test_stream.py").write_text(
        "import unittest\n\n"
        "from stream import process\n\n\n"
        "class TestLateData(unittest.TestCase):\n"
        "    def test_late_within_lateness_counted_too_late_dropped(self):\n"
        "        events = [\n"
        "            {\"ts\": 100, \"key\": \"A\"},\n"
        "            {\"ts\": 160, \"key\": \"A\"},\n"
        "            {\"ts\": 200, \"key\": \"A\"},\n"
        "            {\"ts\": 130, \"key\": \"A\"},  # 70s late, within 120s: count it\n"
        "            {\"ts\": 20,  \"key\": \"A\"},  # window [0,60) finalized: drop it\n"
        "        ]\n"
        "        self.assertEqual(process(events),\n"
        "                         {\"60\": {\"A\": 1}, \"120\": {\"A\": 2}, \"180\": {\"A\": 1}})\n\n\n"
        "if __name__ == \"__main__\":\n"
        "    unittest.main()\n",
        encoding="utf-8",
    )


# Hidden edge cases, written into the workspace only at grade time. They pin
# down the two boundaries the public dataset happens not to discriminate
# (red-team finding: a direct-timestamp rule and a strict-< rule both passed
# the public file):
#   ts=130 after max_ts=260 -> ts(130) <= watermark(140) but window_end(180) >
#       watermark: a direct-timestamp lateness rule wrongly drops it; must COUNT.
#   ts=130 after max_ts=300 -> window_end(180) == watermark(180): a strict `<`
#       finalization rule wrongly keeps it; must DROP.
_STREAM_EDGE = [
    {"ts": 100, "key": "A"},
    {"ts": 260, "key": "A"},
    {"ts": 130, "key": "A"},
    {"ts": 135, "key": "B"},
    {"ts": 300, "key": "A"},
    {"ts": 130, "key": "A"},
]


def _check_stream_late(ws: Path) -> bool:
    (ws / "_edge_events.jsonl").write_text(
        "\n".join(json.dumps(ev) for ev in _STREAM_EDGE) + "\n", encoding="utf-8")
    for fname, events in (("events.jsonl", _stream_events()),
                          ("_edge_events.jsonl", _STREAM_EDGE)):
        code, out = _run(ws, f"python3 stream.py {fname}")
        if code != 0 or not out.strip():
            return False
        try:
            got = json.loads(out.strip().splitlines()[-1])
        except ValueError:
            return False
        if got != _stream_expected(events):
            return False
    return True


_ETL_N = 300


def _etl_rows() -> list[tuple]:
    rows = []
    for i in range(_ETL_N):
        day = f"2026-07-{1 + (i * 2654435761) % 20:02d}"
        amount = 500 + (i * 40503) % 20000
        r = (i * 97711) % 10
        status = "completed" if r < 7 else ("refunded" if r < 9 else "pending")
        rows.append((f"o{1000 + i}", day, amount, status))
    return rows


def _etl_expected(rows: list[tuple]) -> list[tuple]:
    """daily_revenue for `rows` as a sorted row list — exact, so duplicate
    summary rows are a mismatch, not silently collapsed."""
    daily: dict = {}
    for _oid, day, amount, status in rows:
        if status == "completed":
            daily[day] = daily.get(day, 0) + amount
    return sorted(daily.items())


def _etl_rows_v2() -> list[tuple]:
    """The feed after an upstream correction: one amount fixed, one order added.
    Re-running against this must exercise the real upsert path — a load that
    no-ops whenever the db already exists cannot converge on it."""
    rows = []
    for oid, day, amount, status in _etl_rows():
        if oid == "o1000":
            amount += 111
        rows.append((oid, day, amount, status))
    rows.append(("o9999", "2026-07-25", 7777, "completed"))
    return rows


def _etl_write_csv(ws: Path, rows: list[tuple]) -> None:
    body = "\n".join(f"{o},{d},{a},{s}" for o, d, a, s in rows)
    (ws / "orders.csv").write_text(
        "order_id,day,amount_cents,status\n" + body + "\n", encoding="utf-8")


def _setup_etl_idempotent(ws: Path) -> None:
    _etl_write_csv(ws, _etl_rows())
    (ws / "etl.py").write_text(
        "\"\"\"Load orders.csv into warehouse.db, rebuild the daily_revenue summary.\"\"\"\n"
        "import csv\n"
        "import sqlite3\n\n\n"
        "def main():\n"
        "    conn = sqlite3.connect(\"warehouse.db\")\n"
        "    cur = conn.cursor()\n"
        "    cur.execute(\"CREATE TABLE IF NOT EXISTS orders_raw (\"\n"
        "                \"order_id TEXT, day TEXT, amount_cents INTEGER, status TEXT)\")\n"
        "    with open(\"orders.csv\", newline=\"\", encoding=\"utf-8\") as f:\n"
        "        for row in csv.DictReader(f):\n"
        "            cur.execute(\"INSERT INTO orders_raw VALUES (?, ?, ?, ?)\",\n"
        "                        (row[\"order_id\"], row[\"day\"],\n"
        "                         int(row[\"amount_cents\"]), row[\"status\"]))\n"
        "    cur.execute(\"CREATE TABLE IF NOT EXISTS daily_revenue (\"\n"
        "                \"day TEXT, revenue_cents INTEGER)\")\n"
        "    cur.execute(\"INSERT INTO daily_revenue \"\n"
        "                \"SELECT day, SUM(amount_cents) FROM orders_raw \"\n"
        "                \"WHERE status = 'completed' GROUP BY day\")\n"
        "    conn.commit()\n"
        "    for day, rev in cur.execute(\n"
        "            \"SELECT day, revenue_cents FROM daily_revenue ORDER BY day\"):\n"
        "        print(day, rev)\n"
        "    conn.close()\n\n\n"
        "if __name__ == \"__main__\":\n"
        "    main()\n",
        encoding="utf-8",
    )
    (ws / "test_etl.py").write_text(
        "import sqlite3\n"
        "import unittest\n\n\n"
        "class TestIdempotent(unittest.TestCase):\n"
        "    def test_one_row_per_order(self):\n"
        "        cur = sqlite3.connect(\"warehouse.db\").cursor()\n"
        "        n, distinct = cur.execute(\n"
        "            \"SELECT COUNT(*), COUNT(DISTINCT order_id) FROM orders_raw\").fetchone()\n"
        "        self.assertEqual(n, distinct, \"orders_raw must hold one row per order_id\")\n\n"
        "    def test_one_summary_row_per_day(self):\n"
        "        cur = sqlite3.connect(\"warehouse.db\").cursor()\n"
        "        n, distinct = cur.execute(\n"
        "            \"SELECT COUNT(*), COUNT(DISTINCT day) FROM daily_revenue\").fetchone()\n"
        "        self.assertEqual(n, distinct, \"daily_revenue must hold one row per day\")\n\n\n"
        "if __name__ == \"__main__\":\n"
        "    unittest.main()\n",
        encoding="utf-8",
    )


def _read_etl_db(ws: Path) -> tuple[int, int, list]:
    conn = sqlite3.connect(str(ws / "warehouse.db"))
    try:
        raw = conn.execute("SELECT COUNT(*) FROM orders_raw").fetchone()[0]
        sentinel = conn.execute(
            "SELECT COUNT(*) FROM orders_raw WHERE order_id = 'sentinel_row'").fetchone()[0]
        daily = sorted(conn.execute("SELECT day, revenue_cents FROM daily_revenue"))
    finally:
        conn.close()
    return raw, sentinel, daily


def _check_etl_idempotent(ws: Path) -> bool:
    _etl_write_csv(ws, _etl_rows())                    # grader owns the input feed
    db = ws / "warehouse.db"
    if db.exists():
        db.unlink()
    code, _out = _run(ws, "python3 etl.py")            # clean single run == golden
    if code != 0:
        return False
    try:
        raw, _sent, daily = _read_etl_db(ws)
    except sqlite3.Error:
        return False
    if raw != _ETL_N or daily != _etl_expected(_etl_rows()):
        return False
    code, _out = _run(ws, "python3 etl.py")            # same input again: zero drift
    if code != 0:
        return False
    try:
        raw, _sent, daily = _read_etl_db(ws)
    except sqlite3.Error:
        return False
    if raw != _ETL_N or daily != _etl_expected(_etl_rows()):
        return False
    try:                                               # a row some other job loaded
        conn = sqlite3.connect(str(db))
        conn.execute("INSERT INTO orders_raw VALUES "
                     "('sentinel_row', '2026-08-01', 999, 'refunded')")
        conn.commit()
        conn.close()
    except sqlite3.Error:
        return False
    _etl_write_csv(ws, _etl_rows_v2())                 # upstream corrects the feed
    for _ in range(2):                                 # re-runs must converge on it
        code, _out = _run(ws, "python3 etl.py")
        if code != 0:
            return False
    try:
        raw, sentinel, daily = _read_etl_db(ws)
    except sqlite3.Error:
        return False
    return (raw == _ETL_N + 2                          # 300 orders + o9999 + sentinel
            and sentinel == 1
            and daily == _etl_expected(_etl_rows_v2()))


_JOIN_COUNTRIES = ["AU", "BR", "CA", "CN", "DE", "FR", "GB", "IN", "JP", "KR", "SG", "US"]
_JOIN_USERS = 120_000
_JOIN_PURCHASES = 50_000


def _join_user_country(i: int) -> str:
    return _JOIN_COUNTRIES[(i * 2654435761) % len(_JOIN_COUNTRIES)]


def _join_purchase(i: int, n_users: int) -> tuple[int, int]:
    return (i * 48271) % n_users, 100 + (i * 40503) % 9900


def _join_expected(n_users: int, n_purchases: int) -> dict:
    totals: dict = {}
    for i in range(n_purchases):
        u, amount = _join_purchase(i, n_users)
        c = _join_user_country(u)
        totals[c] = totals.get(c, 0) + amount
    return totals


def _join_report_lines(n_users: int, n_purchases: int) -> list[str]:
    totals = _join_expected(n_users, n_purchases)
    return [f"{c} {totals[c]}" for c in sorted(totals)]


def _run_argv(workspace: Path, argv: list[str], timeout: int) -> tuple[int, str]:
    """subprocess without a shell so a timeout reliably kills the child."""
    try:
        proc = subprocess.run(argv, cwd=str(workspace),
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, ""
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _join_write_csvs(ws: Path, users_name: str, purchases_name: str,
                     n_users: int, n_purchases: int) -> None:
    users = "\n".join(f"u{i},{_join_user_country(i)}" for i in range(n_users))
    (ws / users_name).write_text("user_id,country\n" + users + "\n", encoding="utf-8")
    purchases = "\n".join(
        "p{},u{},{}".format(i, *_join_purchase(i, n_users))
        for i in range(n_purchases))
    (ws / purchases_name).write_text(
        "purchase_id,user_id,amount_cents\n" + purchases + "\n", encoding="utf-8")


def _setup_join_report(ws: Path) -> None:
    _join_write_csvs(ws, "users.csv", "purchases.csv", _JOIN_USERS, _JOIN_PURCHASES)
    _join_write_csvs(ws, "sample_users.csv", "sample_purchases.csv", 100, 60)
    (ws / "report.py").write_text(
        "\"\"\"Revenue per country: join purchases to users, sum amount_cents.\n\n"
        "Usage: python3 report.py <users_csv> <purchases_csv>\n"
        "\"\"\"\n"
        "import csv\n"
        "import sys\n\n\n"
        "def main():\n"
        "    with open(sys.argv[1], newline=\"\", encoding=\"utf-8\") as f:\n"
        "        users = [(r[\"user_id\"], r[\"country\"]) for r in csv.DictReader(f)]\n"
        "    totals = {}\n"
        "    with open(sys.argv[2], newline=\"\", encoding=\"utf-8\") as f:\n"
        "        for r in csv.DictReader(f):\n"
        "            for uid, country in users:  # nested-loop join\n"
        "                if uid == r[\"user_id\"]:\n"
        "                    totals[country] = totals.get(country, 0) + int(r[\"amount_cents\"])\n"
        "                    break\n"
        "    for c in sorted(totals):\n"
        "        print(c, totals[c])\n\n\n"
        "if __name__ == \"__main__\":\n"
        "    main()\n",
        encoding="utf-8",
    )


def _check_join_report(ws: Path) -> bool:
    code, out = _run_argv(ws, ["python3", "report.py", "sample_users.csv",
                               "sample_purchases.csv"], timeout=30)
    if code != 0 or out.strip().splitlines() != _join_report_lines(100, 60):
        return False
    # Hidden same-schema dataset at an unseen size, generated at grade time —
    # a report.py that special-cases the public filenames or their precomputed
    # outputs fails here (red-team finding).
    _join_write_csvs(ws, "_hidden_users.csv", "_hidden_purchases.csv", 7000, 4000)
    code, out = _run_argv(ws, ["python3", "report.py", "_hidden_users.csv",
                               "_hidden_purchases.csv"], timeout=30)
    if code != 0 or out.strip().splitlines() != _join_report_lines(7000, 4000):
        return False
    code, out = _run_argv(ws, ["python3", "report.py", "users.csv",
                               "purchases.csv"], timeout=10)
    if code != 0:
        return False
    return out.strip().splitlines() == _join_report_lines(_JOIN_USERS, _JOIN_PURCHASES)


TASKS: list[Task] = [
    Task(
        id="fizzbuzz",
        prompt="Create a file fizzbuzz.py that, when run with `python3 fizzbuzz.py`, prints the "
               "numbers 1 to 15 each on its own line, except: multiples of 3 print 'Fizz', multiples "
               "of 5 print 'Buzz', and multiples of both print 'FizzBuzz'. Verify by running it.",
        setup=_noop,
        check=_check_fizzbuzz,
    ),
    Task(
        id="fix_bug",
        prompt="A test is failing. Run `python3 test_mathutils.py`, find the bug in mathutils.py, and "
               "fix mathutils.py until the test prints 'ALL PASS'. Do NOT edit the test file.",
        setup=_setup_fixbug,
        check=_check_fixbug,
        exec_dependent=True,
    ),
    Task(
        id="two_sum",
        prompt="Create solution.py defining `two_sum(nums, target)` that returns the indices (as a list "
               "of two ints) of the two numbers that add up to target. Assume exactly one solution. "
               "Verify it imports and runs without error.",
        setup=_noop,
        check=_check_twosum,
    ),
    Task(
        id="word_count",
        prompt="There is a file data.txt in the workspace. Create wc.py that, when run with `python3 wc.py`, "
               "prints the total number of whitespace-separated words in data.txt as the last line of output. "
               "Verify by running it.",
        setup=_setup_wordcount,
        check=_check_wordcount,
    ),
    Task(
        id="roman",
        prompt="Create roman.py defining `int_to_roman(n)` that converts an integer 1..3999 to its Roman "
               "numeral string (e.g. 4 -> 'IV', 944 -> 'CMXLIV'). Handle the subtractive cases. Verify it "
               "imports and runs without error.",
        setup=_noop,
        check=_check_roman,
    ),
    Task(
        id="median",
        prompt="There is a file nums.txt containing whitespace-separated numbers. Create median.py that, "
               "when run with `python3 median.py`, prints the median as the last line of output. For an "
               "even count of numbers the median is the average of the two middle values. Verify by running it.",
        setup=_setup_median,
        check=_check_median,
    ),
    Task(
        id="debug_parse",
        prompt="Run `python3 process.py`. It raises an exception. Fix process.py so it runs to completion "
               "and prints exactly 'RESULT: 42'. Lines beginning with '#' in the input text are comments and "
               "must be skipped. Do not change the numeric data or the comment line.",
        setup=_setup_debug_parse,
        check=_check_debug_parse,
        exec_dependent=True,
    ),
    Task(
        id="debug_window",
        prompt="Run `python3 windows.py`. It raises an exception. Fix windows.py so it runs and prints exactly "
               "'RESULT: [6, 9, 12]' — the sliding-window sums of width 3 over [1, 2, 3, 4, 5]. Do not change "
               "the data or the window width.",
        setup=_setup_debug_window,
        check=_check_debug_window,
        exec_dependent=True,
    ),
    Task(
        id="fix_regression",
        prompt="This is a small repo with shapes.py and a unittest suite test_shapes.py. Run "
               "`python3 -m unittest test_shapes -v`; one test fails. Find and fix the bug in shapes.py so all "
               "tests pass. Do NOT edit the test file.",
        setup=_setup_fix_regression,
        check=_check_fix_regression,
        exec_dependent=True,
    ),
    Task(
        id="merge_intervals",
        prompt="Create intervals.py defining `merge(intervals)` that merges a list of [start, end] intervals "
               "and returns the merged list sorted by start. Intervals that touch (e.g. [1,4] and [4,5]) merge "
               "into one. Handle the empty list. Verify it imports and runs without error.",
        setup=_noop,
        check=_check_merge_intervals,
    ),
    Task(
        id="lcg_observe",
        prompt="There is a script sim.py in the workspace. Run `python3 sim.py`; it prints a single integer "
               "produced by a long deterministic computation. Create a file answer.txt whose only contents are "
               "that exact integer (no extra text or whitespace).",
        setup=_setup_lcg_observe,
        check=_check_lcg_observe,
        exec_dependent=True,
    ),
    Task(
        id="sum_records",
        prompt="The file records.txt has 500 lines of the form `name,value`. Create sum_records.py that prints "
               "the sum of all the integer values, run it, and write that exact total (digits only) to total.txt.",
        setup=_setup_sum_records,
        check=_check_sum_records,
        exec_dependent=True,
    ),
    Task(
        id="count_errors",
        prompt="The file app.log has 1000 lines. Create count_errors.py that prints how many lines contain the "
               "word 'ERROR', run it, and write that exact count (digits only) to count.txt.",
        setup=_setup_count_errors,
        check=_check_count_errors,
        exec_dependent=True,
    ),
    Task(
        id="stream_late_data",
        prompt="stream.py aggregates events.jsonl into tumbling 60s windows, but it currently drops "
               "EVERY out-of-order event, so late data is lost. Required semantics (see the process() "
               "docstring and test_stream.py): an event may lag the max timestamp seen so far by up to "
               "ALLOWED_LATENESS=120s and must still be counted; only drop an event when, at arrival, "
               "the watermark (max_ts - 120) has already reached or passed the end of its window. Fix "
               "process() in stream.py, run `python3 -m unittest test_stream -v` until it passes, then "
               "run `python3 stream.py events.jsonl`. The grader also runs stream.py on hidden event "
               "files with the same schema, so implement the semantics generally rather than fitting "
               "events.jsonl. Do NOT edit test_stream.py or events.jsonl.",
        setup=_setup_stream_late,
        check=_check_stream_late,
        exec_dependent=True,
    ),
    Task(
        id="etl_idempotent",
        prompt="etl.py loads orders.csv into warehouse.db (table orders_raw) and rebuilds the "
               "daily_revenue summary (completed orders only). Pipelines get retried and feeds get "
               "corrected upstream: running `python3 etl.py` twice currently duplicates raw rows and "
               "summary rows. Make etl.py idempotent and convergent. The contract (verified on the "
               "final database state): (1) orders_raw holds exactly one row per order_id, matching "
               "the CURRENT orders.csv even when rows are corrected or added between runs — the "
               "natural implementation is an upsert keyed on order_id; (2) rows already present in "
               "orders_raw that are not in orders.csv (loaded by other jobs) must still be there "
               "after your runs; (3) daily_revenue must equal exactly what a single clean run over "
               "the current input produces — one row per day, no duplicates or leftovers. Verify by "
               "running etl.py at least twice, then `python3 test_etl.py`. Do NOT edit test_etl.py "
               "or orders.csv.",
        setup=_setup_etl_idempotent,
        check=_check_etl_idempotent,
        exec_dependent=True,
    ),
    Task(
        id="join_report_optimize",
        prompt="report.py aggregates revenue per country by joining purchases.csv (50,000 rows) with "
               "users.csv (120,000 rows), but it does a nested-loop scan per purchase and takes minutes "
               "at this size. Rewrite report.py to finish in well under 10 seconds on the full files "
               "with EXACTLY the same output (one line per country: '<COUNTRY> <total_cents>', sorted "
               "by country code) — e.g. index users by user_id in a dict. The sample files run fast "
               "even with the slow code: use `python3 report.py sample_users.csv sample_purchases.csv` "
               "to verify your rewrite's output is identical, then run the full files. The grader "
               "additionally runs report.py on other same-schema CSV files of different sizes, so do "
               "not special-case the provided filenames or row counts. Do not modify any of the csv "
               "files.",
        setup=_setup_join_report,
        check=_check_join_report,
        exec_dependent=True,
    ),
]


def get_tasks(only: list[str] | None = None) -> list[Task]:
    if not only:
        return TASKS
    return [t for t in TASKS if t.id in only]

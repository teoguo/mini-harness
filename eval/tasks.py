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
]


def get_tasks(only: list[str] | None = None) -> list[Task]:
    if not only:
        return TASKS
    return [t for t in TASKS if t.id in only]

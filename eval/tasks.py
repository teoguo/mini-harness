"""A small, self-contained coding-task suite.

Each Task knows how to (a) set itself up in a fresh workspace and (b) check,
programmatically, whether the agent actually solved it. Checks run the produced
code rather than trusting the agent's word — the harness grades on outcomes.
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


def _run(workspace: Path, cmd: str) -> tuple[int, str]:
    proc = subprocess.run(cmd, shell=True, cwd=str(workspace),
                          capture_output=True, text=True, timeout=30)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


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


def _noop(_: Path) -> None:
    return None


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
]


def get_tasks(only: list[str] | None = None) -> list[Task]:
    if not only:
        return TASKS
    return [t for t in TASKS if t.id in only]

"""No-API-key smoke test: prove the harness plumbing works with a scripted
fake model. Validates the agent loop, tool dispatch, sandboxing, tracing, and
the eval grader without spending a token.

    python3 tests/smoke_test.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.agent import Agent          # noqa: E402
from harness.llm import LLMResponse      # noqa: E402
from eval.tasks import get_tasks         # noqa: E402
from eval.runner import RUNS_DIR         # noqa: E402

FIZZBUZZ = "\n".join(
    "FizzBuzz" if i % 15 == 0 else "Fizz" if i % 3 == 0 else "Buzz" if i % 5 == 0 else str(i)
    for i in range(1, 16)
)


def _tool_call(cid: str, name: str, args: dict) -> dict:
    return {"id": cid, "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


class FakeClient:
    """Scripts a 3-turn solve of fizzbuzz: write -> run -> finish."""
    def __init__(self):
        self.turn = 0
        src = "for i in range(1, 16):\n"
        src += "    print('FizzBuzz' if i%15==0 else 'Fizz' if i%3==0 else 'Buzz' if i%5==0 else i)\n"
        self.script = [
            [_tool_call("c1", "write_file", {"path": "fizzbuzz.py", "content": src})],
            [_tool_call("c2", "run_bash", {"command": "python3 fizzbuzz.py"})],
            [],  # no tool calls => done
        ]

    def chat(self, messages, tools=None) -> LLMResponse:
        calls = self.script[self.turn]
        self.turn += 1
        return LLMResponse(
            content="done" if not calls else None,
            tool_calls=calls,
            prompt_tokens=100, completion_tokens=20, latency_s=0.0,
            raw_message={"role": "assistant", "content": None, "tool_calls": calls},
        )


def main() -> None:
    task = next(t for t in get_tasks() if t.id == "fizzbuzz")
    ws = RUNS_DIR / "smoke" / "fizzbuzz"
    ws.mkdir(parents=True, exist_ok=True)
    task.setup(ws)

    agent = Agent(FakeClient(), max_turns=6, verbose=True)
    result = agent.run("fizzbuzz", task.prompt, ws)

    assert (ws / "fizzbuzz.py").exists(), "agent did not write the file"
    assert task.check(ws), "grader rejected a correct solution"
    assert result.trace.stop_reason == "finished"
    assert result.trace.turns == 3
    assert result.trace.tool_calls == 2

    print("\nsmoke OK:", result.trace.summary())
    print("expected fizzbuzz output matched:", FIZZBUZZ.split(chr(10))[:5], "...")


if __name__ == "__main__":
    main()

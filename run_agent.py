"""One-off: point the agent at a fresh workspace and give it a task.

    export HARNESS_API_KEY=sk-...
    python3 run_agent.py "create hello.py that prints hello world, then run it"
"""
from __future__ import annotations

import sys
from pathlib import Path

from harness import Agent, LLMClient

WORKSPACE = Path(__file__).resolve().parent / "workspace"


def main() -> None:
    if len(sys.argv) < 2:
        print('usage: python3 run_agent.py "your task"')
        raise SystemExit(1)
    task = " ".join(sys.argv[1:])
    WORKSPACE.mkdir(exist_ok=True)

    agent = Agent(LLMClient(), verbose=True)
    result = agent.run("adhoc", task, WORKSPACE)

    print("\n--- agent ---")
    print(result.final_text or "(no final message)")
    print("\n--- trace ---")
    print(result.trace.summary())


if __name__ == "__main__":
    main()

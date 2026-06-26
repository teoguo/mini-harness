"""The agent loop — the heart of the harness.

    model -> (tool_calls?) -> execute tools -> feed results back -> repeat
                                  |
                                  +-- no tool_calls => agent is done

This is what "Model + Harness = Agent" means concretely: the model only emits
text and tool-call requests; the harness is the loop, the tool execution, the
sandbox, the turn budget, and the instrumentation around it.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .llm import LLMClient
from .tools import execute, tool_schemas
from .trace import Step, Trace

DEFAULT_SYSTEM = """You are a coding agent working inside a sandboxed workspace.
You solve the task by calling tools: read_file, write_file, list_dir, run_bash.
Always verify your work by running it (e.g. run_bash 'python3 file.py' or the tests)
before you finish. When the task is fully done and verified, reply with a short
plain-text summary and DO NOT call any more tools."""


@dataclass
class AgentResult:
    final_text: str
    trace: Trace


class Agent:
    def __init__(
        self,
        client: LLMClient,
        system_prompt: str = DEFAULT_SYSTEM,
        max_turns: int = 12,
        verbose: bool = False,
        allowed_tools: list[str] | None = None,
        compact: bool = False,
        token_budget: int = 6000,
        keep_recent_tools: int = 2,
    ):
        self.client = client
        self.system_prompt = system_prompt
        self.max_turns = max_turns
        self.verbose = verbose
        # None = all tools; a list ablates the harness down to a subset.
        self.allowed_tools = allowed_tools
        # Context management: when on, compact old tool outputs once the live
        # prompt token count (reported by the API) exceeds token_budget.
        self.compact = compact
        self.token_budget = token_budget
        self.keep_recent_tools = keep_recent_tools

    _ELIDED = "[older tool output elided by context compaction to stay within budget]"

    def _compact_history(self, messages: list[dict]) -> bool:
        """Truncate the content of older tool-result messages, preserving the
        system prompt, the task description, and the most recent tool outputs.

        Tool messages are kept in place (their tool_call_id must still line up
        with the assistant turn that requested them) — only their *content* is
        shrunk. Returns True if anything was actually compacted this pass.
        """
        tool_idxs = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
        # Leave the most recent N tool outputs intact (recent context matters most).
        candidates = tool_idxs[: max(0, len(tool_idxs) - self.keep_recent_tools)]
        changed = False
        for i in candidates:
            if messages[i]["content"] != self._ELIDED:
                messages[i]["content"] = self._ELIDED
                changed = True
        return changed

    def run(self, task_id: str, task_prompt: str, workspace: Path) -> AgentResult:
        messages: list[dict] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": task_prompt},
        ]
        tools = tool_schemas(self.allowed_tools)
        trace = Trace(task_id=task_id)
        final_text = ""

        for turn in range(1, self.max_turns + 1):
            resp = self.client.chat(messages, tools=tools)
            tool_names = [tc["function"]["name"] for tc in resp.tool_calls]
            trace.add(Step(
                turn=turn,
                latency_s=resp.latency_s,
                prompt_tokens=resp.prompt_tokens,
                completion_tokens=resp.completion_tokens,
                tool_calls=tool_names,
            ))
            if self.verbose:
                print(f"  turn {turn}: {tool_names or '[final answer]'}  "
                      f"({resp.total_tokens if hasattr(resp, 'total_tokens') else resp.prompt_tokens + resp.completion_tokens} tok)")

            # No tool calls => the agent considers itself done.
            if not resp.tool_calls:
                final_text = resp.content or ""
                trace.stop_reason = "finished"
                break

            # Echo the assistant turn (with its tool_calls) back into history,
            # then append one tool result per call. Order/ids must line up.
            messages.append(resp.raw_message)
            for tc in resp.tool_calls:
                name = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = execute(name, args, workspace, allowed=self.allowed_tools)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": result,
                })

            # Context management: if the live prompt has outgrown the budget,
            # compact older tool outputs before the next model call.
            if self.compact and resp.prompt_tokens > self.token_budget:
                if self._compact_history(messages):
                    trace.compactions += 1
                    if self.verbose:
                        print(f"  [compacted history @ {resp.prompt_tokens} prompt tok]")
        else:
            trace.stop_reason = "max_turns"

        return AgentResult(final_text=final_text, trace=trace)

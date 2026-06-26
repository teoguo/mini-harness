# mini-harness

A minimal **coding agent** built from the agent-loop up — plus an **eval/profiling harness** that measures it. The point isn't another chatbot wrapper; it's to show the *harness* layer concretely: `Model + Harness = Agent`.

The model only ever emits text and tool-call requests. Everything that makes it an agent — the loop, tool execution, the sandbox, the turn budget, the instrumentation — is the harness, and that's what this repo is.

```
model ──▶ tool_calls? ──▶ execute tools (sandboxed) ──▶ feed results back ──┐
  ▲                                                                          │
  └──────────────────────────── repeat ◀────────────────────────────────────┘
                          (no tool_calls ⇒ agent is done)
```

## What's here

| Layer | File | What it does |
|---|---|---|
| LLM client | `harness/llm.py` | Raw OpenAI-compatible HTTP (stdlib only). Returns content, tool_calls, **token usage**. |
| Tools | `harness/tools.py` | `read_file / write_file / list_dir / run_bash`, registry pattern, **path sandbox**. |
| Agent loop | `harness/agent.py` | The loop itself — tool dispatch, history management, turn budget. |
| Tracing | `harness/trace.py` | Per-turn latency / tokens / tool calls → the numbers we profile on. |
| Eval suite | `eval/tasks.py` | 4 self-grading coding tasks (write-from-scratch, **debug a failing test**, implement-to-interface, read-compute). Checks run the code, not the agent's word. |
| Profiler | `eval/run_eval.py` | Pass-rate, avg turns, tool calls, tokens, latency across the suite. |
| Ablation | `eval/ablation.py` | Change **one** harness variable, hold the model fixed, measure the delta. |

## Run it

Zero dependencies — just Python 3.9+ and an API key.

```bash
# 1. no key needed: validate the whole pipeline with a scripted fake model
python3 tests/smoke_test.py

# 2. point at a real model (DeepSeek by default; any OpenAI-compatible endpoint works)
cp .env.example .env && $EDITOR .env && source .env

# 3. one-off task
python3 run_agent.py "create hello.py that prints hello world, then run it"

# 4. profile the agent across the task suite
python3 eval/run_eval.py

# 5. measurement-driven harness design: does 'plan first' help?
python3 eval/ablation.py
```

Example profile output:

```
=== profile ===
{ "tasks": 4, "passed": 4, "pass_rate": 1.0,
  "avg_turns": 3.5, "avg_tool_calls": 4.2,
  "avg_total_tokens": 2840.0, "avg_latency_s": 6.1 }
```

## Design notes

- **Stdlib-only LLM client.** No SDK, on purpose — the request/response contract (messages, `tools`, `tool_calls`, `usage`) is the thing the harness is built on, so it's worth seeing raw.
- **Tools fail soft.** A bad path or a crashing command becomes *tool output*, not a dead loop — the agent has to see and recover from its own mistakes, which is most of what real agent work is.
- **Sandbox by construction.** Every file tool resolves inside one workspace dir; `..` and absolute paths are rejected. `run_bash` is cwd-pinned, time-limited, output-capped.
- **Outcome grading.** Tasks are graded by executing the produced code (run the test, diff the output), never by asking the model if it succeeded.
- **The harness is measurable.** Every run is a `Trace`; the eval is the same instinct as inference profiling — fix the model, vary the harness, read the deltas — applied to agents instead of kernels.

## Why this design (the Harness thesis)

A model's raw capability is fixed at inference time; what you *get out of it* is set by the harness around it — how tools are exposed, how context is fed back, how many turns it gets, how failures are surfaced. This repo is small enough to read in one sitting and instrumented enough to answer "did that harness change actually help?" with a number rather than a vibe.

## Where it goes next (2-day backlog)

- [ ] Context management: token-budget the history, truncate/compact old tool output (ties directly to KV-cache economics).
- [ ] More ablations: turn-budget sweep, tool-set ablation (remove `run_bash` → does pass-rate collapse?), temperature.
- [ ] Harder tasks: multi-file repos, real pytest suites, a planted regression to localize.
- [ ] Pass@k and cost-per-solve curves.

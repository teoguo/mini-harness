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
| Eval suite | `eval/tasks.py` | 13 self-grading coding tasks (write-from-scratch, **debug a failing test**, **multi-file unittest repo**, read-compute, **observe-an-opaque-value**). 7 need run/verify to solve. Checks run the code, not the agent's word. |
| Profiler | `eval/run_eval.py` | Pass-rate, avg turns, tool calls, tokens, latency across the suite. |
| Ablation | `eval/ablation.py` | Change **one** harness variable (tool set, prompt, compaction, turn budget, temp), hold the model fixed, measure the delta. |
| pass@k | `eval/passk.py` | Run the suite k times; report pass@1 / pass@k and run-to-run spread. |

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
python3 eval/run_eval.py --save eval/results/baseline.json

# 5. measurement-driven harness design — change one harness knob, read the delta:
python3 eval/ablation.py tools     # headline: drop run_bash -> does pass-rate collapse?
python3 eval/ablation.py compact   # context compaction on vs off
python3 eval/ablation.py turns     # max_turns sweep {4,8,12,16}
python3 eval/ablation.py plan      # 'plan first' system prompt
python3 eval/ablation.py model     # cross-model: run_bash ablation on chat vs reasoner
python3 eval/ablation.py factorial # 2x2: turn budget x plan-first (interaction)

# 6. variance: run the suite k times
python3 eval/passk.py --k 3 --temp 0.7
```

Example profile output (real, DeepSeek `deepseek-chat`, 13 tasks):

```
=== profile ===
{ "tasks": 13, "passed": 13, "pass_rate": 1.0,
  "avg_turns": 4.85, "avg_tool_calls": 4.38,
  "avg_total_tokens": 12480.5, "avg_latency_s": 8.26 }
```

## Findings

Held the model fixed (DeepSeek `deepseek-chat`, temp 0), changed one harness knob at a
time, graded by running the code. Full write-up in [FINDINGS.md](FINDINGS.md); headlines:

| Harness change | pass@1 | tokens/task | read as |
|---|---|---|---|
| **baseline** (all tools) | 1.000 | 12.5k | reference |
| **− `run_bash`** (no execution feedback) | **0.769** (−23.1 pp) | 45.3k (**3.6×**) | execution feedback is worth +23 pp *and* 3.6× fewer tokens |
| **+ context compaction** | 1.000 (0 pp) | **7.97k (−39%)** | budget the history → −39% tokens, no pass-rate cost |
| **+ plan-first prompt** | 1.000 | 12.7k (−10%) | small efficiency win, no correctness change |
| **turn budget = 4** (vs 8/12/16) | 0.923 | 8.1k | too tight — drops the longest-horizon task; knee at 8 |

- **pass@k** (k=3, temp 0.7, 39 attempts): pass@1 = pass@3 = 1.000, stdev 0 — the suite has
  no run-to-run flakiness, so the deltas above are signal, not noise.
- **Cross-model** (`run_bash` ablation on `deepseek-chat` vs `deepseek-reasoner`): identical
  **−23.1 pp**, interaction 0.0 pp — the finding generalizes; a stronger model doesn't reason
  around the missing tool, it just fails more expensively (~1.8× tokens, ~5.6× wall-clock).
- **2×2 factorial** (turn budget × plan-first): main effects +7.7 pp (turns 4→8) / 0.0 pp
  (plan), **interaction 0.0 pp** — the knobs are independent; the budget sets a hard floor that
  planning can't compress below.
- **Honest scope:** N = 13 is small (small-N); absolute numbers are noisy, the *deltas and
  their direction* are the point. The 10/13 tasks that survive losing `run_bash` are the
  honest nuance — execution feedback only bites when the agent must observe a value it
  can't predict in-context. This is a portfolio measurement testbed, **not** a production agent.

## Design notes

- **Stdlib-only LLM client.** No SDK, on purpose — the request/response contract (messages, `tools`, `tool_calls`, `usage`) is the thing the harness is built on, so it's worth seeing raw.
- **Tools fail soft.** A bad path or a crashing command becomes *tool output*, not a dead loop — the agent has to see and recover from its own mistakes, which is most of what real agent work is.
- **Sandbox by construction.** Every file tool resolves inside one workspace dir; `..` and absolute paths are rejected. `run_bash` is cwd-pinned, time-limited, output-capped.
- **Outcome grading.** Tasks are graded by executing the produced code (run the test, diff the output), never by asking the model if it succeeded.
- **The harness is measurable.** Every run is a `Trace`; the eval is the same instinct as inference profiling — fix the model, vary the harness, read the deltas — applied to agents instead of kernels.

## Why this design (the Harness thesis)

A model's raw capability is fixed at inference time; what you *get out of it* is set by the harness around it — how tools are exposed, how context is fed back, how many turns it gets, how failures are surfaced. This repo is small enough to read in one sitting and instrumented enough to answer "did that harness change actually help?" with a number rather than a vibe.

## Where it goes next

Done so far: context compaction, tool-set / turn-budget / plan-first ablations, multi-file
unittest repo + planted-regression tasks, pass@k, **cross-model comparison** (chat vs
reasoner) and a **2×2 factorial** (turn budget × plan-first). Still open:

- [ ] Harder, longer-horizon tasks — the current suite is zero-variance (too easy) for
      `deepseek-chat`; real flakiness needs tasks that genuinely stress the agent, and would
      give the cross-model / factorial designs more room to surface an interaction.
- [ ] Temperature ablation across the full suite; system-prompt variants.
- [ ] Cost-per-solve curves and a per-task cost breakdown (CSV export is in `eval/results/`).
- [ ] More of the factorial grid (e.g. compaction × turn budget) and a third model.

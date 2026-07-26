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
| Eval suite | `eval/tasks.py` | 16 self-grading coding tasks, including 3 data-systems tasks for stream late-data semantics, ETL idempotency/convergence, and a join rewrite under a golden-result + wall-clock gate. 10 need run/verify to solve. Checks run the code, not the agent's word. |
| Data-task self-test | `tests/test_data_tasks.py` | No-key adversarial regression test for the 3 data-systems graders: planted bugs and known gaming attempts fail; reference solutions pass. |
| Profiler | `eval/run_eval.py` | Pass-rate, avg turns, tool calls, tokens, latency across the suite. |
| Ablation | `eval/ablation.py` | Change **one** harness variable (tool set, prompt, compaction, turn budget, temp), hold the model fixed, measure the delta. |
| pass@k | `eval/passk.py` | Run the suite k times; report pass@1 / pass@k and run-to-run spread. |

## Run it

Zero dependencies — just Python 3.9+ and an API key.

```bash
# 1. no key needed: validate the whole pipeline with a scripted fake model
python3 tests/smoke_test.py
python3 tests/test_data_tasks.py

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

Example profile output from the original 13-task baseline (real, DeepSeek
`deepseek-chat`, before the 3 data-systems tasks were added):

```
=== profile ===
{ "tasks": 13, "passed": 13, "pass_rate": 1.0,
  "avg_turns": 4.85, "avg_tool_calls": 4.38,
  "avg_total_tokens": 12480.5, "avg_latency_s": 8.26 }
```

## Findings

Held the model fixed (DeepSeek `deepseek-chat`, temp 0), changed one harness knob at a
time, graded by running the code. The existing figures below are the original 13-task
baseline; the 16-task suite has not yet been re-profiled. Full write-up in
[FINDINGS.md](FINDINGS.md); headlines:

| Harness change | pass@1 | tokens/task | read as |
|---|---|---|---|
| **baseline** (all tools) | 1.000 | 12.5k | reference |
| **− `run_bash`** (no execution feedback) | **0.769** (−23.1 pp) | 45.3k (**3.6×**) | execution feedback is worth +23 pp *and* 3.6× fewer tokens |
| **+ context compaction** | 1.000 (0 pp) | **7.97k (−39%)** | budget the history → −39% tokens, no pass-rate cost |
| **+ plan-first prompt** | 1.000 | 12.7k (−10%) | small efficiency win, no correctness change |
| **turn budget = 4** (vs 8/12/16) | 0.923 | 8.1k | too tight — drops the longest-horizon task; knee at 8 |

- **pass@k** on the original 13-task baseline (k=3, temp 0.7, 39 attempts):
  pass@1 = pass@3 = 1.000, stdev 0. The 3 new data-systems tasks are designed to be
  harder; their solve rate and run-to-run variance are not yet established by a
  full-suite or repeated run.
- **Cross-model** (`run_bash` ablation on `deepseek-chat` vs `deepseek-reasoner`): identical
  **−23.1 pp**, interaction 0.0 pp — the finding generalizes; a stronger model doesn't reason
  around the missing tool, it just fails more expensively (~1.8× tokens, ~5.6× wall-clock).
- **2×2 factorial** (turn budget × plan-first): main effects +7.7 pp (turns 4→8) / 0.0 pp
  (plan), **interaction 0.0 pp** — the knobs are independent; the budget sets a hard floor that
  planning can't compress below.
- **Honest scope:** the published N = 13 baseline is small; absolute numbers are noisy,
  and the *deltas and their direction* are the point. The 10/13 tasks that survive losing
  `run_bash` are the honest nuance — execution feedback only bites when the agent must
  observe a value it can't predict in-context. The current suite has 16 tasks, but the 3
  harder additions have not yet been folded into those measurements. This is a portfolio
  measurement testbed, **not** a production agent.

## Design notes

- **Stdlib-only LLM client.** No SDK, on purpose — the request/response contract (messages, `tools`, `tool_calls`, `usage`) is the thing the harness is built on, so it's worth seeing raw.
- **Tools fail soft.** A bad path or a crashing command becomes *tool output*, not a dead loop — the agent has to see and recover from its own mistakes, which is most of what real agent work is.
- **File-tool sandbox by construction.** Every file tool resolves inside one workspace
  dir; `..` and absolute paths are rejected. `run_bash` is cwd-pinned, time-limited, and
  output-capped, but it is not an OS sandbox.
- **Outcome grading.** Tasks are graded by executing the produced code (run the test, diff the output), never by asking the model if it succeeded.
- **Grading integrity and threat model.** Data-task checks re-derive golden outcomes from
  deterministic mirror generators and use hidden grade-time datasets; they do not trust
  visible tests, agent claims, JSON formatting, or public-file outputs. Eval workspaces
  live under the OS temp directory rather than inside the repo, blocking the simple
  relative-path escape to reference code found in adversarial review. A model running
  shell commands can still attempt absolute-path discovery because `run_bash` is not
  process-isolated; container isolation is the intended stronger boundary. The graders
  were hardened after external adversarial review against hardcoded outputs, visible-test
  edits, watermark-boundary near misses, append/no-op ETL retries, and destructive reloads.
- **The harness is measurable.** Every run is a `Trace`; the eval is the same instinct as inference profiling — fix the model, vary the harness, read the deltas — applied to agents instead of kernels.

## Why this design (the Harness thesis)

A model's raw capability is fixed at inference time; what you *get out of it* is set by the harness around it — how tools are exposed, how context is fed back, how many turns it gets, how failures are surfaced. This repo is small enough to read in one sitting and instrumented enough to answer "did that harness change actually help?" with a number rather than a vibe.

## Where it goes next

Done so far: context compaction, tool-set / turn-budget / plan-first ablations, multi-file
unittest repo + planted-regression tasks, pass@k, **cross-model comparison** (chat vs
reasoner) and a **2×2 factorial** (turn budget × plan-first). Still open:

- [x] Harder, longer-horizon tasks — partially addressed with late-data, retry-safe ETL,
      and full-size join-optimization tasks; difficulty is not yet established by repeated
      or full-suite measurement.
- [ ] Re-run the baseline, pass@k, and headline ablations across all 16 tasks.
- [ ] Isolate `run_bash` in a container or equivalent process sandbox.
- [ ] Temperature ablation across the full suite; system-prompt variants.
- [ ] Cost-per-solve curves and a per-task cost breakdown (CSV export is in `eval/results/`).
- [ ] More of the factorial grid (e.g. compaction × turn budget) and a third model.

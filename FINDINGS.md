# Findings

What this testbed is for: **hold the model fixed, change one thing in the
harness, read the delta.** Every number below is from running the produced code
(outcome grading), never the model's self-report.

## Method

- **Model (fixed):** DeepSeek `deepseek-chat`, OpenAI-compatible HTTP, temperature 0.0
  for ablations (0.7 only for the pass@k variance probe).
- **Suite:** 13 self-grading coding tasks (`eval/tasks.py`). 7 are *execution-dependent*
  (need run/verify to solve realistically), incl. a multi-file unittest repo and three
  "observe-an-unpredictable-value" tasks.
- **Grading:** each task runs the produced code (a script, a unittest suite, a recomputed
  oracle) and checks the outcome. Graders were validated against reference solutions before
  any API spend.
- **Honest scope:** this is a portfolio-grade *measurement* testbed, **not** a production
  agent. N = 13 tasks is small; treat absolute numbers as small-N and lean on the deltas
  and their direction. The endpoint is not bit-exact even at temp 0, so per-task token
  counts carry run-to-run noise (±, see the pass@k note); pass-rate and the structural
  token cut from compaction are stable.

Baseline (all tools, temp 0): **pass@1 = 1.0 (13/13)**, ~4.85 turns/task, ~12–13k tokens/task, ~8.3 s/task.

---

## 1. Execution feedback (`run_bash`) — the headline  ⭐

**Cut the one tool that lets the agent run code, hold everything else fixed.**

| | all tools | no `run_bash` | delta |
|---|---|---|---|
| pass@1 | 1.000 | **0.769** | **−23.1 pp** |
| avg tokens/task | 12.5k | 45.3k | **+3.6×** |
| avg latency/task | 8.3 s | 17.0 s | +2.0× |

```
pass@1            cut run_bash ->  pass-rate falls, tokens explode
  all_tools    ████████████████████ 1.00      tokens  ████▌                12.5k
  no_run_bash  ███████████████▍     0.77 (-23pp)       ████████████████████ 45.3k (3.6x)
```

Three tasks flip to FAIL without execution: `lcg_observe` (a 1000-step opaque
computation), `sum_records` and `count_errors` (aggregates over files larger than
the read cap). These are exactly the tasks whose answer is a value the model
**cannot predict or compute in-context** — so it has nothing to substitute for
running.

**The nuance (and the honest part):** the other 10/13 tasks still pass without
`run_bash`. A strong model one-shots ordinary write-from-scratch and read-the-bug
tasks, and for moderate aggregations it will even *read the whole file into context
and do the arithmetic by hand* rather than run code — at **3.6× the tokens, and it
still fails the hard cases** (`sum_records` burned 260k tokens blind and never
converged). So execution feedback buys two things: **correctness on
unpredictable-output tasks, and efficiency everywhere else.**

> This finding took two iterations. Iteration 1 (cut `run_bash`) showed **0 pp** —
> the suite at the time leaked expected answers in the prompts, so the model could
> reason out fixes without running. Iteration 2 added observe-an-opaque-value tasks
> and a `read_file` truncation marker so reading can't substitute for running. That
> is the experiment-design half of harness work: a null result usually means the
> task isn't testing the thing you think it is.

## 2. Context compaction — token budget the history

**Token-budget the message history; elide old tool outputs once the live prompt
exceeds the budget** (keep the system prompt, the task, and the most recent tool
results intact).

| | no compaction | compaction (budget 3k) | delta |
|---|---|---|---|
| avg tokens/task | 13,084 | **7,975** | **−39.0%** |
| pass@1 | 1.000 | 1.000 | 0.0 pp |

Free lunch on this suite: **−39% tokens at zero pass-rate cost.** The saving is
concentrated where it should be — the long-context tasks: `count_errors`
51k→13k (−75%), `sum_records` 59k→27k (−54%) — while short tasks are untouched
(their history never crosses the budget). The reason it's lossless here is that
the agent re-derives state by *running code*, not by re-reading stale tool output,
so eliding old outputs costs nothing. (Ties directly to KV-cache economics: fewer
prompt tokens per turn = cheaper, faster, and more headroom before the context
window.)

## 3. "Plan first" system prompt

Asking the agent to write a one-line plan before acting:

| | baseline | plan-first |
|---|---|---|
| pass@1 | 1.000 | 1.000 |
| avg turns | 5.15 | 4.69 |
| avg tokens | 14,122 | 12,685 (−10%) |

No correctness change on an easy suite, but a small, consistent **efficiency** win
(~0.5 fewer turns, ~10% fewer tokens). Part of this is within run-to-run noise;
the direction (planning trims wasted tool calls) is plausible but I would not
over-claim it at N = 13.

## 4. Turn budget sweep

`max_turns ∈ {4, 8, 12, 16}` — pass-rate vs. cost:

| max_turns | pass@1 | avg turns | avg tokens |
|---|---|---|---|
| 4  | **0.923** | 3.92 | 8.1k |
| 8  | 1.000 | 4.92 | 13.3k |
| 12 | 1.000 | 4.77 | 12.9k |
| 16 | 1.000 | 4.54 | 12.4k |

Clean knee at **8 turns**. A budget of 4 is too tight — it drops `count_errors`,
the longest-horizon task (read big file → write script → run → write the answer).
Above 8, tasks finish on their own, so extra budget adds no pass-rate and costs
nothing. The harness lesson: the turn budget is a real quality knob, but only up
to the longest task's natural horizon; past that it's dead headroom.

## 5. pass@k — is any of this run-to-run noise?

k = 3 at temperature 0.7 (n = 13, so 39 attempts):

- **pass@1 = 1.000, pass@3 = 1.000, per-run spread stdev = 0.0** — every task passed
  all three times.

The baseline suite has **no flakiness**, even with sampling turned up. That matters
for the ablations above: the −23 pp from cutting `run_bash` and the −39% tokens from
compaction are **not** noise artifacts — the underlying agent is stable on this suite,
so the deltas are real signal. (The flip side: a zero-variance suite is a *small/easy*
suite. To stress real flakiness you'd want harder, longer-horizon tasks — see backlog.)

---

## One-line takeaways

- **Execution feedback is worth +23 pp pass-rate and 3.6× fewer tokens** — but only on
  tasks whose output the model can't predict; it's invisible on ones it can one-shot.
- **Context compaction is worth −39% tokens at no pass-rate cost** on this suite.
- **The turn budget matters up to the longest task's horizon (8 here), then stops.**
- **A null result is information:** the first `run_bash` ablation read 0 pp and told me
  the *tasks*, not the tool, were the problem.

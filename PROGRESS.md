# PROGRESS

Autonomous build log. Newest entries appended at the bottom of the log section.
Top of file = at-a-glance gate table (kept current).

## Gate scoreboard (G1–G8)

| Gate | Target | Measured | Status |
|---|---|---|---|
| G1 smoke test green | always passes | passes | ✅ |
| G2 full eval, 0 uncaught crashes | retry+backoff impl | 5x backoff, runner try/except; 0 crashes | ✅ |
| G3 task set ≥8, ≥3 execution-dependent | 8+ / 3+ | 13 tasks, 7 exec-dependent | ✅ |
| G4 baseline pass@1 ≥ 0.90 | ≥0.90 | 1.0 (13/13, small-N) | ✅ |
| G5 [headline] cut run_bash → ≥15pp drop | ≥15pp | **−23.1pp** (1.0→0.769) | ✅ |
| G6 compaction → ≥25% token cut, ≤5pp pass loss | ≥25% / ≤5pp | **−39.0%** tok, 0pp pass loss | ✅ |
| G7 pass@k (k≥3) with spread | report w/ spread | pass@1=pass@3=1.0, stdev 0 (k=3,temp .7,39 attempts) | ✅ |
| G8 delivery: real numbers, clean repo, no key | — | README+FINDINGS real numbers, no key leak, smoke green | ✅ |

**All gates G1–G8 met.** Cost guard: full-eval-equivalents run ≈ 22. Budget ~60 → well under.

### M5 — delivery (G8)
- FINDINGS.md written (method + 5 findings + honest small-N scope + ASCII chart).
- README rewritten with real numbers (13-task profile, findings table, updated commands/backlog).
- CSV export `eval/export_csv.py` → `eval/results/summary.csv` (11 rows).
- Cleaned `__pycache__`/`_runs`; smoke green; grep confirms no key in tracked files.

## Assumptions / decisions log
- DeepSeek `deepseek-chat`, temperature 0.0, OpenAI-compatible HTTP, stdlib only.
- Model held FIXED across all ablations; only the harness varies.
- small-N is labelled honestly everywhere; no production claims.

## Log

### M0 — env + baseline (P0-1)
- Created `.env` (gitignored), probed API (pong, ~0.9s latency).
- Smoke test green (G1).
- Baseline eval on 4 tasks: **pass@1 = 1.0**, avg 4.75 turns, avg 5399 tok, avg 7.58s.
  - Saved to `eval/results/baseline.json`.
  - Note: `two_sum` burned 8 turns / 11.7k tok — outlier, watch it.

### M1 — harness mechanisms (G2 + ablation machinery)
- LLMClient retry: 5x exponential backoff on 429/5xx/timeout/conn; 402 fails fast. runner already try/excepts per task → G2 satisfied (0 uncaught crashes across all runs since).
- Tool whitelist (`allowed_tools`) threaded Agent→Config→runner; disabled tool returns soft error.
- Context compaction (`compact`, `token_budget`) implemented (used in G6).
- Flexible `ablation.py` (tools/plan/compact/turns/temp) with JSON save.

### M2 — task suite 4→13 (G3, G4)
- Added roman, median, debug_parse, debug_window, fix_regression(multi-file unittest), merge_intervals, + 3 run-required: lcg_observe, sum_records, count_errors.
- 7 exec-dependent tasks. All 13 graders validated against reference solutions locally (correct→pass, buggy→fail) before any API spend.
- Baseline pass@1 = 1.0 (13/13). G4 ✓.

### M3 — headline run_bash ablation (G5)  ⭐
- Iteration 1: cut run_bash → **0.0pp** drop. Root signal: model one-shots ordinary tasks; debug tasks leaked the expected answer in the prompt → no execution needed.
- Iteration 2 (hypothesis: need tasks where an unpredictable value must be *observed*):
  - Made `read_file` surface a truncation marker (honest tool feedback).
  - Enlarged sum_records (4000 lines/42KB) & count_errors (5000/75KB) past the read cap, scrambled values → reading/inference can't substitute for running.
  - Result: cut run_bash → **−23.1pp** (1.0 → 0.769). 3 flips: lcg_observe, sum_records, count_errors — all the observe-an-opaque-value tasks.
  - Side finding: without run_bash the agent burns **3.6× tokens** (12.5k→45.3k avg) AND still fails the hard 3 (sum_records tried 260k tok, never converged). Execution feedback buys both correctness *and* efficiency.
  - Honest nuance: 10/13 tasks survive without run_bash — execution feedback is load-bearing specifically when the agent must observe a value it cannot predict or compute in-context.
- Saved `eval/results/ablation_tools.json`.

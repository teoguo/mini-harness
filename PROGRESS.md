# PROGRESS

Autonomous build log. Newest entries appended at the bottom of the log section.
Top of file = at-a-glance gate table (kept current).

## Gate scoreboard (G1–G8)

| Gate | Target | Measured | Status |
|---|---|---|---|
| G1 smoke test green | always passes | passes | ✅ |
| G2 full eval, 0 uncaught crashes | needs retry+backoff | retry impl pending | ⏳ |
| G3 task set ≥8, ≥3 execution-dependent | 8+ / 3+ | 4 tasks (baseline) | ⏳ |
| G4 baseline pass@1 ≥ 0.90 | ≥0.90 | 1.0 (4/4, small-N) | ✅ (re-verify on full set) |
| G5 [headline] cut run_bash → ≥15pp drop | ≥15pp | not yet measured | ⏳ |
| G6 compaction → ≥25% token cut, ≤5pp pass loss | — | not started | ⏳ |
| G7 pass@k (k≥3) with spread | — | not started | ⏳ |
| G8 delivery: real numbers, clean repo, no key | — | in progress | ⏳ |

Cost guard: full-eval-equivalents run so far ≈ 1. Budget ~60.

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

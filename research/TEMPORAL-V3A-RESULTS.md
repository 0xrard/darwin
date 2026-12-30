# Temporal change frequency v3a — results

Local component study, following frozen protocol `d26d8679418518716763fe66e22e7d9e574f776e`. Calibration lock committed before holdout at `f7fae29c76346194f6c42e34a2eee51e590d5045` (blob `09c91ccb5e6da87fdab26837a2a10eae57485364`). No production or Virtax changes, no cloud use.

## Method

Eight requests per history and test window, with 0/1/3/7 version changes at the seven between-request opportunities. Version notification invalidates the full warmed state. Same deterministic version-specific input and request-specific scenario RNG across replay, shared checkpoint, undo log and Linux fork. Each alternative's mutations discarded. Cached immutable digest and full mutable digest checked for modeled state equivalence. This is a synthetic request-clock workload, not asynchronous arrivals or independently measured changes per second. Prefix version stream is generated; target stream executes actual builds and writes, with elapsed event timestamps. Version changes do not coincide with scenario dirty-page fraction (fixed 10%). The unused inherited config field alternatives=3 does not determine window length (8). No isolation or memory constraints in this component. No incremental warm-state update control because full invalidation is part of this synthetic workload's semantics.

16 calibration seeds 19101–19116 and 16 holdout seeds 19201–19216. State 2/8 MiB and warmup 0/512 SHA-256 operations. Three shuffled repeats per method, 384 measured arms, 3,072 request scenarios. All 32 cases equivalent across methods and repeats. First 12 holdout cases have stable change count; last four reverse/change the count. Those four all have 8 MiB state and 512 warmup units, so the subsets are not a controlled estimate of the causal effect of drift alone. Burst/regular arrangement is varied; 0/7 changes necessarily have identical schedules. Timing includes hashing, rebuild, restore, fork and IPC; excludes outer interpreter startup. Same local host, batches across invocations.

Nonnegative ridge model trained exclusively on calibration, with frequency-blind feature ablation (same fitting algorithm, first three features only) and calibration fixed winner undo. Prediction sees previous window only; no online replanning or forecast uncertainty. All selection comparisons are offline predictions scored against the fastest measured median across three repeats, not an end-to-end measured planner deployment. Prefix measurement cost is excluded. Aware selected undo 12 and replay 4; blind and fixed select undo in all 16. Measured winners: replay 4, shared 6, undo 6, fork 0.

## Holdout

| Metric | Aware | Blind / fixed |
|---|---:|---:|
| Exact fastest | 7/16 | 6/16 |
| Within 15% measured oracle | 11/16 | 11/16 |
| Median regret | 1.5301% | 2.5519% |
| Mean regret | 33.6008% | 12.8898% |
| Maximum regret | 368.0192% | 58.3981% |

Gate FAILED. Equivalence and median regret meet targets; within 15% is 68.75%, below 80%, and mean regret is higher than blind. Stable count subset mean regret 11.2119% aware vs 14.0752% blind (exact 6/12 vs 5/12); drift subset mean 100.7678% vs 9.3337% (exact 1/4 each). Descriptive only; small sample, timing variation. No claim of general frequency-aware superiority.

Worst case 19216: observed 7 changes, target 0. Aware selects replay, measured .478322446 s vs shared .102201457 s and undo .104534502 s. Replay builds 8 times; each reused-state method builds once. Historical rate is stale. Aware chooses replay and suffers 368.02% regret; blind undo suffers 2.28%. This is not an implementation state mismatch. Do not tune against this holdout.

## Reproduction

From repository root on Linux, use a fresh directory:
```bash
PYTHONPATH=research python3 -S -m unittest discover -s research/tests -p test_temporal_v3a.py -v
OUT=/tmp/darwin-temporal-v3a
python3 -S research/temporal_v3a.py --stage calibration --output "$OUT"
python3 -S research/temporal_v3a.py --stage holdout --output "$OUT"
```

Five new tests pass locally (counts, disjoint seeds, invalidation/equivalence, no future leakage, fit/model). Full repo regression not rerun locally. `--limit N` resumes completed cases. Independent reproduction recalibrates machine-dependent timings; exact winners and coefficients may vary. Raw calibration and holdout JSON, lock, logs, and source in evidence archive. Source hashes matched. Combined v3 validation (50+ holdout configurations, 5 repeats per method), measured warmup, temporal arrival rate, online replanning, uncertainty and memory budget remain open. Next experiment should freeze new seeds and test a risk-aware rolling policy versus the strong blind fallback, charging switching and measurement cost. No Boxd or final validation.

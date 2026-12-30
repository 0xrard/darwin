# Temporal v3b — results

Local component, protocol frozen at 91bd747df20ad2a682f377f7cdb77bf2cd2b6663. Measured calibration lock frozen before holdout at 0cdf7ce9c39876fd8fa034a16a79ede90510e089, blob 62c8dded670d30e27c8512c7fb13e73e849d9f9c. Prior v3a lock blob 09c91ccb5e6da87fdab26837a2a10eae57485364. No changes to optimizer, legacy runtime, production or Virtax. No Boxd.

## Methods and reproduction

Python 3.13.5 on local Linux. Eight calibration cases (20101–20108), 24 holdout cases (20201–20224), three repeats per method. 96 calibration arms and 504 holdout arms = 600 completed measured arms, 4,800 request scenarios. 32/32 cases exact modeled state equivalence across arms/repeats. One holdout batch hit the tool timeout after saving 22 cases; resumed the last two without modifying the lock or previously completed cases. Incomplete arm not counted. Five new unit tests passed. Full latest runtime/research regression not executed locally; dependencies reconstructed from previous evidence and matched Git blob hashes. Source and test blobs match local files.

From repo root, fresh output directory:
```bash
PYTHONPATH=research python3 -S -m unittest discover -s research/tests -p test_temporal_v3b.py -v
OUT=/tmp/darwin-temporal-v3b
mkdir -p "$OUT"
cp evidence/research/temporal-v3a-lock.json "$OUT/v3a-lock.json"
python3 -S research/temporal_v3b.py --stage calibration --output "$OUT"
python3 -S research/temporal_v3b.py --stage holdout --output "$OUT"
```
Use --limit N to run batches, keeping locks unchanged. Machine-dependent timings and recalibrated choices may differ. To reproduce the frozen policy on a new measurement run, copy evidence/research/temporal-v3b-lock.json to "$OUT/calibration-lock.json" after calibration and before holdout; preserve both versions of the lock. Raw timing and trace JSON supplied in evidence archive.

Costs calibrated from per-request cold and hit medians, not independent hardware benchmarks or actual services. All methods receive the current external version notification, not future changes. Rolling uses last seven indicators; risk considers a heuristic ambiguity interval and minimax absolute predicted regret over three rate candidates, with hysteresis. Actual switching discards state, rebuilds as needed, and is included in execution timing. Oracle is the fastest measured median static method, not a clairvoyant dynamic policy. Old aware/blind and calibrated fixed evaluated from actual static arm medians (no separately charged planner decision cost). New policies actually execute each request. No claim of hard safety bounds, statistical confidence intervals or production isolation.

## Holdout results

| Policy | Median signed regret | Mean | Max | Within 15% | Exact or better |
|---|---:|---:|---:|---:|---:|
| v3a aware | 0.86% | 49.73% | 460.88% | 17/24 | 11/24 |
| v3a blind | 0.00% | 6.46% | 45.49% | 20/24 | 14/24 |
| Calibrated fixed | 3.64% | 9.77% | 46.40% | 17/24 | 11/24 |
| Rolling | 1.34% | 5.35% | 43.71% | 19/24 | 8/24 |
| Risk-static | 4.59% | 11.96% | 65.29% | 17/24 | 7/24 |
| Risk-switch | 6.87% | 8.42% | 30.03% | 15/24 | 6/24 |

Frozen primary gate FAILED. Equivalence passes. Risk-switch fails median <=5%, within15 >=90%, max <=25%, mean below both old blind and calibrated fixed (beats fixed but not blind). No holdout retuning. Mean regret for stable count (16 cases) aware 7.02%, blind 8.63%, rolling 1.82%, risk-switch 8.05%; drift (8 cases) aware 135.16%, blind 2.11%, rolling 12.42%, risk-switch 9.15%. Stable count includes different burst spacing. Descriptive only, three repeats, potentially noisy.

Old aware worst seed 20210: 2 MiB, warm 512, prefix 7 changes, target 0. Replay 168.82 ms, oracle undo 30.10 ms, risk-switch 33.34 ms (+10.78%). Actual risk-switch chose undo from outset, not a switch. Risk-switch worst seed 20204: 2 MiB, warm 0, prefix 7 changes, target 0. Undo static oracle 17.19 ms, risk-switch 22.35 ms (30.03%, 5.16 ms absolute). Maximum absolute risk-switch penalty across cases 36.38 ms.

Across 72 executions per new policy, rolling performs 24 switches and 318 builds; risk-static and risk-switch each 0 switches and 312 builds. Risk-static and risk-switch have identical method traces (undo for 432 requests and shared for 144 requests each). Therefore differences in observed timing between these two policies cannot establish benefit of switching or hysteresis. Risk-switch's lower measured worst-case relative to v3a is descriptive, not proof of bounded risk or a causal switching gain. Timing variability, workload size, and current calibration can affect measured rankings. Risk interval covers forecast ambiguity, not empirical latency uncertainty. Baseline blind remains strong in drift; rolling has better overall mean but worse drift than blind. Do not promote v3b as the default. Preserve simpler blind policy as provisional research fallback, not a guaranteed safe method. Next: independent reproducibility and memory-budget-aware capability with measured uncertainty, retaining existing planner architecture; no cross-service or VM claim and no final validation.

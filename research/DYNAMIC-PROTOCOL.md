# Non-stationary workload research — dynamic-v1

Local synthetic experiment only. This is a separate executable research lab, not a change to the existing runtime/darwin.py benchmark, production scheduler, or Virtax adapter. Results are exploratory, not final validation.

## Protocol

- Four candidates, 30 rounds, 150 proposals per candidate per round. 18,000 search evaluations + 4 initial + 16 revalidations = 18,020 logical objective evaluations per arm. Every proposal counts, including rejected/no-op proposals. Symmetric integer 2-opt deltas and separable Rastrigin coordinate deltas avoid recomputing full objectives. No claim of equal CPU work across workloads. Re-evaluate current and archived solutions at generations 11 and 21; restart uses two fresh solutions instead. All arms get the same boundary notification, not future shifts or optimum.
- TSP: 45 synthetic cities, rounded integer Euclidean distances; phases 2 and 3 independently penalize random undirected edges (15% at 4x; 25% at 3x). Rastrigin: 20 dimensions, domain [-5.12,5.12], center shifts at both boundaries; phase 3 changes cosine amplitude 10 to 3 and frequency 1 to 2. Independent problem and candidate RNGs. Same proposal family within workload.
- Development seeds 6101–6130: choose the best median postshift fixed-inherit score from five profiles (0.1, 0.4, 1.6, 6.4 homogeneous and one heterogeneous); tie-break mean then profile. Lock parameters and recovery targets before holdout seeds 7101–7150. Static sham-boundary controls use first 10 holdout seeds. Subprocess verification uses first 5 holdout seeds per workload, fixed-inherit and adaptive-inherit, two persistent spawned workers.
- Arms: tuned fixed inheritance and continuation, adaptive inheritance and continuation (four-round mean source-relative gain by temperature, fixed cyclic probe, reset feedback on change), scheduled high-to-low adaptation, restart-on-change, and feedback-free probe with matched cyclic exploration and fixed exploitation. The probe control was added after fixed tuning but before holdout execution. Inheritance copies best donor current and archived states to worst slot after each nonfinal round; continuation keeps each state. These are application copies, not VM forks. Continuation uses matched fixed profile, not independently tuned continuation.
- Primary endpoint: mean normalized generation-end champion cost over generations 11–30. Normalize TSP by n times mean off-diagonal edge cost; Rastrigin by 10*n. Not cumulative regret against an optimum oracle. Secondary endpoints: final fitness, phase means, recovery to common phase-specific target (tuned development median end-phase normalized cost, locked), censored at ten rounds, sampled once per 600 proposals. Paired median baseline minus adaptive, 4,000 bootstrap resamples of seeds, exploratory 95% interval; no multiple-comparison adjustment. Positive interval entirely above zero is evidence for that configuration only. No holdout retuning or stopping.

## Reproduce

From repo root, use a fresh output directory; preserve locks across stages. Holdout/static stages resume completed seeds.

```bash
PYTHONPATH=research python3 -m unittest discover -s research/tests -p test_dynamic_lab.py -v
for workload in tsp rastrigin; do
  for stage in tune holdout static verify; do
    python3 research/dynamic_lab.py "$stage" --workload "$workload" --output /tmp/darwin-dynamic-results
  done
done
```

## Results (2026-12-30)

Five new tests passed on Linux/Python 3.13.5. 300 fixed tuning runs plus 60 repeated tuned-reference runs, 700 dynamic holdout runs, 140 static runs, and 20 subprocess checks: 1,220 runs and 21,984,400 counted logical objective evaluations. All completed rows verified for unique seed/arm and budget. Subprocess report deterministic fields match the memory model 20/20, excluding timing and derived recovery field. This verifies the new lab's worker pool, not legacy LocalProvider. The existing full suite on the latest HEAD was not rerun locally.

| Temperature profile | TSP development median | Rastrigin development median |
|---|---:|---:|
| 0.1 | 0.19765210 | 0.93400334 |
| 0.4 | 0.19789138 | 0.36009447 |
| 1.6 | 0.25383643 | 0.15875071 |
| 6.4 | 0.43181739 | 0.28070235 |
| Heterogeneous | 0.20921428 | 0.18562660 |

Locked fixed profiles: TSP [0.1,0.1,0.1,0.1], Rastrigin [1.6,1.6,1.6,1.6]. Recovery targets: TSP [0.18033545128654666,0.18905916986149218], Rastrigin [0.09277934091156462,0.06328235754333439].

| Arm | TSP holdout median postshift | Rastrigin holdout median postshift |
|---|---:|---:|
| fixed-inherit | 0.198835 | 0.151816 |
| fixed-continue | 0.206786 | 0.172748 |
| adaptive-inherit | 0.204317 | 0.155558 |
| adaptive-continue | 0.213711 | 0.185952 |
| probe-inherit | 0.202422 | 0.151939 |
| scheduled-inherit | 0.260948 | 0.159806 |
| restart-inherit | 0.264687 | 0.333012 |

Primary paired median difference (fixed-inherit minus adaptive-inherit): TSP -0.002928, exploratory 95% interval [-0.007117, 0.000245], 19/0/31 wins/ties/losses; Rastrigin -0.006230, [-0.020532, 0.001217], 21/0/29. Neither supports adaptive superiority.

Feedback-free probe versus adaptive: TSP -0.000199 [-0.002366, 0.001650], Rastrigin -0.009301 [-0.014140, -0.002014] (probe minus adaptive). Feedback is not established as valuable here. Adaptive inheritance versus adaptive continuation: TSP 42/0/8, median difference 0.011043 [0.005461, 0.015406]; Rastrigin 42/0/8, 0.037204 [0.025005, 0.049512]. Local application-state inheritance only.

Rastrigin final median adaptive 6.549 versus fixed 11.866; scheduled 5.860. Adaptive meets second shifted-phase threshold 50/50 versus fixed 31/50, but first threshold only 10/50 versus fixed 23/50. TSP fixed meets thresholds 17/50 and 22/50 versus adaptive 12/50 and 18/50. Recovery counts distinguish success from conditional time; target is not optimality. Static controls use sham boundaries, not directly comparable absolute costs to dynamic. Static primary adaptive wins TSP 2/10, Rastrigin 5/10. Full JSON reports and test logs are in operator evidence archive; reproduce via commands above.

## Limitations and next steps

Synthetic workloads, five-profile tuning grid, fixed tuning targets inheritance only, scheduled policy not tuned. Adaptive arm is a new four-round temperature-score heuristic rather than the exact previous local_intelligence.py controller. All arms know change boundaries; unknown-change detection not tested. Protocol is not external preregistration. Probe control was added before holdout but after fixed tuning; fixed tuning unchanged. Timing diagnostics can be affected by contention. No equal-time, memory, energy, cost, or Virtax claim. Diagnose phase-dependent performance on development seeds only, then freeze a new unseen holdout. No final validation or cloud resource use.

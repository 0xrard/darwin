# Phase-aware v3 — results

Protocol committed before the development and holdout runs: a7d535839c278f5febf664c03007589fa78c5e4e (research/PHASE-V3-PROTOCOL.md). This is local application-state research, not Virtax performance or final validation. No runtime changes.

## Reproduce

From repository root, use a fresh output directory:

```bash
PYTHONPATH=research python3 -m unittest discover -s research/tests -v
OUT=/tmp/darwin-phase-v3
for w in tsp rastrigin; do
  python3 research/phase_lab.py tune --workload "$w" --output "$OUT"
  python3 research/phase_lab.py holdout --workload "$w" --output "$OUT"
  python3 research/phase_lab.py verify --workload "$w" --output "$OUT"
done
```

Holdout can resume completed seeds, using --limit N for the number of additional seeds in a batch. Tuning locks must remain unchanged. 180 TSP + 220 Rastrigin tuning runs, 350 holdout runs per workload, 10 verification runs per workload: 1,120 measured runs, 13,614,720 logical evaluations at 12,156 per run. Dev and holdout disjoint, five scenarios balanced. The five new tests pass; research regression suite 20/20 passes in reconstructed local checkout. The full current runtime suite has not been rerun locally. Verification uses two persistent spawned worker processes in this lab, not the disk-backed LocalProvider or darwin.py route. All deterministic report fields match memory 20/20 excluding elapsed time.

## Locked baselines and primary results

TSP fixed-inherit and independently tuned fixed-continue both select temperature .25; Rastrigin both select 1.6. Scheduled-inherit selects cool in both workloads. TSP schedule collapses to fixed due to lower temperature bound .25, and its recovery probe grid has only two distinct temperatures (.25 and .5). This is an actual limitation of the frozen design, not evidence of independent schedule superiority.

| Arm | TSP primary median | Rastrigin primary median | TSP final median | Rastrigin final median |
|---|---:|---:|---:|---:|
| fixed-inherit | .2299576 | .1377499 | 6190.5 | 13.4388 |
| fixed-continue | .2458154 | .1466942 | 6355 | 16.1166 |
| scheduled-inherit | .2299576 | .1369814 | 6190.5 | 13.3289 |
| refined-inherit | .2291717 | .1332625 | 6192.5 | 9.0188 |
| phase-inherit | .2284788 | .1353817 | 6170 | 11.3535 |
| phase-continue | .2475356 | .1450348 | 6412 | 13.6011 |
| phase-selective | .2443948 | .1413804 | 6287 | 12.9658 |

Here refined-inherit denotes the previous local_intelligence.plan adaptive controller (adaptive=True) with inheritance, NOT the static refined-inherit CLI arm. This name was frozen by the protocol. All primary results are the per-seed average over generations 8–20, then median across 50 seeds. Lower is better.

| Workload / target vs base | Paired median gain | 95% interval | W/T/L |
|---|---:|---|---|
| TSP phase vs fixed | 0 | [-.0002515443, 0] | 15/14/21 |
| TSP phase vs scheduled | 0 | [-.0002515443, 0] | 15/14/21 |
| Rastrigin phase vs fixed | 0 | [-.0021334724, .0043837846] | 24/5/21 |
| Rastrigin phase vs scheduled | 0 | [-.0017408658, .0025616639] | 24/5/21 |
| TSP phase vs previous refined | 0 | [-.0002515443, .0002670316] | 22/4/24 |
| Rastrigin phase vs previous refined | -.0121997113 | [-.0262201215, -.0017026063] | 18/0/32 |
| TSP phase-inherit vs phase-continue | .0086277868 | [.0067586131, .0106892354] | 45/0/5 |
| Rastrigin phase-inherit vs phase-continue | .0128185742 | [.0104887303, .0192743086] | 40/0/10 |
| TSP selective vs phase-inherit | -.0059057907 | [-.0091979523, -.0031348058] | 13/0/37 |
| Rastrigin selective vs phase-inherit | -.0095759622 | [-.0128374251, -.0034615440] | 9/0/41 |

Primary success gate NOT met. Selective copying reduces TSP copies 950 to 298 and Rastrigin 950 to 282, but significantly degrades the primary score in paired comparison. Inheritance supports search quality, not proof of VM efficiency.

## Detection and recovery

Phase-inherit TSP detects 97/100 actual changes, 0 false positives; Rastrigin 100/100, 0 false positives. Across all seven arms, TSP 687/700, Rastrigin 700/700, 0 false positives; arms share scenarios and are not independent samples. Detection is simple deterministic objective re-evaluation of incumbents/archive, not learned or external monitoring. Same test rule but state-dependent observations can differ across arms. No noise or hidden unobservable objective shifts. Evaluation overhead 152 revalidations per run, paid equally. One generation resolution. Gradual changes can repeatedly reset feedback.

Median three-generation post-change normalized cost (40 changing seeds, overlapping windows allowed): TSP fixed .2209691, scheduled .2209691, phase .2240957; Rastrigin fixed .2199775, scheduled .2368958, phase .2491588. Phase-aware does not show faster recovery on this endpoint. It is not a time-to-target measurement; no wall-clock inference. Exact detection in noiseless simulation is not evidence of real-world detection accuracy.

## Limitations and next decision

The implementation follows the committed design; source is committed after the runs and its blob hash checked against the tested file. The stationary scenario is deliberately included in primary aggregation. Revalidation can reset archived minima across environments. The short recovery window truncates at run end if a recurrent shift occurs near the end. The old adaptive controller is evaluated through v2 search kernels with v3 revalidation, not a verbatim v2 run. Conditional arm thresholds were not retuned on holdout. All results remain exploratory; no general optimizer or VM branching superiority. End further adaptive tuning for this milestone; prioritize fair execution-method comparisons, reused machine replay, application checkpoint and VM timing, and total PSS/IPC instrumentation. Those resource tasks are NOT completed here. No Boxd usage or final validation.

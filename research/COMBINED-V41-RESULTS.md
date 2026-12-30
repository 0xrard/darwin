# Combined planner v4.1 — local follow-up results

Protocol frozen at dc32e69341c639c5a20e3b18875964b9d0d43675; calibration lock committed before holdout at 5392d405df79878c51c3d473b8ea6233735237b1, blob 16b9f928cb71f0b85d214e6703b8063b7b7f8260. Existing combined_v4, shard_benchmark and shard_resource blobs matched Git. No production, optimizer, Virtax, representative cross-service or Boxd changes.

16 fresh calibration configurations 24101–24116, 50 fresh holdout configurations 24201–24250. Same synthetic workload family, four static methods, 2–4 workers, six versioned requests, three unsampled timing repeats per static calibration method, five per holdout static method and admitted adaptive policy; two separate barrier memory repeats per method/configuration. 2049 measured arms (1427 timing, 622 memory), 34488 worker scenarios, 2832960 query steps excluding warmup. All 66 cases exact modeled equivalence. Five new unit tests and five existing combined-v4 tests passed locally; full repository regression not run locally. Local Python 3.13.5, cgroup CPU quota four cores and memory limit 4 GiB. PSS is max across two repeats and six barriers, not physical peak, enforcement, or a transferable upper bound. Fresh worker groups per arm, fresh coordinator per configuration; coordinator retains prior arm results which may influence PSS. Current version observed before decision, not future. No real temporal arrival frequency or dirty-page measurement. Old-v4-style rule uses fresh calibration and old margin formula, not original coefficients. Static recommendations evaluated offline; adaptive arms actually execute and include decision, IPC, restore and cleanup, but admission cost outside timing. Oracle fastest eligible measured static median under sampled PSS constraint, not clairvoyant dynamic optimum.

| Policy | Accepted | Sampled violations | Isolation violations | Correct abstentions | False abstentions | Safe | Median regret | Mean regret | Max regret | Within 15% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v4.1 | 29 | 0 | 0 | 17 | 4 | 29 | 14.59% | 16.34% | 86.01% | 15/29 |
| v4-style adaptive | 18 | 0 | 0 | 17 | 15 | 18 | 7.31% | 9.01% | 59.19% | 11/18 |
| New static guarded | 29 | 0 | 0 | 17 | 4 | 29 | 0% | 10.40% | 94.75% | 24/29 |
| Old static guarded | 18 | 0 | 0 | 17 | 15 | 18 | 0% | 1.25% | 14.91% | 18/18 |
| Point | 33 | 1 | 0 | 17 | 0 | 32 | 0% | 3.77% | 40.01% | 29/32 |
| Fixed | 50 | 19 | 0 | 0 | 0 | 31 | 0% | 1.81% | 30.01% | 30/31 |

33 feasible cases, 17 infeasible. Admission gate passes: false refusals 4/33 = 12.12% versus 15/33 = 45.45% old-style. Both zero sampled violations for executed policies, not a hard guarantee. New margin 0.409–0.727 MiB versus old 2.131–2.369 MiB. Static guard coverage 199/200 new, 200/200 old; uncovered child-replay at seed 24218 (26.821289 MiB vs upper 26.708713 MiB) demonstrates empirical bound can miss. Point violation seed 24220: fork 27.153320 MiB on 27 MiB budget. New guard permits child-replay instead. Four false refusals all middle-budget isolated cases. Guarded v4.1 initial selections shared 16, fork 8, child-replay 5; no switch across 145 timing runs (or 90 old-v4-style timing runs). No evidence of adaptive benefit. Timing uncertainty calibration errors 34.08–55.81% at 80th percentile, not confidence intervals or statistical coverage. Same-method trace does not guarantee identical timings; differences may be measurement variability or overhead, not causally identified. On common 29 safe cases, v4.1 mean signed regret 5.93 percentage points above new static; on 18 common safe cases, v4.1 mean regret 1.02 percentage points below old adaptive. Conditional metrics for different acceptance sets not directly comparable. No significance claim.

Worst v4.1 seed 24244: 2 workers, 640 docs/worker, 32 warm queries, 80 steps, isolated, previous frequent then stable, budget 23 MiB. Only child-replay admitted: predicted upper 22.754 MiB, actual 21.864 MiB, static median 113.07 ms; fork upper 23.230 MiB, actual 22.101 MiB, static median 58.06 ms. v4.1 actual 108.00 ms, 86.01% regret. Static with new guard 94.75% regret. This is primarily a conservative eligibility decision, not switching failure. The target remains challenging when budget is close to the method boundary. Do not tune on this holdout.

Primary adaptive gate FAILED (median, within 15%, max, mean versus static); static candidate gate also FAILED (within 15% and max). Admission, equivalence and sampled isolation/memory constraints pass. Neither candidate promoted as proven default. Retain simplest static candidate as research control only; no need to continue repeating this synthetic family indefinitely. Distinguish working mechanisms from demonstrated performance. Next work can use representative cross-service experiments to evaluate actual stateful runtime value while keeping open performance limitations explicit, or a new targeted protocol if admission or adaptive performance is a strict prerequisite. No final validation.

Reproduce from repository root on Linux with a fresh output directory:
```bash
PYTHONPATH=research python3 -S -m unittest discover -s research/tests -p 'test_combined_v4*.py' -v
OUT=/tmp/darwin-combined-v41
python3 -S research/combined_v41.py --stage calibration --output "$OUT"
python3 -S research/combined_v41.py --stage holdout --output "$OUT"
```
Use --limit N to resume completed configurations. Recalibrate on target host. Raw data, decision CSV, source and tests in evidence archive. No hard memory guarantee, production integration, external workload generality or Virtax performance claim.

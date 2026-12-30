# Execution planner v2 — local holdout results

Protocol committed before calibration: `c7d206af970a513b568c89defa75a446c4ccedc8` (research/PLANNER-V2-PROTOCOL.md). Calibration model committed before holdout: `9cdf6b161a65fbb6cc50632fbb921a1cb2c5c5f9`, blob `7ff779d4b6bb7ddfd483aff987ae74e231b7d68f`. No changes to the production runtime, legacy strategies, or Virtax adapter. This is an advisory research planner.

## Design and reproduction

Linux x86_64, Python 3.13.5, kernel 6.18.64. Six methods run actual deterministic scenarios: same-process replay, shared immutable index/mutable checkpoint, undo log, fresh-process replay, fresh-process portable transfer, and Linux fork. State size 2/8/16 MiB, SHA-256 warmup work 0/512/2048 units (32 KiB per operation), dirty fraction 1/10/50% of mutable pages, 2/3/5 sequential alternatives. Dirty fraction describes write intensity per scenario, not a measured temporal arrival/change rate. Half of the holdout requests require an independent process boundary. Only the three process-based methods are eligible for those requests; this is application state isolation, not VM/network or adversarial security isolation. All methods are benchmarked for equivalence regardless of eligibility; excluded methods cannot win the constrained oracle.

Fit the specified nonnegative ridge model on calibration medians, freeze coefficients, then evaluate previously unseen combinations/seeds. Inputs are bounded synthetic work descriptors, not measured warmup seconds supplied by an actual service. Launch/restore/IPC/cleanup and verification are included in timing, and their aggregate influence is fitted, not separately identified as causal coefficients. Fixed baseline: lowest mean of calibration case medians per isolation class (shared without requirement, fork with requirement). No retuning on holdout. Two repeats per case/method, shuffled method order, fresh arm subprocess, no PSS sampling. Arm timer excludes outer interpreter startup but includes child process startup/cleanup. Full portable transfer uses local stdin rather than disk or network; state signatures check cached immutable digest and mutable bytes, not arbitrary process memory. Local fork and process launches assume trusted code.

From repo root, use a fresh output directory:

```bash
PYTHONPATH=research python3 -S -m unittest discover -s research/tests -p test_planner_v2.py -v
OUT=/tmp/darwin-planner-v2
python3 -S research/planner_v2.py --stage calibration --output "$OUT"
python3 -S research/planner_v2.py --stage holdout --output "$OUT"
```

Use `--limit N` to resume in batches. Results: 16 calibration cases, 12 holdout cases, 336 measured arms and 1,152 scenario executions. 28/28 cases equivalent. Five new unit tests pass. Full current repository regression was not rerun locally. Exact tested source/test blobs verified. Raw calibration and holdout JSON, model, measurement CSV and logs in operator archive; per-seed decisions and frozen model also in GitHub. Independent remeasurement can produce a different fitted model and measured winners because timing varies by host and load.

## Holdout results

| Metric | Planner | Class-specific fixed baseline | Always fork |
|---|---:|---:|---:|
| Exact measured winner | 11/12 | 8/12 | 6/12 |
| Within 15% of eligible oracle | 11/12 | 10/12 | 6/12 |
| Median regret | 0% | 0% | 11.4569% |
| Mean regret | 3.8509% | 4.4249% | 46.3922% |
| Maximum regret | 46.2110% | 21.5608% | 226.0403% |

Zero planner eligibility violations. Frozen primary gate passed (median regret <=10%, >=80% within 15%, zero eligibility violations). Method selections: fork 6, undo 5, shared 1; oracle fork 6, undo 4, shared 2. All isolated cases chose fork, and fork was measured fastest in every isolated case. Thus no evidence yet of choosing among multiple isolated winners. Among the six unconstrained cases, planner chose the measured winner in five. The fixed baseline is competitive, with lower worst-case regret. No statistical significance claim; only 12 holdout cases, two repeats each. "Oracle" is the fastest measured median among eligible methods, not a noise-free ground truth.

Missed case 18001: 2 MiB, no warmup operations, 10% dirty mutable pages, 3 alternatives, no process isolation requirement. Predicted undo 20.89 ms vs shared 37.95 ms; measured undo 22.96 ms vs shared 15.70 ms (absolute penalty 7.26 ms; relative 46.21%). Do not change the frozen model to repair this holdout. Future risk-aware decision rules require a new protocol and unseen validation.

## Limitations and next gate

This result supports workload-dependent local decision-making for the tested synthetic state family, not a general planner guarantee. Feature ablation, robustness to independent startup/IPC changes, calibration uncertainty, actual PSS budget constraints, broader state sizes, temporal change frequency, multi-process service workload, and host transfer remain untested. Fork is not assumed to support adversarial isolation. No automatic execution or integration into production orchestration. No VM equal-time, Virtax overhead, cost-to-target or final validation; zero Boxd use. The next local experiment should address measured warmup/restore overhead and uncertainty on a multi-process workload; then compare equivalent real Virtax paths with explicitly eligible checkpoints and reused-machine replay.

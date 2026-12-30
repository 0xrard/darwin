# Multi-process planner v3d — local component results

Protocol frozen before measurement at `25a201e03d737f202c467f4d897924c3680df0d7`; calibration lock committed before holdout at `0f7663bdfa935713d428a429d9e5220642a2c4d0` (blob `e329108ead5898993ce8d00609c6ecb2a431431c`). Existing shard_resource and shard_benchmark blobs matched Git. No production, optimizer, Virtax or temporal changes. No Boxd.

8 calibration cases (22101–22108), 8 holdout (22201–22208), 2/3/4 cooperating spawned workers, 1000–5000 synthetic documents per worker, 128–512 warmup queries, three policies with 1000 queries per worker per alternative. Four methods, two unsampled timing repeats and one separate external sampled-PSS arm per case/method, 192 arms, 1728 worker-scenarios, 1,728,000 query steps excluding warmup. All 16 cases exact modeled state and query-ledger equivalence. Four new tests passed. Python 3.13.5, local cgroup CPU quota four cores and memory limit 4 GiB. 3542 recorded memory samples (including incomplete ones; only stable complete PID trees accepted). Every sampled arm observed all workers and fork children as required. No hard PSS limit or independent host transfer claim. No actual dynamic planner execution: recommendations scored offline against static arms. Timing is measured unsampled wall and CPU, not a VM cost.

| Policy | Recommendations | Safe | Violations | Correct refusals | False refusals | Median regret | Mean regret | Max regret |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Aware guarded | 10 | 10 | 0 | 8 | 6 | 0% | 31.16% | 225.90% |
| Aware point | 16 | 16 | 0 | 8 | 0 | 0% | 27.79% | 225.90% |
| Blind guarded | 2 | 2 | 0 | 8 | 14 | 16.80% | 16.80% | 33.60% |
| Fixed shared | 24 | 16 | 8 | 0 | 0 | 0% | 27.79% | 225.90% |

24 budget decisions share eight independent configurations; 16 feasible, eight infeasible. Primary gate FAILED: zero sampled violations, 100% equivalence, median safe regret <=10% pass, but false refusals 6/16=37.5% exceed 20%. Guarded aware upper estimates cover 28/32 measured PSS values, blind 32/32 at the cost of larger margins. All accepted aware choices were shared, timing-only aware and blind both pick shared in every case, measured fastest shared 4/8, fork 3/8, portable 1/8. No evidence of workload-dependent method switching in this component. Lower blind regret is conditional on two accepted decisions and not directly comparable. Point-estimate policy avoids false refusals here but cannot guarantee future budget safety. No holdout retuning.

Illustration, matched 2000 docs/worker and warmup 256 across different seeds: shared sampled PSS 41.82 MiB (2 workers), 54.00 MiB (3), 66.20 MiB (4). Worker count helps narrow resource prediction, not proof of latency prediction improvement. Worst case seed 22205 (2 workers, 3500 docs, warmup 384, loose 56 MiB): shared predicted 289.17 ms and measured median 805.85 ms (1009.50 and 602.20 ms); fork predicted 376.26 ms and measured 247.27 ms (257.36 and 237.19 ms). Shared PSS 48.45 MiB, fork 52.53 MiB, both feasible. Timing variability and cost model limitations remain; do not remove outliers or attribute causality without evidence. 225.90% regret retained.

Reproduce from repo root with fresh output directory:

```bash
PYTHONPATH=research python3 -S -m unittest discover -s research/tests -p test_multiprocess_v3d.py -v
OUT=/tmp/darwin-multiprocess-v3d
python3 -S research/multiprocess_v3d.py --stage calibration --output "$OUT"
python3 -S research/multiprocess_v3d.py --stage holdout --output "$OUT"
```

`--limit N` resumes completed configurations; model freezes on completion of calibration. Machine-specific timing and PSS may differ. Raw JSON, tests and dependencies in evidence archive. Full repository regression not rerun locally. Next combined validation must handle borderline budget decisions, resource sampling uncertainty, measured latency variance, and isolation/temporal interactions; no claims of cross-service or VM correctness. Combined target 50+ holdout configurations and >=5 repeats remains open. No final validation.

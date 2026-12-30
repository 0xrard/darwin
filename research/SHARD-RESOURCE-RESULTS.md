# Local two-shard resource benchmark — shard-resource-v2

Exploratory synthetic search workload with actual cooperating worker processes; not a production search service or Virtax benchmark. No runtime changes, cloud operations, or final validation. Uses the existing `shard_benchmark.py` (blob `0d7c8cd903ad7af669b6878e669e48258b217bcb`).

## Design

Three fresh seeds (16001–16003), 4,000 or 20,000 documents per shard, two spawned shard workers, 512 terms, 12 distinct postings per document, 32 pending queries, 64-entry cache, 256 warmup queries per rebuilt index, 1,600 queries per policy per shard. FIFO, LRU, and no-cache query paths. Four methods: replay rebuilds in the same worker; portable pickle captures complete application state and discards the redundant source copy; shared retains the immutable index and restores only mutable fields; worker fork creates a child at a quiescent IPC boundary. Only trusted self-generated pickle payloads are used. This is not arbitrary machine-state capture, and shared/replay are not independent scenario process isolation. Fork uses the previous cooperating worker helper, not a coordinator snapshot or network socket capture.

Each case executes all four methods twice: once without memory sampling for timing and CPU, once with external sampling for memory. All eight runs are shuffled by seeded order, and execute identical query streams. Compare full modeled initial/final state signatures, ledgers, hits and misses across methods and measurement passes; identical query result ledgers across policies. Six cases, 48 arms, 288 shard-scenarios, 460,800 scenario query steps (excluding warmup). Three independent seeds per size, not six independent observations. Descriptive medians only; no significance claim. Linux x86_64, Python 3.13.5, kernel 6.18.64, isolated subprocess arms with `-S`.

Timing starts inside the arm before spawning workers, includes preparation, signatures, IPC, execution and cleanup, excludes outer interpreter startup. CPU is delta of getrusage SELF + CHILDREN after joining all workers (including waited descendants). External sampler is excluded from CPU and PSS; unsampled arms still use lightweight outer polling. No equal wall-clock budget, energy or cost comparison.

## Memory instrumentation and correction

External process scans `/proc/*/stat` for parent relationships and reads `/proc/PID/smaps_rollup` PSS and RSS at a target 10 ms interval. Sampling can take longer; report records timestamps and read durations. Include coordinator, Python resource tracker, two workers, and live fork children. Exclude benchmark driver, unrelated processes and kernel allocations. Discard samples if a process disappears or the discovered tree changes during reading. This is best-effort discovery, not atomic or absolute peak memory. Stable endpoint PID sets cannot rule out all short-lived processes between scans. Check every arm observes at least 4 processes (5 for fork). Actual maximum observed 4 for nonfork and 6 for every fork arm. 1,519 samples, of which 1,472 accepted. Sum PSS across the sampled tree; RSS double-counts shared pages. Timing and memory values originate from separate runs, not a combined score.

Initial implementation relied on optional `/proc/PID/task/PID/children`, missing on the test host. It sampled only the coordinator, so the entire first report was excluded, including its timing for consistency. Retained separately as `invalid-pid-discovery.json`. Repeated all six cases with corrected PID discovery and added regression tests. After the valid runs removed an unused import (statistics, already imported by dependency) and lengthened the sampling unit test; no benchmark algorithm changed. The 4 new and 3 existing shard tests passed. Full current repository regression not run locally. Batches ran in one host environment across separate invocations; timing can vary with contention. No claim of preregistration.

## Measurements

Median per-size maximum sampled PSS and RSS, and separate unsampled wall and CPU seconds:

| Docs per shard | Method | PSS MiB | RSS MiB | Wall s | CPU s | Serialized checkpoint bytes (both shards) |
|---:|---|---:|---:|---:|---:|---:|
| 4,000 | replay | 49.244 | 67.410 | .375489 | .718125 | 0 |
| 4,000 | portable | 51.563 | 69.781 | .377007 | .706147 | 296698 |
| 4,000 | shared | 49.266 | 67.508 | .279183 | .546068 | 11336 |
| 4,000 | fork | 53.517 | 102.234 | .263168 | .480634 | 0 |
| 20,000 | replay | 91.931 | 110.074 | 1.412666 | 2.497979 | 0 |
| 20,000 | portable | 103.170 | 121.359 | .681081 | 1.319208 | 1457639 |
| 20,000 | shared | 91.197 | 109.227 | .583101 | 1.094366 | 20115 |
| 20,000 | fork | 95.062 | 183.555 | .658558 | 1.150339 | 0 |

Fork beats replay on unsampled wall time for all six paired cases; median paired reduction 35.42% (4k), 52.88% (20k). Fork beats shared on wall in 3/3 small cases, 1/3 large cases; shared uses less PSS than fork in all six. At 20k, shared checkpoint median is 20,115 serialized bytes vs full portable 1,457,639. Zero fork payload is not zero memory or cost. At 20k, fork uses ~4.24% higher median PSS than shared and ~12.94% longer median wall time. This workload supports reuse over replay, but not general fork superiority. Immutable index is a synthetic in-memory posting structure; optimized app checkpoint is a strong control here. The workload does not exercise arbitrary cross-service state or real network connections. Undo log from pss-v1 is not included in this study; shared reset provides a compact application-specific control. No new IPC microbenchmark; phase seconds include IPC, execution, restore and verification, and cannot isolate transport latency.

## Reproduction

From repository root on Linux:

```bash
PYTHONPATH=research python3 -S -m unittest discover -s research/tests -p 'test_shard*.py' -v
python3 -S research/shard_resource.py --output /tmp/darwin-shard-resource-v2.json
```

Use fresh output for independent replication; `--limit 1` runs one new case and the same output resumes settings-matched cases. Per-case CSV is in `evidence/research/shard-resource-measurements.csv`; raw samples, invalid attempt and logs in operator evidence archive. No Boxd use. Next gate: design fair real Virtax execution-method comparison with reused VM replay, optimized app checkpoint, equal wall-clock budgets, and measured cost-to-target. Real VM behavior remains untested here.

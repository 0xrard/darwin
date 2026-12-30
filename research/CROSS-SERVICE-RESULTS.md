# Representative cross-service workload — local results

Protocol and provisional planner strategy committed before measurements at 38201718942e9cb328a702b9f03c0d818deef1ab. No change to legacy runtime, optimizer, planner implementation or Virtax. No Boxd. The static cost-based planner with v4.1 admission remains provisional; no synthetic model transferred to this workload.

## Architecture and controls

Three separately spawned Python processes: API command service, bounded LRU cache, fulfillment worker. Actual file-backed SQLite 3.46.1 shared between API and worker; order creation atomically decrements inventory and inserts order plus outbox record. Worker selects pending order rows, then updates order and outbox status together in a transaction and maintains process-local fulfilled/effort counters. The outbox is a transactional mirror, not a separate broker. API/cache/worker exchange actual pipe RPCs. No Redis available, no HTTP, remote network, asynchronous concurrency, crash recovery, external side effects, or production deployment. All checkpoint operations at quiescent RPC boundaries: SQLite in-memory backup plus cache LRU order, hit/miss counters, worker counters. No arbitrary memory, kernel/socket capture, or atomic cross-service restore under failure. Trusted local processes only.

Three methods execute the same three alternatives FIFO/priority/shortest: fresh-stack replay, reused-stack replay (strong baseline: reset DB/cache/worker, keep processes alive), and checkpoint (warm once, backup, restore before every alternative including first). Each scenario places 30 identical orders and fulfills 40 pending orders. Effort is synthetic work metadata used for scheduling, not CPU cycles or elapsed fulfillment latency. 64 SKUs with 10000 initial stock each, warm 300/1200 orders, warm drain half, cache capacity 32. Generated traffic, representative architecture, not real traffic. Invariants check inventory stock, order/outbox agreement, cache freshness and worker counters; exact logical digest includes ordered SQL rows, cache entry order and counters, and worker state. No SQLite physical-page or VM digest claim.

Three seeds 25101–25103 at each size, two shuffled repeats per method, 36 completed arms, 108 alternatives, 6/6 cases equivalent across all methods and repeats; initial signatures equal across alternatives and three distinct final digests per case. Two tests passed locally. Python 3.13.5, single local host, CPU self plus joined children; wall includes stack startup, warmup, backup/restore, IPC, scenarios, invariants and cleanup, excludes outer interpreter launch. No separate PSS measurement. Two timed-out batch invocations on 1200-order cases left no completed unsaved arm in the report; completed smaller cases retained. Large cases resumed per arm in new coordinator using same arm function and deterministic order, with atomic persistence after every completed arm. Incomplete attempts excluded, not counted as successful. Driver process lifetime differs between sizes (outer launch excluded). No retrospective workload or method change; no full repository regression locally.

## Measurements

Medians across three per-seed medians (two repeats); paired reductions are median of per-seed relative reductions. Descriptive, no statistical significance claim.

| Warm orders | Fresh replay wall s | Reused replay wall s | Checkpoint wall s | Paired reduction vs reused | Paired reduction vs fresh |
|---:|---:|---:|---:|---:|---:|
| 300 | 3.237482 | 3.317409 | 1.336613 | 59.71% | 58.71% |
| 1200 | 11.844367 | 11.510858 | 4.726680 | 53.75% | 60.59% |

| Warm orders | Fresh CPU s | Reused CPU s | Checkpoint CPU s | Checkpoint bytes | Median restore ms | Median capture ms |
|---:|---:|---:|---:|---:|---:|---:|
| 300 | 1.990465 | 1.361562 | 0.753169 | 28927 | 4.579 | 0.855 |
| 1200 | 4.963629 | 4.401312 | 1.982118 | 69890 | 7.600 | 2.615 |

Checkpoint bytes = SQLite logical allocated page bytes + pickle length of cache/worker snapshots; not peak RAM or on-wire storage. Restore includes verification, capture includes backup and snapshot IPC. Checkpoint faster than reused replay and fresh replay in all six paired seed/size medians. Frozen component gate PASSED: exact state and invariant equivalence, positive median paired time reduction vs reused replay at both sizes. This establishes a strong application-level control, not a Virtax advantage. Actual VM branching must beat this control when eligible, and a general-purpose application checkpoint may not be available without explicit hooks.

Median final metrics across three seeds:

| Warm orders | Policy | Orders | Completed | Pending high priority | Cumulative synthetic effort |
|---:|---|---:|---:|---:|---:|
| 300 | FIFO | 330 | 190 | 53 | 1981 |
| 300 | Priority | 330 | 190 | 29 | 1944 |
| 300 | Shortest | 330 | 190 | 54 | 1655 |
| 1200 | FIFO | 1230 | 640 | 231 | 6567 |
| 1200 | Priority | 1230 | 640 | 203 | 6624 |
| 1200 | Shortest | 1230 | 640 | 231 | 6260 |

Scheduling outcomes differ; priority lowers high-priority backlog and shortest lowers modeled effort on these samples, not a measured user-latency or CPU optimization. All alternatives have the same fixed fulfillment count.

## Reproduction

From repository root on Linux, use a fresh output file:

```bash
PYTHONPATH=research python3 -S -m unittest discover -s research/tests -p test_cross_service.py -v
python3 -S research/cross_service.py --output /tmp/cross-service.json --limit 1
```

Repeat the second command up to six times to complete all configurations (or omit --limit). Optional `python3 -S research/cross_service_resume.py` from repo root records one large-case arm at a time in large-progress.json; run 18 times for that separate sequence. Do not merge duplicate complete cases. Raw small cases, large arm progress, merged 36 arms, CSV, test logs and exact source in operator evidence archive. Host timing varies. Next master research: reused-machine replay on actual Virtax and comparison with optimized application checkpoint, with resource authorization and VM-safe orchestration; equal-time, cost-to-target, planner/runtime integration, agent review and final validation remain open.

# DARWIN v0.9.3-rc1 — release candidate

Status: local validation passed; real Virtax queue validation pending. This candidate keeps the existing TSP algorithms and the public static replay unchanged. The local bounded-optimizer research and advisory execution planner are intentionally not production defaults and remain outside this focused branch.

## Scope

- Existing multi-process TSP: preserve all v0.9.2 execution modes and evidence.
- Experimental queue-recovery: deterministic dispatch simulation with 12 available workers, temporarily reduced to 4 (first third of the scenario). Service times are known in the simulation; paused active work resumes after capacity returns. This is not a real production queue.
- Compare replay (fresh guest plus warmup for each of three policies) with machine branching (one warmup, one Point, three sequential child restores). Verify exact observed state inheritance, parent isolation, scenario equivalence, and owned-resource cleanup. At most two active experiment VMs.
- Host API: require loopback Host and matching Origin where supplied, reject weak configured bearer tokens, enforce body size/framing, socket timeout, and SSE concurrency limit. New job directories and metadata are private. Existing stores and guest networks must already be trusted. Not a multi-tenant or publicly exposed API.
- Queue job history provides JSON download; no queue-specific live lineage UI or public job launch.

## Evidence and limits

Real Virtax TSP holdout results (45 cities, 300 warmup / 300 step batches, 8 generations, and 10,200 objective evaluations per policy):

| Policy | Seed 101 fitness | Seed 101 seconds | Seed 101 forks | Seed 202 fitness | Seed 202 seconds | Seed 202 forks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Continue-only | 576.46 | 3.927 | 0 | 651.83 | 3.588 | 0 |
| Cost-aware | 621.51 | 21.516 | 12 | 628.49 | 24.225 | 14 |
| Adaptive-continue | 596.92 | 3.846 | 0 | 700.53 | 3.962 | 0 |
| Continue-first | 600.10 | 6.876 | 2 | 700.53 | 7.029 | 2 |

Source: operator's completed v0.9.2 reports; raw reports retained by operator. Lower fitness is better. Continue-first is not generally superior. The new branch does not change these policies.

Separate local CPU-model research matched 13 historical runs / 89 generations and explored 30 development and 20 holdout seeds. Bounded-continue won against continue-only on 17/20 holdout seeds (5.33% mean paired fitness improvement); bounded-fork made no model forks on these 20 seeds. No Virtax performance claim follows. The separate local Linux queue study found equivalent scenario results across replay, application checkpoint, and process fork; application checkpoint was competitive. The advisory planner was within 10% of the fastest measured method in 7/10 cases, and chose the exact fastest in 3/10. Those research modules and full reports remain outside this focused release candidate.

## Local verification

44 tests passed on the focused release candidate. The larger integration research bundle passed 55 tests separately before the queue-specific tick-budget correction. Local tests cover actual guest HTTP, Linux process fork, synthetic VM orchestration, exact budget bounds, cancellation, state corruption, API input protection, private metadata and existing TSP/browser evidence. They do not provision Virtax VMs.

From a trusted configured Virtax host, use the same job store as existing runs and confirm that no active/unresolved jobs remain. First run:

```bash
cd runtime
python3 -m unittest discover -s tests -v
```

Only then, if adequate credits and capacity are available, run one real queue experiment:

```bash
python3 darwinctl.py --store "$DARWIN_STORE" run \
  --network "$DARWIN_NETWORK" --workload queue-recovery --mode queue-compare \
  --seeds 1301 --warmup 2000 --steps 600 --generations 1 \
  --max-forks 3 --max-evaluations 10000 --confirm
```

For queue-recovery, the evaluation cap represents simulated ticks per arm per seed, not TSP objective evaluations. The replay arm uses 7,800 ticks (6,000 warmup, 1,800 scenario); the fork arm uses 3,800 (2,000 warmup, 1,800 scenario). These are planned work counts, not measured savings in time, cost, energy or memory. One comparison creates three replay guests plus one fork parent and three sequential children; final cleanup is required. Queue HTTP remains for an isolated trusted network only. Application checkpoint is a local baseline, not included in this real VM comparison.

Acceptance: completed status; both arms complete three scenario rows; pair equivalence true; three exact child inheritance checks and parent isolation checks true; clean resource journals. Compare wall time even if replay wins. Inspect and redact infrastructure IDs, paths and process tokens before publishing raw reports. Real queue capture/restore, failure recovery and independent-host deployment are unverified until tested. Do not merge or tag as a final release solely on local tests.

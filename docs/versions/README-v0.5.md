# DARWIN v0.5 — Multi-process Evolution

Validation candidate for Virtax 0.1.26 on the existing Boxd cluster. Previous real reports are included in `evidence-v0.3/` and `evidence-v0.4/`. v0.5 adds a multi-process workload and branching controller. Local tests exercise real Python processes/IPC/HTTP and a deliberately modeled controller provider; **no real Virtax v0.5 execution has occurred yet**.

## Why

v0.4 preserved equivalent state at all five tested sizes (1–256 MiB) but full-machine inheritance was slower than the direct binary application checkpoint in every measured case (one seed per size, nested environment). Do not claim a speedup. v0.5 tests a different engineering benefit: application-independent inheritance of several interacting process states without implementing a serializer/restorer for each.

## Run on Boxd

Upload/extract this ZIP and enter `darwin-v0.5/`. In the existing host terminal:

```sh
source ~/.virtax-env
python3 -m unittest discover -s tests -v
vx machine list
free -h
df -h /
```

Expect 15 tests. Check available Boxd credit and storage, ensure previous six lab microVMs are hibernated, and do not run competing experiments. The new experiment creates at most three active Virtax microVMs (1 vCPU and 1 GiB each); this leaves a nominal fourth vCPU for host services. Actual storage/memory use may differ; stop if capacity is insufficient. Do not expose the guest HTTP port or cluster API publicly: use only the trusted private experiment network. Endpoints are unauthenticated lab controls, not production services.

First run one branching round:

```sh
python3 multi_lab.py --network net_YOURNETWORK --generations 1 --steps 300 --confirm
```

Only after a successful run with empty cleanup errors/remaining resources/pending, run three branching rounds:

```sh
python3 multi_lab.py --network net_YOURNETWORK --generations 3 --steps 300 --confirm
```

Both commands use seed 42, 45 cities and 300 warmup steps per worker by default. The second command creates a fresh experiment rather than resuming the first. The 3-round run uses 600 initial warmup plus 3 x 1,200 branch objective evaluations (4,200 total, excluding initial route evaluation). Peak active VM count is three. The controller captures a Point, forks twice from it, checks state equality, evaluates the two strategies on the same step budget, selects the best and deletes the old parent and losing sibling. It releases the Point and retains only the champion until the next generation; final cleanup removes the final champion too. Prior resources are never intentionally modified. `--confirm` authorizes creation/removal of experiment-owned resources only. If error, stop and inspect report and resource journal before retrying. Cleanup is best effort; pending resources may require manual inspection by name prefix. Do not delete unrelated resources.

## What is real in this workload

Each VM has a Python HTTP coordinator and two actual OS worker processes linked by persistent duplex pipes. Both workers perform stochastic 2-opt TSP search with distinct RNG streams, routes, objective values and in-memory queues of 32 precomputed swap proposals/acceptance draws. Workers consume and replenish proposals during computation; queues are not dummy memory. The coordinator has an in-memory ledger and counts evaluations. No application checkpoint/restore endpoint exists. Read-only summary endpoints return fingerprints, not enough data to restore the workers. SHA-256 digests cover each worker's route, best route, RNG state, step count and queue. The coordinator ledger digest covers the execution rounds and worker digests. A process random token and PID identify each of three processes. The controller passes the guest source to the proven Virtax CLI create path and resumes the entire guest via Point; it does not recreate process state manually.

Capture occurs at an explicit quiescent application boundary after synchronous IPC completes: pending proposals exist in worker memory, but in-flight IPC messages or arbitrary asynchronous capture are NOT tested. Two children must exactly match the parent's coordinator and worker summaries including tokens, PIDs, queue digests and steps. In round 1, branch A executes before B; the controller verifies B and parent remain unchanged. Subsequent rounds evaluate both children in parallel. Every round checks parent state remains unchanged and A remains unchanged after B. Different temperatures are applied under equal per-branch budgets; final state divergence is recorded rather than assumed. Winning branch is selected by best route cost (ties preserve branch order), not by raw step count. No algorithmic or timing superiority claim is made by v0.5: there is no independent-search or app serialization baseline for this new multi-process workload. It also does not establish that Virtax is unique versus other VM/process checkpoint technologies. No physical RAM efficiency, production readiness, arbitrary process support, or external service state is claimed.

## Evidence

The terminal prints `multi-lab-reports/run-*/report.json`. Upload the report even on failure. It includes machine/Point IDs, worker/coordinator states, exact inheritance, branch isolation, strategy and worker divergence, fitness, evaluation counts, timings, selection and cleanup. `resources/resources.json` tracks resource IDs and operations. `reports-v0.5/local-tests.log` contains local test output, including the explicitly modeled provider test, which is NOT VM evidence.

Prior v0.3 TSP and v0.4 state scaling commands remain in `README-v0.3.md` and `README-v0.4.md`.

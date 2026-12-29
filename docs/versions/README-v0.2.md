# DARWIN v0.2 — Local evolutionary execution runtime

**Development build. No Virtax VM integration yet.** Local subprocesses exchange application-level JSON state, not machine memory. This is an algorithm and API prototype, and a future baseline for Virtax. Python 3.10+, standard library only.

## Quickstart (Muse / Linux / macOS)
Extract the zip and enter the `darwin-v0.2` directory. On Muse, use an authorized workspace, not host configuration. No sudo, network, packages, or root access needed.

```sh
python3 --version
python3 -m unittest discover -s tests -v
python3 darwin.py demo --workload tsp --workers 2 --memory-budget-mb 512
python3 darwin.py demo --workload rastrigin --size 12 --workers 2 --memory-budget-mb 512
python3 darwin.py benchmark --workload tsp --seeds 5 --generations 3 --steps 150 --workers 2 --output muse-reports
python3 darwin.py benchmark --workload rastrigin --size 12 --seeds 5 --generations 3 --steps 150 --workers 2 --output muse-reports
```
On Windows use `py` instead of `python3` if needed. If RAM is low, use `--workers 1`. The scheduler limits concurrent subprocesses using estimated memory per worker and available CPU affinity; it does not enforce actual RAM or read current free memory. Benchmark results include time, scores, evaluation budgets, candidate lineage and paired comparisons. Use `--output muse-reports` to preserve bundled reports.

## Modes
- `random`: independently sampled initial genomes, independent ongoing search (not repeated cold restarts).
- `mutation`: copy and mutate an elite genome, keep the losing candidate's own state.
- `inherit`: replace a losing candidate with a fork of elite application state, then mutate genome.
- `adaptive`: same inheritance with increased mutation strength on stagnation/low genome diversity. No guarantee of improved diversity or outcomes.

The two built-in workloads minimize fitness: travelling salesperson route length (`tsp`) and multimodal continuous optimization (`rastrigin`). Each step evaluates one candidate, with one additional initialization evaluation per population member. Random seeds are paired between modes. The benchmark's relative improvement is the mean of per-seed relative improvements, not the ratio of mean scores. Bootstrap intervals are exploratory, especially with five seeds. Timing is local end-to-end timing, not a controlled VM benchmark.

## Architecture
- `darwin.py`: selection, mutation scheduling, experiment lifecycle, CLI, reporting.
- `workloads.py`: `Workload` protocol and registry. Add a class with initialize/advance/initial_genome/mutate/diversity methods and register it; state must be JSON-compatible, with `best_cost` and `steps` fields. Current adapter assumes minimization.
- `providers.py`: execution provider protocol and LocalProvider. Future Virtax provider needs real cluster authentication, provisioning, guest command/metric protocol, consistent snapshots and resource lifecycle. No mock Virtax API is included.
- `worker.py`: independent subprocess for one execution slice.
- `scheduler.py`: estimated concurrency budget.
- `tests/`: correctness, branch isolation, repeatability, budget, cleanup, and workload tests.
- `reports/`: actual local demo and benchmark outputs plus test log.

## Current evidence and limitations
7 automated tests passed. Five paired seeds per workload, four modes, 3 generations, 4 candidates, 150 steps per candidate per generation (1,800 evaluation steps plus four initial evaluations per run). Inheritance improves mean per-seed relative score versus independent search by 3.51% (TSP) and 1.03% (Rastrigin). Adaptive mutation shows no improvement over fixed inheritance in these small experiments. Results do not prove general superiority or any Virtax benefit. A stronger evaluation should include larger seed sets, optimized conventional solvers, and time-matched as well as evaluation-matched comparisons.

## Next: real Virtax
Prove a running guest's RAM-only state survives a fork without app checkpointing; verify branch isolation; test end-to-end execution against cold start and efficient application checkpoints; implement the provider and report actual VM/Point IDs. On nested virtualization, label timing as development-only and avoid claiming bare-metal performance. Never store credentials in reports or repositories.

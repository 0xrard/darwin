# Local optimizer entrypoint review — experimental

This update addresses the independent 30 Dec re-check: earlier Virtax and research changes did not alter runtime/darwin.py. The existing four legacy arms remain unchanged; do not claim that the legacy `adaptive` arm has improved. The default benchmark now includes four additional executable arms, and `--suite legacy` reproduces the old arm set. `--suite refined` selects only the new arms. The CLI demo remains legacy adaptive by default; explicitly choose a refined mode to use the new controller.

## Controls

| Mode | Bounded proposal | Adaptive controller | Application inheritance |
|---|---|---|---|
| refined-inherit | yes | no | yes |
| refined-continue | yes | no | no |
| refined-adaptive | yes | yes | yes |
| refined-adaptive-continue | yes | yes | no |

All four use the same seeded initial population and temperature bounds (TSP 0.25–4; Rastrigin 0.05–8). Rastrigin adds a mixture of Gaussian scales (0.25, 1, 1, 4) with no extra objective evaluations. The fixed controls keep initial bounded parameters. Adaptive modes calculate relative slice gains against the actual starting best cost, including inherited donor state. The first slice has no observed gain. A rolling four-round temperature score and median gain select a bounded anchor; two low-gain slices at the same slot allow TSP operator exploration. Slot history can span a change of lineage and operator/temperature observations are confounded; this is a heuristic, not causal learning. Adaptive controls use the same parameter rule with or without inheritance. Inheriting arms retain the same rank-based replacement schedule; no-inheritance arms keep their states. The controller changes temperature/operators, not the legacy `mutation_strength` field. JSON `local_policy` includes source-relative gains, scores, reasons, and actually applied `next_genomes`. `scheduler.py` remains a concurrency budget helper, not the search controller. These are application checkpoints, not Virtax forks. No change to Virtax adaptive_lab, queue runtime, or public replay.

## Reproduction

From repo root:

```bash
cd runtime
python3 -m unittest discover -s tests -v
python3 darwin.py benchmark --suite all --workload tsp --seed 42 --seeds 10 --population 4 --generations 10 --steps 150 --size 45 --workers 2 --output reports-local-tsp
python3 darwin.py benchmark --suite all --workload rastrigin --seed 42 --seeds 10 --population 4 --generations 10 --steps 150 --size 20 --workers 2 --output reports-local-rastrigin
cd ..
PYTHONPATH=research python3 -m unittest discover -s research/tests -v
python3 research/local_entrypoint_benchmark.py --seed 42 --seeds 10 --output /tmp/development
python3 research/local_entrypoint_benchmark.py --seed 4501 --seeds 20 --output /tmp/holdout
# Verify memory-model fitness against real darwin.py worker subprocesses (about 5 minutes, not for CI):
PYTHONPATH=research python3 research/subprocess_holdout.py --seed 4501 --seeds 20 --output /tmp/holdout-real
```

The two `darwin.py` commands use actual local worker subprocesses (two requested workers). Use the original agent's exact Rastrigin dimension to reproduce its historical fitness; the attached agent report did not specify it. The research script calls the same `run` and workload implementations using a memory provider (one worker) to accelerate fitness experiments; not a process timing measurement. Development seeds 42–51 were used to revise controller responsiveness; configuration frozen before 4501–4520. Population 4, 10 generations, 150 steps, 6,000 search evaluations + 4 initial evaluations per arm. TSP size 45, Rastrigin dimension 20. 480 model runs (2 workloads × 30 seeds × 8 modes).

## Measured results (mean fitness; lower is better)

| Mode | TSP development | TSP holdout | Rastrigin development | Rastrigin holdout |
|---|---:|---:|---:|---:|
| random | 634.330351 | 657.540988 | 101.500292 | 102.752000 |
| mutation | 634.993603 | 655.847462 | 103.771758 | 100.072677 |
| inherit | 617.082129 | 624.608713 | 112.056161 | 92.411172 |
| adaptive | 618.560525 | 628.008232 | 106.277176 | 94.779474 |
| refined-inherit | 612.501320 | 630.282702 | 40.664460 | 37.816790 |
| refined-continue | 641.458730 | 656.884482 | 55.735583 | 52.086053 |
| refined-adaptive | 620.518512 | 622.727439 | 37.758330 | 42.235794 |
| refined-adaptive-continue | 630.329459 | 652.146539 | 55.931632 | 48.092302 |

TSP legacy development numbers match the agent's reported 10-seed values to reported precision. The Rastrigin dimension differs or is unknown, so do not compare its absolute fitness to the agent's older report. Holdout refined-adaptive versus legacy adaptive: TSP 11 wins, 1 tie, 8 losses; mean paired relative improvement 0.76%, exploratory bootstrap absolute improvement interval [-8.08,18.56]. Rastrigin 19 wins, 0 ties, 1 loss; 52.71%, interval [37.73,67.05]. Versus matched refined-inherit: TSP 9 wins, 3 ties, 8 losses, 1.21% paired improvement, interval [-1.28,17.62]; Rastrigin 10 wins, 10 losses, -10.06% paired improvement, interval [-12.68,3.24]. Thus adaptive superiority over the matched fixed controller is NOT established. Rastrigin proposal improvements are stronger than the adaptation effect. Against matched adaptive no-inheritance control: TSP 17/1/2, 4.47%; Rastrigin 13/0/7, 12.01%. These are local application inheritance results only, not proof of VM branching or equal wall-time efficiency. Holdout actual parameter changes for refined-adaptive: TSP 276, Rastrigin 222 across 20 seeds (fixed controls zero).

Actual subprocess verification: all eight modes on seed 4501 with two workers, the same parameters above, both workloads; all 16 final fitness values match the memory model exactly. Runtime 47/47 tests passed, previous separate research tests 6/6 passed. This is one seed per workload in real CLI, not a 20-seed subprocess run. The complete JSONs and logs are supplied to the operator as a downloadable evidence package; this document records the aggregate results and executable reproduction script. No new Boxd run, no final validation.

Next: independently reproduce the full CLI with agent's original parameters and more unseen seeds. Keep legacy results unchanged and distinguish the matched-controller comparisons from legacy comparisons. Neither universal adaptation superiority nor Virtax performance superiority is established.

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
# Historical v0.2 / 30 Dec report Rastrigin dimension (--size 12):
python3 darwin.py benchmark --suite all --workload rastrigin --seed 42 --seeds 5 --population 4 --generations 3 --steps 150 --size 12 --workers 2 --output reports-local-rastrigin-d12-short
python3 darwin.py benchmark --suite all --workload rastrigin --seed 42 --seeds 10 --population 4 --generations 10 --steps 150 --size 12 --workers 2 --output reports-local-rastrigin-d12-deep
cd ..
PYTHONPATH=research python3 -m unittest discover -s research/tests -v
python3 research/local_entrypoint_benchmark.py --seed 42 --seeds 10 --output /tmp/development
python3 research/local_entrypoint_benchmark.py --seed 4501 --seeds 20 --output /tmp/holdout
# Verify memory-model fitness against real darwin.py worker subprocesses (about 5 minutes, not for CI):
PYTHONPATH=research python3 research/subprocess_holdout.py --seed 4501 --seeds 20 --output /tmp/holdout-real
```

The `darwin.py` commands use actual local worker subprocesses (two requested workers). The older 30 Dec agent report did not print `--size` for Rastrigin; re-running with `--size 12` (the [v0.2 README](../docs/versions/README-v0.2.md) default) reproduces its legacy Rastrigin means to reported precision. Keep `dim=12` and `dim=20` results strictly separated. The research script calls the same `run` and workload implementations using a memory provider (one worker) to accelerate fitness experiments; not a process timing measurement. Development seeds 42–51 were used to revise controller responsiveness; configuration frozen before 4501–4520. Population 4, 10 generations, 150 steps, 6,000 search evaluations + 4 initial evaluations per arm. TSP size 45, Rastrigin dimension 20. 480 model runs (2 workloads × 30 seeds × 8 modes).

## Measured results — TSP (`size=45`) and Rastrigin (`dim=20`)

Population 4, 10 generations, 150 steps (6,000 search + 4 initial evaluations per arm). Values are `mean / median` fitness (lower is better).

| Mode | TSP dev (`size=45`, seeds 42–51) | TSP holdout (`size=45`, seeds 4501–4520) | Rastrigin dev (`dim=20`, seeds 42–51) | Rastrigin holdout (`dim=20`, seeds 4501–4520) |
|---|---:|---:|---:|---:|
| random | 634.330351 / 629.388346 | 657.540988 / 652.210579 | 101.500292 / 94.913089 | 102.752000 / 96.744894 |
| mutation | 634.993603 / 622.211255 | 655.847462 / 658.852609 | 103.771758 / 106.089294 | 100.072677 / 89.299975 |
| inherit | 617.082129 / 618.573222 | 624.608713 / 625.395594 | 112.056161 / 119.105011 | 92.411172 / 69.204937 |
| adaptive | 618.560525 / 613.190163 | 628.008232 / 627.842696 | 106.277176 / 119.036721 | 94.779474 / 76.364289 |
| refined-inherit | 612.501320 / 604.971066 | 630.282702 / 625.812478 | 40.664460 / 35.408732 | 37.816790 / 40.795083 |
| refined-continue | 641.458730 / 640.456771 | 656.884482 / 659.339037 | 55.735583 / 45.869847 | 52.086053 / 48.417983 |
| refined-adaptive | 620.518512 / 611.956885 | 622.727439 / 622.936718 | 37.758330 / 32.727302 | 42.235794 / 34.871032 |
| refined-adaptive-continue | 630.329459 / 633.275667 | 652.146539 / 658.479506 | 55.931632 / 48.141634 | 48.092302 / 38.318925 |

TSP legacy development numbers match the agent's reported 10-seed values to reported precision. Holdout `refined-adaptive` versus legacy `adaptive`: TSP 11 wins, 1 tie, 8 losses; mean paired relative improvement 0.76%, exploratory bootstrap absolute improvement interval [-8.08, 18.56]. Rastrigin (`dim=20`) 19 wins, 0 ties, 1 loss; 52.71%, interval [37.73, 67.05]. Versus matched `refined-inherit`: TSP 9 wins, 3 ties, 8 losses, 1.21% paired improvement, interval [-1.28, 17.62]; Rastrigin (`dim=20`) 10 wins, 10 losses, -10.06% paired improvement, interval [-12.68, 3.24]. Notice that on Rastrigin `dim=20` holdout `refined-inherit` has the lower mean (37.82 vs 42.24) while `refined-adaptive` has the lower median (34.87 vs 40.80), and on `dim=20` development `refined-adaptive` is lower on both mean and median (37.76 / 32.73 vs 40.66 / 35.41). Neither `refined-adaptive` nor `refined-inherit` is established as consistently best over the other: adaptive superiority over the matched fixed controller is NOT established, and the clear Rastrigin gain comes from the bounded multiscale proposal plus application inheritance. Against matched adaptive no-inheritance control: TSP 17/1/2, 4.47%; Rastrigin (`dim=20`) 13/0/7, 12.01%. These are local application inheritance results only, not proof of VM branching or equal wall-time efficiency. Holdout actual parameter changes for `refined-adaptive`: TSP 276, Rastrigin 222 across 20 seeds (fixed controls zero).

## Historical Rastrigin (`dim=12`) reproduction

Measured via real `runtime/darwin.py` worker subprocesses (`--size 12`, `--population 4`, `--steps 150`, `--workers 2`). Do not compare `dim=12` absolute fitness to `dim=20`. Values are `mean / median` fitness (lower is better).

| Mode | Rastrigin short (`dim=12`, seeds 42–46, 3 gen) | Rastrigin deep (`dim=12`, seeds 42–51, 10 gen) |
|---|---:|---:|
| random | 67.461846 / 54.844095 | 48.960138 / 39.880120 |
| mutation | 67.461846 / 54.844095 | 48.960138 / 39.880120 |
| inherit | 66.398304 / 54.844095 | 51.466594 / 56.246244 |
| adaptive | 66.398804 / 54.844095 | 53.726202 / 56.231156 |
| refined-inherit | 42.874276 / 27.553603 | 14.527681 / 8.946592 |
| refined-continue | 44.893170 / 31.490058 | 23.484530 / 19.458246 |
| refined-adaptive | 41.500874 / 25.616460 | 16.517127 / 8.591757 |
| refined-adaptive-continue | 44.893170 / 31.490058 | 15.906743 / 9.864325 |

The legacy rows reproduce the historical 30 Dec report's Rastrigin means to reported precision (short: 67.462 / 67.462 / 66.398 / 66.399; deep: 48.960 / 48.960 / 51.467 / 53.726). On `dim=12` deep (10 seeds), `refined-adaptive` versus legacy `adaptive` wins 10/0/0 (bootstrap absolute improvement [24.09, 50.32]), and `refined-inherit` versus `refined-continue` wins 9/0/1 (interval [4.03, 15.40]). Between the two matched inheriting arms, `refined-adaptive` versus `refined-inherit` is 6 wins / 0 ties / 4 losses (`refined-inherit` has lower mean 14.53 vs 16.52, while `refined-adaptive` has slightly lower median 8.59 vs 8.95; bootstrap interval [-8.04, 2.46] crosses zero), again showing parity rather than consistent dominance by either arm.

## Subprocess verification and limits

Full holdout subprocess verification (`research/subprocess_holdout.py --seed 4501 --seeds 20`) ran all eight modes on all 20 holdout seeds (4501–4520) for both TSP (`size=45`) and Rastrigin (`dim=20`) via `runtime/darwin.py` with two workers: all 160 TSP runs and all 160 Rastrigin runs (320/320) matched the memory model's final fitness with 0 mismatches. Runtime unit tests: 55/55 passed; research unit tests: 6/6 passed. No new Boxd run, no equal-wall-time VM comparison, and no final validation.

Next: evaluate additional unseen seeds if needed while keeping legacy results unchanged and distinguishing matched-controller comparisons from legacy comparisons. Neither universal adaptation superiority nor Virtax performance superiority is established.

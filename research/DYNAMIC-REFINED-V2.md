# Dynamic refined v2 — Muse verification brief

A separate local dynamic route exposed through runtime/darwin.py. Legacy run(), static modes, existing LocalProvider, local_intelligence.py, dynamic-v1, and Virtax runtime are unchanged. The dynamic subprocess route calls worker.py with an explicit --dynamic-slice flag, two concurrent subprocess slots and JSON state transfer. The coordinator keeps checkpoints in memory rather than the legacy LocalProvider's disk JSON store. Not VM branching or a cloud timing benchmark.

## Frozen protocol

Population 4, 20 generations, 150 proposals per candidate per generation, one shift at start of generation 11. 12,000 proposals + 4 initial + 8 revalidations = 12,012 logical objective evaluations. First two deterministic environments of dynamic-v1: TSP 45 cities, 15% independent undirected edge penalties at 4x; Rastrigin 20 dimensions, center shifts by seeded +/-2 with bounds, cosine structure unchanged. All arms know the boundary, not future shift or optimum. Revalidate current and archived best at shift, reset controller history and parameters for both. Both inherit best donor into worst slot each nonfinal round. Adaptive calls existing local_intelligence.plan with source-relative gains including donor costs, same initial homogeneous parameters and scale as fixed. It adapts temperature and TSP operator, not scale. TSP reversal uses exact delta, swap/relocate full objective; matched logical proposals, not CPU work.

Development seeds 8101–8130 only. Fixed TSP grid: temperatures .25,1,4; span scales .25,1; reverse/swap/relocate (18 profiles). Fixed Rastrigin grid: .1,.4,1.6,6.4; Gaussian multiplier .5,1,2 (12 profiles). Choose median postshift mean normalized champion cost, tie-break mean then profile JSON. Lock parameters before fresh holdout 9101–9150; no adaptive-specific tuning or holdout retuning. Primary endpoint mean normalized generation-end champion cost, generations 11–20 (normalization as dynamic-v1); secondary final raw fitness. Paired median fixed minus adaptive, 4,000 seed bootstrap resamples via v1 paired(), W/T/L. Entire primary 95% interval must be positive per workload. Primary and secondary specified before runs; no posthoc switch. Exploratory intervals, no multiple-comparison adjustment.

## Reproduce from repository root

Use a fresh output directory; tuning lock prevents retuning. Holdout resumes completed seeds.

```bash
git pull --ff-only origin main
PYTHONPATH=research python3 -m unittest discover -s research/tests -v
OUT=/tmp/darwin-dynamic-refined-v2
for w in tsp rastrigin; do
  python3 runtime/darwin.py dynamic tune --workload "$w" --output "$OUT"
  python3 runtime/darwin.py dynamic holdout --workload "$w" --output "$OUT"
  python3 runtime/darwin.py dynamic verify --workload "$w" --workers 2 --output "$OUT"
done
```

## Actual results

TSP locked temperature .25, scale 1, reverse (development median 0.1964731768). Rastrigin locked temperature 1.6, scale 2, multiscale (development median 0.1431078555). 900 tuning runs, 200 holdout runs, 20 subprocess verification runs: 1,120 runs and 13,453,440 logical evaluations. All budgets 12,012.

| Workload | Mode | Postshift mean | Postshift median | Final mean | Final median |
|---|---|---:|---:|---:|---:|
| TSP | refined-inherit | 0.1962843852 | 0.1964202446 | 6290.46 | 6322.5 |
| TSP | refined-adaptive | 0.1963141846 | 0.1956964658 | 6301.18 | 6339.5 |
| Rastrigin | refined-inherit | 0.1442808825 | 0.1422090393 | 13.97736450 | 13.55176337 |
| Rastrigin | refined-adaptive | 0.1383009014 | 0.1354892524 | 9.16700048 | 8.73446746 |

| Endpoint | Paired median gain | 95% interval | Adaptive W/T/L |
|---|---:|---|---|
| TSP primary | 0 | [-0.000125815, 0] | 15/15/20 |
| TSP final | 0 | [-9, 0] | 12/18/20 |
| Rastrigin primary | 0.005028154 | [-0.001279390, 0.017664090] | 30/0/20 |
| Rastrigin final | 4.733269204 | [3.188578034, 6.259051584] | 47/0/3 |

Neither primary interval entirely positive. Rastrigin secondary final median is 35.55% lower; do not claim overall success or general adaptive superiority. Adaptive made 280 (TSP) and 971 (Rastrigin) parameter changes; fixed zero. Phase resets not counted as controller changes. Finite tuning grid, not a globally optimal baseline.

## Per-seed subprocess verification

20/20 all deterministic fields including generation histories match memory, excluding timing. Two concurrent slots, 80 slices/run, 1,600 subprocess slices. Each cell is identical model and subprocess final fitness.

| Seed | TSP fixed | TSP adaptive | Rastrigin fixed | Rastrigin adaptive |
|---|---:|---:|---:|---:|
| 9101 | 6163 | 6198 | 17.22798224159642 | 8.41742709711041 |
| 9102 | 6266 | 6336 | 11.350025303236981 | 6.827473428856818 |
| 9103 | 5500 | 5514 | 16.266304629872767 | 6.31305991193563 |
| 9104 | 6260 | 6260 | 14.578406753870807 | 8.75530330630596 |
| 9105 | 6132 | 6132 | 13.455543563395532 | 16.29255570240723 |

Four new tests pass; all 15 research tests pass on reconstructed local checkout. Legacy smoke regression, seed 42, pop 4, 3 gen, 20 steps, size 10, 2 workers: 8/8 workload/mode pairs match previous runtime on deterministic generation metrics and genomes, excluding IDs/timing. Latest full runtime suite including concurrent reconciliation update not rerun locally. Source hashes checked. Raw locks, holdout histories, verification JSON and logs supplied in operator evidence archive. No Boxd, no final validation, no Virtax claims. Unknown-change detection and time-matched VM comparisons remain open.

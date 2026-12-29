# DARWIN v0.6 — Intelligent Evolution Runtime

DARWIN branches complete running Virtax microVMs, mutates workload strategy, evaluates candidates and keeps the best environment. v0.6 adds a budgeted scheduling experiment to the three-process workload verified in v0.5. The previous CLI tools and tests remain available.

## What is new

- Three search operators (reverse, swap, relocate) in `adaptive_guest.py`; two Linux worker processes communicate with a coordinator over persistent IPC pipes. Pending proposals remain in RAM. There is no application checkpoint/restore endpoint.
- `adaptive_lab.py`: three policies with identical warmup and objective evaluation budgets per completed round.
  - `fixed`: two forks per round, temperature changes only (same search behavior as v0.5, but v0.6 uses identical sequential branch execution for all policies).
  - `diversity`: same fork schedule; switches to swap/relocate when a duplicate worker state was observed in either of the preceding two rounds.
  - `cost`: same diversity logic, but skips branching after duplicate worker state or low relative gain coupled with high measured fork overhead. A skipped round executes two sequential batches on the existing champion. Reconsiders branching the next round. This is a heuristic, not a learned or globally optimal scheduler.
- State duplication is exact equality of the two worker digests (including route, RNG state, pending tasks, and steps), not equality of coordinator ledger or fitness alone.
- Exact inheritance and parent/sibling isolation checks on every actual fork. A duplicate outcome is a valid observation, not an infrastructure failure.
- Hard evaluation and fork counts for successful runs, maximum three new live workload VMs, and an optional **soft** elapsed time limit checked between rounds (not a hard wall-clock timeout; provisioning, operations, and cleanup can overrun). Fork budget counts successful child creation; failed creation aborts, and potentially unknown resources are recorded as pending. Budget is per mode per seed, not aggregate Boxd spend.
- JSON decision traces and paired results; randomized mode order by seed; median summary. `seconds` includes setup and in-run retirement, excludes final cleanup. `fork_overhead_seconds` includes capture and both fork-to-ready calls, not retirement or verification. Wall time comparisons include the scheduling policy, not just hypervisor cost.

## Run on the existing Boxd Virtax host

Use the existing internal network and operator environment. Check remaining credit and available memory. Do not expose guest ports outside your trusted private network: guest HTTP control is unauthenticated and intended only for this isolated lab. Old experiment resources are not managed by this script. All created resources are prefixed and tracked; cleanup attempts only run-owned IDs. If there is a pending resource or cleanup error, inspect the resource journal before another run.

```sh
cd ~/darwin-v0.6
source ~/.virtax-env
python3 -m unittest discover -s tests -v
vx machine list
python3 adaptive_lab.py --network net_YOURNETWORK --mode compare --seeds 42 --generations 5 --steps 300 --confirm
```

This runs three policies sequentially, each with 600 warmup evaluations plus 5 × 1,200 = 6,600 objective evaluations. Each worker's initial route scoring is not counted in that budget (two initial scores per mode). Fixed and diversity use up to 10 forks each; cost may use fewer. At most 3 experiment VMs exist at once; each requests 1 CPU and 1 GiB RAM. No time cap by default so completed policy pairs have matched evaluation counts. Lower fitness is better. `--max-forks` applies to all modes; if it cannot accommodate two forks, even fixed/diversity continue in-place. Keep it >= twice the number of rounds for an unconstrained fixed comparison.

If seed 42 finishes with zero cleanup errors and no remaining resources, repeat with independent seeds:

```sh
python3 adaptive_lab.py --network net_YOURNETWORK --mode compare --seeds 7 123 --generations 5 --steps 300 --confirm
```

Report: `adaptive-lab-reports/run-*/report.json`. Each run includes decisions, actual machine and point identifiers, state comparisons, timings, budgets, fitness and cleanup. Journals are in the per-mode resource folders. `pairs.equal_evaluation_budget` must be true before comparing fitness at matched compute budgets. Duplicate counts should be interpreted relative to `fork_rounds`, since continuation rounds have no sibling pair. Different policies may spend equal evaluations on different search paths; no guarantee of superior fitness or runtime. No dollar cost estimation is implemented.

## Evidence and limitations

- `evidence-v0.5/` contains the original two uploaded Boxd reports. Six exact inheritances in the three-round experiment and zero cleanup errors; third round had identical worker digests despite different temperatures.
- `reports-v0.6/local-tests.log`: local test results. Local worker/IPC tests use real Linux processes; modeled provider tests only verify orchestration invariants. v0.6 has not been tested on a real Virtax host by the author of this archive. Prior v0.5 evidence is not v0.6 evidence.
- Experiments use a synthetic TSP workload and nested Boxd virtualization, not bare-metal. No production or general performance claims. Capture is at a quiescent application round boundary, not mid-IPC. No persistent SDK/API or dashboard yet.
- Time cap is soft, no exact VM memory consumption or financial spend enforcement. Existing resources remain under user control.

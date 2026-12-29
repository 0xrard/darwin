# DARWIN v0.4 — Stateful Computing Lab (validation candidate)

This release preserves the v0.3 TSP runtime and adds a separate RAM scaling experiment. v0.3 was validated on the user's Boxd/Virtax 0.1.26 cluster. Its actual comparison report is bundled under `evidence-v0.3/`. The **new v0.4 workload and binary transfer are locally tested only**; the real VM experiment has not yet been run.

## Quickstart on existing Boxd host

Upload/extract ZIP, enter `darwin-v0.4/`, then:

```sh
source ~/.virtax-env
python3 -m unittest discover -s tests -v
vx machine list
```

Check credits, disk space and available RAM/CPU. Keep the six original experiment machines hibernated. Use the existing trusted private network; do not expose port 8080 publicly. Guest endpoints are unauthenticated and intended only for this lab. No API keys are bundled. No new Boxd machine is required.

Run a matched smoke test first:

```sh
python3 state_lab.py --network net_YOURNETWORK --sizes 1 --seeds 42 --confirm
```

If this succeeds with matching state and clean resource cleanup, run the exploratory scaling sweep:

```sh
python3 state_lab.py --network net_YOURNETWORK --sizes 16 64 128 256 --seeds 42 --confirm
```

If time/credits allow, repeat selected sizes with additional seeds (e.g. `--sizes 64 256 --seeds 43 44 45 46`). Five matched seeds are a preliminary estimate, not a robust general performance claim. Do not run multiple controllers simultaneously. Stop on errors and inspect the report/journal before retrying; do not delete existing resources. The run creates at most two active experiment VMs, each 1 vCPU and 1 GiB guest RAM. The 256 MiB setting may fail due to actual resource conditions; start small. Checkpoint direct transfer requires guest-to-guest networking on the private network, which is not yet verified. No fallback to mocks or a slower transfer is used.

## What is being measured

Each candidate represents placement of millions of logical items across 32 shards, one byte per item. Initial placement is skewed; randomized relocation decisions reduce load imbalance. Every byte represents a real assignment used by the objective and future mutations. This is a synthetic, deliberately sparse-update optimization workload, not a production database or real-world scheduler. Large problems improve more slowly under fixed steps. There is no claim of algorithmic superiority from this workload. The experiment varies state size, not the number of evaluations within a matched pair.

- `virtax`: guest has no checkpoint or restore endpoint. Capture a Point, retire loser, copy Point disk, create from Point, wait for readiness. Verify inherited state, including live token.
- `app`: direct uncompressed binary checkpoint from the donor guest to a warm target guest over the private network; restore into its existing bytearray using bounded reads. Only small metadata is JSON; no base64, disk, host relay or unnecessary boot. Process token must remain distinct, while full state digest must match.
- Same initial placements, proposal seeds, selection, mutation schedule, two candidates, and two generations (default). The modes are ordered via deterministic shuffle per pair. Both histories must match candidate-by-candidate; a mismatch exits nonzero.

`handoff_seconds` excludes explicit digest/identity verification but includes source capture and loser retirement for VM mode and includes transfer/restore for app mode. `verify_seconds` is separate. `compute_seconds` includes state digest response; `seconds` includes initial provisioning and initialization, all generations, verification and intermediate Point removal, but not final cleanup/preflight. Virtax `operations` records CLI durations; `fork_ready_seconds` includes disk copy/wait, create and readiness. This does not isolate hypervisor-only restoration. No physical RAM consumption, COW savings, compression/delta-aware checkpoints, multi-process inheritance or bare-metal performance is measured in v0.4. A specialized incremental or compressed app checkpoint may outperform the full binary baseline. Report limitations rather than extrapolating.

## Evidence

The terminal prints report location `state-lab-reports/run-*/report.json`. It includes individual runs, paired equivalence, median timing per size, actual machine and Point IDs, digests, process tokens, per-operation timing, and cleanup outcome. Upload that JSON for analysis. Individual `resources.json`/`history.json` files are incremental evidence. Cleanup is best effort and scoped to experiment-owned resources. If `pending` or remaining resources are nonempty, inspect the reported prefix before retrying. Snapshot-owned disks are managed by Point lifecycle, as in the proven v0.3 flow. No pre-existing resource is automatically removed.

v0.3 commands remain available in `README-v0.3.md`. The bundled prior report is historical, not a v0.4 result.

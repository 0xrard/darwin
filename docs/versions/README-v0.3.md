# DARWIN v0.3 — Virtax integration candidate

This release retains v0.2 local runtime (`darwin.py`) and adds `virtax_run.py` for actual microVM execution via `vx`. No fallback to mocks exists in the production CLI. Tested locally: 10 unit/integration tests, including an actual local HTTP guest process and a fake adapter for orchestration logic. **Not yet tested against a live Virtax cluster.** The previous manual RAM inheritance experiment was separate.

## Boxd quickstart

1. Upload this archive to `your Virtax host home directory`, extract `darwin-v0.3/`, then `cd` into it. No extra Python packages are needed (Python 3.10+).
2. `source ~/.virtax-env` if that file is your existing CLI config. Never print or share API keys.
3. `vx machine list` — hibernate unused prior experiments using verified CLI help; keep their points and evidence. Ensure two free vCPU slots and 2 GiB guest RAM plus host headroom; check credit. This script does not touch those prior machines. Use a trusted private experiment network; do not expose guest port 8080 publicly (guest HTTP is unauthenticated).
4. `python3 -m unittest discover -s tests -v`
5. Run one small test first:

```sh
python3 virtax_run.py --network net_YOURNETWORK --mode virtax --population 2 --generations 3 --steps 300 --workers 2 --confirm
```

Only after that passes and all new resources are cleaned up, run the matched comparison:

```sh
python3 virtax_run.py --network net_YOURNETWORK --mode compare --population 2 --generations 3 --steps 300 --workers 2 --confirm
```

Each run performs 1,800 search evaluations plus 2 initial evaluations, with the same initial seeds and mutation policy. Modes: `virtax` (RAM state via Point, copied disk, machine create from Point; app checkpoint endpoint disabled), `app` (explicit app state checkpoint, restore into warm loser VM, not an artificially slow reboot baseline), `independent` (no inter-candidate transfer or mutation; initial genomes remain fixed). Same algorithm in the first two modes should yield the same fitness under matching seeds. Compare transfer latency and end-to-end time, not fitness, to evaluate full-VM vs app checkpoint. Independent is an algorithmic baseline, not a dedicated cold-boot timing baseline. This small TSP state may strongly favor app checkpoints; do not claim speedup if it does not occur. More seeds and workloads needed for robust conclusions.

## Reports and cleanup

`virtax-reports/run-*/report.json` includes fitness, actual machine and point IDs, inherited token, digest, steps, timing, and cleanup outcome. Per-mode `resources.json` is the incremental resource journal and `history.json` holds partial generation records. The controller uses a unique `darwin03-` prefix, verifies cleanup verbs via `vx ... --help`, and limits its own live population to 2–3 VMs. Only resources whose IDs were created by this run are targeted for cleanup. A timed-out creation can leave an unknown ID; inspect the journal's pending name and `vx machine list`, `vx point list`, `vx disk list` before manually cleaning up. No existing machines are automatically hibernated or removed. Resource cleanup is best effort, not a guarantee. Do not rerun blindly on failure. A `--confirm` flag is required to launch any live experiment.

The CLI is based on the user-verified 0.1.26 creation/capture/copy/fork syntax and the upstream README (https://github.com/boxd-sh/virtax). Cleanup and IP parsing still need live validation. Timings from Boxd describe a nested virtualization development setup only. No physical memory or bare-metal claims. No UI in this release. The local v0.2 results in `reports/` are historical, not v0.3 Virtax results.

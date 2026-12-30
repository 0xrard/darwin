# DARWIN

**The evolutionary execution runtime for living machines.**

Branch running environments. Evolve execution strategies. Select better outcomes.

`v0.9.3-rc1` · `Powered by Virtax` · `Python 3.10+` · `Self-hosted` · `Apache-2.0`

[Public replay](https://darwin-silk.vercel.app/) · [Release candidate notes](docs/reviews/release-v0.9.3-rc1.md) · [Quick start](#quick-start) · [How it works](#how-it-works) · [Engineering results](#engineering-results) · [Repository structure](#repository-structure) · [Troubleshooting](#troubleshooting)

## Release candidate status

The existing Virtax multi-process TSP runtime remains unchanged. This candidate adds an experimental CLI-only queue-recovery comparison and host API/job-store hardening. The queue workload compares three dispatch policies from equivalent initial states using replay and Virtax Points. Local tests have passed; real Virtax queue execution and its timing are not yet verified. See the [release candidate notes and reproduction command](docs/reviews/release-v0.9.3-rc1.md). The public static replay is unchanged.

## What is DARWIN?

DARWIN is a developer-facing experimental runtime that explores alternative execution strategies by branching **running virtual machines**, rather than restarting every candidate from scratch.

Ordinary application-level branching requires developers to serialize and reconstruct the state needed by their workload. That can be practical for a single process with a known state format, but coordinating a consistent checkpoint across multiple processes, random-number generators, queues and communication channels is more involved.

DARWIN uses Virtax Points to inherit the running environment. Its scheduler evaluates competing candidates, selects a champion, and decides when another fork is worth its overhead. The current demonstrator is a multi-process route optimization workload (Traveling Salesman Problem, or TSP). It is an experimental platform, not a universal optimizer or a production VM service.

### What was built for the Virtax Holiday Hackathon

- A Python orchestration layer around the real Virtax CLI: image-backed machines, Points, disk copies, restores and run-owned resource cleanup.
- A multi-process guest with persistent coordinator/worker state and IPC, plus exact inheritance and branch-isolation checks.
- Fixed, diversity-aware and cost-aware execution policies under matched evaluation budgets.
- A self-hosted CLI, typed experiment configuration, persistent job store and authenticated HTTP/SSE API.
- Visual Evolution Lab: interactive lineage, machine inspector, decision trace, benchmark comparison and evidence explorer.
- Recorded real Virtax experiments and a read-only public replay that can be explored without a Virtax account.

## Why Virtax?

Virtax provides the machine, disk, Point and private-network primitives that make this experiment possible. DARWIN composes them into a workload-specific evolutionary execution loop.

| Virtax primitive | DARWIN's use |
| --- | --- |
| Machine | Run a coordinator and two worker processes in a guest VM |
| Point | Capture the running VM at a quiescent round boundary |
| Disk | Copy the Point's boot disk for a child |
| Restore | Start a child from the Point, inheriting memory and running processes |
| Network | Reach each guest through its own private IP address |

The guest exposes a small workload-control and observation interface. It does not implement an application checkpoint/restore endpoint for the machine-fork path. DARWIN checks the observed inherited state before allowing a child to advance.

See [Virtax architecture](https://virtax.dev/architecture/) and the [official documentation](https://docs.virtax.dev/).

## How it works

```mermaid
flowchart TD
    A[Genesis machine] --> B[Warm up coordinator and workers]
    B --> C[Evaluate scheduler policy]
    C --> D{Fork or continue?}
    D -->|Fork| E[Capture running VM as Point]
    E --> F[Restore candidate A]
    E --> G[Restore candidate B]
    F --> H[Verify inheritance and mutate strategy]
    G --> H
    H --> I[Evaluate candidates and verify isolation]
    I --> J[Retain best observed candidate]
    D -->|Continue| K[Advance existing champion]
    K --> J
    J --> L{Budget remaining?}
    L -->|Yes| C
    L -->|No| M[Save evidence and clean up run-owned resources]
```

The cost-aware policy uses prior duplicate worker state, observed fitness gain and measured fork overhead to decide whether to continue in place. It revisits branching after one continuation. Lower route cost is better. The policy is a heuristic, not a learned scheduler or a guarantee of optimality.

## Architecture

```mermaid
flowchart LR
    subgraph Public["Public demo"]
      P["Static replay (Vercel)"] --> E["Bundled historical evidence"]
    end
    subgraph Host["Your Linux Virtax host"]
      U["Local browser / SSH tunnel"] --> A["Authenticated DARWIN API"]
      C["CLI / Python SDK"] --> S["Persistent job store"]
      A --> S
      S --> R["Adaptive runtime"]
      R --> V["Virtax CLI (vx)"]
      R --> J["JSON reports and resource journals"]
      V --> M["Machines / Points / Disks"]
      R <-->|Private guest HTTP| M
    end
```

The public website is replay-only: it cannot provision VMs. Reviewers can launch new experiments on their own Virtax infrastructure using the self-hosted runtime, without access to the author's server or credentials.

## Experimental local optimizer

`runtime/darwin.py benchmark` now executes eight arms by default, including bounded/multiscale search with matched adaptive and no-inheritance controls, reporting both mean and median fitness with explicit comparison directions. Use `--suite legacy` for the original four arms, or `--suite refined` for the new ones. The legacy `adaptive` mode is intentionally unchanged; `refined-adaptive` and `refined-inherit` perform comparably on Rastrigin (neither is consistently best across mean/median and splits; the main gain comes from the bounded multiscale proposal plus application inheritance). See [local entrypoint benchmark and reproduction notes](research/LOCAL-ENTRYPOINT.md) for explicit problem sizes (`size=45` TSP, `dim=20` and historical `dim=12` Rastrigin), 20-seed real-subprocess holdout verification, and limitations. These runs use application checkpoints, not Virtax.

## Quick start

### A. Explore the replay (no Virtax required)

Clone the repository and serve the static site:

```bash
git clone https://github.com/0xrard/darwin.git
cd darwin
python3 -m http.server 8000 --bind 127.0.0.1 --directory public
```

Open **http://127.0.0.1:8000** in a browser on that computer. Alternatively, open `public/index.html` directly.

Use the Evolution Lab to play a recorded experiment, select machines, inspect state evidence, review scheduler decisions, or compare benchmarks. The records come from actual Boxd runs; replay animation timing is illustrative. No new VMs are created.

### B. Self-hosted live execution

#### 1. Prepare your Virtax environment

Requirements:

- A Linux Virtax host with supported x86-64 or arm64 hardware, KVM (nested virtualization if using a cloud VM), and a kernel of 6.17 or later.
- A working Virtax cluster and authenticated `vx` CLI. The recorded environment used Boxd with Virtax 0.1.26; other releases and host configurations have not yet been independently validated.
- Git and Python 3.10+ on the Linux machine running DARWIN. The core runtime uses the Python standard library; no pip installation is required.
- A trusted private Virtax network whose guest private IPs are reachable from the DARWIN host. The internal guest HTTP interface is unauthenticated: do not publish guest port 8080.
- Adequate CPU, RAM and storage pool headroom. DARWIN can have up to three experiment guest VMs at once, each requesting 1 vCPU and 1 GiB of memory, in addition to host and cluster overhead. Points and disks also consume resources. The recorded Boxd host had 4 vCPU and 16 GiB RAM.

If Virtax is not installed, follow its [single-server installation guide](https://docs.virtax.dev/setup/install/one-server) first. It covers cluster configuration, the installer, operator credentials and CLI setup. Do not reinstall an already working cluster.

On the Linux machine where DARWIN will run, configure the CLI with **your own** API endpoint and operator key following that guide. If your installation has a private environment file, load it (for example `source ~/.virtax-env` on our Boxd setup). That file is not supplied by DARWIN and must never be committed.

Check your environment:

```bash
python3 --version
uname -r
ls -l /dev/kvm
free -h
vx --version
vx node list
vx machine list
vx network list
```

Use an existing trusted network or create a dedicated one:

```bash
vx network create --name darwin-lab
```

Copy its actual `net_...` identifier from the output. Keep the network private. Verify that the host can reach guest IPs before relying on live execution. DARWIN creates the guest disks from `docker.io/library/python:3.12-slim`; the cluster must be able to pull that image.

#### 2. Clone and validate DARWIN

```bash
git clone https://github.com/0xrard/darwin.git
cd darwin/runtime
python3 -m unittest discover -s tests -v
python3 darwinctl.py workloads
```

If you already cloned in section A, simply enter that checkout's `runtime/` directory. The suite contains 53 tests, including guest-process, orchestration and local HTTP/SSE checks; the tests do not provision real Virtax machines.

Set your own network ID in this shell:

```bash
read -r -p "Virtax network ID: " DARWIN_NETWORK
export DARWIN_NETWORK
```

Use the same persistent job store for all CLI/API commands. The default is `runtime/platform-jobs/`. If upgrading an existing deployment, pass `--store /path/to/existing/platform-jobs` **before** the subcommand, consistently, to retain its history and lock.

#### 3. Run a real smoke experiment (CLI)

**This command creates real resources in your Virtax cluster.** Check capacity and any infrastructure charges before confirming.

```bash
python3 darwinctl.py run \
  --network "$DARWIN_NETWORK" \
  --mode cost --seeds 42 \
  --generations 1 --steps 300 \
  --max-forks 2 --max-evaluations 1800 \
  --confirm
```

The CLI prints a job ID and progress. The run uses one warmup and one generation, with at most two child forks. Once complete, check the job and cleanup status:

```bash
python3 darwinctl.py history
read -r -p "Job ID: " JOB_ID
python3 darwinctl.py status "$JOB_ID"
python3 darwinctl.py resources "$JOB_ID"
python3 darwinctl.py report "$JOB_ID" > report.json
```

A successful job should have status `completed`, an available report, no unresolved pending resources, and no remaining run-owned machines, Points or disks in the journals. Raw reports are stored under `runtime/platform-jobs/<job-id>/engine/run-*/report.json`. Inspect them for inherited state, branch decisions, final fitness, evaluation counts and cleanup. Do not publish newly generated raw reports without removing private infrastructure identifiers and process tokens.

#### 4. Start the Visual Evolution Lab (Live Mode)

Use the same runtime directory, network and job store:

```bash
python3 darwinctl.py serve --network "$DARWIN_NETWORK" --port 8787
```

The server generates a fresh bearer token in a private `0600` file under the trusted job store and prints only its path, unless `DARWIN_API_TOKEN` was supplied (in that case no token file is created). Read the token privately on the host and enter it in the browser; never paste it into shared logs or commit it. The generated file is removed on normal shutdown; a forced termination may leave a stale file. Starting the API alone does not create VMs.

If the browser runs on the DARWIN host, open **http://127.0.0.1:8787**. If the host is remote, open a **second terminal on your own computer** and forward its loopback port over SSH:

```bash
ssh -N -L 8787:127.0.0.1:8787 USER@HOST
```

Replace `USER@HOST` with your real SSH login. Keep that tunnel open, then visit **http://127.0.0.1:8787** on your own computer.

In the local web app:

1. Open **New experiment**.
2. Enter the DARWIN API token and select **Connect**.
3. Choose a scheduler strategy, seed, generation count, steps and resource budgets. Start with one generation and two forks.
4. Tick the explicit VM-creation authorization.
5. Select **Start live experiment**.
6. Observe the lineage and decision trace as completed rounds arrive. Inspect the final result, job history and downloadable report.

A self-hosted live browser smoke test has completed on the existing Boxd infrastructure: one generation, two verified forks, 1,800 evaluations, fitness 809.5176 and zero cleanup errors. A fresh independent host and longer browser runs remain to be validated.

Never expose this development API directly to the Internet. It is loopback-only and is designed for a trusted operator using an SSH tunnel. Public replay is a separate artifact.

#### 5. Stop or cancel safely

Closing the browser or foreground CLI does not cancel a job. Use the job ID to request cancellation:

```bash
python3 darwinctl.py cancel "$JOB_ID"
python3 darwinctl.py status "$JOB_ID"
python3 darwinctl.py resources "$JOB_ID"
```

Cancellation is cooperative at round boundaries, not an emergency stop. Let cleanup finish before shutting down the host. A per-store lock prevents concurrent platform jobs; it does not coordinate independent stores or manual/legacy Virtax operations. Do not bypass a blocked job or remove unrelated machines.

## Experiment configuration

| Parameter | Default | Meaning |
| --- | ---: | --- |
| Workload | multi-tsp | Built-in coordinator + two-worker route optimization; experimental queue-recovery via CLI (see candidate notes) |
| Mode | cost | fixed, diversity, cost, continue-only, scheduled-skip, adaptive-continue, continue-first, compare, ablation, or refinement |
| Seeds | 42 | Reproducible random seeds |
| Cities | 45 | Route problem size |
| Warmup | 300 | Steps per worker |
| Steps | 300 | Steps per worker in each batch |
| Generations | 3 | Maximum evolution rounds |
| Max forks | 6 | Maximum successful child forks per mode/seed |
| Max evaluations | 4200 | Objective evaluation budget per mode/seed |
| Max seconds | 0 | No soft time cap; nonzero limits checked between rounds |
| Gain threshold | 0.02 | Relative-gain threshold for cost-aware policy |
| Overhead ratio | 0.5 | Fork overhead threshold for cost-aware policy |

The full configuration schema is in [platform_sdk.py](runtime/platform_sdk.py); [examples/config.json](examples/config.json) is a reusable starting point. Replace the network placeholder in a private copy before using `python3 darwinctl.py run --config /path/to/config.json --confirm`. Budgets are not monetary limits. Compare mode applies limits separately to each seed and policy.

## Engineering results

### Adaptive scheduler comparison

Nine completed policy/seed runs on Boxd nested virtualization (45 cities, 5 rounds, 300 warmup / 300 step batches; each used 6,600 counted objective evaluations). Fitness is route length (lower is better). Runtime includes setup and in-run retirement, but excludes final cleanup.

| Seed (45 cities, 5 rounds) | Fixed fitness | Diversity fitness | Cost-aware fitness | Fixed time | Cost-aware time |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 42 | 574.86 | 575.90 | 587.76 | 18.31 s | 15.47 s |
| 7 | 623.39 | 623.39 | 585.51 | 18.38 s | 15.37 s |
| 123 | 667.41 | 667.41 | 651.29 | 18.08 s | 15.09 s |

Across these three seeds, cost-aware execution used 8 rather than 10 forks per run (20% fewer) and reduced mean reported runtime from 18.26 s to 15.31 s (16.13%). Fitness improved versus fixed on two seeds and worsened on one. All nine recorded runs reported zero cleanup errors. This is a small paired comparison, not a universal performance claim.

### What the other experiments establish

| Experiment | Observation | Evidence |
| --- | --- | --- |
| TSP comparison | Machine branching compared with application checkpoint and independent search | [v0.3 report](evidence/v0.3/boxd-tsp-compare.json) |
| State scaling | Binary application checkpoint had lower measured handoff time at all five tested sizes, 1–256 MiB | [1 MiB](evidence/v0.4/boxd-1mib.json), [16–256 MiB](evidence/v0.4/boxd-scaling.json) |
| Multi-process | Captured and restored coordinator/worker state at quiescent boundaries without a guest checkpoint endpoint | [v0.5 full run](evidence/v0.5/boxd-three-generations.json) |
| Adaptive execution | Equal-evaluation comparison of fixed, diversity and cost-aware scheduling | [seed 42](evidence/v0.6/boxd-seed42.json), [seeds 7 & 123](evidence/v0.6/boxd-seeds7-123.json) |
| Developer platform | Real Virtax job executed through CLI/platform | [v0.7 report](evidence/v0.7/boxd-platform.json) |

Public reports preserve numerical results and state digests while pseudonymizing infrastructure identifiers and process tokens and omitting private paths/network identifiers. They are recorded evidence, not live telemetry. See [evidence/](evidence/) for all eight Boxd reports and the separate local benchmark records.

### Reproduce the scheduler experiment

From `runtime/` with your own working Virtax network and adequate budget, run one seed first:

```bash
python3 darwinctl.py run \
  --network "$DARWIN_NETWORK" \
  --mode compare --seeds 42 \
  --generations 5 --steps 300 \
  --max-forks 12 --max-evaluations 10000 \
  --confirm
```

This matches the recorded five-round scheduler configuration. The three policies run sequentially; each completed policy is expected to consume 6,600 counted evaluations, excluding two initial route scores. Check the report's `pairs.equal_evaluation_budget` field (for each paired seed), completion and cleanup before comparing results. After a clean first run, repeat with `--seeds 7 123` if budget permits.

Different infrastructure and measured overhead may produce different scheduling decisions, fitness or timing. Do not treat the recorded numerical results as guaranteed. The historical comparison alone cannot isolate the benefit of adaptive decisions from the benefit of fewer forks.

### v0.9.1 — Five-policy ablation

The new CLI `ablation` mode runs fixed, diversity, cost, continue-only and scheduled-skip. Existing `compare` retains the original three policies. Continue-only performs two sequential batches without branching; scheduled-skip skips every fourth generation irrespective of fitness or duplicate state, subject to the same budgets. Its schedule was selected retrospectively to match the historical five-round skip pattern, so it is a control rather than a blind holdout. Each policy uses the same seed and evaluation budget. Results must distinguish objective quality, fork counts and runtime; lower route cost is better. The new policies passed local model-based tests; real Virtax ablation measurements are pending.

From `runtime/`, on your configured Virtax host, with `DARWIN_NETWORK` set to your network ID:

```bash
python3 darwinctl.py run \
  --network "$DARWIN_NETWORK" \
  --mode ablation --seeds 42 \
  --generations 5 --steps 300 \
  --max-forks 12 --max-evaluations 10000 \
  --confirm
```

Start with one seed, then repeat with `--seeds 7 123` if budget permits. A complete one-seed run contains five policies and 6,600 counted evaluations per policy. Check equal evaluation budgets, final report status and cleanup before comparing. The public replay remains unchanged; the new policy options are intended for CLI experiments.

### v0.9.2 — Continue-first refinement

The real Virtax v0.9.1 ablation (45 cities, seed 42, five rounds, 300 warmup / 300 step batches, 6,600 counted evaluations per policy) challenged the previous scheduler:

| Policy (45 cities, seed 42, 5 rounds) | Final route cost (lower is better) | Reported runtime | Forks |
| --- | ---: | ---: | ---: |
| Continue-only | 541.32 | 3.77 s | 0 |
| Fixed | 574.86 | 17.93 s | 10 |
| Diversity-aware | 575.90 | 18.22 s | 10 |
| Scheduled-skip | 587.76 | 15.30 s | 8 |
| Cost-aware | 587.76 | 15.36 s | 8 |

Continue-only outperformed both branching strategies and the adaptive scheduler in this run. Cost-aware and scheduled-skip reached identical fitness. The run is on the existing Boxd host and a development seed; it is not a holdout. The raw report remains with the operator. These observations motivate a new experimental policy, not a claim of improved performance.

- `continue-first`: observe at least two continuation rounds; probe branching after two consecutive gains below the existing threshold (2% by default), within the fork budget. Observe two continuation rounds after each probe. Reject further probes if the previous fork produced duplicate state or no gain, or if high measured overhead coincided with gain/second no better than recent continuation.
- During low-gain periods, rank operators by observed relative improvement over the last four rounds and explore a different operator. Outside those periods retain the original reverse search. This is a heuristic, not a learned predictive model.
- Distinct deterministic child random streams are activated only after both exact inheritance checks; the inherited 32 pending proposals per worker are retained, and new proposals use the new stream. Legacy policies retain their old RNG behavior.
- `adaptive-continue` uses the same mutation heuristic without forking or child reseeding. This control helps separate adaptive mutation from the combined effect of branching and child RNG changes.
- `refinement` compares continue-only, cost, adaptive-continue and continue-first. `compare` and `ablation` preserve the previous policy sets. New policies are exposed through CLI/SDK/API configuration, not the existing web experiment selector.

Run a new seed not used in the reported Virtax experiments:

```bash
python3 darwinctl.py run \
  --network "$DARWIN_NETWORK" \
  --mode refinement --seeds 101 \
  --generations 8 --steps 300 \
  --max-forks 16 --max-evaluations 10200 \
  --confirm
```

Use the same store as earlier if applicable (pass `--store /path/to/platform-jobs` before `run`). This is real paid infrastructure work: four policies, eight rounds, 10,200 evaluations per policy, 40,800 total if all complete. Check capacity, costs, completed rounds, equal evaluation counts, inheritance, isolation and cleanup. If budget permits, repeat with seed 202 without adjusting policy parameters. If parameters change after inspecting a seed, it is no longer a holdout.

The new policy passed local process and synthetic orchestration tests; real Virtax performance is unverified. At v0.9.2 the older local TSP/Rastrigin optimizer was unchanged; the subsequent experimental local entrypoint update is documented above. No performance superiority or general workload support is claimed.

## Repository structure

```text
darwin/
├── runtime/
│   ├── darwinctl.py          # Command-line entry point
│   ├── platform_api.py       # Authenticated HTTP and SSE
│   ├── platform_runtime.py   # Job store, locking and worker lifecycle
│   ├── platform_sdk.py       # Typed experiment configuration
│   ├── adaptive_lab.py       # Adaptive scheduling and experiment engine
│   ├── adaptive_guest.py     # Multi-process guest workload
│   ├── intelligence.py       # Experimental continue-first policy
│   ├── virtax_run.py         # Virtax resource orchestration
│   ├── multi_*.py            # Multi-process experiments
│   ├── state_*.py            # State scaling experiments
│   ├── tests/               # Automated tests
│   └── ...                  # Earlier workload and runtime modules
├── web/
│   ├── index.template.html   # Visual Lab source template
│   ├── index.html            # Built self-hosted UI
│   ├── build.py              # Embed recorded evidence
│   └── browser_check.py      # Optional DOM checks
├── public/
│   └── index.html            # Public replay-only deployment
├── evidence/
│   ├── v0.3/ ... v0.7/       # Redacted real Boxd reports
│   └── local/                # Local benchmark records
├── docs/
│   ├── versions/             # Historical release notes
│   ├── reviews/              # UI refinement review
│   ├── DESIGN.md
│   └── PRODUCT.md
├── examples/
│   └── config.json
├── .gitignore
├── vercel.json
└── README.md
```

Historical release notes refer to earlier folder layouts. Use this README for current paths and commands.

## Developer interfaces

| Command | Description |
| --- | --- |
| `darwinctl.py workloads` | List registered workloads |
| `darwinctl.py run ... --confirm` | Execute an experiment |
| `darwinctl.py history` | List persisted jobs |
| `darwinctl.py status JOB_ID` | Inspect status and completed rounds |
| `darwinctl.py resources JOB_ID` | Inspect resource journals |
| `darwinctl.py reconcile [JOB_ID]` | Read-only reconciliation plan for unresolved jobs, journals, and pending resources (never deletes or calls `vx`) |
| `darwinctl.py report JOB_ID` | Read a partial or final report |
| `darwinctl.py cancel JOB_ID` | Request cooperative cancellation |
| `darwinctl.py serve --network NET_ID` | Serve the local UI/API |

Prefix commands with `python3` and run them from `runtime/`. The initial SDK exposes `Experiment` and `Store` for programmatic control; arbitrary workload plugins are not implemented.

API endpoints (all `/api/` routes require a bearer token):

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | /api/health | API readiness, not Virtax connectivity |
| GET | /api/workloads | Workload registry |
| GET | /api/jobs | Job history |
| POST | /api/jobs | Create job with explicit confirm:true |
| GET | /api/jobs/{id} | Status |
| GET | /api/jobs/{id}/events | SSE snapshots and heartbeat |
| GET | /api/jobs/{id}/report | Recorded job report |
| GET | /api/jobs/{id}/resources | Resource journals |
| POST | /api/jobs/{id}/cancel | Cooperative cancellation |
| GET | /api/evidence | Historical evidence names |

## Testing and public deployment

```bash
# From repository root:
(cd runtime && python3 -m unittest discover -s tests -v)
python3 web/build.py
```

The build regenerates the self-hosted UI from the source template and bundled evidence. The public replay is a separately hardened static artifact and is not overwritten by this command.

Optional DOM checks require Playwright and Chromium; see [web/browser_check.py](web/browser_check.py) for the executable path setting. They test offline replay interactions, not real Virtax execution.

To deploy the public replay to Vercel, import this repository with framework preset **Other**, root directory `./`, no build or install command, and output directory `public`. No credentials or environment variables are needed. The included [vercel.json](vercel.json) disables outbound connections from the public demo using Content Security Policy. Do not deploy the private API as a Vercel function.

## Reliability review

See [the follow-up security audit](docs/reviews/security-audit-followup.md) for durable journal writes, fail-closed metadata handling, local crash/timeout tests and remaining limitations. Runtime requires Python standard library only; browser tooling is optional. Keep the job store private and the guest network trusted. No automatic deletion by resource-name prefix is supported.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| vx not found or authentication failure | Install the CLI, configure your own API endpoint/key, then run vx node list |
| Invalid network ID | Supply the real net_... identifier from your cluster |
| Guest HTTP not ready | Check private routing from the DARWIN host to the guest IP and port 8080; do not expose it publicly |
| Insufficient memory or storage | Inspect cluster capacity and existing machines, disks and Points |
| Another experiment active | Check job history; wait for completion or request cooperative cancellation |
| Cleanup required / interrupted | Inspect the job's journals, reconcile only run-owned resources and any pending creation before retrying |
| API returns 401 | Use the DARWIN API token from the current server's private token file or configured environment, not the Virtax operator key |
| Browser cannot connect | Check the server process, loopback port and SSH tunnel |
| Public site cannot start a job | Expected: Vercel is replay-only. Use your self-hosted UI |

Keep the job store and journals until cleanup is verified. An unresolved job blocks new runs in that store; do not create a second store merely to bypass the lock. If manually reconciling an interrupted run, verify its resources with Virtax before archiving the resolved job outside the store. Never delete unrelated resources.

## Limitations and status

- The live platform currently exposes one built-in multi-process TSP workload; it is not a general-purpose arbitrary program branching API.
- Captures occur at quiescent round boundaries, not during in-flight IPC.
- Recorded performance is from nested Boxd virtualization, not bare-metal; scheduler results cover only three seeds.
- Application-level checkpointing was faster in the tested binary-state handoff scenarios.
- Runtime time limits are soft, cancellation is cooperative, and there is no financial spending cap.
- Automatic cleanup is attempted for run-owned resources; failures can require operator reconciliation.
- Live browser execution on a fresh, independently configured host remains to be validated. Public replay and the real runtime are deliberately separate.

## License

Copyright 2026 0xrard. Licensed under the [Apache License, Version 2.0](LICENSE).

Built for the [Virtax Holiday Hackathon](https://virtax.dev/hackathon/). The project prioritizes reproducible infrastructure experiments, transparent evidence and explicit resource ownership.

# DARWIN 0.7 — Developer Platform

A developer-facing control layer for the tested DARWIN 0.6 Virtax engine. Real execution uses `vx` and the configured private network. No automatic simulation fallback. Historical Boxd evidence is read-only and distinct from newly executed jobs.

## Quick start (Boxd/Linux, Python 3.10+)

```sh
source ~/.virtax-env
python3 -m unittest discover -s tests -v
python3 darwinctl.py workloads
python3 darwinctl.py run --network net_YOURNETWORK --generations 3 --max-forks 6 --max-evaluations 4200 --confirm
python3 darwinctl.py history
```

The default job uses `multi-tsp`, cost-aware mode, seed 42, 45 cities, two workers, 300 warmup and 300 steps per worker per batch, maximum three active guest VMs (1 GiB each), and 4,200 objective evaluations. Existing manually created VMs are not managed by this platform. Check available resources before running. Use `--config example-config.json` for a reusable experiment; `--confirm` is always necessary. `compare` runs modes sequentially and limits apply per mode/seed, not in aggregate. Time budget is a soft per-run limit checked between rounds. The CLI can run with `--detach`; closing the foreground CLI does not cancel its job. Use `cancel` explicitly.

```sh
python3 darwinctl.py status JOB_ID
python3 darwinctl.py resources JOB_ID
python3 darwinctl.py report JOB_ID > report.json
python3 darwinctl.py cancel JOB_ID
```

Replace JOB_ID with the printed job identifier. Cancellation is cooperative: a current round and resource cleanup may need to finish before cancellation completes. Do not kill the worker or hibernate Boxd while a job is active. The platform persists job metadata, raw engine reports, logs and resource journals under `platform-jobs/`. A per-store Linux file lock blocks concurrent platform runs. It does not coordinate manual `vx` calls, old scripts or separate stores. If an interrupted job or cleanup error is detected, new jobs using the same store are blocked. Inspect its `resources.json` journals and reconcile known experiment resources before manually moving that job directory into an archive outside the store. Never remove unrelated machines or start another job just to bypass this check.

## Local REST API

```sh
export DARWIN_API_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
python3 darwinctl.py serve --network net_YOURNETWORK
```

The server listens on `127.0.0.1:8787` and requires `Authorization: Bearer <token>` on every endpoint. Keep the token private. `/api/health` confirms the HTTP service, not Virtax connectivity. `POST /api/jobs` accepts a JSON Experiment configuration plus `confirm:true`; the server fixes the network to the configured network. Defaults match the CLI. Example using an already exported token in the same shell (start the server in a separate terminal with the same token, or use a shell background process for local testing):

```sh
curl -fsS -H "Authorization: Bearer $DARWIN_API_TOKEN" http://127.0.0.1:8787/api/health
curl -fsS -H "Authorization: Bearer $DARWIN_API_TOKEN" -H 'Content-Type: application/json' -d '{"confirm":true,"mode":"cost"}' http://127.0.0.1:8787/api/jobs
```

| Method | Path | Meaning |
|---|---|---|
| GET | /api/workloads | Built-in workload registry |
| GET | /api/jobs | Persistent job history |
| POST | /api/jobs | Launch a confirmed experiment |
| GET | /api/jobs/JOB_ID | Status and latest completed rounds |
| GET | /api/jobs/JOB_ID/resources | Resource journals (IDs, not physical RAM metrics) |
| GET | /api/jobs/JOB_ID/report | Raw partial/final report |
| GET | /api/jobs/JOB_ID/events | SSE snapshots on state change, heartbeat while active |
| POST | /api/jobs/JOB_ID/cancel | Cooperative cancellation request |
| GET | /api/evidence | Bundled historical Boxd report names |
| GET | /api/evidence/evidence-v0.6/boxd-seed42.json | Original historical report |

SSE sends named `snapshot` events with `{job, resources, report}`. It polls atomically written engine reports/journals once per second. It is not a durable event-by-event log. For browser integration use authenticated streaming fetch, not native EventSource (which cannot set an Authorization header). Do not expose directly to public internet: no TLS, user accounts, or production deployment hardening. No external CORS access. A same-origin UI or authenticated proxy is future work.

## Python SDK (initial)

```python
from platform_sdk import Experiment, GuestContract
from platform_runtime import Store

store = Store('platform-jobs')
config = Experiment(network='net_YOURNETWORK')
job = store.start(config)  # explicitly launches real paid infrastructure work
print(store.status(job))
```

`Experiment` validates configuration and budgets. `GuestContract` documents a host-side adapter with `state()` and `advance(steps, temperature, operator)`. The registered workload `multi-tsp` uses `/state` and `/advance` inside each guest. New arbitrary guest programs are not yet loadable through the registry/API: v0.6 engine currently enforces two workers, three process identities, 64 queued tasks and exact state equality. A future general adapter must replace these workload-specific invariants with suitable checks. Do not advertise this initial SDK as a universal plug-in system.

## Evidence and tests

- `evidence-v0.3` through `evidence-v0.6`: original user-supplied Boxd JSON, nested virtualization, not bare metal.
- `reports-v0.7/local-tests.log`: 25 local tests, including real local HTTP/SSE, configuration validation, locking and modeled cancellation. No new real Virtax results claimed for v0.7.
- `README-v0.6.md`: previous engine and benchmark instructions.

This release does not include a visual dashboard, host RAM telemetry, public hosting, or a monetary spending limit. Stop/cancel is cooperative, not an emergency kill switch. Runtime engine scheduling and mutation are unchanged except cancellation checks. The next release should provide live visualization and a clearly labeled historical replay mode, followed by scheduler ablations and final documentation.

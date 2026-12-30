# Follow-up security and reliability review

Scope: independent review of the RC1 platform runtime, followed by local fixes on top of the experimental local optimizer. Not a penetration test, production security certification, or new Virtax experiment.

## Implemented

- API health metadata reads PLATFORM_VERSION from platform_sdk.py (0.9.3-rc1). The experimental local optimizer has a separate version. Health still does not test Virtax connectivity.
- Generated bearer tokens are no longer printed. A unique 0600 token file in the trusted job store is used; the path alone appears in stdout. Explicit DARWIN_API_TOKEN avoids that file. Normal shutdown removes the generated file. Forced termination may leave a stale file; only the token of the current server is accepted. The UI HTML is intentionally public on loopback; all /api/ routes require authentication.
- Job metadata and Virtax resource journals share durable_io.write: unique exclusive temporary file, 0600, flush and fsync, atomic replacement, parent-directory fsync. This is Linux-oriented and assumes a trusted local filesystem with working durability semantics. Do not infer survival of every host/storage failure. New writes are private; existing store permissions need operator review.
- Missing or malformed metadata in a recognized job directory fails closed, including when starting another job. API returns 500 for known persistent-data errors and 404 for unknown job IDs. Invalid top-level reports and journal records are rejected; this is not comprehensive schema validation. The journal is not a substitute for querying the actual cloud.
- Local worker exceptions include bounded stderr on nonzero exit and a clearer timeout message without overwriting the candidate state.
- Six extra local tests: metadata fail-closed; health and HTTP error codes; token file privacy and stdout; actual process exit at the pending-create boundary (no VX operation); mocked CLI timeout and cleanup failure; failed local-worker diagnostics.

## Safe recovery policy

Do not delete machines, disks, or Points solely because they begin with darwin04-. A timed-out cloud create may still complete. Existing interrupted or cleanup_required jobs must block new experiments. Retain the job folder and journals, inspect them with `darwinctl.py reconcile [JOB_ID]` (strictly read-only: never modifies store files or invokes `vx`) and `darwinctl.py resources JOB_ID`, and compare exact IDs and pending operation names with the corresponding `vx machine/disk/point` lists on the intended cluster. Verify ownership and dependencies before any manual removal. Do not mark a job resolved merely because a resource is temporarily absent from a listing. Explicit, confirmed active reconciliation remains future work. Never remove historical or unrelated resources.

## Verification

Local Linux/Python 3.13.5: 53 runtime tests and 6 research tests passed. Source/test blobs matched the locally tested files. Run from repository root:

    cd runtime
    python3 -m unittest discover -s tests -v
    cd ..
    PYTHONPATH=research python3 -m unittest discover -s research/tests -v

No new VM, Boxd credits, or benchmark performance claims. Durable writes add I/O to the orchestration path, so subsequent timing comparisons must use a consistent commit and filesystem. A mock timeout and a local process exit do not prove real Virtax crash recovery. Existing unredacted logs and journals should remain private.

## Remaining audit items

- Real Virtax mid-create/restore/cleanup failure and host interruption tests, plus explicit confirmed active reconciliation (read-only `darwinctl.py reconcile` planning is now implemented locally).
- Guest HTTP remains unauthenticated on the trusted private network. Not intended for hostile multi-tenant use. Loopback bearer/Host/Origin checks are useful boundaries, not a guarantee against every attack.
- The evidence allowlist is constructed at import; restart the server after adding evidence. Deliberately retain this behavior for now.
- Incremental formatting and type checking are separate tasks (correctness lint via `ruff.toml` is enabled in CI). Do not reformat the entire runtime in a security patch.
- Repository license: Apache-2.0 (`LICENSE`, Copyright 2026 0xrard). No mandatory third-party Python packages for runtime and unit tests. Optional browser checks need separate tooling.

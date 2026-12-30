# Placement comparison — local preparation

The frozen protocol is VIRTAX-CHECKPOINT-PROTOCOL.md at 080c2f314de42d52c318d42a84571cc92ced998b. New opt-in workload placement-recovery, mode placement-compare. Existing queue and state benchmark paths remain available. The guest embeds the existing Placement implementation without changing its balancing algorithm. The optimized same-process application baseline uses raw immutable bytes plus 32 counters and step metadata, restores in place twice, and runs the first alternative directly. The payload byte counter excludes small metadata and Python overhead. This is a favorable same-process baseline, not an isolated or remote portable checkpoint. No artificial warmup delay.

Local verification: Python 3.13.5, 4/4 tests passed in 9.078 seconds. Exact state_guest.py blob matched the repository. Real loopback HTTP guest processes were used for fresh replay, reused replay and application checkpoint, with test-only bind/readiness instrumentation. Exact initial and final logical state across all three, actual checkpoint restoration and deterministic repeated scenario, SDK validation, cancellation before provisioning. Comparison function checked with a modeled reference for the absent fork arm; no local VM fork claim. Local host VX dependency was an archived copy and the tests used the loopback adapter rather than invoking VX. No full checkout regression or real Virtax benchmark performed locally. New source and SDK blobs matched the tested files.

First operator run only, after checking previous managed jobs and host resources. Seed 27101, 16 MiB, warmup 10 units, scenario 3 units, total operation budget 116 units (116000 modeled balancing operations across all four methods; initialization operations not counted). The next warmup levels 500 and 2000 are fixed by the protocol; inspect the pilot report and cleanup before running them. Use the authorized private Virtax network; guest control endpoints are not public services. No Boxd provisioning from local tests.

```bash
cd ~/darwin-validation
git pull --ff-only origin main
source ~/.virtax-env
cd runtime
export DARWIN_STORE="$HOME/darwin-v0.7/platform-jobs"
python3 darwinctl.py --store "$DARWIN_STORE" history
vx machine list
# After confirming no unresolved jobs or unexpected resources:
python3 darwinctl.py --store "$DARWIN_STORE" run --network "$DARWIN_NETWORK" --workload placement-recovery --mode placement-compare --size 16 --seeds 27101 --warmup 10 --steps 3 --generations 1 --max-forks 3 --max-evaluations 116 --confirm
```

Export the report and resource inventory using the actual returned job ID. Do not bypass managed cleanup checks, and do not claim superiority before real measurements. Final validation deferred.

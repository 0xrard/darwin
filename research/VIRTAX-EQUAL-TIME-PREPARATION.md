# Equal-time preparation

Frozen pilot protocol: research/VIRTAX-EQUAL-TIME-PROTOCOL.md (7ef0e773c14966454669122e4249979f22db4569). New opt-in managed workload tsp-equal-time, mode equal-time; old engines unchanged. New guest validates checkpoint contents, returns a best-route witness; host checks route permutation and recomputes objective before deadline scoring. The actual search deadline includes provisioning, initialization, warmup, HTTP, branch operations and verification. No post-deadline response can improve the score. In-flight work may finish late; final cleanup is separately timed and mandatory. Equal peak capacity, not equal actual VM-seconds. Sequential search only. Adaptive rule is experimental and frozen, not production planner.

Local tests: six tests passed in 8.597 s. Real loopback HTTP for continue-only, multi-start and application checkpoint (small 12-city test with evaluation cap, not a performance benchmark). Deadline boundary and late score exclusion tested explicitly, adaptive guard, invalid route/checkpoint and disabled checkpoint endpoint, cancellation before provisioning, SDK restrictions. The host adapter used an archived VX module for imports, not actual vx calls. Local source hashes for equal_time.py, equal_time_guest.py, test_equal_time.py and platform_sdk.py match uploaded blobs. No actual VM branch execution, no full local checkout regression, no Boxd access from this environment. CI must pass before operator runs the pilot.

First run: seed 28101, 15 s per arm. Use existing managed store and authorized private network. Verify previous journals and host inventory before spending. Do not delete unrelated machines.

```bash
cd ~/darwin-validation
git pull --ff-only origin main
source ~/.virtax-env
cd runtime
export DARWIN_STORE="$HOME/darwin-v0.7/platform-jobs"
python3 darwinctl.py --store "$DARWIN_STORE" reconcile --all
vx machine list
# Only after confirming no unresolved or unexpected resources:
python3 darwinctl.py --store "$DARWIN_STORE" run --network "$DARWIN_NETWORK" --workload tsp-equal-time --mode equal-time --size 100 --seeds 28101 --warmup 3000 --steps 3000 --generations 1 --max-forks 6 --max-evaluations 3000000 --max-seconds 15 --confirm
```

Export report and resource journals for actual returned job ID; inspect no-result, late work, failures, scoring, and cleanup before progressing. No claim of Virtax superiority prior to measurements.

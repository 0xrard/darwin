# Local PSS and IPC — pss-v1

Exploratory synthetic page-state experiment, not a Virtax benchmark. No legacy/runtime changes, no cloud operations. This extends execution-method comparisons with an application-specific undo-log control. Not preregistered.

## Protocol

Linux x86_64, Python 3.13.5, page size 4096 bytes. Three seeds 15001–15003, immutable buffer 16 or 64 MiB and mutable buffer one quarter that size (total application state 20 or 80 MiB). Three deterministic scenarios per arm each modifying one byte in each of a seeded sample of 1% or 50% of mutable pages. Immutable and mutable buffers are repeated pseudorandom blocks, not a representative production index. Five methods: rebuild in reused process; full portable in-memory byte checkpoint (discard source, restore copies); shared immutable index plus mutable byte checkpoint; application-specific per-page undo log (record original bytes before each write); sequential Linux fork retaining parent. All methods run in fresh subprocess arms in shuffled order; scenario initial and final SHA-256 signatures and touched page counts match across methods. Fork child waits at a socket barrier before exit, parent state verified. Shared/undo also verify restored state. No machine/VM checkpoint, no network session state, no concurrent sibling branches.

Read /proc/PID/smaps_rollup for Pss, Rss and private pages. Sample empty process, warmed state where applicable, ready checkpoint, active scenario and after each scenario. For fork, sum parent and child PSS/RSS at quiescent barrier, reading sequentially, not an atomic kernel-wide sample. For other methods sample one worker. External benchmark driver, kernel memory and unrelated processes excluded. Max sampled PSS is not true peak; transient copy allocations and work between samples may be missed. Absolute process PSS includes interpreter/environment overhead (empty process median ~81.8 MiB in this container). Payload bytes exclude metadata/allocator overhead; fork's zero serialized payload does NOT mean zero memory cost. Wall time includes setup, hashing, scenario work, sampling, restore and child cleanup, excludes outer Python process startup. Verification work differs among methods. Cases resumed across time-limited sessions; timing is noisy, not equal-time or inferential statistics. Python warned that fork occurred in a multithreaded process in this environment; all observed runs completed, but do not use this harness as production fork safety evidence.

## Results

12/12 paired cases equivalent, 60 arms and 180 scenarios. 5/5 new local tests pass. Existing full runtime/research suite not rerun locally at this HEAD.

Median active max sampled PSS, MiB (three seeds per cell):

| Method | 20 MiB state, 1% | 20 MiB state, 50% | 80 MiB state, 1% | 80 MiB state, 50% |
|---|---:|---:|---:|---:|
| reused-replay | 105.740 | 105.764 | 177.748 | 177.869 |
| portable | 121.740 | 121.783 | 241.850 | 241.908 |
| shared | 109.740 | 109.771 | 193.732 | 193.865 |
| undo | 101.826 | 103.826 | 161.924 | 170.139 |
| fork | 104.013 | 105.963 | 164.101 | 172.059 |

For 80 MiB/1% fork summed RSS median 332.641 MiB vs summed PSS 164.101 MiB. This illustrates why summed RSS is misleading for shared pages. Fork PSS ~32.15% below portable, but ~1.34% above undo. For 80 MiB/50% fork PSS grows to 172.059 MiB. Undo serialized/log payload 167,936 bytes (1%) or 8,388,608 bytes (50%); portable 83,886,080 bytes; shared 16,777,216 bytes. Undo requires application cooperation and cannot represent arbitrary machine state.

Median instrumented arm wall seconds:

| Method | 20 MiB, 1% | 20 MiB, 50% | 80 MiB, 1% | 80 MiB, 50% |
|---|---:|---:|---:|---:|
| reused-replay | .3865 | .3111 | 1.6957 | 1.3077 |
| portable | .4191 | .2951 | 1.2274 | 1.3837 |
| shared | .3074 | .3617 | 1.2447 | 1.2457 |
| undo | .2870 | .6725 | 1.5292 | 1.0812 |
| fork | .3317 | .6373 | 1.6874 | 1.3624 |

No consistent speed superiority. IPC microbenchmark separately measures socketpair raw echo (payload each direction; excludes process startup; includes user-space copying), 3 batches of 20 retained round trips per size, first warmup dropped. Pooled median RTT 64 B 75.596 us, 4 KiB 42.033 us, 1 MiB 7349.855 us. Small-message medians nonmonotonic due to noise; not a Virtax/network latency measure.

## Reproduction

From repository root:
```bash
PYTHONPATH=research python3 -m unittest discover -s research/tests -p test_pss_lab.py -v
python3 research/pss_lab.py --output /tmp/darwin-pss-v1.json
```
Use a fresh output path for independent reproduction; same path resumes completed cases. Raw JSON, measurement CSV and test log are provided in operator evidence archive. Source and tests verified by matching Git blob hashes. Linux /proc and fork required.

Next: instrument real multi-process workload at quiescent boundaries and with external sampling, use more repeats, isolate timing from instrumentation, measure CPU, and compare fresh/reused VM replay and optimized application checkpoint under Virtax. These local measurements are NOT VM PSS, equal-time, cost-to-target, or final validation.

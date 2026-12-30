# Reused-machine replay — real Virtax results

Three operator-supplied JSON reports, seeds 26101–26103, from the Boxd Virtax host running the opt-in queue-reuse-compare benchmark prepared at 3c839116fb6409f66a5ab2a2fe79fda493b1eb4a. Host topology not automatically detected. Raw reports retained privately; this public summary excludes network and machine IDs, process tokens, and local paths. Results verified by reading all three JSON files and comparing tick, digest, metrics, policy result, source/final state and reused-machine identity; all nine arms completed.

Fixed protocol: 2000 warmup ticks, 600 scenario ticks per policy, FIFO/deadline/shortest; one run per method per seed; method order varied by seed. Fresh replay provisions three machines, reused replay provisions one and resets twice, VM fork provisions one parent and three children. Each arm includes startup, warmup, resets/capture/forks as applicable, scenario execution and deletion. Preflight/final cleanup outside timer. No new VM runs performed for this analysis.

| Seed | Fresh replay seconds | Reused replay seconds | VM fork seconds | Order |
|---|---:|---:|---:|---|
| 26101 | 10.156113588 | 3.562450429 | 8.092539505 | fresh, fork, reused |
| 26102 | 9.971994105 | 4.245019491 | 7.526836296 | reused, fresh, fork |
| 26103 | 9.932107355 | 4.090335950 | 7.484421242 | fork, fresh, reused |
| Median | 9.971994105 | 4.090335950 | 7.526836296 | |

Median paired time reductions: fork vs fresh 24.520249%; reused vs fresh 58.817038%; reused vs fork 45.348667%. Reused fastest 3/3, fork faster than fresh 3/3, fork faster than reused 0/3. Each seed: replay/reused 6000 warmup +1800 scenario ticks; fork 2000 warmup +1800 scenario ticks, 51.282051% fewer total modeled ticks. Ticks are not CPU seconds, money, or equal-time evaluation. After initial provision, reused readiness ranged 53.53–64.63 ms (reset + warmup + HTTP); fork readiness ranged 1.0985–1.1562 s across all nine children. The workload has cheap deterministic warmup, so extra VM branching overhead dominates. Do not generalize the ranking to all workloads.

All 27 scenario executions have matching modeled initial and final state across methods for each seed/policy. All nine reused scenarios preserve machine and process identity per seed; all nine forks report exact inheritance and unchanged parent. Reports show empty remaining resource dictionaries, no cleanup errors, and null pending operations for every arm. Independent host resource inventory after all three jobs was not supplied. Shortest policy chosen in all arms; this scheduling outcome is not a branching-specific advantage.

Research experiment complete; functional criteria met, performance superiority over reused replay not established. Three seeds, one timing repeat each, one synthetic queue workload, no measured VM memory, billed credits, optimized checkpoint comparison, equal-time or cost-to-target. No production readiness or final validation. Preserve negative evidence for agent review. Next master research: Virtax vs optimized application checkpoint, measured on same host and workload with fair competing methods.

# Virtax vs optimized application checkpoint — completed research matrix

Protocol frozen at 080c2f314de42d52c318d42a84571cc92ced998b; implementation ca73a6899b88b88837433f2a2a0faff951ebc006. This report supersedes the pilot and heavy-warmup replication summaries, preserving their evidence. All nine operator-supplied JSON files were re-read and checked with Python. No new VM provisioning was performed during analysis. Raw reports remain private; this document excludes network IDs, machine IDs, process tokens and local paths.

## Results

16 MiB logical placement state, identical 1-vCPU/1-GiB guest configuration, 3,000 real balancing operations per alternative, three policies (bias .15/.65/1.0), sequential scenarios. One timing observation per seed/method/warmup. Wall time includes lifecycle and verification inside the engine, not preflight or final outer cleanup.

| Seed | Warmup units (1000 ops/unit) | Fresh replay s | Reused replay s | App checkpoint s | VM fork s |
|---|---:|---:|---:|---:|---:|
| 27101 | 10 | 12.092547032 | 5.327065591 | 4.536974678 | 9.346389854 |
| 27101 | 500 | 14.491066465 | 7.301875751 | 5.345478040 | 10.158829898 |
| 27101 | 2000 | 21.192519245 | 14.557955093 | 7.506325542 | 12.646711700 |
| 27102 | 10 | 12.135938923 | 5.115174426 | 4.621504697 | 9.605235683 |
| 27102 | 500 | 14.314385754 | 7.567476529 | 5.293698910 | 9.980265192 |
| 27102 | 2000 | 21.080157544 | 14.039861815 | 7.572918979 | 12.218930428 |
| 27103 | 10 | 12.188354970 | 5.167387030 | 4.616358020 | 9.328343379 |
| 27103 | 500 | 14.454400792 | 7.300353141 | 5.428410534 | 9.999036668 |
| 27103 | 2000 | 21.137417878 | 13.684740128 | 7.644118232 | 12.034451313 |

| Warmup units | Mean fresh s | Mean reused s | Mean app s | Mean fork s | Mean paired fork reduction vs fresh/reused/app (%) |
|---:|---:|---:|---:|---:|---|
| 10 | 12.138947 | 5.203209 | 4.591612 | 9.426656 | +22.3425 / -81.2512 / -105.3047 |
| 500 | 14.419951 | 7.389902 | 5.355862 | 10.046044 | +30.3325 / -35.9921 / -87.5915 |
| 2000 | 21.136698 | 14.094186 | 7.574454 | 12.300031 | +41.8087 / +12.7192 / -62.4217 |

Paired reduction is mean of 100*(1-fork_seconds/baseline_seconds), not ratio of means. Fork beats fresh 9/9, reused 3/9 (3/3 at heavy warmup only), app 0/9. App wins all nine. Reused-versus-fork ranking reverses between 500k and 2M operations for each seed; no precise or universal threshold estimated. Fork readiness 1.264293–1.336134 s across 27 children, app restore 0.032234–0.239709 s across 18 restores, including HTTP/verification work in those timers; not isolated intrinsic snapshot latency. Both fork and app warm once, so raising warmup alone cannot be assumed to remove the app advantage. Same-process app checkpoint has different isolation capability from separate VM branches. No unmeasured memory savings or billing claims.

## Verification

9/9 configs, 36/36 arms, 108/108 alternatives. All four modes per case; completed flags, exact logical source and final state (steps, digest, objective and bytes) matched by policy, source/final token and PID consistent, one machine and matching initial identity for reused/app, three distinct scenario machines for fresh/fork, all 27 forks report exact inheritance and unchanged parent, all 18 app restores match initial state. All arms selected policy 2. All arms have empty cleanup error lists, empty remaining-resource dictionaries and null pending operations. Operation counts checked: 60,564,000 modeled balancing operations summed across the study (warmup + scenario; excludes initialization and verification). This is not CPU time or money. Independent host inventory was not supplied, and report flags do not independently prove hypervisor isolation.

## Conclusion and limits

Research matrix completed; functional gate met; general performance superiority not established. Evidence supports a conditional advantage over expensive replay but not optimized application checkpoint. Single synthetic workload, one state size, three seeds, one timing repeat per configuration/method; no statistical confidence, real VM PSS/CPU or monetary billing comparison, concurrent branches, multi-service machine-level checkpoint, or production validation. Preserve all negative findings for independent agent review. Do not extend warmup just to manufacture a win. Next master research: Virtax equal-time (compare quality at a common elapsed-time budget with overhead included), then cost-to-target, Virtax-aware planner, runtime integration, full regression and independent review before final validation.

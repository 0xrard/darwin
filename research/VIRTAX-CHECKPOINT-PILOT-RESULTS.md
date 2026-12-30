# Virtax vs optimized application checkpoint — pilot results

Operator-supplied Virtax reports for seed 27101, 16 MiB, 3,000 balancing operations per alternative. All three frozen warmup configurations completed. Python re-read all three raw JSON reports and checked all 36 scenarios' source/final logical state (steps, digest, objective, size), completion and process identity; nine forks have exact inheritance and unchanged parent; same-machine identity for reused/app. All 12 arms report no cleanup errors, empty remaining-resource dictionaries, null pending. Independent host inventory not supplied. Raw reports remain private; no resource IDs, tokens or host paths here.

| Warmup operations | Fresh replay (s) | Reused replay (s) | App checkpoint (s) | VM fork (s) |
|---:|---:|---:|---:|---:|
| 10,000 | 12.092547032 | 5.327065591 | 4.536974678 | 9.346389854 |
| 500,000 | 14.491066465 | 7.301875751 | 5.345478040 | 10.158829898 |
| 2,000,000 | 21.192519245 | 14.557955093 | 7.506325542 | 12.646711700 |

Fork faster than fresh 3/3, reused 1/3, app 0/3. At 2M, fork reduced wall time 13.1285% versus reused and 40.3246% versus fresh; app reduced time 40.6460% versus fork. Fork minus app gaps 4.809415, 4.813352, 5.140386 s. Fork minus reused gaps 4.019324, 2.856954, -1.911243 s. Observed ordering reversal between 500k and 2M, not a validated exact threshold or universal break-even. Warmup response times at 2M: fork 3.800442 s, app 3.538796 s, reused 4.096032/3.484153/3.571507 s, including initialization and HTTP. Both app/fork warm once; more warmup alone need not favor fork over app. App is a same-process, in-memory checkpoint without machine isolation; fork supplies separate VM children and preserves parent. Neither comparison measures actual VM memory, billing or parallel throughput. All three cases are one seed, one state size, one timing repeat per arm; no statistical confidence or production claim.

Pilot complete, replication not yet performed. Retain negative evidence. Follow frozen protocol with seeds 27102 and 27103 at all three levels if spending authorized, starting with one seed/case and verifying cleanup. No new provisioning by this analysis. Equal-time and cost-to-target remain separate studies. Final validation deferred.

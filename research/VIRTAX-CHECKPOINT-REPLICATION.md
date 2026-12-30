# Virtax checkpoint pilot — heavy warmup replication

Five operator-supplied raw JSON reports were re-read with Python (UTF-8 BOM supported). All 20 arms and 60 alternatives completed, matching logical source and final state per policy across four methods; stable reused/application process and machine identity, 15 exact fork inheritances with parent unchanged, no reported cleanup errors, remaining resources or pending operations. Independent post-job host inventory is still not supplied. Raw identifiers and private paths omitted.

## Heavy warmup: 2,000,000 operations, 16 MiB state, 3,000 operations per alternative

| Seed | Fresh replay (s) | Reused replay (s) | App checkpoint (s) | VM fork (s) |
|---|---:|---:|---:|---:|
| 27101 | 21.192519245 | 14.557955093 | 7.506325542 | 12.646711700 |
| 27102 | 21.080157544 | 14.039861815 | 7.572918979 | 12.218930428 |
| 27103 | 21.137417878 | 13.684740128 | 7.644118232 | 12.034451313 |
| Mean | 21.136698222 | 14.094185679 | 7.574454251 | 12.300031147 |

Mean paired time reduction: fork vs fresh 41.81%, fork vs reused 12.72%; fork took 62.42% longer than same-process checkpoint (mean paired relative difference). Fork beats both replay methods 3/3 at heavy warmup; checkpoint beats fork 3/3. Across all five configurations fork beats fresh 5/5, reused 3/5, app 0/5. No universal threshold established. Warmup crossover observed on seed 27101 only; low and medium warmup replication still pending for seeds 27102 and 27103 (four cases). No memory, billing, equal-time, or statistical generalization claims. No new VM provisioning for this analysis. Retain failed superiority claim for independent review.

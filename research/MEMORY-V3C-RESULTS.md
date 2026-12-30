# Memory-budget-aware planner v3c — results

Local advisory component only. Protocol frozen at 548a1fd98a29989e6216d2343131d08423f4fdbf; model frozen before holdout at 527bc83f0e0be68173580ad5d5715a94d446c810, blob 9954254ba788202dd64a20b31b7c45cbe8fc818d. Existing pss_lab dependency blob bc54d5f885e3bb8e7509927d0da00664c0c7c08f. No runtime or Virtax changes, no Boxd use.

8 calibration seeds 21101–21108, 12 holdout seeds 21201–21212, two repeats per method, five methods, three alternatives per arm. 200 measured arms, 600 scenarios, 20/20 exact modeled state equivalence; four new tests passed. 36 budget decisions reuse 12 independent holdout configurations, not 36 independent executions. All five methods executed for measurement regardless of budget; recommendations assessed offline against measured max sampled PSS and median instrumented wall. No hard enforcement. Budget levels derive solely from calibration estimates. Middle/loose feasible and tight infeasible in all 12 configurations. Max measured PSS across two repeats used for feasibility, not physical peak or cgroup usage. PSS includes interpreter, excludes driver and kernel. Timing includes memory reads and hashing. Synthetic immutable buffer plus mutable quarter: holdout total state 7.5, 12.5, 17.5 MiB; dirty .1 or .3. Local Python 3.13.5, fresh subprocess arms. Full current repo regression not rerun locally.

| Policy | Executed recommendations | Sampled violations | Correct refusals | False refusals | Median regret (safe) | Mean regret (safe) | Max regret (safe) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Unconstrained | 36 | 12 | 0 | 0 | 4.15% | 7.63% | 30.53% |
| Point estimate | 24 | 0 | 12 | 0 | 4.15% | 7.63% | 30.53% |
| Guarded | 24 | 0 | 12 | 0 | 6.18% | 8.98% | 30.53% |

Frozen component gate PASSED: zero sampled violations, 0/24 false refusals, median regret <=10%, all state equivalent. Guarded upper estimates cover 60/60 method/config measured maxima versus point estimates 22/60; largest point underestimate only .03583 MiB. Margin ~1.01–1.02 MiB. Guarded selects undo 16 and reused-replay 8, point selects undo 8 and replay 16. Guard changes eight middle-budget choices but prevents no additional measured violations in this sample. Guarded exactly matches fastest feasible method in 6/24; no claim of superiority over unguarded, general peak-memory guarantee, or time optimality. Worst regret 30.53% exceeds earlier proposed combined planner max 25%, which is not a gate for this memory component. Loose and middle budget outcomes share measurements. No independently timed run after applying policy. No isolation constraint in this component; combined memory/isolation/temporal/uncertainty validation still needed.

Example 21203: immutable 10 MiB + mutable 2.5 MiB, dirty .1, budget 25 MiB. Reused replay sampled max 24.134766 MiB; guard excludes replay since predicted upper >25. Undo selected and measured 21.901367 MiB with 10.367767% time regret against replay. At 38 MiB budget guard selects replay, which is measured fastest. At 19 MiB budget no method feasible and planner abstains. This illustrates a conservative trade-off, not a demonstrated avoided violation.

Reproduce from repository root:
```bash
PYTHONPATH=research python3 -S -m unittest discover -s research/tests -p test_memory_v3c.py -v
OUT=/tmp/darwin-memory-v3c
python3 -S research/memory_v3c.py calibration --output "$OUT"
python3 -S research/memory_v3c.py holdout --output "$OUT"
```
Fresh output directory recommended, --limit N resumes batches. Independent timings/PSS may differ by machine and load; do not treat committed host calibration as portable. Raw measurements, decisions, model and tests in operator evidence archive. Next: measured multi-process planner, combined validation (50+ new configurations, >=5 repeats), explicit resource enforcement separately from PSS estimates. Temporal/uncertainty/replanning remain open as documented; cross-service and Virtax benchmarking deferred.

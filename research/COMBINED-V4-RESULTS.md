# Combined planner v4 — local holdout results

Protocol frozen at e8bc619acceac45def7fffbdaa119291c78e649e; calibration lock frozen at d9b9765aeff9cd21fb6d98e730f7f2f40ca54d8b, blob c699b7ce594e188e6ddfb87774b05aecebe90172. Existing shard_benchmark and shard_resource blobs verified. Local synthetic search workload, not a representative cross-service service or VM. No production/optimizer changes, no Boxd.

16 calibration and 50 fresh holdout configurations (23101–23116 and 23201–23250). 1594 measured arms = 1307 unsampled timing and 287 separate barrier PSS arms; 9564 request batches, 29412 worker scenarios, 2356416 query steps excluding warmup. Five timing repeats per static method and admitted combined policy in holdout; three per static calibration method. One sampled memory arm per method/configuration. All 66 cases exact modeled result equivalence. Five new tests passed locally; full repository regression not run locally. Each arm launches fresh fork-context workers within a fresh configuration subprocess; retained previous arm results in the coordinator can affect PSS. Six barrier samples per memory arm, exact expected live coordinator/worker/child PID set verified. PSS at barriers excludes external driver, not a hard memory limit or physical peak. No actual cgroup enforcement. Child-replay/fork are separate process executions, not adversarial isolation. Query count proxies work/mutation intensity, not actual dirty-page rate. Temporal versions advance at request boundaries, not an independently measured wall-clock arrival process. Cost models fit cold/hit/total times, not separately identified warmup and restore components.

| Policy | Accepted | Sampled violations | Isolation violations | Correct abstentions | False abstentions | Safe decisions | Median signed regret | Mean signed regret | Max regret | Within 15% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Combined | 23 | 0 | 0 | 17 | 10 | 23 | 5.54% | 2.71% | 43.60% | 17/23 |
| Static guarded (blind) | 23 | 0 | 0 | 17 | 10 | 23 | 0% | 0.71% | 6.67% | 23/23 |
| Point | 33 | 1 | 0 | 17 | 0 | 32 | 0% | 2.33% | 25.82% | 30/32 |
| Fixed | 50 | 18 | 0 | 0 | 0 | 32 | 0% | 2.33% | 25.82% | 30/32 |

Gate FAILED: equivalence, isolation and zero sampled violations passed; false abstention 10/33 = 30.30% (target <=20%), median 5.54% (<=5%), within 15% 17/23 = 73.91% (>=90%), max 43.60% (<=25%), mean 2.71% not below static guarded 0.71%. Signed regret against fastest eligible measured static median, not clairvoyant dynamic optimum. Negative regret possible. Conditional metrics across different acceptance sets are not directly comparable. Static baselines scored from measured method arms, not charged a separate policy runtime; combined actually executes and charges its decisions, switching and rebuild. All 200 static method/config sampled PSS maxima covered by guards; guard adds about 2.16–2.32 MiB. Ten false abstentions all middle budget; nine require isolation. Point policy accepts all 33 feasible requests but violates PSS once (seed 23232, fork sampled 26.289 MiB versus 26 MiB, eligible child-replay 25.086 MiB). Do not remove guard solely from this data.

Combined actually switches in 7 of 23 admitted configurations (35 switches across 115 timing runs). This proves switching is executable, not that switching improves time. Worst seed 23230, 4 workers, 640 docs, 32 warm queries, 112 query steps, process isolation, prefix stable to all-change, 38 MiB budget: fork static 159.61 ms, combined 229.19 ms, sampled 33.22 vs 32.57 MiB. Static measured oracle winners across feasible holdout: shared 13, fork 12, child-replay 5, replay 3. Among admitted cases mean combined regret: stable 5 cases -19.51%, frequent 4 cases 4.60%, burst 5 cases 0.49%, sudden stable 4 cases 13.55%, sudden frequent 5 cases 16.98%. Small confounded subsets, no causal claim. Uncertainty interval is heuristic forecast ambiguity, not calibrated latency uncertainty. Full workload generality not proven. No holdout retuning. Preserve prior component failures; static guarded is provisional stronger timing baseline but still fails admission gate. Next: separate admission calibration and adaptive benefit, use independent new configurations, avoid another blind parameter search; if complexity fails, prefer simpler eligible policy. Representative cross-service, hard resource enforcement, and Virtax validation remain open.

Reproduction from repo root on Linux, fresh output directory:
```bash
PYTHONPATH=research python3 -S -m unittest discover -s research/tests -p test_combined_v4.py -v
OUT=/tmp/darwin-combined-v4
python3 -S research/combined_v4.py --stage calibration --output "$OUT"
python3 -S research/combined_v4.py --stage holdout --output "$OUT"
```
Use --limit N to resume batches. Raw calibration/holdout, model, decisions and test log in operator archive. Recalibrate on the target host; timings, PSS and ranking may change. No final validation.

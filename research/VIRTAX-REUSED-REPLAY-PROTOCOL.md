# Reused-machine replay — Virtax preparation and protocol

Status: implemented opt-in queue-reuse-compare and tested local HTTP guest/control flow only. No real Virtax machine was provisioned in this change. Do not mark the master research benchmark complete. Existing queue-compare retains the two original arms.

The comparison has three arms, randomly ordered by seed (existing seed+951 rule):
- replay: three fresh machines, warm from genesis for each policy.
- reused-replay: one fresh machine, same guest PID and token, two explicit resets to seed-defined genesis, then repeat warmup for each policy. Reset discards queue state, RNG, metrics and ledger; no checkpoint or arbitrary state import.
- vm-fork: warm once, capture one point, fork three children, check exact initial inheritance and unchanged parent.

Same queue-recovery model, policies FIFO/deadline/shortest, seed and horizon across arms. Test a first seed 26101, then remaining 26102–26103 only after verifying resources and obtaining spending approval. Warmup 2000 ticks, horizon 600. For each seed new comparison requires total modeled work budget 7*warmup+9*steps=19400 ticks; max_forks=3 per seed. Planned eight machine instances per seed (five fresh, three forks), peak two concurrently in the existing orchestrator, not a billing quote. Report per-arm wall time including provision/reset/warm/capture/fork/scenario/deletion, exact source/final modeled state equivalence, per-policy results, identity consistency, actual cleanup journals and pending resources. Preflight and final cleanup outside arm timer remain visible in managed job metadata. Record actual results even if no advantage. No equal-time/cost-to-target claim.

Local tests: five pass on Python 3.13.5, real loopback HTTP processes with test-only dynamic port/readiness instrumentation, no Virtax operations. Fresh replay starts three guests; reused starts one and performs two resets. Identical three policy outcomes and same process token/PID for reused. Default reset route disabled, invalid seed rejected, cancellation before launch and SDK total tick budget tested. Initial test runs had local startup failures; port/readiness fixture corrected and final tests passed. Test uses local provider adapter, not VM fork measurement; complete repo CI separate. Existing trusted private guest network only: opt-in reset endpoint must not be exposed publicly; no adversarial isolation or arbitrary service reset claim.

After explicit approval and on a configured Virtax host, check the managed job store and resource journals, use the existing authorized network, and run the new mode through darwinctl. Never bypass unresolved jobs. Start with one seed:
```bash
cd runtime
python3 darwinctl.py --store "$DARWIN_STORE" history
# Only after reviewing history/resources and authorizing the real VM run:
python3 darwinctl.py --store "$DARWIN_STORE" run --network "$DARWIN_NETWORK" --workload queue-recovery --mode queue-reuse-compare --seeds 26101 --warmup 2000 --steps 600 --generations 1 --max-forks 3 --max-evaluations 19400 --confirm
```
Read report and resources using actual job ID. No cost or real VM measurement has been made by these local tests. Further Virtax vs optimized application checkpoint, equal-time and cost-to-target remain separate work.

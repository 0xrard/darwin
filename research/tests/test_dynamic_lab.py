import copy
import random
import unittest
from unittest.mock import patch
import dynamic_lab as d


class DynamicLabTests(unittest.TestCase):
    def test_environment_independent_and_static_control(self):
        for w in d.WORKLOADS:
            n, phases, scales = d.problem(w, 42)
            self.assertEqual(d.problem(w, 42), (n, phases, scales))
            self.assertNotEqual(phases[0], phases[1])
            self.assertNotEqual(phases[1], phases[2])
            self.assertEqual(d.problem(w, 42, False)[1], [phases[0]]*3)
            self.assertTrue(all(s > 0 for s in scales))

    def test_deltas_match_full_objective_and_state_isolation(self):
        for w in d.WORKLOADS:
            n, phases, _ = d.problem(w, 42)
            for phase in phases:
                x=d.initial(w,n,random.Random(2)); c=d.value(w,phase,x)
                state=(x,c,x[:],c); original=copy.deepcopy(state)
                result=d.advance((w,phase,state,1.6,12,500))
                self.assertEqual(state,original)
                self.assertAlmostEqual(result[1],d.value(w,phase,result[0]),places=8)
                self.assertAlmostEqual(result[3],d.value(w,phase,result[2]),places=8)
                self.assertLessEqual(result[3],c+1e-8)
                if w=='tsp': self.assertEqual(sorted(result[0]),list(range(n)))
                else: self.assertTrue(all(-5.12<=v<=5.12 for v in result[0]+result[2]))

    def test_revalidation_never_retains_stale_cost(self):
        for w in d.WORKLOADS:
            n, phases, _=d.problem(w,42)
            x=d.initial(w,n,random.Random(3)); state=(x,-1,x[:],-1)
            for fresh in (False,True):
                with patch.object(d,'value',wraps=d.value) as f:
                    result=d.revalidate(w,phases[1],state,fresh,n,5)
                    self.assertEqual(f.call_count,2)
                self.assertEqual(result[1],d.value(w,phases[1],result[0]))
                self.assertEqual(result[3],d.value(w,phases[1],result[2]))
                self.assertLessEqual(result[3],result[1])

    def test_budget_and_controls(self):
        for w in d.WORKLOADS:
            for arm in d.ARMS:
                with patch.object(d,'value',wraps=d.value) as f, patch.object(d,'advance',wraps=d.advance) as a:
                    r=d.run(w,42,arm,(.4,)*4)
                    self.assertEqual(f.call_count,20)
                    self.assertEqual(sum(c.args[0][-1] for c in a.call_args_list),18000)
                self.assertEqual(r['evaluations'],18020)
                self.assertEqual(r['inheritance'],29 if arm.endswith('inherit') else 0)
                self.assertEqual([r['history'][i]['evaluations'] for i in (9,10,19,20,29)],[6004,6612,12012,12620,18020])
                if arm.startswith('fixed'): self.assertEqual(r['parameter_changes'],0)
                if arm.startswith('adaptive'): self.assertGreater(r['parameter_changes'],0)
                for a,b in zip(r['history'],r['history'][1:]):
                    if a['phase']==b['phase']: self.assertLessEqual(b['best'],a['best']+1e-8)

    def test_paired_and_censored_recovery(self):
        rows=[dict(seed=s,arm=a,postshift=v) for s,a,v in [(1,'a',2),(1,'b',1),(2,'a',4),(2,'b',4)]]
        r=d.paired(rows,'a','b'); self.assertEqual((r['wins'],r['ties'],r['losses']),(1,1,0))
        row={'history':[{'normalized':2.}]*30}; self.assertEqual(d.recovery(row,[1.,2.]),[None,1])

if __name__=='__main__': unittest.main()

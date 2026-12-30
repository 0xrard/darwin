import copy
import random
import unittest
from unittest.mock import patch
import phase_lab as p


class PhaseLabTests(unittest.TestCase):
    def test_deterministic_schedule(self):
        for w in ('tsp','rastrigin'):
            for scenario,count in zip(p.SCENARIOS,(1,4,3,0,2)):
                n,envs=p.environments(w,11101,scenario)
                self.assertEqual((n,envs),p.environments(w,11101,scenario))
                self.assertEqual(sum(a!=b for a,b in zip(envs,envs[1:])),count)
        self.assertFalse(set(p.DEV)&set(p.HOLD))

    def test_revalidation(self):
        for w in ('tsp','rastrigin'):
            n,envs=p.environments(w,11101,'abrupt')
            x=p.initial(w,n,random.Random(1)); c=p.value(w,envs[0],x)
            state=[[x,c,x[:],c] for _ in range(4)]; original=copy.deepcopy(state)
            self.assertFalse(p.recheck(w,envs[0],state)[1])
            with patch.object(p,'value',wraps=p.value) as f:
                out,detected=p.recheck(w,envs[-1],state)
                self.assertEqual(f.call_count,8)
            self.assertTrue(detected); self.assertEqual(state,original)
            self.assertTrue(all(s[1]==p.value(w,envs[-1],s[0]) and s[3]==p.value(w,envs[-1],s[2]) for s in out))

    def test_budget_and_copying(self):
        for w,base in [('tsp',.25),('rastrigin',1.6)]:
            for arm in p.ARMS:
                with patch.object(p,'value',wraps=p.value) as f, patch.object(p,'advance',wraps=p.advance) as adv:
                    r=p.run(w,11101,'abrupt',arm,base)
                    self.assertEqual(f.call_count,156); self.assertEqual(adv.call_count,80)
                self.assertEqual(r['evaluations'],12156)
                self.assertEqual(r['copies'],sum(x['copied'] for x in r['history']))
                if arm.endswith('continue'): self.assertEqual(r['copies'],0)
                elif arm.endswith('inherit'): self.assertEqual(r['copies'],19)
                else: self.assertLessEqual(r['copies'],19)
                self.assertEqual(r['fp'],0)

    def test_stationary_no_false_detection(self):
        for w,base in [('tsp',.25),('rastrigin',1.6)]:
            for arm in p.ARMS:
                r=p.run(w,11104,'stationary',arm,base)
                self.assertEqual((r['tp'],r['fp'],r['fn']),(0,0,0))

    def test_delta_matches_full_objective(self):
        for w,base in [('tsp',.25),('rastrigin',1.6)]:
            n,envs=p.environments(w,11101,'gradual')
            for env in envs:
                x=p.initial(w,n,random.Random(2)); c=p.value(w,env,x)
                state=[x,c,x[:],c]; original=copy.deepcopy(state)
                out=p.advance((w,env,state,p.profile(w,base),123))
                self.assertEqual(state,original)
                self.assertAlmostEqual(out[1],p.value(w,env,out[0]),places=8)
                self.assertAlmostEqual(out[3],p.value(w,env,out[2]),places=8)


if __name__=='__main__': unittest.main()

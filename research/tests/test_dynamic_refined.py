import copy
import random
import unittest
from unittest.mock import patch

import dynamic_refined as d


class DynamicRefinedTests(unittest.TestCase):
    def test_grid_and_seed_disjoint(self):
        self.assertEqual(len(d.profiles('tsp')),18)
        self.assertEqual(len(d.profiles('rastrigin')),12)
        self.assertFalse(set(d.DEV)&set(d.HOLD))

    def test_proposals_match_objective(self):
        for w in ('tsp','rastrigin'):
            n,envs,_=d.problem(w,42)
            for env in envs[:2]:
                x=d.initial(w,n,random.Random(2)); c=d.value(w,env,x)
                state=[x,c,x[:],c]; original=copy.deepcopy(state)
                for profile in d.profiles(w):
                    r=d.advance((w,env,state,profile,12))
                    self.assertEqual(state,original)
                    self.assertAlmostEqual(r[1],d.value(w,env,r[0]),places=8)
                    self.assertAlmostEqual(r[3],d.value(w,env,r[2]),places=8)
                    self.assertLessEqual(r[3],c+1e-8)

    def test_budget_revalidation_and_controller(self):
        for w in ('tsp','rastrigin'):
            for arm in d.ARMS:
                with patch.object(d,'revalidate',wraps=d.revalidate) as rv, patch.object(d,'advance',wraps=d.advance) as adv:
                    r=d.run(w,42,arm,d.profiles(w)[0])
                    self.assertEqual(rv.call_count,4)
                    self.assertEqual(adv.call_count,80)
                self.assertEqual(r['evaluations'],12012)
                self.assertEqual(r['history'][9]['evaluations'],6004)
                self.assertEqual(r['history'][10]['evaluations'],6612)
                if arm=='refined-inherit': self.assertEqual(r['parameter_changes'],0)
                for a,b in zip(r['history'],r['history'][1:]):
                    if a['phase']==b['phase']: self.assertLessEqual(b['best'],a['best']+1e-8)

    def test_actual_json_worker(self):
        for w in ('tsp','rastrigin'):
            n,envs,_=d.problem(w,42); env=envs[1]
            x=d.initial(w,n,random.Random(2)); c=d.value(w,env,x)
            task=(w,env,[x,c,x[:],c],d.profiles(w)[-1],12)
            self.assertEqual(d.worker(task),d.advance(task))


if __name__=='__main__': unittest.main()

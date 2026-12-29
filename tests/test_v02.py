import unittest, tempfile
from darwin import run, paired
from providers import LocalProvider
from scheduler import Scheduler
from workloads import get_workload
class V02Tests(unittest.TestCase):
    def test_scheduler(self):
        self.assertEqual(Scheduler(8,256,128).slots(8), min(2,Scheduler(2).slots(8)))
        with self.assertRaises(ValueError): Scheduler(2,64,128).slots(4)
    def test_adaptive_both_workloads(self):
        for name in ('tsp','rastrigin'):
            with tempfile.TemporaryDirectory() as d:
                p=LocalProvider(d,name)
                r=run('adaptive',42,4,4,30,12,2,p,name)
                self.assertEqual(r['branches'],3)
                self.assertEqual(r['evaluations'],480)
                self.assertEqual(list(p.root.iterdir()),[])
                self.assertTrue(all(1<=g['mutation_strength']<=3 for g in r['history']))
    def test_rastrigin_optimum(self):
        self.assertEqual(get_workload('rastrigin').objective([0]*10),0)
    def test_paired_comparison(self):
        rows=[dict(mode=m,seed=s,best_cost=c) for s in [1,2] for m,c in [('random',10),('adaptive',8)]]
        r=paired(rows,[1,2],'random','adaptive'); self.assertEqual(r['wins'],2); self.assertEqual(r['mean_relative_improvement_pct'],20)

import tempfile, unittest
from local_intelligence import plan, bounded, MODES
from providers import LocalProvider
from darwin import run
from workloads import get_workload
from unittest.mock import patch

class LocalIntelligenceTests(unittest.TestCase):
    def test_adaptation_is_triggered_and_bounded(self):
        genomes=[{'temperature':2.,'cooling':.99}]*2
        states=[{'best_cost':100.}]*2
        prior={'candidates':[{'genome':g} for g in genomes], 'local_policy':{'slice_gains':[0.,0.]}}
        fixed,_=plan(genomes,states,[100.,100.],[prior],'tsp',False)
        adaptive,trace=plan(genomes,states,[100.,100.],[prior],'tsp',True)
        self.assertEqual(fixed,genomes)
        self.assertNotEqual(adaptive,fixed)
        self.assertEqual(trace['slice_gains'],[0.,0.])
        self.assertTrue(all(.25<=g['temperature']<=4 for g in adaptive))
        self.assertNotEqual(adaptive[1]['operator'],'reverse')

    def test_real_worker_matched_controls(self):
        for workload in ('tsp','rastrigin'):
            for mode in MODES:
                with tempfile.TemporaryDirectory() as d:
                    p=LocalProvider(d,workload); r=run(mode,42,4,4,30,12,2,p,workload)
                    self.assertEqual(r['evaluations'],480)
                    self.assertEqual(r['initial_evaluations'],4)
                    self.assertEqual(r['branches'],0 if mode.endswith('continue') else 3)
                    self.assertFalse(list(p.root.iterdir()))
                    self.assertTrue(all('local_policy' in g for g in r['history']))
                    self.assertEqual(r['history'][0]['local_policy']['slice_gains'],[None]*4)
                    for prev,cur in zip(r['history'],r['history'][1:]):
                        source={c['slot']:c['best_cost'] for c in prev['candidates']}
                        ids={c['id']:c['best_cost'] for c in prev['candidates']}
                        for e in prev['events']:
                            if 'child' in e: source[e['slot']]=ids[e['donor']]
                        for i,c in enumerate(cur['candidates']):
                            self.assertAlmostEqual(cur['local_policy']['slice_gains'][i],max(0.,(source[i]-c['best_cost'])/max(abs(source[i]),1e-12)))

    def test_multiscale_budget_and_reproducibility(self):
        w=get_workload('rastrigin'); s=w.initialize(42,12,1); g=bounded({'temperature':1.,'cooling':.99},'rastrigin')
        with patch.object(w,'objective',wraps=w.objective) as f:
            a=w.advance(s,g,60,2); self.assertEqual(f.call_count,60)
        self.assertEqual(a,w.advance(s,g,60,2))
        self.assertTrue(all(-5.12<=x<=5.12 for x in a['x']+a['best']))

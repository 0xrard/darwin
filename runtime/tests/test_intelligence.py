import unittest
from adaptive_guest import Coordinator
from adaptive_lab import run, comparison_modes, duplicate
from multi_lab import verify_advance
from intelligence import decision, choose
from platform_sdk import Experiment
from test_adaptive_lab import Model, settings


def row(gain=.001, action='continue', **extra):
    return dict(action=action, relative_gain=gain, round_seconds=1.,
                fork_overhead_ratio=.9, duplicate_worker_state=False, branches=[], **extra)


class IntelligenceTests(unittest.TestCase):
    def test_continue_first_and_probe(self):
        def act(history, forks=0, limit=12):
            return decision('continue-first',history,forks,limit,.02,.5)[0]
        self.assertEqual(act([]),'continue')
        self.assertEqual(act([row()]),'continue')
        self.assertEqual(act([row(.03),row()]),'continue')
        self.assertEqual(act([row(),row()]),'fork')
        self.assertEqual(act([row(),row()],2,3),'continue')
        self.assertEqual(act([row(),row(action='fork')]),'continue')
        self.assertEqual(act([row(0,action='fork'),row(),row()]),'continue')
        self.assertEqual(decision('adaptive-continue',[row(),row()],0,12,.02,.5)[0],'continue')

    def test_operator_history(self):
        h=[row(),row()]
        h[0]['branches']=[dict(operator='relocate',source={'best_cost':100},final={'best_cost':90})]
        choices, trace=choose(1.,h,.02)
        self.assertEqual(choices[0][1],'relocate')
        self.assertNotEqual(choices[0][1],choices[1][1])
        self.assertAlmostEqual(trace['operator_mean_gain']['relocate'],.1)
        self.assertIsNone(trace['operator_mean_gain']['swap'])

    def test_model_budgets_and_child_streams(self):
        self.assertEqual(comparison_modes('refinement'),['continue-only','cost','adaptive-continue','continue-first'])
        for mode in ('adaptive-continue','continue-first'):
            cfg=Experiment('net_test',mode=mode)
            self.assertIn(mode,cfg.command('out','cancel'))
            vx=Model(); r={'history':[]}; run(vx,settings(),mode,42,r,lambda:None)
            self.assertEqual(r['evaluations'],640)
            self.assertLessEqual(vx.peak,3)
            self.assertEqual(len(vx.m),1); self.assertEqual(vx.p,{})
            self.assertEqual([g['action'] for g in r['history'][:2]],['continue']*2)
            if mode=='continue-first':
                branches=[b for g in r['history'] if g['action']=='fork' for b in g['branches']]
                self.assertTrue(branches)
                self.assertTrue(all(b['exact_inheritance'] for b in branches))
                self.assertEqual(len({b['stream_seed'] for b in branches}),len(branches))
            else: self.assertEqual(r['forks'],0)

    def test_real_worker_streams(self):
        a,b,c=Coordinator(42),Coordinator(42),Coordinator(42)
        try:
            x,y,z=[q.advance(100,2.) for q in (a,b,c)]
            self.assertTrue(duplicate(x,y) and duplicate(y,z))
            aa=a.advance(100,1.,'reverse',101); bb=b.advance(100,1.,'reverse',102); cc=c.advance(100,1.,'reverse',101)
            for before,after in ((x,aa),(y,bb),(z,cc)): verify_advance(before,after,100)
            self.assertFalse(duplicate(aa,bb)); self.assertTrue(duplicate(aa,cc))
            with self.assertRaises(ValueError): a.advance(100,1.,stream_seed=-1)
            self.assertEqual(a.state(),aa)
        finally:
            for q in (a,b,c): q.close()

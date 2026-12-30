import copy, unittest
from types import SimpleNamespace
from adaptive_guest import Coordinator, digest
from adaptive_lab import plan, strategies, duplicate, run, comparison_modes
from multi_lab import verify_advance

class Model:
    """Synthetic provider for orchestration invariants, not a VM benchmark."""
    def __init__(self): self.m={}; self.p={}; self.n=0; self.peak=0
    def fresh(self,*_):
        self.m['m0']=dict(token='coord',pid=1,rounds=0,evaluations=0,best_cost=100.,ledger_digest='initial',pending_count=64,workers=[dict(token=f'w{i}',pid=i+2,steps=0,best_cost=100.,digest='initial',pending_count=32,pending_digest='initial') for i in range(2)]); self.peak=1; return 'm0'
    def http(self,m,path='/state',data=None,timeout=0):
        s=self.m[m]
        if data:
            s['rounds']+=1; s['evaluations']+=2*data['steps']; s['best_cost']-=.1; s['ledger_digest']=digest([s['ledger_digest'],data])
            for w in s['workers']:
                w['steps']+=data['steps']; w['best_cost']-=.1; w['digest']=digest([w['digest'],data['operator'],data['steps']]); w['pending_digest']=digest([w['pending_digest'],data['steps']])
        return copy.deepcopy(s)
    def capture(self,m): self.n+=1; p=f'p{self.n}'; self.p[p]=copy.deepcopy(self.m[m]); return p
    def fork(self,p): self.n+=1; m=f'm{self.n}'; self.m[m]=copy.deepcopy(self.p[p]); self.peak=max(self.peak,len(self.m)); return m
    def delete(self,m): del self.m[m]
    def remove_resource(self,kind,p): del self.p[p]

def settings(**overrides):
    return SimpleNamespace(**(dict(size=45,warmup=20,steps=30,generations=5,max_evaluations=1000,max_forks=12,max_seconds=0,gain_threshold=.02,overhead_ratio=.5)|overrides))

class AdaptiveTests(unittest.TestCase):
    def test_policy_duplicate_and_overhead(self):
        row=dict(action='fork',duplicate_worker_state=True,relative_gain=.2,fork_overhead_ratio=.9)
        self.assertEqual(plan('cost',[row],2,12,.02,.5)[0],'continue')
        self.assertEqual(plan('fixed',[row],2,12,.02,.5)[0],'fork')
        self.assertEqual(plan('cost',[dict(row,duplicate_worker_state=False,relative_gain=.01)],2,12,.02,.5)[0],'continue')
        self.assertEqual(plan('cost',[dict(row,action='continue')],2,12,.02,.5)[0],'fork')
        self.assertEqual(plan('fixed',[],2,3,.02,.5)[0],'continue')
    def test_operator_selection(self):
        history=[{'duplicate_worker_state':True}]
        self.assertEqual({op for _,op in strategies('diversity',1,history)},{'swap','relocate'})
        self.assertEqual({op for _,op in strategies('fixed',1,history)},{'reverse'})
    def test_real_worker_mutations(self):
        a,b=Coordinator(42),Coordinator(42)
        try:
            x=a.advance(300,2.); y=b.advance(300,2.); self.assertTrue(duplicate(x,y))
            xx=a.advance(300,2.,'swap'); yy=b.advance(300,2.,'relocate')
            verify_advance(x,xx,300); verify_advance(y,yy,300); self.assertFalse(duplicate(xx,yy))
            self.assertEqual(a.state(),xx)
            with self.assertRaises(ValueError): a.advance(10,1.,'bad')
            self.assertEqual(a.state(),xx)
        finally: a.close(); b.close()
    def test_equal_budget_and_isolation(self):
        results={}
        for mode in ('fixed','diversity','cost'):
            vx=Model(); r={'history':[]}; run(vx,settings(),mode,42,r,lambda:None); results[mode]=r
            self.assertEqual(r['evaluations'],640); self.assertLessEqual(vx.peak,3); self.assertEqual(len(vx.m),1); self.assertEqual(vx.p,{})
            self.assertTrue(all(b['exact_inheritance'] for g in r['history'] if g['action']=='fork' for b in g['branches']))
        self.assertLess(results['cost']['forks'],results['fixed']['forks']); self.assertGreater(results['cost']['continue_rounds'],0)
        self.assertLess(results['diversity']['duplicate_rounds'],results['fixed']['duplicate_rounds'])
    def test_ablation_modes_and_fixed_schedule(self):
        self.assertEqual(comparison_modes('compare'),['fixed','diversity','cost'])
        self.assertEqual(comparison_modes('ablation'),['fixed','diversity','cost','continue-only','scheduled-skip'])
        for mode,expected in [('continue-only',['continue']*5),('scheduled-skip',['fork','fork','fork','continue','fork'])]:
            vx=Model(); r={'history':[]}; run(vx,settings(),mode,42,r,lambda:None)
            self.assertEqual([g['action'] for g in r['history']],expected)
            self.assertEqual(r['evaluations'],640)
            self.assertEqual(r['forks'],2*expected.count('fork'))
            self.assertEqual(vx.peak,1 if mode=='continue-only' else 3)
            self.assertEqual(len(vx.m),1); self.assertEqual(vx.p,{})
            self.assertTrue(all(b['exact_inheritance'] for g in r['history'] if g['action']=='fork' for b in g['branches']))
        for g in range(1,11):
            history=[{'action':'fork','duplicate_worker_state':True,'relative_gain':0,'fork_overhead_ratio':1} for _ in range(g-1)]
            self.assertEqual(plan('scheduled-skip',history,0,20,.02,.5)[0],'continue' if g%4==0 else 'fork')
        self.assertEqual(plan('scheduled-skip',[],2,3,.02,.5)[0],'continue')

    def test_hard_evaluation_and_fork_caps(self):
        vx=Model(); r={'history':[]}; run(vx,settings(max_forks=1,max_evaluations=280),'cost',42,r,lambda:None)
        self.assertEqual(r['evaluations'],280); self.assertEqual(r['forks'],0); self.assertEqual(r['stop_reason'],'evaluation_budget'); self.assertEqual(vx.peak,1)

if __name__=='__main__': unittest.main()

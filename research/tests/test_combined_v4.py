import unittest
import combined_v4 as v


class CombinedTests(unittest.TestCase):
    def test_design(self):
        a,b=v.design('calibration'),v.design('holdout')
        self.assertEqual((len(a),len(b)),(16,50))
        self.assertFalse({c['seed'] for c in a}&{c['seed'] for c in b})
        self.assertEqual(sum(c['isolation'] for c in b),25)
        self.assertEqual({c['workers'] for c in b},{2,3,4})

    def test_admission(self):
        c=dict(v.design('holdout')[0],isolation=True,level='loose')
        p={m:dict(pss=10.,upper=12.,wall=1.) for m in v.METHODS}
        self.assertEqual(v.admission(c,p)[1],list(v.METHODS[2:]))
        self.assertEqual(v.admission(dict(c,level='tight'),p)[1],[])

    def test_switch_hysteresis(self):
        p={m:dict(cold=.01,hit=.001) for m in v.METHODS}
        p['replay']=dict(cold=.1,hit=.1)
        self.assertEqual(v.decide(p,['replay','shared'],[0]*5,3,'replay',False,2)[0],'replay')
        self.assertEqual(v.decide(p,['replay','shared'],[0]*5,4,'replay',False,2)[0],'shared')

    def test_actual_equivalence_and_barrier(self):
        c=dict(v.design('calibration')[0],isolation=True)
        runs=[v.arm(c,m,True) for m in v.METHODS]
        self.assertTrue(all(r['results']==runs[0]['results'] for r in runs))
        self.assertTrue(all(len(s['pids'])==5 for s in runs[-1]['snapshots']))
        self.assertTrue(all(len(s['pids'])==3 for s in runs[0]['snapshots']))
        self.assertTrue(all(r['pss']>0 for r in runs))

    def test_no_future_leak(self):
        c=dict(v.design('calibration')[0],isolation=True)
        p={m:dict(cold=.01,hit=.001) for m in v.METHODS}
        a=v.arm(c,'combined',False,p,list(v.METHODS[2:]))
        b=v.arm(dict(c,stream=[0,0,1,3,4,5]),'combined',False,p,list(v.METHODS[2:]))
        strip=lambda r:[{k:w for k,w in t.items() if k!='seconds'} for t in r['trace'][:3]]
        self.assertEqual(strip(a),strip(b))
        self.assertTrue(all(t['method'] in v.METHODS[2:] for t in a['trace']))


if __name__=='__main__': unittest.main()

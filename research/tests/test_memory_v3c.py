import unittest
import memory_v3c as m


class MemoryTests(unittest.TestCase):
    def test_design(self):
        a,b=m.design('calibration'),m.design('holdout')
        self.assertEqual((len(a),len(b)),(8,12))
        self.assertFalse({x['seed'] for x in a}&{x['seed'] for x in b})
        self.assertFalse({(x['mib'],x['dirty']) for x in a}&{(x['mib'],x['dirty']) for x in b})

    def test_constraints(self):
        p={k:dict(pss=10+i,upper=11+i,wall=5-i) for i,k in enumerate(m.METHODS)}
        self.assertIsNone(m.choose(p,10,'guarded'))
        self.assertEqual(m.choose(p,12,'guarded'),m.METHODS[1])
        self.assertEqual(m.choose(p,12,'point'),m.METHODS[2])
        self.assertEqual(m.choose(p,12,'unconstrained'),m.METHODS[-1])
        with self.assertRaises(ValueError): m.choose(p,float('nan'),'guarded')

    def test_calibration_and_guard(self):
        rows=[dict(config=c,equivalent=True,methods={k:[dict(max_sampled_pss_kib=1024*(10+c['mib']+i),wall_seconds=.1*(i+1))] for i,k in enumerate(m.METHODS)}) for c in m.design('calibration')]
        model=m.calibrate(rows)
        for r in rows:
            p=m.predict(r['config'],model)
            self.assertTrue(all(p[k]['upper']>=m.actual(r)[k]['pss']+1-1e-10 for k in m.METHODS))
        with self.assertRaises(ValueError): m.predict(dict(mib=17,dirty=.1),model)
        result=m.assess(rows,model)
        self.assertEqual(result['guarded_coverage'],[40,40])
        self.assertEqual(result['totals']['guarded']['violations'],0)

    def test_measured_equivalence(self):
        r=m.measure(dict(seed=42,mib=4,dirty=.1))
        self.assertTrue(r['equivalent'])
        self.assertEqual(len(r['methods']),5)
        self.assertTrue(all(len(v)==2 for v in r['methods'].values()))
        self.assertTrue(all(v['pss']>0 and v['wall']>0 for v in m.actual(r).values()))


if __name__=='__main__': unittest.main()

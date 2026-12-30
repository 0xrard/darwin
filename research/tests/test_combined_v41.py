import unittest
import combined_v41 as w
import combined_v4 as v


class V41Tests(unittest.TestCase):
    def test_design(self):
        a,b=w.design('calibration'),w.design('holdout')
        self.assertEqual((len(a),len(b)),(16,50))
        self.assertFalse({c['seed'] for c in a+b}&{c['seed'] for s in ('calibration','holdout') for c in v.design(s)})
        self.assertEqual(sum(c['isolation'] for c in b),25)

    def test_admission(self):
        p={m:dict(pss=10.,upper=10.5,old_upper=12.,wall=1.) for m in w.METHODS}
        c=dict(w.design('holdout')[1],level='middle')
        self.assertEqual(w.admission(c,p),(10,[],[],list(w.METHODS[2:])))
        p['fork']['pss']=9.; p['fork']['upper']=9.5
        self.assertEqual(w.admission(c,p)[1],['fork'])

    def test_switch(self):
        p={m:dict(cold=.01,hit=.001,wall=.01,cold_error=.1,hit_error=.1) for m in w.METHODS}
        p['replay'].update(cold=.1,hit=.1,wall=.1)
        self.assertEqual(w.decide(p,['replay','shared'],[0]*5,0,None,True,-2)[0],'shared')
        self.assertEqual(w.decide(p,['replay','shared'],[0]*5,3,'replay',False,2)[0],'replay')
        self.assertEqual(w.decide(p,['replay','shared'],[0]*5,4,'replay',False,2)[0],'shared')
        p['replay']['cold_error']=1.
        self.assertEqual(w.decide(p,['replay','shared'],[0]*5,4,'replay',False,2)[0],'replay')

    def test_real_equivalence(self):
        c=dict(w.design('calibration')[0],isolation=True)
        p={m:dict(cold=.01,hit=.001,wall=.01,cold_error=.1,hit_error=.1) for m in w.METHODS}
        ref=v.arm(c,'fork',True)
        try:
            v.decide=w.decide
            got=v.arm(c,'combined',True,p,list(w.METHODS[2:]))
        finally: v.decide=w.OLD_DECIDE
        self.assertEqual(ref['results'],got['results'])
        self.assertTrue(all(t['method'] in w.METHODS[2:] for t in got['trace']))
        self.assertTrue(all(len(s['pids'])==5 for s in got['snapshots']))

    def test_quantile(self):
        self.assertEqual(w.quantile([1,2,3,4,5],.8),4)


if __name__=='__main__': unittest.main()

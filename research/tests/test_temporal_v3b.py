import unittest
import temporal_v3b as t


class TemporalRiskTests(unittest.TestCase):
    def test_design(self):
        c,h=t.design('calibration'),t.design('holdout')
        self.assertEqual((len(c),len(h)),(8,24))
        self.assertFalse({r['seed'] for r in c}&{r['seed'] for r in h})
        self.assertEqual(sum(r['prefix'][-1]!=r['stream'][-1] for r in h),8)

    def test_uncertainty(self):
        self.assertEqual(t.forecast([1]*7,0),(1,0.,1.))
        self.assertEqual(t.forecast([1]*4+[0]*3,3)[1:],(0.,1.))
        self.assertEqual(t.forecast([0]*7,7),(0,0.,.35))

    def test_equivalent_and_builds(self):
        c=t.design('holdout')[3]; cost={m:dict(cold=.01,hit=.001 if m!='replay' else .01) for m in t.METHODS}
        cal={t.key(c):dict(cost=cost)}
        rows=[t.arm(c,m,cal) for m in t.ARMS]
        self.assertTrue(all(r['results']==rows[0]['results'] for r in rows))
        self.assertEqual([r['builds'] for r in rows[:4]],[8,1,1,1])
        self.assertEqual(rows[5]['switches'],0)

    def test_switch_hysteresis(self):
        cost={m:dict(cold=.01,hit=.001) for m in t.METHODS}; cost['replay']=dict(cold=.1,hit=.1)
        self.assertEqual(t.decision(cost,[0]*7,3,'replay',False,False,2,True)[0],'replay')
        self.assertNotEqual(t.decision(cost,[0]*7,4,'replay',False,False,2,True)[0],'replay')

    def test_forecast_no_future(self):
        c=t.design('holdout')[3]; cost={m:dict(cold=.01,hit=.003) for m in t.METHODS}
        cal={t.key(c):dict(cost=cost)}
        a=t.arm(c,'risk-switch',cal); b=t.arm(dict(c,stream=[0,0,0,0,1,2,3,4]),'risk-switch',cal)
        strip=lambda r:[{k:v for k,v in x.items() if k!='seconds'} for x in r['trace'][:4]]
        self.assertEqual(strip(a),strip(b))

if __name__=='__main__': unittest.main()

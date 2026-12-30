import unittest
import planner_v2 as p


class PlannerV2Tests(unittest.TestCase):
    def test_design(self):
        cal=p.configurations('calibration'); hold=p.configurations('holdout')
        self.assertEqual((len(cal),len(hold)),(16,12))
        self.assertFalse({r['seed'] for r in cal}&{r['seed'] for r in hold})
        self.assertEqual(sum(r['isolation'] for r in hold),6)
        self.assertFalse({tuple(r[k] for k in ('mib','warm','dirty','alternatives')) for r in cal}&{tuple(r[k] for k in ('mib','warm','dirty','alternatives')) for r in hold})

    def test_equivalent_actual_methods(self):
        c=p.configurations('holdout')[0]
        rows=[p.arm(c,m) for m in p.METHODS]
        self.assertTrue(all(r['results']==rows[0]['results'] for r in rows))
        self.assertTrue(all(r['wall_seconds']>0 for r in rows))

    def test_isolation_is_hard_constraint(self):
        c=dict(p.configurations('holdout')[0],isolation=True)
        model={m:[0.]*7 for m in p.METHODS}
        for m in p.ISOLATED:
            model[m][0]=1.
        r=p.recommend(c,model)
        self.assertIn(r['chosen'],p.ISOLATED)
        self.assertEqual(set(r['excluded']),set(p.METHODS[:3]))

    def test_domain_and_invalid_model(self):
        c=p.configurations('holdout')[0]; model={m:[1.]*7 for m in p.METHODS}
        for change in ({'mib':17},{'warm':-1},{'dirty':float('nan')},{'alternatives':6},{'isolation':1}):
            with self.assertRaises(ValueError): p.recommend(dict(c,**change),model)
        with self.assertRaises(ValueError): p.recommend(c,{})

    def test_fit_synthetic_costs_and_assessment(self):
        rows=[]
        for c in p.configurations('calibration'):
            rows.append(dict(config=c,methods={m:[{'wall_seconds':(i+1)*sum(p.features(c))} for _ in range(2)] for i,m in enumerate(p.METHODS)}))
        model=p.fit(rows)
        self.assertTrue(all(v>=0 for b in model.values() for v in b))
        out=p.assess(rows,model,p.baseline(rows))
        self.assertTrue(out['summary']['gate_pass'])
        self.assertEqual(out['summary']['exact_winners'],len(rows))


if __name__=='__main__':
    unittest.main()

import unittest
import temporal_v3a as t


class TemporalTests(unittest.TestCase):
    def test_counts(self):
        for n in (0,1,3,7):
            for burst in (False,True):
                self.assertAlmostEqual(t.observed(t.versions(n,burst)), n/7)
        self.assertNotEqual(t.versions(3,True),t.versions(3,False))

    def test_design(self):
        cal=t.design('calibration'); hold=t.design('holdout')
        self.assertEqual(len(cal),16); self.assertEqual(len(hold),16)
        self.assertFalse({r['seed'] for r in cal}&{r['seed'] for r in hold})
        self.assertTrue(all(t.observed(r['prefix'])==t.observed(r['stream']) for r in hold[:12]))
        self.assertTrue(all(t.observed(r['prefix'])!=t.observed(r['stream']) for r in hold[12:]))

    def test_invalidation_equivalence(self):
        c=t.design('calibration')[2]
        rows=[t.arm(c,m) for m in t.METHODS]
        self.assertTrue(all(r['results']==rows[0]['results'] for r in rows))
        self.assertEqual([r['builds'] for r in rows],[8,4,4,4])
        self.assertEqual(len({r['initial'] for r in rows[0]['results']}),4)

    def test_no_future_leak(self):
        c=t.design('holdout')[-1]
        self.assertEqual(t.features(c,True),t.features(dict(c,stream=t.versions(7,False)),True))

    def test_model(self):
        rows=[dict(config=c,methods={m:[dict(wall_seconds=(i+1)*sum(t.features(c,True)))] for i,m in enumerate(t.METHODS)}) for c in t.design('calibration')]
        for aware in (True,False):
            model=t.fit(rows,aware)
            self.assertEqual(t.choose(rows[0]['config'],model,aware)[0],'replay')
        with self.assertRaises(ValueError):
            t.choose(rows[0]['config'],{},True)


if __name__=='__main__':
    unittest.main()

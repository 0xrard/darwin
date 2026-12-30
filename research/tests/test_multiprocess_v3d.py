import unittest
import multiprocess_v3d as p


class MultiProcessTests(unittest.TestCase):
    def test_design(self):
        c,h=p.design('calibration'),p.design('holdout')
        self.assertEqual((len(c),len(h)),(8,8))
        self.assertFalse({r['seed'] for r in c}&{r['seed'] for r in h})
        self.assertEqual({r['workers'] for r in h},{2,3,4})

    def test_features(self):
        c=p.design('holdout')[0]; d=dict(c,workers=4)
        self.assertNotEqual(p.features(c,True),p.features(d,True))
        self.assertEqual(p.features(c,False),p.features(d,False))
        with self.assertRaises(ValueError): p.features(dict(c,workers=5),True)

    def test_abstain(self):
        v={m:dict(pss=10.,upper=12.,wall=i+1.) for i,m in enumerate(p.METHODS)}
        self.assertIsNone(p.choose(v,11.))
        self.assertEqual(p.choose(v,11.,False),'replay')
        self.assertEqual(p.choose(v,12.),'replay')

    def test_actual_three_workers(self):
        c=p.design('holdout')[1]
        a=p.arm(c,'shared'); b=p.arm(c,'fork')
        self.assertEqual(a['results'],b['results'])
        self.assertTrue(all(len(r)==3 for r in a['results'].values()))


if __name__=='__main__': unittest.main()

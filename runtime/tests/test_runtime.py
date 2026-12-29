import tempfile, unittest
from providers import LocalProvider
from darwin import run
from workload import length,cities

class RuntimeTests(unittest.TestCase):
    def test_fork_independence(self):
        with tempfile.TemporaryDirectory() as d:
            p=LocalProvider(d); m=p.start(1,20,42); genome={'temperature':1,'cooling':.99}
            state=p.advance(m,genome,100,5); pt=p.snapshot(m); a=p.fork(pt,m); b=p.fork(pt,m)
            self.assertEqual(p.read(a),state); self.assertEqual(p.read(b),state)
            p.advance(a,genome,50,6)
            self.assertEqual(p.read(a)['steps'],150); self.assertEqual(p.read(b),state); self.assertEqual(p.read(m),state)
            self.assertAlmostEqual(length(p.read(a)['best'],cities(1,20)),p.read(a)['best_cost'])
            for x in [m,a,b]: p.delete(x)
            p.release(pt); self.assertEqual(list(p.root.iterdir()),[])
    def test_budget_and_cleanup(self):
        for mode in ['random','mutation','inherit']:
            with tempfile.TemporaryDirectory() as d:
                p=LocalProvider(d); r=run(mode,4,4,3,30,20,2,p)
                self.assertEqual(r['evaluations'],360); self.assertEqual(r['branches'],2 if mode=='inherit' else 0)
                self.assertEqual(list(p.root.iterdir()),[])
                self.assertEqual(sorted(g['best_cost'] for g in r['history'])[::-1],[g['best_cost'] for g in r['history']])
    def test_reproducible(self):
        results=[]
        for _ in range(2):
            with tempfile.TemporaryDirectory() as d: results.append(run('inherit',7,4,3,30,20,2,LocalProvider(d))['best_cost'])
        self.assertEqual(*results)

if __name__=='__main__': unittest.main()

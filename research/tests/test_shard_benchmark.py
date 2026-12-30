import pickle
import unittest
from shard_benchmark import State, evaluate, compare, METHODS, POLICIES

class ShardTests(unittest.TestCase):
    def test_checkpoint_and_pending(self):
        s=State(42,100,20); sig=s.signature(); payload=s.checkpoint()
        self.assertEqual(len(s.pending),32)
        a=evaluate(s,'fifo',50); s.reset(payload)
        self.assertEqual(s.signature(),sig)
        self.assertEqual(a,evaluate(s,'fifo',50))

    def test_policy_results(self):
        s=State(42,100,20); results=[evaluate(pickle.loads(pickle.dumps(s)),p,80) for p in POLICIES]
        self.assertEqual(len({r['ledger'] for r in results}),1)
        self.assertTrue(all(r['hits']+r['misses']==80 for r in results))
        self.assertEqual(results[-1]['hits'],0)

    def test_real_ipc_and_cooperative_fork(self):
        r=compare(42,100,20,40,0); self.assertTrue(r['equivalent'])
        self.assertEqual(set(r['methods']),set(METHODS))
        self.assertEqual(r['methods']['replay']['index_builds'],6)
        for m in METHODS[1:]:
            self.assertEqual(r['methods'][m]['index_builds'],2)
            self.assertTrue(all(s['parent_unchanged'] for p in POLICIES for s in r['methods'][m]['scenarios'][p]['shards']))
        self.assertGreater(r['methods']['portable-checkpoint']['checkpoint_bytes'],r['methods']['shared-checkpoint']['checkpoint_bytes'])
        self.assertTrue(all(m['wall_seconds']>0 and m['cpu_seconds']>0 for m in r['methods'].values()))

import pickle
import unittest
from queue_lab import warm,scenario,compare,POLICIES

class QueueLabTests(unittest.TestCase):
    def test_checkpoint_and_determinism(self):
        a=warm(42,200); b=pickle.loads(pickle.dumps(a)); c=warm(42,200)
        self.assertEqual(a.signature(),b.signature()); self.assertEqual(a.signature(),c.signature())
        before=a.signature(); self.assertEqual(scenario(b,'deadline',90),scenario(c,'deadline',90)); self.assertEqual(a.signature(),before)
    def test_policies_share_arrivals(self):
        results=[scenario(warm(42,200),p,90) for p in POLICIES]
        self.assertEqual(len({x['arrivals'] for x in results}),1)
        self.assertGreater(len({x['final_digest'] for x in results}),1)
    def test_actual_child_fork_and_equivalence(self):
        r=compare(42,200,90)
        self.assertTrue(r['equivalent']); self.assertTrue(r['methods']['process-fork']['parent_unchanged'])
        self.assertEqual(r['methods']['replay']['warmup_ticks_executed'],600)
        self.assertEqual(r['methods']['process-fork']['warmup_ticks_executed'],200)

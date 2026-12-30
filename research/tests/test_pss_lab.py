import os
import unittest
import pss_lab as p


class PssTests(unittest.TestCase):
    def test_resident_memory_fields(self):
        r = p.sample([os.getpid()])
        self.assertGreater(r['Pss'], 0)
        self.assertLessEqual(r['Pss'], r['Rss'])
        self.assertEqual(r['processes'], 1)

    def test_undo_exact(self):
        index, data = p.build(42, 1)
        original = p.signature(index, data)
        log = []
        result = p.scenario(index, data, 42, 0, .5, log)
        self.assertNotEqual(original, result['digest'])
        self.assertEqual(result['pages'], len(log))
        for offset, old in log:
            data[offset:offset+p.PAGE] = old
        self.assertEqual(original, p.signature(index, data))

    def test_fork_isolation_and_equivalence(self):
        index, data = p.build(42, 1)
        original = p.signature(index, data)
        result, active = p.branch(index, data, 42, 1, .5)
        self.assertEqual(original, p.signature(index, data))
        self.assertEqual(active['processes'], 2)
        self.assertLessEqual(active['Pss'], active['Rss'])
        self.assertEqual(result, p.scenario(index, data, 42, 1, .5))

    def test_five_arms(self):
        rows = [p.arm(43, 1, .5, method) for method in p.METHODS]
        ref = [r['digest'] for r in rows[0]['results']]
        for row in rows:
            self.assertEqual(ref, [r['digest'] for r in row['results']])
            self.assertGreater(row['max_sampled_pss_kib'], 0)

    def test_ipc_payload(self):
        rows = p.ipc()
        self.assertEqual([r['bytes_each_way'] for r in rows], [64,4096,1048576])
        self.assertTrue(all(len(r['samples_seconds']) == 20 for r in rows))

if __name__ == '__main__':
    unittest.main()

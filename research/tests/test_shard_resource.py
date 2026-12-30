import os
import subprocess
import sys
import unittest
from shard_resource import METHODS, arm, descendants, measured, sample


class ShardResourceTests(unittest.TestCase):
    def test_sample(self):
        row = sample(os.getpid())
        self.assertIn(os.getpid(), row['pids'])
        self.assertGreater(row['Pss'], 0)
        self.assertLessEqual(row['Pss'], row['Rss'])

    def test_child_discovery(self):
        with subprocess.Popen([sys.executable, "-S", "-c", "import time; time.sleep(2)"]) as child:
            self.assertIn(child.pid, descendants(os.getpid()))
            child.terminate()

    def test_equivalence(self):
        rows = [arm(42, 100, 8, 20, m) for m in METHODS]
        for row in rows:
            self.assertEqual(rows[0]['results'], row['results'])
            self.assertGreaterEqual(row['cpu_seconds'], 0)
        self.assertGreater(rows[1]['checkpoint_bytes'], rows[2]['checkpoint_bytes'])
        self.assertEqual(rows[3]['checkpoint_bytes'], 0)

    def test_external_sampling(self):
        timing = measured(42, 1000, 32, 5000, 'fork', False)
        memory = measured(42, 1000, 32, 5000, 'fork', True)
        self.assertNotIn('samples', timing)
        self.assertGreater(memory['complete_samples'], 0)
        self.assertGreaterEqual(memory['max_processes'], 5)
        self.assertGreater(memory['max_sampled_pss_kib'], 0)
        self.assertEqual(timing['results'], memory['results'])


if __name__ == '__main__':
    unittest.main()

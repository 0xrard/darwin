import json, subprocess, sys, tempfile, unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))
from darwin import paired


class BenchmarkReportTests(unittest.TestCase):
    def test_paired_direction_is_explicit(self):
        rows = [{'mode': 'base', 'seed': s, 'best_cost': c} for s, c in [(0, 10.), (1, 10.), (2, 10.)]]
        rows += [{'mode': 'target', 'seed': s, 'best_cost': c} for s, c in [(0, 8.), (1, 10.), (2, 12.)]]
        r = paired(rows, [0, 1, 2], 'base', 'target')
        self.assertEqual((r['target'], r['base']), ('target', 'base'))
        self.assertEqual((r['wins'], r['ties'], r['losses']), (1, 1, 1))
        self.assertAlmostEqual(r['mean_absolute_improvement'], 0.0)
        self.assertIn('base_cost - target_cost', r['definition'])

    def test_cli_report_has_median_and_banner(self):
        with tempfile.TemporaryDirectory() as out:
            p = subprocess.run([sys.executable, str(RUNTIME / 'darwin.py'), 'benchmark', '--suite', 'legacy',
                                '--seeds', '3', '--generations', '2', '--steps', '20', '--output', out],
                               capture_output=True, text=True, check=True, timeout=120)
            self.assertIn('DARWIN local v0.3-experimental', p.stdout)
            self.assertNotIn('DARWIN v0.2 |', p.stdout)
            rep = json.loads((Path(out) / 'benchmark-tsp.json').read_text())
            for v in rep['summary'].values():
                self.assertIn('median_best_cost', v)
            for c in rep['comparisons'].values():
                self.assertIn('definition', c)


if __name__ == '__main__':
    unittest.main()

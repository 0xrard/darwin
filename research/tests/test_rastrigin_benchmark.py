import tempfile
import unittest
from unittest.mock import patch
from rastrigin_benchmark import MultiscaleRastrigin, MemoryProvider, compare
from darwin import run
from providers import LocalProvider
from workloads import Rastrigin


class RastriginResearchTests(unittest.TestCase):
    def test_evaluation_budget_and_bounds(self):
        w=MultiscaleRastrigin(); state=w.initialize(42,10,42)
        with patch.object(w,'objective',wraps=w.objective) as objective:
            result=w.advance(state,{'temperature':2.,'cooling':.99},100,123)
            self.assertEqual(objective.call_count,100)
        self.assertEqual(result['steps'],100)
        self.assertLessEqual(result['best_cost'],state['best_cost'])
        self.assertTrue(all(-5.12<=x<=5.12 for x in result['x']+result['best']))
        self.assertEqual(result,w.advance(state,{'temperature':2.,'cooling':.99},100,123))

    def test_model_matches_legacy_provider(self):
        with tempfile.TemporaryDirectory() as d:
            a=run('adaptive',42,4,3,30,8,1,LocalProvider(d,'rastrigin'),'rastrigin')
            provider=MemoryProvider(Rastrigin())
            b=run('adaptive',42,4,3,30,8,1,provider,'rastrigin')
            self.assertEqual(a['best_cost'],b['best_cost'])
            self.assertEqual([g['best_cost'] for g in a['history']],[g['best_cost'] for g in b['history']])
            self.assertEqual(a['evaluations'],b['evaluations'])
            self.assertFalse(provider.states); self.assertFalse(provider.points)

    def test_matched_budget(self):
        r=compare([7,11],size=8,generations=3,steps=20)
        self.assertEqual(len(r['runs']),10)
        self.assertTrue(all(x['evaluations']==240 and x['initial_evaluations']==4 for x in r['runs']))

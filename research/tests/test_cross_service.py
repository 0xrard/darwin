import unittest
from cross_service import Stack, arm


class CrossServiceTests(unittest.TestCase):
    def test_checkpoint_restores_all_services(self):
        with Stack() as stack:
            initial=stack.call('warm',(7,80))
            self.assertGreater(stack.call('capture'),0)
            changed=stack.call('scenario',(8,'priority'))
            self.assertEqual(changed['initial'],initial)
            self.assertNotEqual(changed['final']['digest'],initial['digest'])
            self.assertEqual(stack.call('restore'),initial)
            self.assertEqual(stack.call('scenario',(8,'priority')),changed)

    def test_replay_equivalence_and_policy_difference(self):
        a=arm(7,80,'reused-replay'); b=arm(7,80,'checkpoint')
        self.assertEqual(a['results'],b['results'])
        self.assertGreater(len({r['final']['digest'] for r in a['results'].values()}),1)


if __name__=='__main__': unittest.main()

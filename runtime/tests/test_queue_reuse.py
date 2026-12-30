"""Local guest HTTP and host control-flow tests; no VM provisioning."""
import json
import select
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from queue_lab import QueueState, scenario, POLICIES
from queue_virtax import execute, equivalent, guest_source, compare_state
from platform_sdk import Experiment


class LocalGuest:
    def __init__(self):
        self.processes = {}
        self.starts = 0
        self.resets = 0

    def fresh(self, seed, allow_reset=False):
        # Test-only bind/readiness instrumentation; no changes to guest state logic.
        source = guest_source().replace("host='0.0.0.0', port=8080", "host='127.0.0.1', port=0")
        source = source.replace('as server: server.serve_forever()', 'as server:\n        print(server.server_address[1], flush=True)\n        server.serve_forever()')
        cmd = [sys.executable, '-u', '-c', source, str(seed)]
        if allow_reset:
            cmd.append('reuse')
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.starts += 1
        machine = f'local-{self.starts}'
        self.processes[machine] = (proc, None)
        try:
            if not select.select([proc.stdout], [], [], 15)[0]:
                raise RuntimeError('local guest readiness timeout')
            port = int(proc.stdout.readline())
            self.processes[machine] = (proc, port)
            self.http(machine)
            return machine
        except BaseException:
            self.delete(machine)
            raise

    def http(self, machine, path='/state', data=None, timeout=5):
        _, port = self.processes[machine]
        if path == '/reset':
            self.resets += 1
        req = Request(f'http://127.0.0.1:{port}{path}', data=None if data is None else json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
        with urlopen(req, timeout=min(timeout, 5)) as response:
            return json.load(response)

    def delete(self, machine):
        proc, _ = self.processes.pop(machine)
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)
        proc.stdout.close()
        proc.stderr.close()

    def close(self):
        for machine in list(self.processes):
            self.delete(machine)


class ReusedReplayTests(unittest.TestCase):
    def test_reset_disabled_by_default(self):
        local = LocalGuest()
        self.addCleanup(local.close)
        m = local.fresh(42)
        warmed = local.http(m, '/warm', {'ticks': 30})
        with self.assertRaises(HTTPError) as err:
            local.http(m, '/reset', {})
        self.assertEqual(err.exception.code, 404)
        self.assertEqual(warmed, local.http(m))

    def test_reset_exact_genesis_and_identity(self):
        local = LocalGuest()
        self.addCleanup(local.close)
        m = local.fresh(42, allow_reset=True)
        initial = local.http(m)
        self.assertEqual(initial['digest'], QueueState(42).signature())
        warmed = local.http(m, '/warm', {'ticks': 50})
        local.http(m, '/scenario', {'policy': 'shortest', 'horizon': 30})
        with self.assertRaises(HTTPError):
            local.http(m, '/reset', {'seed': 43})
        self.assertEqual(local.http(m, '/reset', {}), initial)
        self.assertEqual(local.http(m, '/warm', {'ticks': 50}), warmed)

    def test_real_local_http_replay_equivalence(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(warmup=100, steps=60, cancel_file=str(Path(tmp) / 'cancel'))
            rows = {}
            for mode in ('replay', 'reused-replay'):
                local = LocalGuest()
                try:
                    row = {'history': []}
                    self.assertTrue(execute(local, args, mode, 42, row, lambda: None))
                    self.assertEqual(local.starts, 1 if mode == 'reused-replay' else 3)
                    self.assertEqual(local.resets, 2 if mode == 'reused-replay' else 0)
                    self.assertFalse(local.processes)
                    self.assertEqual(row['warmup_ticks_executed'], 300)
                    rows[mode] = row
                finally:
                    local.close()
            reused = rows['reused-replay']
            self.assertEqual(len({r['machine'] for r in reused['history']}), 1)
            self.assertEqual(len({(r['source']['token'], r['source']['pid']) for r in reused['history']}), 1)
            for policy, a, b in zip(POLICIES, rows['replay']['history'], reused['history']):
                self.assertEqual(a['policy'], policy)
                self.assertEqual(compare_state(a['source']), compare_state(b['source']))
                self.assertEqual(compare_state(a['final']), compare_state(b['final']))
                self.assertEqual(a['result'], b['result'])
                expected = QueueState(42)
                for _ in range(100):
                    expected.step()
                self.assertEqual(b['result'], scenario(expected, policy, 60))
            # Equivalence checker: a modeled reference only, not a VM fork test.
            rows['vm-fork'] = rows['replay']
            self.assertTrue(equivalent(rows))
            reused['history'][0]['result']['pending'] += 1
            self.assertFalse(equivalent(rows))

    def test_cancel_before_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            cancel = Path(tmp) / 'cancel'
            cancel.touch()
            local = LocalGuest()
            self.addCleanup(local.close)
            args = SimpleNamespace(warmup=100, steps=60, cancel_file=str(cancel))
            self.assertFalse(execute(local, args, 'reused-replay', 42, {'history': []}, lambda: None))
            self.assertEqual(local.starts, 0)

    def test_sdk_opt_in_budget(self):
        cfg = dict(network='net_test', workload='queue-recovery', generations=1, warmup=100, steps=60, max_forks=3)
        legacy = Experiment(**cfg, mode='queue-compare', max_evaluations=480)
        self.assertNotIn('--include-reused', legacy.command('out', 'cancel'))
        with self.assertRaises(ValueError):
            Experiment(**cfg, mode='queue-reuse-compare', max_evaluations=1239)
        new = Experiment(**cfg, mode='queue-reuse-compare', max_evaluations=1240)
        self.assertIn('--include-reused', new.command('out', 'cancel'))


if __name__ == '__main__':
    unittest.main()

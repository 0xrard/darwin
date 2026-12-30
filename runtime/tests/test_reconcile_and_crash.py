import fcntl
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from durable_io import write
from platform_runtime import ROOT, Store, read
from platform_sdk import Experiment
from virtax_run import VX


def _install_fake_vx(bin_dir: Path, body: str) -> Path:
    script = bin_dir / 'vx'
    script.write_text('#!' + sys.executable + '\n' + body)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def _snapshot_tree(root: Path) -> dict:
    snap = {}
    for p in sorted(root.rglob('*')):
        rel = str(p.relative_to(root))
        if p.is_symlink():
            snap[rel] = ('symlink', os.readlink(p))
        elif p.is_dir():
            snap[rel] = ('dir', None)
        else:
            snap[rel] = ('file', p.read_bytes())
    return snap


class CrashPathAndReconcileTests(unittest.TestCase):
    def test_real_subprocess_timeout_during_vx_create_persists_pending_and_cleans_prior_resources(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            bin_dir = base / 'bin'
            bin_dir.mkdir()
            journal_dir = base / 'journal'
            calls_log = base / 'vx-calls.log'
            _install_fake_vx(
                bin_dir,
                f'''import sys, time
with open({str(calls_log)!r}, 'a') as f:
    f.write(' '.join(sys.argv[1:]) + '\\n')
args = sys.argv[1:]
if args[:2] == ['disk', 'from-image']:
    print('ID: dsk_created1')
elif args[:2] == ['machine', 'create']:
    time.sleep(2.0)
elif args[:2] == ['disk', 'remove']:
    print('removed', args[2])
else:
    sys.exit(2)
''',
            )
            env_path = str(bin_dir) + os.pathsep + os.environ.get('PATH', '')
            with patch.dict(os.environ, {'PATH': env_path}):
                vx = VX('net_test', journal_dir, timeout=0.25)
                vx.remove = {'machine': 'remove', 'disk': 'remove', 'point': 'remove'}
                disk_id, _ = vx.create('disks', 'dsk', ('disk', 'from-image', 'img', '--name', 'boot-1'), 'boot-1')
                self.assertEqual(disk_id, 'dsk_created1')
                with self.assertRaisesRegex(RuntimeError, 'timed out.*' + vx.prefix):
                    vx.create('machines', 'mch', ('machine', 'create', '--name', 'vm-pending'), 'vm-pending')

                row = read(journal_dir / 'resources.json')
                self.assertEqual(row['pending'], {'kind': 'machines', 'name': 'vm-pending'})
                self.assertIn('dsk_created1', row['resources']['disks'])
                self.assertTrue(any(ev.get('op') == 'machine create' and ev.get('timeout') for ev in row['events']))

                # Cleanup removes already-tracked disk while retaining unconfirmed pending create.
                errors = vx.cleanup()
                self.assertEqual(errors, [])
                after = read(journal_dir / 'resources.json')
                self.assertEqual(after['resources']['disks'], {})
                self.assertEqual(after['pending'], {'kind': 'machines', 'name': 'vm-pending'})
                self.assertIn('disk remove dsk_created1', calls_log.read_text())

    def test_vx_create_parse_failure_retains_pending_in_journal(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            bin_dir = base / 'bin'
            bin_dir.mkdir()
            journal_dir = base / 'journal'
            _install_fake_vx(bin_dir, "print('ok without id line')\n")
            env_path = str(bin_dir) + os.pathsep + os.environ.get('PATH', '')
            with patch.dict(os.environ, {'PATH': env_path}):
                vx = VX('net_test', journal_dir, timeout=2.0)
                with self.assertRaisesRegex(RuntimeError, 'Cannot parse mch ID'):
                    vx.create('machines', 'mch', ('machine', 'create', '--name', 'vm-truncated'), 'vm-truncated')
            row = read(journal_dir / 'resources.json')
            self.assertEqual(row['pending'], {'kind': 'machines', 'name': 'vm-truncated'})
            self.assertEqual(row['resources']['machines'], {})

    def test_vx_cleanup_partial_failure_retains_failed_and_removes_others(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            bin_dir = base / 'bin'
            bin_dir.mkdir()
            journal_dir = base / 'journal'
            _install_fake_vx(
                bin_dir,
                '''import sys
args = sys.argv[1:]
if args[:3] == ['machine', 'stop', 'mch_stuck']:
    print('busy', file=sys.stderr)
    sys.exit(1)
if args[:3] == ['disk', 'remove', 'dsk_attached']:
    print('disk in use by mch_stuck', file=sys.stderr)
    sys.exit(1)
print('ok', ' '.join(args))
''',
            )
            env_path = str(bin_dir) + os.pathsep + os.environ.get('PATH', '')
            with patch.dict(os.environ, {'PATH': env_path}):
                vx = VX('net_test', journal_dir, timeout=2.0)
                vx.remove = {'machine': 'remove', 'disk': 'remove', 'point': 'remove'}
                vx.resources['machines']['mch_stuck'] = {'name': 'm-stuck', 'disk': 'dsk_attached'}
                vx.resources['disks']['dsk_attached'] = {'name': 'd-attached'}
                vx.resources['disks']['dsk_free'] = {'name': 'd-free'}
                vx.resources['points']['pnt_ok'] = {'name': 'p-ok'}
                vx.save()
                errors = vx.cleanup()
            self.assertEqual(len(errors), 2)
            self.assertTrue(any('machine stop' in e for e in errors))
            self.assertTrue(any('disk remove' in e for e in errors))
            row = read(journal_dir / 'resources.json')
            self.assertIn('mch_stuck', row['resources']['machines'])
            self.assertIn('dsk_attached', row['resources']['disks'])
            self.assertEqual(row['resources']['points'], {})
            self.assertNotIn('dsk_free', row['resources']['disks'])

    def test_reconcile_cli_reports_pending_and_tracked_without_modifying_store(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(d)
            clean_id = 'job-aaaa00000001'
            dirty_id = 'job-bbbb00000002'
            for jid, status in ((clean_id, 'completed'), (dirty_id, 'cleanup_required')):
                p = store.root / jid
                p.mkdir(mode=0o700)
                write(p / 'job.json', {
                    'id': jid,
                    'status': status,
                    'created': 1.0,
                    'config': Experiment('net_test').to_dict(),
                })

            jdir = store.root / dirty_id / 'engine' / 'run-1234' / '42-cost' / 'resources'
            jdir.mkdir(parents=True, mode=0o700)
            write(jdir / 'resources.json', {
                'prefix': 'darwin04-abc1234567',
                'resources': {
                    'machines': {},
                    'disks': {'dsk_orphan1': {'name': 'darwin04-abc1234567-boot'}},
                    'points': {'pnt_orphan2': {'name': 'darwin04-abc1234567-point'}},
                },
                'pending': {'kind': 'machines', 'name': 'darwin04-abc1234567-vm1'},
                'events': [{'op': 'machine create', 'seconds': 180.0, 'timeout': True}],
            })
            write(store.root / dirty_id / 'engine' / 'run-1234' / 'report.json', {
                'status': 'failed',
                'runs': [{
                    'mode': 'cost',
                    'seed': 42,
                    'status': 'failed',
                    'history': [],
                    'cleanup_errors': ['vx disk remove failed'],
                    'pending': {'kind': 'machines', 'name': 'darwin04-abc1234567-vm1'},
                    'remaining_resources': {'machines': {}, 'disks': {'dsk_orphan1': {'name': 'x'}}, 'points': {}},
                }],
            })

            before = _snapshot_tree(store.root)

            out_store = subprocess.run(
                [sys.executable, str(ROOT / 'darwinctl.py'), '--store', str(store.root), 'reconcile'],
                capture_output=True, text=True, check=True, timeout=30,
            )
            plan = json.loads(out_store.stdout)
            self.assertEqual(plan['mode'], 'read-only')
            self.assertEqual(plan['total_jobs'], 2)
            self.assertEqual(plan['unresolved_jobs'], 1)
            self.assertEqual(plan['blocking_job_ids'], [dirty_id])
            self.assertEqual([j['job_id'] for j in plan['jobs']], [dirty_id])

            out_all = subprocess.run(
                [sys.executable, str(ROOT / 'darwinctl.py'), '--store', str(store.root), 'reconcile', '--all'],
                capture_output=True, text=True, check=True, timeout=30,
            )
            self.assertEqual(len(json.loads(out_all.stdout)['jobs']), 2)

            out_one = subprocess.run(
                [sys.executable, str(ROOT / 'darwinctl.py'), '--store', str(store.root), 'reconcile', dirty_id],
                capture_output=True, text=True, check=True, timeout=30,
            )
            one = json.loads(out_one.stdout)
            self.assertTrue(one['needs_reconciliation'])
            self.assertTrue(one['blocks_new_jobs'])
            self.assertIn('vx disk get dsk_orphan1', one['inspect_commands'])
            self.assertIn('vx point get pnt_orphan2', one['inspect_commands'])
            self.assertIn('vx machine list', one['inspect_commands'])
            self.assertEqual(one['pending_checks'][0]['name'], 'darwin04-abc1234567-vm1')
            self.assertEqual(len(one['journals'][0]['timed_out_ops']), 1)
            self.assertEqual(len(one['report_cleanup_errors']), 1)
            self.assertIn('Never delete resources solely by darwin04- prefix', one['policy_notice'])

            # Strictly read-only: no files created (not even active.lock) or altered.
            self.assertEqual(_snapshot_tree(store.root), before)

    def test_reconcile_detects_dead_runner_without_mutating_job_json_and_respects_active_lock(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(d)
            jid = 'job-cccc00000003'
            p = store.root / jid
            p.mkdir(mode=0o700)
            write(p / 'job.json', {
                'id': jid,
                'status': 'running',
                'created': 1.0,
                'config': Experiment('net_test').to_dict(),
            })
            before = _snapshot_tree(store.root)

            dead_plan = store.reconcile(jid)
            self.assertEqual(dead_plan['status'], 'running')
            self.assertEqual(dead_plan['effective_status'], 'interrupted')
            self.assertFalse(dead_plan['active_runner'])
            self.assertTrue(dead_plan['blocks_new_jobs'])
            self.assertTrue(dead_plan['needs_reconciliation'])
            # Must not touch job.json or create active.lock.
            self.assertEqual(_snapshot_tree(store.root), before)

            # Now hold active.lock as a live runner would.
            with open(store.root / 'active.lock', 'a+') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                live_plan = store.reconcile(jid)
                self.assertTrue(live_plan['active_runner'])
                self.assertEqual(live_plan['effective_status'], 'running')
                self.assertTrue(live_plan['blocks_new_jobs'])
                self.assertFalse(live_plan['needs_reconciliation'])

    def test_reconcile_handles_corrupt_entries_and_unknown_job_id(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(d)
            bad_meta = store.root / 'job-dddd00000004'
            bad_meta.mkdir(mode=0o700)
            (bad_meta / 'job.json').write_text('{broken')

            bad_journal = store.root / 'job-eeee00000005'
            bad_journal.mkdir(mode=0o700)
            write(bad_journal / 'job.json', {
                'id': bad_journal.name,
                'status': 'failed',
                'created': 1.0,
                'config': Experiment('net_test').to_dict(),
            })
            jdir = bad_journal / 'engine' / 'run-1' / '42-cost' / 'resources'
            jdir.mkdir(parents=True, mode=0o700)
            (jdir / 'resources.json').write_text('not json')

            before = _snapshot_tree(store.root)
            plan = store.reconcile()
            self.assertEqual(plan['unresolved_jobs'], 2)
            by_id = {j['job_id']: j for j in plan['jobs']}
            self.assertEqual(by_id[bad_meta.name]['status'], 'corrupt')
            self.assertTrue(by_id[bad_meta.name]['blocks_new_jobs'])
            self.assertTrue(by_id[bad_journal.name]['needs_reconciliation'])
            self.assertTrue(by_id[bad_journal.name]['errors'])
            self.assertEqual(_snapshot_tree(store.root), before)

            miss = subprocess.run(
                [sys.executable, str(ROOT / 'darwinctl.py'), '--store', str(store.root), 'reconcile', 'job-000000000000'],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(miss.returncode, 1)
            self.assertIn('unknown job', miss.stderr)

    def test_worker_pending_journal_marks_cleanup_required_blocks_start_and_reconciles(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            store = Store(base / 'store')
            fake_engine = base / 'fake_engine.py'
            fake_engine.write_text(f'''import sys
from pathlib import Path
sys.path.insert(0, {str(ROOT)!r})
from durable_io import write
out = Path(sys.argv[sys.argv.index('--output') + 1])
jdir = out / 'run-crash1' / '42-cost' / 'resources'
jdir.mkdir(parents=True, exist_ok=True)
write(jdir / 'resources.json', {{
    'prefix': 'darwin04-crash12345',
    'resources': {{'machines': {{}}, 'disks': {{'dsk_leaked': {{'name': 'darwin04-crash12345-boot'}}}}, 'points': {{}}}},
    'pending': {{'kind': 'machines', 'name': 'darwin04-crash12345-vm'}},
    'events': [{{'op': 'machine create', 'seconds': 180.0, 'timeout': True}}],
}})
sys.exit(1)
''')
            jid = 'job-ffff00000006'
            jpath = store.root / jid
            jpath.mkdir(mode=0o700)
            write(jpath / 'job.json', {
                'id': jid,
                'status': 'queued',
                'created': 1.0,
                'config': Experiment('net_test').to_dict(),
            })
            # Run platform_runtime.worker with a fake engine inside a real subprocess holding active.lock.
            runner = f'''import fcntl
from pathlib import Path
import platform_runtime as pr
pr.WORKLOADS['multi-tsp'] = dict(pr.WORKLOADS['multi-tsp'], engine={str(fake_engine)!r})
lock = open({str(store.root / 'active.lock')!r}, 'a+')
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
try:
    pr.worker(Path({str(jpath)!r}), lock.fileno())
finally:
    lock.close()
'''
            subprocess.run([sys.executable, '-c', runner], cwd=ROOT, check=True, timeout=15)
            self.assertEqual(store.status(jid)['status'], 'cleanup_required')
            with self.assertRaisesRegex(RuntimeError, 'unresolved prior job: ' + jid):
                store.start(Experiment('net_test'))
            rec = store.reconcile(jid)
            self.assertTrue(rec['needs_reconciliation'])
            self.assertIn('vx disk get dsk_leaked', rec['inspect_commands'])
            self.assertIn('vx machine list', rec['inspect_commands'])
            self.assertEqual(rec['pending_checks'][0]['name'], 'darwin04-crash12345-vm')


if __name__ == '__main__':
    unittest.main()

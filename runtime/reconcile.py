"""Read-only reconciliation planner for DARWIN job stores and Virtax journals.

Never modifies store metadata, never deletes files, and never invokes the vx CLI.
"""
import fcntl
import os
import re

KIND_TO_CLI = {'machines': 'machine', 'disks': 'disk', 'points': 'point'}
SAFE_REMOVAL_ORDER = [
    'machines: stop with --force --wait, then remove',
    'points: remove after confirming no pending restores depend on them',
    'disks: remove after dependent machines and points are removed',
]
POLICY_NOTICE = (
    'Read-only reconciliation plan. No Virtax commands were executed and no store '
    'files were modified. Never delete resources solely by darwin04- prefix; verify '
    'exact IDs, pending operation names, and dependencies on the target cluster first.'
)


def lock_is_active(store_root):
    """Check whether active.lock is exclusively held without creating or writing files."""
    lock_path = store_root / 'active.lock'
    if not lock_path.exists():
        return False
    fd = os.open(lock_path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def _singular(kind):
    return KIND_TO_CLI.get(kind, kind[:-1] if kind.endswith('s') else kind)


def _add_unique(items, value):
    if value not in items:
        items.append(value)


def reconcile_job(store, job_id):
    """Build a strictly read-only reconciliation plan for one recognized job."""
    from platform_runtime import StoreDataError, metadata, read

    p = store.folder(job_id)
    active_lock = lock_is_active(store.root)
    errors = []
    notes = []
    journals = []
    inspect_commands = []
    pending_checks = []
    cleanup_errors = []
    report_pending = []
    report_remaining = []

    try:
        meta = metadata(p)
    except StoreDataError as exc:
        return {
            'mode': 'read-only',
            'job_id': job_id,
            'status': 'corrupt',
            'effective_status': 'corrupt',
            'active_runner': False,
            'blocks_new_jobs': True,
            'needs_reconciliation': True,
            'network': None,
            'workload': None,
            'errors': [str(exc)],
            'notes': ['Job metadata is missing or unreadable; fail closed and inspect job directory manually.'],
            'journals': [],
            'pending_checks': [],
            'report_cleanup_errors': [],
            'report_pending': [],
            'report_remaining_resources': [],
            'inspect_commands': [],
            'safe_removal_order': list(SAFE_REMOVAL_ORDER),
            'policy_notice': POLICY_NOTICE,
        }

    status = meta['status']
    active_runner = status in ('queued', 'running') and active_lock
    if status in ('queued', 'running') and not active_lock:
        effective_status = 'interrupted'
        notes.append(
            'job.json still reports ' + status + ' while active.lock is free; runner appears '
            'terminated (job.json was not modified by read-only reconcile).'
        )
    else:
        effective_status = status
        if active_runner:
            notes.append('Job is currently active; wait for completion or cancel before reconciling.')

    config = meta.get('config') if isinstance(meta.get('config'), dict) else {}

    for jpath in sorted((p / 'engine').glob('run-*/*/resources/resources.json')):
        rel = str(jpath.relative_to(p))
        try:
            if jpath.is_symlink():
                raise StoreDataError('symlink resource journal: ' + rel)
            row = read(jpath)
            if not isinstance(row, dict) or not isinstance(row.get('resources'), dict) or 'pending' not in row:
                raise StoreDataError('invalid resource journal: ' + rel)
        except StoreDataError as exc:
            errors.append(str(exc))
            continue

        prefix = row.get('prefix')
        pending = row.get('pending')
        tracked = {}
        for kind in ('machines', 'points', 'disks'):
            bucket = row['resources'].get(kind)
            if isinstance(bucket, dict) and bucket:
                tracked[kind] = dict(bucket)
                for ident in sorted(bucket):
                    _add_unique(inspect_commands, f'vx {_singular(kind)} get {ident}')
        for kind, bucket in row['resources'].items():
            if kind not in ('machines', 'points', 'disks') and isinstance(bucket, dict) and bucket:
                tracked[kind] = dict(bucket)

        if isinstance(pending, dict) and pending.get('kind') and pending.get('name'):
            cmd = f"vx {_singular(pending['kind'])} list"
            _add_unique(inspect_commands, cmd)
            pending_checks.append({
                'source': rel,
                'prefix': prefix,
                'kind': pending['kind'],
                'name': pending['name'],
                'command': cmd,
                'note': 'A timed-out or interrupted create may have completed on the cluster; match this exact name and verify ownership before removal.',
            })

        timed_out_ops = [
            ev for ev in row.get('events', [])
            if isinstance(ev, dict) and ev.get('timeout')
        ]
        journals.append({
            'journal': rel,
            'prefix': prefix,
            'pending': pending,
            'tracked_resources': tracked,
            'timed_out_ops': timed_out_ops,
            'dirty': bool(pending) or bool(tracked),
        })

    try:
        report = store.report(job_id)
    except StoreDataError as exc:
        errors.append(str(exc))
        report = None

    for run in (report or {}).get('runs', []):
        if not isinstance(run, dict):
            continue
        run_tag = {'mode': run.get('mode'), 'seed': run.get('seed')}
        if run.get('cleanup_errors'):
            cleanup_errors.append({**run_tag, 'errors': list(run['cleanup_errors'])})
        if run.get('pending'):
            report_pending.append({**run_tag, 'pending': run['pending']})
            if isinstance(run['pending'], dict) and run['pending'].get('kind') and run['pending'].get('name'):
                cmd = f"vx {_singular(run['pending']['kind'])} list"
                _add_unique(inspect_commands, cmd)
        rem = run.get('remaining_resources')
        if isinstance(rem, dict):
            non_empty = {k: dict(v) for k, v in rem.items() if isinstance(v, dict) and v}
            if non_empty:
                report_remaining.append({**run_tag, 'resources': non_empty})
                for kind in ('machines', 'points', 'disks'):
                    for ident in sorted(non_empty.get(kind, {})):
                        _add_unique(inspect_commands, f'vx {_singular(kind)} get {ident}')

    if effective_status == 'interrupted' and not journals:
        notes.append(
            'No resource journals found yet; inspect engine.log and runner.log and verify '
            'cluster listings before manually archiving this job.'
        )

    blocks_new_jobs = effective_status in ('queued', 'running', 'interrupted', 'cleanup_required', 'corrupt')
    dirty = (
        bool(errors)
        or any(j['dirty'] for j in journals)
        or bool(cleanup_errors)
        or bool(report_pending)
        or bool(report_remaining)
    )
    needs_reconciliation = (not active_runner) and (
        effective_status in ('interrupted', 'cleanup_required', 'corrupt') or dirty
    )

    return {
        'mode': 'read-only',
        'job_id': job_id,
        'status': status,
        'effective_status': effective_status,
        'active_runner': active_runner,
        'blocks_new_jobs': blocks_new_jobs,
        'needs_reconciliation': needs_reconciliation,
        'network': config.get('network'),
        'workload': config.get('workload'),
        'errors': errors,
        'notes': notes,
        'journals': journals,
        'pending_checks': pending_checks,
        'report_cleanup_errors': cleanup_errors,
        'report_pending': report_pending,
        'report_remaining_resources': report_remaining,
        'inspect_commands': inspect_commands,
        'safe_removal_order': list(SAFE_REMOVAL_ORDER),
        'policy_notice': POLICY_NOTICE,
    }


def reconcile_store(store, include_clean=False):
    """Build a strictly read-only reconciliation plan across all jobs in a store."""
    all_plans = []
    for p in sorted(store.root.glob('job-*'), reverse=True):
        if not re.fullmatch(r'job-[0-9a-f]{12}', p.name):
            continue
        if p.is_symlink() or not p.is_dir():
            all_plans.append({
                'mode': 'read-only',
                'job_id': p.name,
                'status': 'corrupt',
                'effective_status': 'corrupt',
                'active_runner': False,
                'blocks_new_jobs': True,
                'needs_reconciliation': True,
                'network': None,
                'workload': None,
                'errors': ['invalid job directory: ' + p.name],
                'notes': ['Recognized job entry is not a private directory; inspect store manually.'],
                'journals': [],
                'pending_checks': [],
                'report_cleanup_errors': [],
                'report_pending': [],
                'report_remaining_resources': [],
                'inspect_commands': [],
                'safe_removal_order': list(SAFE_REMOVAL_ORDER),
                'policy_notice': POLICY_NOTICE,
            })
            continue
        all_plans.append(reconcile_job(store, p.name))

    selected = (
        all_plans
        if include_clean
        else [r for r in all_plans if r['needs_reconciliation'] or r['active_runner']]
    )
    return {
        'mode': 'read-only',
        'store': str(store.root),
        'lock_active': lock_is_active(store.root),
        'total_jobs': len(all_plans),
        'unresolved_jobs': sum(1 for r in all_plans if r['needs_reconciliation']),
        'blocking_job_ids': [r['job_id'] for r in all_plans if r['blocks_new_jobs']],
        'jobs': selected,
        'safe_removal_order': list(SAFE_REMOVAL_ORDER),
        'policy_notice': POLICY_NOTICE,
    }

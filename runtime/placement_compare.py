"""Real Virtax matched placement comparison; run through managed darwinctl only."""
import argparse
import json
import random
import re
import time
import uuid
from pathlib import Path
from virtax_run import VX, ROOT, IMAGE

METHODS = ('replay', 'reused-replay', 'app-checkpoint', 'vm-fork')
POLICIES = (.15, .65, 1.)


def guest_source():
    return (ROOT/'state_guest.py').read_text().split('\ndef serve():', 1)[0] + '\n' + (ROOT/'placement_compare_guest.py').read_text()


class PlacementVX(VX):
    def fresh(self, size, seed, mode):
        name = self.prefix+'-'+uuid.uuid4().hex[:8]
        disk, _ = self.create('disks', 'dsk', ('disk', 'from-image', IMAGE, '--name', name+'-boot'), name+'-boot')
        self.cmd('disk', 'wait', disk)
        return self.machine(name, disk, ('--cpus', '1', '--memory', '1G'), ('python', '-u', '-c', guest_source(), str(size), str(seed), mode))


def logical(s):
    return {k:s[k] for k in ('steps', 'best_cost', 'digest', 'state_bytes')}


def identity(s):
    return s['token'], s['pid']


def execute(vx, a, mode, seed, row, save):
    start = time.monotonic(); parent = point = reusable = genesis = reference = None
    warmups = forks = 0; phases = []
    if mode not in METHODS: raise ValueError('unknown mode')

    def cancelled(): return Path(a.cancel_file).exists()

    def warm(machine):
        nonlocal warmups
        before = vx.http(machine)
        if before['steps'] != 0 or before['state_bytes'] != 0: raise RuntimeError('not genesis')
        t = time.monotonic(); result = vx.http(machine, '/warm', {'units':a.warmup}, timeout=120)
        phases.append(time.monotonic()-t); warmups += 1
        if identity(before) != identity(result) or result['steps'] != a.warmup*1000 or result['state_bytes'] != a.size*1048576: raise RuntimeError('invalid warm state')
        return result

    if cancelled(): return False
    if mode in ('app-checkpoint', 'vm-fork'):
        parent = vx.fresh(a.size, seed, mode); reference = warm(parent)
        t = time.monotonic()
        if mode == 'vm-fork': point = vx.capture(parent)
        else:
            captured = vx.http(parent, '/capture', {}, timeout=120)
            if captured['state'] != reference or captured['payload_bytes'] != a.size*1048576: raise RuntimeError('capture mismatch')
            row['checkpoint_payload_bytes'] = captured['payload_bytes']
        row.update(capture_seconds=time.monotonic()-t, source=reference); save()
    for i, bias in enumerate(POLICIES):
        if cancelled(): return False
        t = time.monotonic(); reset_seconds = restore_seconds = 0.
        if mode == 'vm-fork':
            machine = vx.fork(point); forks += 1; initial = vx.http(machine)
            if initial != reference: raise RuntimeError('inheritance mismatch')
        elif mode == 'app-checkpoint':
            machine = parent
            if i:
                rt = time.monotonic(); initial = vx.http(machine, '/restore', {}, timeout=120); restore_seconds = time.monotonic()-rt
            else: initial = vx.http(machine)
            if initial != reference: raise RuntimeError('checkpoint restoration mismatch')
        else:
            if mode == 'reused-replay':
                if reusable is None:
                    reusable = vx.fresh(a.size, seed, mode); genesis = vx.http(reusable)
                else:
                    rt = time.monotonic(); reset = vx.http(reusable, '/reset', {}, timeout=120); reset_seconds = time.monotonic()-rt
                    if reset != genesis: raise RuntimeError('reset mismatch')
                machine = reusable
            else: machine = vx.fresh(a.size, seed, mode)
            initial = warm(machine)
            if reusable is not None and identity(initial) != identity(genesis): raise RuntimeError('reused identity mismatch')
            if reference is None: reference = initial
            if logical(initial) != logical(reference): raise RuntimeError('replay mismatch')
        r = dict(generation=i+1, policy=i, bias=bias, machine=machine, source=initial, ready_seconds=time.monotonic()-t, reset_seconds=reset_seconds, restore_seconds=restore_seconds, status='started')
        row['history'].append(r); save()
        t = time.monotonic(); final = vx.http(machine, '/scenario', {'units':a.steps, 'policy':i}, timeout=120)
        if identity(initial) != identity(final) or final['steps'] != initial['steps']+a.steps*1000 or final['state_bytes'] != initial['state_bytes']: raise RuntimeError('scenario mismatch')
        unchanged = vx.http(parent) == reference if mode == 'vm-fork' else None
        if mode == 'vm-fork' and not unchanged: raise RuntimeError('parent changed')
        r.update(final=final, parent_unchanged=unchanged, exact_inheritance=True if mode == 'vm-fork' else None, scenario_seconds=time.monotonic()-t, status='completed'); save()
        if mode in ('replay', 'vm-fork'): vx.delete(machine)
    if reusable is not None: vx.delete(reusable)
    if parent is not None: vx.delete(parent)
    if point is not None: vx.remove_resource('point', point)
    row.update(initial=reference, warmup_seconds=phases, warmup_operations=warmups*a.warmup*1000, scenario_operations=len(POLICIES)*a.steps*1000, forks=forks, fresh_machines=3 if mode=='replay' else 1, selected_policy=min(row['history'], key=lambda r:(r['final']['best_cost'],r['policy']))['policy'], completed_rounds=len(POLICIES), seconds=time.monotonic()-start)
    return True


def equivalent(rows):
    if set(rows) != set(METHODS): return False
    ref = rows['replay']
    for row in rows.values():
        if len(row['history']) != 3 or logical(row['initial']) != logical(ref['initial']): return False
        for x, y in zip(ref['history'], row['history']):
            if x['policy'] != y['policy'] or logical(x['source']) != logical(y['source']) or logical(x['final']) != logical(y['final']): return False
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--network', required=True); p.add_argument('--seeds', type=int, nargs='+', required=True)
    p.add_argument('--size', type=int, required=True); p.add_argument('--warmup', type=int, required=True); p.add_argument('--steps', type=int, required=True)
    p.add_argument('--output', required=True); p.add_argument('--cancel-file', required=True); p.add_argument('--confirm', action='store_true'); a = p.parse_args()
    if not a.confirm or not re.fullmatch(r'net_[a-zA-Z0-9]+', a.network) or not (1<=len(a.seeds)<=5 and len(set(a.seeds))==len(a.seeds) and all(0<=s<1000000 for s in a.seeds) and 4<=a.size<=64 and 1<=a.warmup<=2000 and 1<=a.steps<=20): p.error('invalid parameters or missing --confirm')
    folder = Path(a.output)/('run-'+uuid.uuid4().hex[:10]); folder.mkdir(parents=True)
    report = dict(version='placement-compare-v1', workload='placement-recovery', environment='Virtax host; topology not automatically detected', settings=vars(a), policies=POLICIES, runs=[], pairs=[], status='started')
    def save():
        target=folder/'report.json'; tmp=target.with_suffix('.tmp'); tmp.write_text(json.dumps(report, indent=2, allow_nan=False)); tmp.replace(target)
    save()
    for seed in a.seeds:
        modes=list(METHODS); random.Random(seed+a.size+a.warmup).shuffle(modes); rows={}
        for mode in modes:
            if Path(a.cancel_file).exists(): report['status']='cancelled'; save(); return
            vx=PlacementVX(a.network, folder/f'{seed}-{mode}'/'resources', timeout=240)
            row=dict(mode=mode, seed=seed, history=[], status='failed'); report['runs'].append(row); save()
            try:
                vx.preflight(); row['status']='completed' if execute(vx,a,mode,seed,row,save) else 'cancelled'
            except Exception as exc: row['error']=str(exc)
            finally: row.update(cleanup_errors=vx.cleanup(), remaining_resources=vx.resources, pending=vx.pending); save()
            if row['status']=='failed' or row['cleanup_errors'] or row['pending'] or any(vx.resources.values()): report['status']='failed'; save(); raise SystemExit(1)
            if row['status']=='cancelled': report['status']='cancelled'; save(); return
            rows[mode]=row
        same=equivalent(rows); report['pairs'].append(dict(seed=seed, mode_order=modes, equivalent=same)); save()
        if not same: report['status']='failed'; save(); raise SystemExit(1)
    report['status']='completed'; save(); print('Completed:',folder/'report.json',flush=True)


if __name__ == '__main__': main()

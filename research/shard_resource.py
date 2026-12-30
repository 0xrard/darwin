"""Two-shard local search resource measurement; no VM or cloud operations."""
import argparse
import json
import multiprocessing as mp
import os
import pickle
import random
import subprocess
import sys
import time
from pathlib import Path
from shard_benchmark import State, evaluate, branch, receive, dispose, cpu_seconds

METHODS = ('replay', 'portable', 'shared', 'fork')
POLICIES = ('fifo', 'lru', 'no-cache')
VERSION = 'shard-resource-v2'


def worker(conn, seed, docs, warm, method):
    try:
        base = payload = initial = None
        if method != 'replay':
            base = State(seed, docs, warm)
            initial = base.signature()
            if method == 'portable':
                payload = pickle.dumps(base, protocol=5)
                base = None  # do not retain a redundant full source copy
            elif method == 'shared':
                payload = base.checkpoint()
        conn.send({'initial': initial, 'checkpoint_bytes': len(payload or b'')})
        while True:
            cmd = conn.recv()
            if cmd is None:
                break
            policy, steps = cmd
            if method == 'replay':
                row = evaluate(State(seed, docs, warm), policy, steps)
            elif method == 'portable':
                row = evaluate(pickle.loads(payload), policy, steps)
            elif method == 'shared':
                base.reset(payload)
                row = evaluate(base, policy, steps)
                base.reset(payload)
            else:
                row = branch(base, policy, steps)['result']
            if initial is not None and row['initial'] != initial:
                raise RuntimeError('restored state differs')
            if base is not None and base.signature() != initial:
                raise RuntimeError('parent changed')
            conn.send(row)
    finally:
        conn.close()


def arm(seed, docs, warm, steps, method):
    start = time.perf_counter(); cpu = cpu_seconds(); peers = []
    ctx = mp.get_context('spawn')
    try:
        for shard in range(2):
            rx, tx = ctx.Pipe()
            p = ctx.Process(target=worker, args=(tx, seed*100+shard, docs, warm, method))
            try:
                p.start()
            except BaseException:
                rx.close(); tx.close(); raise
            tx.close(); peers.append((p, rx))
        ready = [receive(c) for _, c in peers]
        prepare = time.perf_counter()-start; results = {}; phases = {}
        for policy in POLICIES:
            t = time.perf_counter()
            for _, c in peers:
                c.send((policy, steps))
            results[policy] = [receive(c) for _, c in peers]
            phases[policy] = time.perf_counter()-t
        for _, c in peers:
            c.send(None)
        for p, _ in peers:
            p.join(5)
            if p.exitcode != 0:
                raise RuntimeError('worker shutdown failed')
    finally:
        for p, c in peers:
            c.close(); dispose(p)
    return dict(results=results, phase_seconds=phases, prepare_seconds=prepare,
                checkpoint_bytes=sum(r['checkpoint_bytes'] for r in ready),
                wall_seconds=time.perf_counter()-start, cpu_seconds=cpu_seconds()-cpu)


def descendants(pid):
    # /proc/PID/task/PID/children is optional on Linux. Walk PPid instead.
    children = {}
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry/'stat').read_text()
            ppid = int(stat.rsplit(')', 1)[1].split()[1])
        except (FileNotFoundError, ProcessLookupError, PermissionError, ValueError, IndexError):
            continue
        children.setdefault(ppid, []).append(int(entry.name))
    found = {pid}; pending = [pid]
    while pending:
        for child in children.get(pending.pop(), []):
            if child not in found:
                found.add(child); pending.append(child)
    return sorted(found)

def sample(pid):
    pids = descendants(pid); total = {'Pss': 0, 'Rss': 0}; observed = []
    for p in pids:
        try:
            fields = {}
            for line in Path(f'/proc/{p}/smaps_rollup').read_text().splitlines():
                key, _, val = line.partition(':')
                if key in total:
                    fields[key] = int(val.split()[0])
            if len(fields) == 2:
                observed.append(p)
                for key in total:
                    total[key] += fields[key]
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError as e:
            if e.errno not in (3, 22):
                raise
    return dict(**total, pids=observed, discovered=len(pids), complete=len(pids)==len(observed) and pids==descendants(pid))


def measured(seed, docs, warm, steps, method, sampling):
    cmd = [sys.executable, '-S', __file__, '--arm', method, '--seed', str(seed),
           '--docs', str(docs), '--warm', str(warm), '--steps', str(steps)]
    start = time.perf_counter(); samples = []
    # stdout is small but use a temporary file to avoid pipe capacity deadlock.
    import tempfile
    with tempfile.TemporaryFile(mode='w+t') as stdout, tempfile.TemporaryFile(mode='w+t') as stderr:
        p = subprocess.Popen(cmd, stdout=stdout, stderr=stderr, start_new_session=True)
        try:
            while p.poll() is None:
                if time.perf_counter()-start > 90:
                    raise TimeoutError('arm timeout')
                if sampling:
                    t = time.perf_counter(); row = sample(p.pid)
                    row.update(seconds=t-start, read_seconds=time.perf_counter()-t)
                    if row['pids']:
                        samples.append(row)
                    time.sleep(max(0, .01-(time.perf_counter()-t)))
                else:
                    time.sleep(.005)
        finally:
            if p.poll() is None:
                import signal
                os.killpg(p.pid, signal.SIGKILL); p.wait()
        stdout.seek(0); stderr.seek(0)
        if p.returncode:
            raise RuntimeError(stderr.read()[-2000:])
        row = json.load(stdout)
    row['outer_wall_seconds'] = time.perf_counter()-start
    if sampling:
        complete = [s for s in samples if s['complete']]
        if not complete:
            raise RuntimeError('no complete memory samples')
        minimum = 5 if method == 'fork' else 4  # coordinator, tracker, two workers, fork child
        if max(len(s['pids']) for s in complete) < minimum:
            raise RuntimeError('missing worker PSS samples')
        row.update(samples=samples, max_sampled_pss_kib=max(s['Pss'] for s in complete),
                   max_sampled_rss_kib=max(s['Rss'] for s in complete),
                   max_processes=max(len(s['pids']) for s in complete),
                   complete_samples=len(complete), sample_read_seconds=sum(s['read_seconds'] for s in samples))
    return row


def compare(seed, docs, warm, steps):
    order = [(m, s) for m in METHODS for s in (False, True)]
    random.Random(seed*100+docs).shuffle(order); rows = {}
    for m, s in order:
        rows.setdefault(m, {})['memory' if s else 'timing'] = measured(seed, docs, warm, steps, m, s)
    ref = rows['replay']['timing']['results']
    if any(r['results'] != ref for v in rows.values() for r in v.values()):
        raise RuntimeError('state equivalence failed')
    if len({tuple(r['ledger'] for r in ref[p]) for p in POLICIES}) != 1:
        raise RuntimeError('query ledgers differ across policies')
    return dict(seed=seed, docs_per_shard=docs, order=order, equivalent=True, methods=rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path); p.add_argument('--arm', choices=METHODS)
    p.add_argument('--seed', type=int, default=16001); p.add_argument('--docs', type=int, default=4000)
    p.add_argument('--warm', type=int, default=256); p.add_argument('--steps', type=int, default=1600)
    p.add_argument('--limit', type=int, default=6); a = p.parse_args()
    if a.arm:
        print(json.dumps(arm(a.seed, a.docs, a.warm, a.steps, a.arm))); return
    if a.output is None:
        p.error('--output required')
    settings = dict(seeds=[16001,16002,16003], docs=[4000,20000], warm=a.warm, steps=a.steps,
                    sample_interval_seconds=.01, methods=list(METHODS))
    report = dict(protocol=VERSION, settings=settings, python=sys.version, kernel=os.uname().release,
                  status='partial', cases=[])
    if a.output.exists():
        old = json.loads(a.output.read_text())
        if old['settings'] != settings or old['protocol'] != VERSION:
            p.error('resume mismatch')
        report = old
    tasks = [(s,d) for s in settings['seeds'] for d in settings['docs']]
    random.Random(16000).shuffle(tasks); done={(r['seed'],r['docs_per_shard']) for r in report['cases']}
    for s,d in [t for t in tasks if t not in done][:a.limit]:
        report['cases'].append(compare(s,d,a.warm,a.steps))
        report['status']='completed' if len(report['cases'])==len(tasks) else 'partial'
        tmp=a.output.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2,allow_nan=False)); tmp.replace(a.output)
        print(s,d,report['status'],flush=True)


if __name__ == '__main__':
    main()

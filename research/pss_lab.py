"""Linux local page-state benchmark; sampled PSS, not VM or peak memory."""
import argparse
import hashlib
import json
import os
import random
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

PAGE = os.sysconf('SC_PAGE_SIZE')
METHODS = ('reused-replay', 'portable', 'shared', 'undo', 'fork')


def memory(pid):
    fields = {}
    for line in Path(f'/proc/{pid}/smaps_rollup').read_text().splitlines():
        key, _, val = line.partition(':')
        if key in ('Pss', 'Rss', 'Private_Clean', 'Private_Dirty'):
            fields[key] = int(val.split()[0])
    if len(fields) != 4:
        raise RuntimeError('incomplete smaps_rollup')
    return fields


def sample(pids):
    rows = [memory(pid) for pid in pids]
    return {k: sum(r[k] for r in rows) for k in rows[0]} | {'processes': len(rows)}


def build(seed, mib):
    # Repeated random blocks deliberately model resident page storage, not a real index.
    rng = random.Random(seed)
    block = rng.randbytes(PAGE)
    index = block * (mib * 1024**2 // PAGE)
    data = bytearray(rng.randbytes(PAGE) * (mib * 1024**2 // PAGE // 4))
    return index, data


def signature(index, data):
    h = hashlib.sha256(index); h.update(data)
    return h.hexdigest()


def scenario(index, data, seed, policy, fraction, log=None):
    rng = random.Random(seed * 100 + policy)
    pages = len(data) // PAGE
    chosen = rng.sample(range(pages), max(1, round(pages * fraction)))
    for p in chosen:
        offset = p * PAGE
        if log is not None:
            log.append((offset, bytes(data[offset:offset+PAGE])))
        data[offset] ^= 1 + rng.randrange(255)
    return {'digest': signature(index, data), 'pages': len(chosen)}


def exact(sock, n):
    result = bytearray()
    while len(result) < n:
        chunk = sock.recv(n-len(result))
        if not chunk:
            raise EOFError('peer closed')
        result.extend(chunk)
    return bytes(result)


def branch(index, data, seed, policy, fraction):
    parent, child = socket.socketpair()
    pid = os.fork()
    if pid == 0:
        parent.close()
        try:
            result = scenario(index, data, seed, policy, fraction)
            child.sendall(json.dumps(result).encode() + b'\n')
            if exact(child, 1) != b'x':
                os._exit(2)
        except BaseException:
            os._exit(3)
        finally:
            child.close()
        os._exit(0)
    child.close(); parent.settimeout(20)
    try:
        with parent.makefile('rb') as stream:
            result = json.loads(stream.readline(1024))
            active = sample([os.getpid(), pid])
            parent.sendall(b'x')
    finally:
        parent.close()
        _, status = os.waitpid(pid, 0)
    if status != 0:
        raise RuntimeError(f'child failed: {status}')
    return result, active


def arm(seed, mib, fraction, method):
    if method not in METHODS:
        raise ValueError(method)
    start = time.perf_counter(); snapshots = {}; results = []
    pid = os.getpid(); snapshots['empty'] = sample([pid])
    index = data = payload = None
    if method != 'reused-replay':
        index, data = build(seed, mib)
        baseline = signature(index, data)
        snapshots['warm'] = sample([pid])
        if method == 'portable':
            payload = index + data
            index = data = None
        elif method == 'shared':
            payload = bytes(data)
    snapshots['ready'] = sample([pid]); prepare = time.perf_counter()-start
    checkpoint_bytes = len(payload) if payload is not None else 0
    for policy in range(3):
        if method == 'reused-replay':
            index, data = build(seed, mib)
            baseline = signature(index, data)
        elif method == 'portable':
            n = mib * 1024**2
            index = payload[:n]; data = bytearray(memoryview(payload)[n:])
        elif method == 'shared':
            data[:] = payload
        if signature(index, data) != baseline:
            raise RuntimeError('initial state differs')
        log = [] if method == 'undo' else None
        t = time.perf_counter()
        if method == 'fork':
            result, active = branch(index, data, seed, policy, fraction)
        else:
            result = scenario(index, data, seed, policy, fraction, log)
            active = sample([pid])
        results.append(result | {'seconds': time.perf_counter()-t})
        snapshots[f'active-{policy}'] = active
        if method == 'undo':
            checkpoint_bytes = max(checkpoint_bytes, sum(len(v) for _, v in log))
            for offset, old in log:
                data[offset:offset+PAGE] = old
            log = None
        elif method == 'shared':
            data[:] = payload
        elif method in ('portable', 'reused-replay'):
            index = data = None
        if method in ('fork', 'undo', 'shared') and signature(index, data) != baseline:
            raise RuntimeError('base state modified')
        snapshots[f'after-{policy}'] = sample([pid])
    return {'method': method, 'baseline': baseline, 'results': results, 'snapshots_kib': snapshots,
            'max_sampled_pss_kib': max(x['Pss'] for x in snapshots.values()),
            'max_sampled_rss_kib': max(x['Rss'] for x in snapshots.values()),
            'active_pss_kib': max(x['Pss'] for k,x in snapshots.items() if k.startswith('active-')),
            'checkpoint_payload_bytes': checkpoint_bytes, 'prepare_seconds': prepare,
            'wall_seconds': time.perf_counter()-start}


def ipc():
    parent, child = socket.socketpair(); pid = os.fork()
    if pid == 0:
        parent.close()
        try:
            for size in (64, 4096, 1048576):
                for _ in range(21):
                    child.sendall(exact(child, size))
        except BaseException:
            os._exit(3)
        finally:
            child.close()
        os._exit(0)
    child.close(); parent.settimeout(20); rows = []
    try:
        for size in (64, 4096, 1048576):
            data = b'a' * size; times = []
            for _ in range(21):
                t = time.perf_counter(); parent.sendall(data)
                if exact(parent, size) != data:
                    raise RuntimeError('IPC data mismatch')
                times.append(time.perf_counter()-t)
            rows.append({'bytes_each_way': size, 'samples_seconds': times[1:],
                         'median_seconds': statistics.median(times[1:])})
    finally:
        parent.close(); _, status = os.waitpid(pid, 0)
    if status != 0:
        raise RuntimeError('IPC child failed')
    return rows


def compare(seed, mib, fraction):
    order = list(METHODS); random.Random(seed+mib+int(fraction*100)).shuffle(order)
    rows = {}
    for method in order:
        proc = subprocess.run([sys.executable, __file__, '--arm', method, '--seed', str(seed),
                               '--mib', str(mib), '--fraction', str(fraction)],
                              capture_output=True, text=True, check=True, timeout=30)
        rows[method] = json.loads(proc.stdout)
    def comparable(r):
        return r['baseline'], [(x['digest'], x['pages']) for x in r['results']]
    if any(comparable(r) != comparable(rows['reused-replay']) for r in rows.values()):
        raise RuntimeError('scenario mismatch')
    return {'seed': seed, 'mib': mib, 'fraction': fraction, 'order': order, 'equivalent': True, 'methods': rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path); p.add_argument('--arm', choices=METHODS)
    p.add_argument('--seed', type=int, default=15001); p.add_argument('--mib', type=int, default=16)
    p.add_argument('--fraction', type=float, default=.01)
    a = p.parse_args()
    if a.arm:
        print(json.dumps(arm(a.seed, a.mib, a.fraction, a.arm))); return
    if a.output is None:
        p.error('--output required')
    tasks = [(s,m,f) for s in (15001,15002,15003) for m in (16,64) for f in (.01,.5)]
    random.Random(15000).shuffle(tasks)
    report = {'protocol': 'pss-v1', 'page_bytes': PAGE, 'python': sys.version, 'kernel': os.uname().release,
              'status': 'partial', 'cases': [], 'ipc': []}
    if a.output.exists():
        report = json.loads(a.output.read_text())
        if report['protocol'] != 'pss-v1':
            p.error('resume mismatch')
    def save():
        tmp = a.output.with_suffix('.tmp'); tmp.write_text(json.dumps(report, indent=2)); tmp.replace(a.output)
    done = {(r['seed'],r['mib'],r['fraction']) for r in report['cases']}
    for s,m,f in tasks:
        if (s,m,f) in done:
            continue
        report['cases'].append(compare(s,m,f)); save(); print(s,m,f,flush=True)
    report['ipc'] = [ipc() for _ in range(3)]
    report['status'] = 'completed'; save()


if __name__ == '__main__':
    main()

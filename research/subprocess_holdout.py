"""Verify memory-model fitness against real darwin.py worker subprocesses.

Runs the actual benchmark CLI (suite all) for each workload and compares every
(mode, seed) final fitness with the memory-provider reproduction used for the
search-quality research. Reports mismatches; exits non-zero if any exist.
Not a timing measurement: memory model uses one worker, CLI uses requested workers.
"""
import argparse, json, subprocess, sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'runtime')); sys.path.insert(0, str(ROOT / 'research'))
from local_entrypoint_benchmark import compare  # noqa: E402

DEFAULT = (('tsp', 45), ('rastrigin', 20))


def cli(workload, size, seed, seeds, out):
    cmd = [sys.executable, str(ROOT / 'runtime' / 'darwin.py'), 'benchmark', '--suite', 'all',
           '--workload', workload, '--seed', str(seed), '--seeds', str(seeds), '--population', '4',
           '--generations', '10', '--steps', '150', '--size', str(size), '--workers', '2', '--output', str(out)]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    return json.loads((out / f'benchmark-{workload}.json').read_text())


def verify(workload, size, seed, seeds, out):
    real = cli(workload, size, seed, seeds, out)
    mem = compare(workload, size, list(range(seed, seed + seeds)))
    key = lambda r: (r['mode'], r['seed'])
    a = {key(r): r['best_cost'] for r in real['runs']}
    b = {key(r): r['best_cost'] for r in mem['runs']}
    bad = [(k, a.get(k), b.get(k)) for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
    return dict(workload=workload, size=size, seeds=[seed, seed + seeds - 1], runs_compared=len(a),
                mismatches=bad, subprocess_summary=real['summary'], memory_summary=mem['summary'])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seed', type=int, default=4501); p.add_argument('--seeds', type=int, default=20)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args(); a.output.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(len(DEFAULT)) as pool:
        reports = list(pool.map(lambda ws: verify(ws[0], ws[1], a.seed, a.seeds, a.output / ws[0]), DEFAULT))
    (a.output / 'verification.json').write_text(json.dumps(reports, indent=2, allow_nan=False))
    for r in reports:
        print(f"{r['workload']}: compared {r['runs_compared']} runs, mismatches={len(r['mismatches'])}")
    sys.exit(1 if any(r['mismatches'] for r in reports) else 0)

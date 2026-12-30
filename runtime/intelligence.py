"""Continue-first policy; deterministic, bounded and explicitly experimental."""
import statistics

MODES = ('adaptive-continue', 'continue-first')
OPERATORS = ('reverse', 'swap', 'relocate')


def decision(mode, history, forks, limit, threshold, overhead_ratio):
    recent = history[-2:]
    gains = [r['relative_gain'] for r in recent]
    info = dict(recent_gains=gains, gain_threshold=threshold, window=2,
                fork_overhead_threshold=overhead_ratio)
    def result(action, reason):
        return action, reason, info
    if mode == 'adaptive-continue':
        return result('continue', 'adaptive mutation control: never fork')
    if forks + 2 > limit:
        return result('continue', 'fork budget insufficient')
    if len(recent) < 2:
        return result('continue', 'collect two rounds of performance history')
    if any(r['action'] == 'fork' for r in recent):
        return result('continue', 'observe two continuation rounds after branching')
    if any(g >= threshold for g in gains):
        return result('continue', 'recent continuation is productive')
    previous = [r for r in history if r['action'] == 'fork']
    if previous:
        last = previous[-1]
        fork_rate = last['relative_gain'] / max(last['round_seconds'], 1e-9)
        continue_rate = sum(gains) / max(sum(r['round_seconds'] for r in recent), 1e-9)
        info.update(prior_fork_gain_per_second=fork_rate,
                    recent_continue_gain_per_second=continue_rate,
                    prior_fork_overhead_ratio=last['fork_overhead_ratio'])
        if last['duplicate_worker_state'] or last['relative_gain'] <= 0:
            return result('continue', 'prior fork probe produced no distinct useful gain')
        if last['fork_overhead_ratio'] >= overhead_ratio and fork_rate <= continue_rate:
            return result('continue', 'prior fork gain per second did not justify overhead')
    return result('fork', 'two low-gain rounds; bounded exploration probe')


def choose(temp, history, threshold):
    # Attribute gains to each batch's actual source, not the generation champion.
    observations = {op: [] for op in OPERATORS}
    for row in history[-4:]:
        for branch in row['branches']:
            source = branch.get('source', branch.get('inherited'))
            if source is not None and 'final' in branch:
                before = source['best_cost']
                observations[branch['operator']].append(
                    (before - branch['final']['best_cost']) / max(before, 1e-12))
    scores = {op: statistics.mean(vals) if vals else None for op, vals in observations.items()}
    low, high = max(.01, temp*.5), min(100., temp*2)
    recent = history[-2:]
    stagnant = len(recent) == 2 and all(r['relative_gain'] < threshold for r in recent)
    if not stagnant:
        choices = [(low, 'reverse'), (high, 'reverse')]
    else:
        ranked = sorted(OPERATORS, key=lambda op: (-(scores[op] or 0), OPERATORS.index(op)))
        exploit = ranked[0]
        explore = next((op for op in OPERATORS if op != exploit and scores[op] is None), ranked[1])
        choices = [(low, exploit), (max(4., high), explore)]
    return choices, dict(operator_mean_gain=scores, operator_observations={op: len(vals) for op, vals in observations.items()}, stagnant=stagnant)

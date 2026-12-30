"""Resume large cases at arm granularity; same benchmark arm and ordering."""
import json, random, sys
from pathlib import Path
from research.cross_service import arm, METHODS

def main():
    path=Path('large-progress.json'); rows=json.loads(path.read_text()) if path.exists() else []
    for seed in range(25101,25104):
        for rep in range(2):
            order=list(METHODS); random.Random(seed*100+1200+rep).shuffle(order)
            for method in order:
                if any((x['seed'],x['rep'],x['method'])==(seed,rep,method) for x in rows): continue
                r=arm(seed,1200,method)
                if any(x['seed']==seed and x['results']!=r['results'] for x in rows): raise RuntimeError('divergence')
                rows.append(dict(seed=seed,rep=rep,**r)); tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(rows,indent=2)); tmp.replace(path)
                print(seed,rep,method,round(r['wall'],4),flush=True)
                return
if __name__=='__main__': main()

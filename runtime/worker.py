"""Execute one budgeted slice. This is a local subprocess, not a VM."""
import json, sys
from workloads import get_workload
if __name__=='__main__':
    if sys.argv[1:]==['--dynamic-slice']:
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'research'))
        from dynamic_refined import advance
        json.dump(advance(json.load(sys.stdin)),sys.stdout,allow_nan=False)
    else:
        r=json.load(sys.stdin)
        json.dump(get_workload(r['workload']).advance(r['state'],r['genome'],r['steps'],r['seed']),sys.stdout,allow_nan=False)

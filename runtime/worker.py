"""Execute one budgeted slice. This is a local subprocess, not a VM."""
import json, sys
from workloads import get_workload
if __name__=='__main__':
    r=json.load(sys.stdin)
    json.dump(get_workload(r['workload']).advance(r['state'],r['genome'],r['steps'],r['seed']),sys.stdout,allow_nan=False)

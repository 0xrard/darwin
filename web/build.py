"""Embed original report objects in a self-contained offline/served HTML app."""
from pathlib import Path
import json
root=Path(__file__).resolve().parents[1]
reports={'evidence-'+p.parent.name+'/'+p.name:json.loads(p.read_text()) for p in sorted(root.glob('evidence/v*/*.json'))}
raw=json.dumps({'sources':reports},ensure_ascii=True,separators=(',',':')).replace('<','\\u003c')
(root/'web/index.html').write_text((root/'web/index.template.html').read_text().replace('__EVIDENCE__',raw),encoding='utf-8')

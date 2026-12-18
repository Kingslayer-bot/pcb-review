"""Read-only .eprj3/.epcb2 metadata. All native geometry lengths are mil unless stated."""
from pathlib import Path
from collections import Counter,defaultdict
import json,hashlib
MM_PER_MIL=.0254
LAYERS={1:'L1',15:'L2',16:'L3',2:'L4'}
def split(path):
 docs=[]
 with Path(path).open(encoding="utf-8-sig") as src:
  for lineno,line in enumerate(src,1):
   if not line.strip():continue
   h,sep,b=line.strip().partition('||')
   if not sep:raise ValueError(f"{path.name}:{lineno}: missing record separator")
   h=json.loads(h);b=json.loads(b.rstrip('|') or '{}')
   if h['type']=='DOCHEAD':docs.append([])
   if not docs:raise ValueError(f"{path.name}:{lineno}: object preceding DOCHEAD")
   docs[-1].append((h,b))
 return docs
def native_id(h):return json.loads(h['id'])

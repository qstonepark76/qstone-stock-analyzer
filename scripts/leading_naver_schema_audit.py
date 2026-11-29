"""Inspect saved actual response table diagnostics before changing parsers.
Offline, no extra provider requests; public table text is data only.
"""
from pathlib import Path
import json
from collections import Counter
for root in ("detail","consensus"):
    paths=sorted(Path(root,"tables").glob("*.json"))
    signatures=Counter();examples={}
    for p in paths:
        obj=json.loads(p.read_text(encoding="utf-8"))
        for kind,v in obj.items():
            ts=v.get("tables",[])
            signatures[(kind,len(ts))]+=1
            for i,t in enumerate(ts):
                sample=t.get("sample",[])
                # Keep a bounded sample per distinct table header shape.
                key=(kind,i,tuple(tuple(len(c) for c in row) for row in sample[:1]))
                if key not in examples and len(examples)<30:
                    examples[key]={"ticker":p.stem,"kind":kind,"index":i,"id":t.get("id"),"summary":t.get("summary"),"rows":t.get("rows"),"sample":[[str(c)[:120] for c in r[:15]] for r in sample[:6]]}
    print("SCHEMA COUNTS",root,json.dumps([{"kind":k,"table_count":n,"files":v} for (k,n),v in signatures.items()],ensure_ascii=False))
    for item in examples.values():print("SCHEMA SAMPLE",root,json.dumps(item,ensure_ascii=False))

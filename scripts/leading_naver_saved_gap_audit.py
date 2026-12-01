"""Offline diagnosis of actual archived Naver responses and score ledger.
No provider requests, no score changes, no merge/deployment.
"""
import json,re
from pathlib import Path
from datetime import date,timedelta
from collections import Counter
from leading_naver_consensus_expand import annual_revision,surprise,parse_day
from leading_direct_financial import number
from final_leading_model import finite
root=Path("expanded")
asof=date(2026,11,27)
records=json.loads((root/"integrated_candidates.json").read_text(encoding="utf-8"))
missing=Counter();weights=Counter()
for r in records:
    for model in ("base","leading"):
        for k,z in r[model]["detail"].items():
            weights[(model,k)]+=1
            if not finite(z.get("points")):missing[(model,k)]+=1
print("SLOT GAPS",json.dumps({m:{k:{"missing":missing[m,k],"total":n} for (mm,k),n in weights.items() if mm==m} for m in ("base","leading")},ensure_ascii=False),flush=True)
for kind in ("surprise_annual","surprise_quarterly"):
    reasons=Counter();examples=[]
    for p in sorted((root/"raw").glob("*-"+kind+".json")):
        r=json.loads(p.read_text(encoding="utf-8"))["payload"]
        if not isinstance(r,dict):reasons["not_object"]+=1;continue
        h=r.get("chartHeader",[]);c=r.get("chartData",{});tab=r.get("tableData",{})
        if not isinstance(h,list) or len(h)!=1 or not isinstance(c,dict):reasons["header_shape"]+=1;continue
        dy=c.get("data_yymm",[])
        rows=tab.get("tableData",[]) if isinstance(tab,dict) else []
        if kind=="surprise_annual":
            k="CNS_FY1"
            if h[0].get(k)!=f"{asof.year}(E)":reason="forecast_header"
            elif not isinstance(dy,list) or len(dy)!=1 or str(dy[0].get(k))!=f"{asof.year}12":reason="period_metadata"
            elif not annual_revision(r,asof):reason="dated_cutoff_or_value"
            else:reason="parser_success"
            dates=c.get("TRD_DT",[]);vs=c.get(k,[])
            pairs=[(d,v) for d,v in zip(dates,vs) if parse_day(d) and finite(number(v))]
            sample={"header":h,"period":dy,"dated_forecast_count":len(pairs),"last_10":pairs[-10:],"keys":list(c)}
        else:
            if not re.fullmatch(r"(20\d{2})/(03|06|09|12)\(A\)",str(h[0].get("ACT_FY0",""))):reason="actual_header"
            elif not surprise(r,asof):reason="table_label_or_value"
            else:reason="parser_success"
            sample={"header":h,"table_header":tab.get("tableHeaderData"),"rows":rows[:8]}
        reasons[reason]+=1
        if len(examples)<4:examples.append({"ticker":p.name[:6],"reason":reason,"sample":sample})
    print("RAW GAP AUDIT",kind,json.dumps({"reasons":dict(reasons),"examples":examples},ensure_ascii=False),flush=True)

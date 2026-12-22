"""Raw FISIS/DART adapters for approved specialist models.
The archived response was collected before the new cutoff; no previous points.
Keep holding and legal-entity pools separate. Preserve the archive timestamp.
"""
from v33_fiscal_year import annual_year,forecast_years
from collections import defaultdict,Counter
from datetime import date
from final_leading_model import finite,percentile,APPROVED_STABILITY_V3
from leading_approved_classification_v4 import regulatory
from leading_approved_special_v2 import yield_rows
from leading_specialist_expanded_replay import parse,norm
from leading_approved_classification_v4_rules import LEGAL,HOLDING_SECURITIES
from fisis_auto import DIRECT
from fisis_holding_auto import DIRECT as HOLDING
from leading_fundamental_inputs import receipt_day
from v33_unified_sources import read
ARCHIVE_DATE=date(2026,11,26)
ARCHIVE_STAMP="2026-11-26T02:01:19+09:00"
def build(rows,cut):
    raw=read("expanded/records.json");out={};groups=defaultdict(dict);conflicts=set()
    if annual_year(cut)!=2025 or cut<ARCHIVE_DATE:return out
    for r in raw:
        z=parse(r,"202512")
        if not z:continue
        key=(z["model"],z["metric"],z["definition"]);cid=z["company"]
        if cid in groups[key] and groups[key][cid]["value"]!=z["value"]:conflicts.add((key,cid))
        groups[key][cid]=z
    for key,cid in conflicts:groups[key].pop(cid,None)
    for (m,k),vs in regulatory(raw).items():
        groups[(m,k,"FISIS approved regulatory definition")]=vs
    groups[("nonlife_insurance","investment_yield_pct","FISIS SI114:D")]=yield_rows(raw)
    for r in rows:
        t=r["ticker"];m=r["financial_model"]
        if t in HOLDING_SECURITIES:continue
        for (model,k,definition),pool in groups.items():
            if m!=model or not pool:continue
            matches=[]
            for cid,z in pool.items():
                known=HOLDING.get(cid) if m=="bank_group" else DIRECT.get(cid)
                named=(m=="bank_group" and known and known[0]==t and norm(known[1])==norm(z["name"])) or (m!="bank_group" and known and known[:2]==(t,m) and norm(known[2])==norm(z["name"]))
                explicit=(t in LEGAL and norm(LEGAL[t])==norm(z["name"])) or (z.get("ticker",z.get("candidate_ticker"))==t and norm(r["name"])==norm(z["name"]))
                if named or explicit:matches.append(z)
            if len(matches)!=1:continue
            e=matches[0];slot="stability" if k==("bis_total_capital_pct" if m=="direct_bank" else (APPROVED_STABILITY_V3.get(m) or (None,))[0]) else k
            lower=k in ("impaired_asset_pct","npl_pct","regulatory_leverage_pct","delinquency_pct")
            vals={cid:z["value"] for cid,z in pool.items() if finite(z["value"])}
            q=percentile(e["value"],list(vals.values()),lower,3)
            if q is not None:
                out[t,slot]={"fraction":q,"value":e["value"],"metric_id":k,"basis":definition,"source_ref":e["source_ref"],"asof":"2025-12-31","available_on":ARCHIVE_DATE.isoformat(),"archive_retrieved_by":ARCHIVE_STAMP,"source_archive_run":45657812226,"peer_count":len(vals),"peer_values":vals,"legal_entity":e["name"],"scope":"consolidated_group" if m=="bank_group" else "regulatory_legal_entity","lower_better":lower}
    # The last approved DART report alternative uses explicit annual receipt
    # and separate holding-specific peer definitions, not a subsidiary ratio.
    ds=read("regulatory/evidence.json");dd={r["ticker"]:r for r in read("audit-fresh-dart/records.json")}
    pools=defaultdict(dict);known={}
    for r in rows:
        t=r["ticker"];m=r["financial_model"]
        for metric,e in ds.get(t,{}).items():
            if not metric.startswith("dart_") or not finite(e.get("value")) or e.get("receipt")!=dd[t].get("receipt") or e.get("scope")!=dd[t].get("scope") or not e.get("source_ref"):continue
            pub=receipt_day(e["receipt"]);group=e.get("peer_group")
            if not pub or not date(2025,12,31)<=pub<=cut or not isinstance(group,list) or len(group)!=4 or group[1]!=m:continue
            k=metric[5:];sig=tuple(group)
            pools[sig][t]=e["value"];known[t,k]=(sig,{**e,"asof":"2025-12-31","available_on":pub.isoformat(),"source_archive_run":46667454733})
    for (t,k),(sig,e) in known.items():
        slot={"group_capital":"ncr_pct","double_leverage":"regulatory_leverage_pct","nim_pct":"net_interest_assets_pct"}.get(k,k)
        if (t,slot) in out:continue
        vals=pools[sig];q=percentile(e["value"],list(vals.values()),k in ("double_leverage","regulatory_leverage_pct"),3)
        if q is not None:out[t,slot]={**e,"fraction":q,"metric_id":k,"peer_values":vals,"peer_count":len(vals),"alternative_metric":k}
    return out

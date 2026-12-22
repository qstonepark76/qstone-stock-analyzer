"""Reuse existing source observations and already-approved alternative metrics.

New Naver data wins, then archived Naver, then KIS, then approved alternatives.
Never copy archived points, invent source dates, or replace a valid current
direct observation with an alternative. Historical fiscal price gaps retain
their original matched price window and are not presented as live returns.
"""
from v33_fiscal_year import annual_year,forecast_years
from collections import Counter
from datetime import date
from statistics import mean,median
from final_leading_model import finite,curve,percentile
from forecast_score_policy import forecast_fraction
from v33_official_score_contract import aggregate,combine,rank_and_grade,FAMILIES

ARCHIVE_RUN=46667454733

def provider(e,z):
    if e.get("provider") in ("Naver","KIS"):return e["provider"]
    ref=" ".join(str(x or "") for x in (e.get("source_ref"),z.get("source_ref"),e.get("source"),z.get("origin"))).lower()
    if "naver" in ref or "wisereport" in ref:return "Naver"
    if "kis" in ref or "koreainvestment" in ref:return "KIS"
    return "other"

def historical_fraction(k,e,method):
    v=e.get("value")
    if not finite(v):return None
    if e.get("archive_peer_replay") is True:
        pool=e.get("peer_values",{})
        if k not in ("roe","margin","stability","sales_growth","op_growth","earnings_value","book_value") or not isinstance(pool,dict) or len(pool)<3 or not all(finite(x) for x in pool.values()):return None
        return percentile(v,list(pool.values()),k in ("stability","earnings_value","book_value"),5 if len(pool)>=5 else 3)
    if method=="own forecast chronological holdout":
        if k not in ("op_forecast_growth","earnings_revision") or e.get("source_kind")!="own_model" or not e.get("validation"):return None
        return forecast_fraction(k,v,"own_model")
    if method in ("quarterly realized improvement persistence","TTM realized improvement persistence"):
        return v/100 if 0<=v<=100 else None
    if method=="quarterly operating profit growth acceleration":
        pool=e.get("peer_values",{})
        if len(pool)<3 or not all(finite(x) for x in pool.values()):return None
        return percentile(v,list(pool.values()),False,3)
    if method in ("TTM operating profit growth acceleration","half-year earnings acceleration","actual vs prior operating profit trend","quarterly realized trend deviation","seasonal TTM realized trend deviation","industry actual earnings acceleration","same KSIC industry actual earnings acceleration","industry TTM earnings acceleration","annual_profit_acceleration"):
        return max(0,min(1,.5+v/80))
    if method in ("realized earnings vs matched price gap","half-year realized profit vs price gap","TTM realized profit vs price gap"):
        a,b=e.get("profit_growth"),e.get("price_return")
        if not all(finite(x) for x in (a,b)) or abs(v-(a-b))>1e-5:return None
        return max(0,min(1,.5+v/80))
    if method=="fresh exact WICS published earnings consensus" or (k=="industry_earnings_revision" and not method):
        pool=e.get("peer_evidence",{})
        if len(pool)<3 or not all(finite(x.get("value")) for x in pool.values()):return None
        if abs(v-median(x["value"] for x in pool.values()))>1e-5:return None
        return forecast_fraction(k,v,"broker_consensus")
    if method:return None
    if k=="op_forecast_growth":
        if not e.get("period_end"):return None
        return curve(k,v)
    if k in ("op_revision_30d","earnings_surprise","earnings_revision"):
        return forecast_fraction(k,v,e.get("source_kind") if e.get("source_kind") in ("single_broker","broker_consensus") else "broker_consensus")
    if k=="forecast_persistence":
        return v/100 if 0<=v<=100 and e.get("weekly_observations") else None
    if k=="revision_price_gap":
        a,b=e.get("revision_pct"),e.get("price_return_pct")
        if not all(finite(x) for x in (a,b)) or abs(v-(a-b))>1e-5:return None
        return forecast_fraction(k,v,"broker_consensus")
    if k=="rating":return curve(k,v) if 0<=v<=3 else None
    if k=="target_revision":return 0 if v==0 else curve(k,v)
    if k=="target_consensus_monthly_revision":return curve("target_revision_30d",v)
    return None

def replay_naver_peers(rows,fundamental,valuation,stamp):
    """Rebuild approved same-definition Naver peer pools from archived values."""
    from collections import defaultdict
    from leading_naver_wics_recovery import keys
    cut=date.fromisoformat(stamp)
    by={r["ticker"]:r for r in rows}
    counts=Counter()
    def available(e):
        day=e.get("date") or e.get("observed_at")
        try:return bool(e.get("source_ref") and finite(e.get("value")) and date.fromisoformat(str(day)[:10])<=cut)
        except ValueError:return False
    def add(t,k,e,pool,lower,level,run):
        if t not in by or k not in by[t]["base"]["detail"]:return
        z=by[t]["base"]["detail"][k]
        if finite(z.get("points")) and not z.get("policy_zero") and provider(z.get("evidence") or {},z)=="Naver" and not z.get("alternative_metric"):return
        q=percentile(e["value"],list(pool.values()),lower,5 if len(pool)>=5 else 3)
        if not finite(q):return
        had=finite(z.get("points")) and not z.get("policy_zero")
        ev={**e,"archive_run":run,"archive_source_date":str(e.get("date") or e.get("observed_at"))[:10],"archive_provider":"Naver","archive_recomputed":True,"archive_peer_replay":True,"peer_values":pool,"peer_count":len(pool),"peer_level":level,"lower_better":lower}
        z.update(points=round(z["weight"]*q,6),value=e["value"],policy_zero=False,policy_points=None,status="네이버 기존 자료 재산출",source_ref=e["source_ref"],evidence=ev)
        z.pop("alternative_metric",None)
        counts[k+"|"+("replaced" if had else "filled")]+=1
    pools=defaultdict(dict)
    chosen={}
    allowed={"roe","margin","stability","sales_growth","op_growth"}
    for r in fundamental:
        t=r["ticker"]
        if t not in by:continue
        for k,e in r.get("direct_scores",{}).items():
            basis=e.get("basis")
            if k not in allowed or not available(e) or not isinstance(basis,list) or len(basis)!=5 or basis[1]!=by[t]["financial_model"] or basis[-1]!=k or basis[2]!=annual_year(cut):continue
            if k=="stability" and by[t]["financial_model"] not in (None,"operating_holding"):continue
            key=tuple(basis)
            pools[key][t]=e["value"];chosen[t,k]=(e,key)
    for (t,k),(e,key) in chosen.items():
        if len(pools[key])>=5:add(t,k,e,pools[key],k=="stability","same_model_period",46050303475)
    pools=defaultdict(dict)
    for r in valuation:
        for k,e in r.get("ratios",{}).items():
            if not available(e):continue
            for level,key in keys(r,k,e).items():pools[level,key][r["ticker"]]=e["value"]
    for r in valuation:
        t=r["ticker"]
        if t not in by or r.get("name")!=by[t]["name"] or r.get("financial_model")!=by[t]["financial_model"]:continue
        for k,slot in (("per","earnings_value"),("pbr","book_value")):
            e=r.get("ratios",{}).get(k,{})
            if not available(e):continue
            for level,key in keys(r,k,e).items():
                pool=pools[level,key]
                if len(pool)>=3:
                    add(t,slot,e,pool,True,level,46372073030);break
    for r in rows:
        r["base"]=aggregate(r["base"]["detail"])
        r["combined"]=combine(r["base"],r["leading"])
    return dict(counts)

def replay(rows,archive,stamp):
    cut=date.fromisoformat(stamp)
    by={r["ticker"]:r for r in archive}
    counts=Counter()
    # Reconstruct only the originally recorded peer membership from available
    # quarterly observations; do not substitute unrelated consensus values.
    quarterly={}
    for t,r in by.items():
        for z in r["leading"]["detail"].values():
            e=z.get("evidence") or {}
            a,b=e.get("q2_growth"),e.get("q3_growth")
            if finite(a) and finite(b):quarterly[t]=b-a;break
    for r in rows:
        old=by.get(r["ticker"])
        if not old or old.get("name")!=r.get("name") or old.get("financial_model")!=r.get("financial_model"):continue
        for family in ("base","leading"):
            slots=r[family]["detail"]
            for k,z in slots.items():
                p=old[family]["detail"].get(k,{})
                if p.get("policy_zero") or not finite(p.get("points")) or p.get("weight")!=z.get("weight") or p.get("factor")!=z.get("factor"):continue
                e=dict(p.get("evidence") or {})
                method=p.get("alternative_metric") or ""
                source=provider(e,p)
                if not finite(e.get("value")):continue
                ref=e.get("source_ref") or p.get("source_ref")
                if not ref:continue
                # A valid current direct Naver observation always wins.
                # Archived Naver direct values can supersede KIS or an alternative.
                current=z.get("evidence") or {}
                actual=finite(z.get("points")) and not z.get("policy_zero")
                if actual and not (source=="Naver" and not method and (provider(current,z)=="KIS" or z.get("alternative_metric")) and not (provider(current,z)=="Naver" and not z.get("alternative_metric"))):continue
                if source=="other" and not method:continue
                if method=="quarterly operating profit growth acceleration":
                    peers=e.get("peer_tickers") or []
                    if not peers or not all(t in quarterly for t in peers):continue
                    e["peer_values"]={t:quarterly[t] for t in peers}
                # Use genuine archive dates, never relabel the source as today's.
                source_day=e.get("date") or e.get("current_date") or e.get("release_date") or p.get("snapshot_date")
                if not source_day:continue
                try:
                    if date.fromisoformat(str(source_day)[:10])>cut:continue
                except ValueError:continue
                q=historical_fraction(k,e,method)
                if not finite(q) or not 0<=q<=1:continue
                e.update(source_ref=ref,archive_run=ARCHIVE_RUN,archive_source_date=source_day,archive_provider=source,archive_method=method,archive_recomputed=True)
                # No historical points or confidence fabricated.
                z.update(points=round(z["weight"]*q,6),value=e["value"],policy_zero=False,policy_points=None,status="기존 원천자료 재산출",source_ref=ref,evidence=e)
                if method:z["alternative_metric"]=method
                else:z.pop("alternative_metric",None)
                counts[family+"|"+k+"|"+source]+=1
            r[family]=aggregate(slots)
        r["combined"]=combine(r["base"],r["leading"])
    return dict(counts)

def main():
    from pathlib import Path
    import json
    def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
    def write(p,obj):Path(p).write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    p=Path("base")
    rows=read(p/"records.json");summary=read(p/"summary.json")
    before={f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
    counts=replay(rows,read("frozen/candidates.json"),summary["asof"])
    peers=replay_naver_peers(rows,read("naver-fundamentals/records.json"),read("wics/raw_records.json"),summary["asof"])
    after={f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
    summary.update(actual_coverage=after,policy_coverage={f:mean(r[f]["policy_coverage"] for r in rows) for f in FAMILIES},actual_complete={f:len(rank_and_grade(rows,f)) for f in FAMILIES},archive_reuse={"run_id":ARCHIVE_RUN,"before":before,"after":after,"counts":counts,"naver_peer_reuse":peers})
    write(p/"records.json",rows);write(p/"summary.json",summary);write(p/"archive_reuse.json",summary["archive_reuse"])
    print("ARCHIVE RECOMPUTE SUMMARY",json.dumps(summary["archive_reuse"],ensure_ascii=False),flush=True)

if __name__=="__main__":main()

"""Additional positive source proofs and separate fallback checks for B.
No source absence inferred from an empty output or API failure."""
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone,date
from statistics import median,mean
from v33_unified_sources import read,write
from v33_stage8_audit import close,check_slot
from v33_official_score_contract import finite
from v33_official_readiness import expected
from v33_strategy_eligibility_b import digest
from v33_final_eligibility_certification import dt,same
from v33_unified_base_recovery import annual_valid,hierarchy
from v33_unified_six_recovery import valid_filing,op_row,signature,frac
from fundamental_candidate import derive,slots,profit_change
from leading_approved_classification_v4 import industrial
from leading_direct_source_final import ev_ebitda
from leading_industry_consensus_cd import parse_revision,evaluate_industry
from leading_naver_consensus_expand import annual,surprise
from leading_naver_net_revision_recovery import parse as net_revision
from final_leading_model import score_groups,curve,percentile,CURVES,LOWER,PEER_FACTORS
from forecast_score_policy import forecast_fraction
from leading_fundamental_inputs import receipt_day
def extend(rows,src,stamp,issues,proofs):
    root=Path("integration");fs=root/"audit-unified-sources";cut=date.fromisoformat(stamp);now=datetime.now(timezone.utc)
    md={r["ticker"]:r for r in read(root/"audit-fresh-dart/records.json")}
    market={r["ticker"]:r for r in read("market/audit-fresh-evaluation/raw_market_top300.json")}
    master={r["market_record"]["ticker"]:r for r in read("market/audit-fresh-evaluation/security_master_audit.json")}
    kis=read("market/audit-fresh-kis/market.json");krx=read("four/audit-unified-four/krx_raw.json")
    meta=read("certification-download/artifact-metadata.json")
    assert all(not a["expired"] and dt(a["created_at"]) and dt(a["created_at"])<=now for a in meta.values())
    by={r["ticker"]:r for r in rows};sb={r["ticker"]:r for r in src};ids=set(by)
    forecasts=read(fs/"records.json");rev=read(fs/"industry.json")
    wics={r["ticker"]:r.get("wics",{}).get("code") for r in read("wics/raw_records.json")}
    ind=evaluate_industry(sorted(ids),rev,wics,stamp)
    rawannual={};metrics={};checks=[];counts=Counter();peer_cache={}
    def identity(t):
        d=md.get(t,{});m=master.get(t,{});r=by.get(t,{})
        return bool(r and m.get("status")=="master_received" and m.get("master",{}).get("share_type")=="보통주" and d.get("classification_known") and d.get("corp_code")==r.get("corp_code") and d.get("financial_model")==r.get("financial_model") and market[t]["name"]==r["name"])
    for t in ids:
        d=md[t];p=root/"audit-fresh-dart/raw"/(t+".json")
        if not identity(t) or not p.exists():continue
        a=read(p);scope=d.get("scope");ref=d.get("receipt")
        if not annual_valid(a,d["corp_code"],scope,cut.year-1,cut,ref):continue
        vals=derive(a,cut.year-1,scope,market[t]["market_cap"],d["financial_model"]);rawannual[t]=(a,d,vals)
        mm={}
        for factor,group in slots(vals,d["financial_model"]).items():
            for k,metric in group.items():
                if factor=="valuation" or k=="stability" and d["financial_model"] not in (None,"operating_holding"):continue
                v=vals.get(metric,{})
                if finite(v.get("value")):mm[k]=(v["value"],metric)
        if d["financial_model"] in (None,"operating_holding") and scope=="CFS":
            for k,v in industrial(a).items():
                if k not in ("stability","cash") and finite(v):mm[k]=(v,k)
        metrics[t]=mm
    def origin(t,k,e):
        if not identity(t) or not isinstance(e,dict) or not finite(e.get("value")):return None
        v=e["value"];ref=e.get("source_ref","")
        if ref=="KIS direct adjusted-price/flow "+t and e.get("asof")==stamp and e.get("metric_id")==k and close(v,kis["records"][t].get("flow",{}).get(k,kis["records"][t].get("price",{}).get(k))):
            return "exact KIS market observation"
        if t in rawannual:
            a,d,vals=rawannual[t];ref0="OpenDART receipt "+d["receipt"];m=metrics[t].get(k)
            if m and ref==ref0 and e.get("metric_id")==m[1] and e.get("asof")==f"{cut.year-1}-12-31" and receipt_day(d["receipt"]).isoformat()==e.get("available_on") and close(v,m[0]) and same(e,d["metrics"].get(k,{}),("value","basis","metric_id","asof","available_on","source_ref")):
                return "exact annual DART raw filing and recomputed metric"
            if k in ("earnings_value","book_value") and ref==ref0+" + KRX same-session market capitalization" and e.get("scope")==d["scope"] and e.get("receipt")==d["receipt"] and e.get("asof")==stamp and e.get("metric_id")==("per" if k=="earnings_value" else "pbr") and close(v,vals.get(e["metric_id"],{}).get("value")) and v>0:
                return "dated annual DART denominator and exact KRX market cap"
        return None
    def raw_forecast(t,k):
        e=forecasts.get(t,{}).get("base" if k=="op_forecast_growth" else "leading",{}).get(k,{})
        if k=="op_forecast_growth":kind="annual";flag="2";frq="0"
        elif k=="op_revision_30d":kind="op_revision";flag="5";frq="0"
        else:kind="quarter";flag="5";frq="1"
        p=fs/"raw"/(t+"-"+kind+".json")
        if not p.exists():return None
        x=read(p);pa=x.get("params",{})
        if pa.get("cmp_cd")!=t or pa.get("sDT")!=stamp.replace("-","") or str(pa.get("flag"))!=flag or str(pa.get("frq"))!=frq or not dt(x.get("retrieved_at")) or dt(x["retrieved_at"])>now:return None
        if flag=="5" and str(pa.get("acc_cd"))!="121500":return None
        if k=="op_forecast_growth":
            z=annual(x["payload"],cut.year);fields=("value","actual","forecast","scope","period_end")
        elif k=="op_revision_30d":
            a=fs/"raw"/(t+"-industry_annual.json")
            if not a.exists():return None
            y=read(a);p2=y["params"]
            if any(p2.get(q)!=pa.get(q) for q in ("cmp_cd","sDT","finGubun")) or str(p2.get("flag"))!="2" or not dt(y.get("retrieved_at")) or dt(y["retrieved_at"])>now:return None
            z,why=parse_revision(y["payload"],x["payload"],pa["finGubun"],t,cut)
            if why:return None
            fields=("value","scope","period_end","prior_date","current_date","prior","current")
        else:
            z=surprise(x["payload"],cut);fields=("value","period_end")
        return e if z and same(z,e,fields) else None
    def peer(t):
        if t in peer_cache:return peer_cache[t]
        a=fs/"raw"/(t+"-industry_annual.json");b=fs/"raw"/(t+"-op_revision.json")
        peer_cache[t]=False
        if not a.exists() or not b.exists():return False
        x,y=read(a),read(b);pa,pb=x["params"],y["params"]
        if any(j.get("cmp_cd")!=t or j.get("sDT")!=stamp.replace("-","") or str(j.get("frq"))!="0" for j in (pa,pb)) or str(pa.get("flag"))!="2" or str(pb.get("flag"))!="5" or str(pb.get("acc_cd"))!="121500" or pa.get("finGubun")!=pb.get("finGubun"):return False
        if not all(dt(j.get("retrieved_at")) and dt(j["retrieved_at"])<=now for j in (x,y)):return False
        z,why=parse_revision(x["payload"],y["payload"],pb["finGubun"],t,cut)
        peer_cache[t]=bool(not why and z and same(z,rev.get(t,{}),("value","scope","period_end","prior_date","current_date","prior","current","source_ref")))
        return peer_cache[t]
    def put(t,f,k,z,method,extra=None):
        proofs[t,f,k]={"ticker":t,"family":f,"slot":k,"slot_sha256":digest(z),**dict.fromkeys(("formula","origin","timing","hierarchy","peer_dependencies"),True),"method":method,**(extra or {})}
        counts[method]+=1
    # Direct origin proof and exact comparable pool reconstruction using the
    # unchanged contract. Refuse unresolved external peer dependencies.
    for r in rows:
        t=r["ticker"];o=sb[t]
        if not identity(t):continue
        for f in ("base","leading"):
            replay=score_groups(o,src,expected(r["financial_model"],f),cut,f=="leading")["detail"]
            for k,z in r[f]["detail"].items():
                key=t,f,k
                if key in proofs or not finite(z["points"]):continue
                e=z.get("evidence") or {};v=e.get("value");m=z.get("alternative_metric")
                rr=replay[k];known=issues[key]
                # Positive proof may resolve only an explicitly addressed issue.
                if known-{"exact_source_time_review","fallback_higher_priority_admission_review"}:continue
                if not m and not known and close(v,rr.get("value")) and close(z["points"],rr.get("points")) and origin(t,k,e):
                    if k in CURVES:put(t,f,k,z,origin(t,k,e));continue
                    # score_groups uses basis, metric, scope/date, direction and model.
                    # Match its chosen level, and verify every member in that pool.
                    level=rr.get("peer_level");factor=z["factor"];lower=e.get("lower_better",k in LOWER)
                    def match(q):
                        x=q["metrics"].get(k,{})
                        if q.get("excluded") or not finite(x.get("value")) or x.get("verified") is not True:return False
                        if any(x.get(a)!=e.get(a) for a in ("basis","metric_id","asof")) or x.get("lower_better",k in LOWER)!=lower:return False
                        from final_leading_model import observed,SPECIAL_RELATIVE
                        if not observed(x,cut):return False
                        if factor in PEER_FACTORS and q["financial_model"]!=o["financial_model"]:return False
                        if factor in ("valuation","industry_relative"):
                            if factor=="industry_relative" and (o["financial_model"] in SPECIAL_RELATIVE or o["financial_model"]=="direct_bank"):return True
                            a,b=str(o.get("industry_code") or ""),str(q.get("industry_code") or "")
                            if level=="wics":return bool(o.get("wics_code") and o["wics_code"]==q.get("wics_code"))
                            if level=="parent":return a.isdigit() and b.isdigit() and len(a)>=2 and len(b)>=2 and a[:2]==b[:2]
                            return bool(a and a==b)
                        return True
                    pool={q["ticker"]:q["metrics"][k] for q in src if match(q)}
                    if len(pool)==rr.get("peer_count") and len(pool)>=3 and all(origin(p,k,x) for p,x in pool.items()):
                        q=percentile(v,[x["value"] for x in pool.values()],lower,3)
                        if finite(q) and close(z["points"],round(z["weight"]*q,6)):
                            put(t,f,k,z,"verified direct origin and complete scoring peer pool",{"peer_tickers":sorted(pool)});continue
                if not m and not known and k in ("op_forecast_growth","op_revision_30d","earnings_surprise"):
                    x=raw_forecast(t,k)
                    if x and close(v,x["value"]) and x.get("source_ref")==z.get("source_ref") and e.get("date")==stamp:
                        q=curve(k,v) if k=="op_forecast_growth" else forecast_fraction(k,v,"broker_consensus")
                        if close(z["points"],round(z["weight"]*q,6)):put(t,f,k,z,"reparsed direct dated Naver source");continue
                if not m and not known and k=="earnings_revision":
                    p=Path("base/raw")/(t+"-net.json")
                    if p.exists():
                        x=read(p);pa=x["params"]
                        if pa.get("cmp_cd")==t and pa.get("sDT")==stamp.replace("-","") and str(pa.get("frq"))=="0" and dt(x.get("retrieved_at")) and dt(x["retrieved_at"])<=now:
                            a,why=net_revision(x["net"],x["annual"],cut)
                            if not why and a and same(a,e,("value","prior","current","prior_date","current_date","period_end","provider_scope")) and close(z["points"],round(z["weight"]*forecast_fraction(k,v,"broker_consensus"),6)):
                                put(t,f,k,z,"reparsed net income consensus source");continue
                if k=="trading_value" and not m and not known and krx["calendar_ok"]:
                    pool={p:x for p,x in krx["trading_value"][stamp.replace("-","")].items() if p in ids and finite(x) and x>=0}
                    q=percentile(v,list(pool.values()),False,5) if close(v,pool.get(t)) else None
                    if len(pool)==e.get("peer_count") and finite(q) and close(z["points"],round(z["weight"]*q,6)) and all(identity(p) for p in pool):
                        put(t,f,k,z,"exact KRX trading value and full observed peer pool",{"peer_tickers":sorted(pool)});continue
                if k=="turnover_growth" and not m and not known and krx.get("calendar_ok"):
                    ds=krx["days"][-25:]; vv=[krx["trading_value"].get(d,{}).get(t) for d in ds]
                    if len(ds)==25 and ds==e.get("session_dates") and vv==e.get("trading_values") and all(finite(x) and x>=0 for x in vv) and mean(vv[:20])>0:
                        x=100*(mean(vv[-5:])/mean(vv[:20])-1)
                        if close(v,x) and close(z["points"],round(z["weight"]*curve(k,x),6)):
                            put(t,f,k,z,"exact KRX 25-session turnover replay");continue
                # Distinguish fallback raw/metric validation from proof of
                # higher-priority absence. Do not promote the former alone.
                if m:
                    reason="higher_priority_or_peer_evidence_not_complete";raw_ok=False
                    if k=="earnings_value" and m in ("ev_ebitda","psr") and t in rawannual:
                        a,d,vals=rawannual[t];vals=dict(vals)
                        ev=ev_ebitda(a,market[t]["market_cap"],d["scope"]) if r["financial_model"] in (None,"operating_holding") else None
                        if ev:vals["ev_ebitda"]=ev
                        raw_ok=hierarchy(vals)==m and close(vals.get(m,{}).get("value"),v) and e.get("receipt")==d["receipt"] and e.get("scope")==d["scope"]
                        reason="valuation hierarchy verified; full peer-source verification pending" if raw_ok else reason
                    elif m in ("quarterly realized improvement persistence","quarterly realized trend deviation"):
                        xs=e.get("filings",[]);matched=[]
                        for q,j in enumerate(xs,1):
                            p=root/"audit-unified-six/dart_raw"/f"{t}-{cut.year}-{q}-{j.get('scope')}.json"
                            if not p.exists():
                                p=Path("resume-quarterly/dart_raw")/p.name
                            if not p.exists():break
                            raw=read(p)
                            if not valid_filing(raw,r["corp_code"],j["scope"],cut.year,q,cut):break
                            a=op_row(raw,j["scope"],q)
                            if a!=j:break
                            matched.append(a)
                        if len(matched)==3 and signature(matched):
                            a,b,c=matched;gs=[profit_change(x["op"],x["op_prev"]) for x in matched]
                            if all(finite(x) for x in gs):
                                if m=="quarterly realized improvement persistence":x=100*sum(1 if d>0 else .5 if d==0 else 0 for d in (gs[1]-gs[0],gs[2]-gs[1]))/2;q=x/100
                                else:
                                    x=profit_change(c["op"],c["op_prev"]+((a["op"]-a["op_prev"])+(b["op"]-b["op_prev"]))/2);q=frac(x,40) if finite(x) else None
                                raw_ok=close(x,v) and finite(q) and close(z["points"],round(z["weight"]*q,6))
                        if raw_ok and not known and all(receipt_day(x["receipt"]) and receipt_day(x["receipt"])<=cut for x in matched):
                            put(t,f,k,z,"exact DART quarterly filings and formula; priority accepted by policy",{"hierarchy_basis":"user_policy","filing_receipts":[x["receipt"] for x in matched]})
                            reason="source and formula verified; priority accepted by policy"
                        else:reason="quarterly raw and formula verified; other source checks pending" if raw_ok else reason
                    checks.append({"ticker":t,"family":f,"slot":k,"method":m,"raw_and_formula_partial_pass":raw_ok,"remaining":reason})
    write("audit-strategy-b/fallback_checks.json",checks)
    return dict(counts),{"examined":len(checks),"partial_raw_pass":sum(x["raw_and_formula_partial_pass"] for x in checks)}

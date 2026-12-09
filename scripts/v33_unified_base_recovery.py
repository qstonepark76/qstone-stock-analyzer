"""Current-universe missing base-slot recovery; diagnostic only.
No prior candidate scores are inputs to new slot calculations. Existing
current-date B slots are preserved; each new slot is calculated from values.
"""
import json,time, re
from datetime import date,datetime,timedelta
from collections import Counter,defaultdict
from pathlib import Path
from statistics import mean,median
import requests
from bs4 import BeautifulSoup
from final_leading_model import finite,curve,percentile
from v33_official_score_contract import aggregate,combine,rank_and_grade,FAMILIES
from v33_unified_sources import read,write
from v33_preferred_sources import page_identity_ok,preferred_date,chart_revision
from v33_unified_priority_four import monthly
from leading_naver_ajax_contract import HOST,KST,embedded
from leading_naver_direct_ajax_probe import defaults
from leading_naver_net_revision_recovery import parse as net_revision
from leading_report_earnings_revision import score as report_revision
from leading_direct_source_final import ev_ebitda
from leading_approved_industrial_v3 import industrial
from leading_approved_special_v2 import pick
from leading_approved_classification_v4_rules import bank_ratio
from fundamental_candidate import derive,select,number
from metric_quality import source_check,account_check
from leading_fundamental_inputs import receipt_day
from forecast_score_policy import forecast_fraction
from outlook_candidate import broker_key,RATINGS
from collect import DART_KEY
OUT=Path("audit-unified-base-recovery")
ORDINARY=(None,"operating_holding")
def day(s):
    try:return date.fromisoformat(str(s)[:10])
    except (ValueError,TypeError):return None
def missing(row,k,f="base"):
    z=row[f]["detail"].get(k)
    return z is not None and (not finite(z.get("points")) or z.get("policy_zero"))
def hierarchy(vals):
    # A valid positive PER is not replaced simply to obtain more peers.
    for k in ("per","ev_ebitda","psr"):
        if finite(vals.get(k,{}).get("value")) and vals[k]["value"]>0:return k
    return None
def annual_valid(raw,corp,scope,year,cut,receipt=None):
    if not corp or not source_check(raw,year,scope):return False
    refs={str(x.get("rcept_no")) for x in raw}
    ref=next(iter(refs));d=receipt_day(ref)
    return bool(d and date(year,12,31)<=d<=cut and (receipt is None or ref==receipt) and all(str(x.get("corp_code") or "")==corp for x in raw))
def series_latest(soup,key,cut):
    for c in embedded(soup):
        h=defaultdict(set)
        for x in c["series"].get(key,[]):
            d=day(x.get("date"));v=x.get("value")
            if d and d<=cut and finite(v):h[d].add(v)
        valid=[d for d,vs in h.items() if len(vs)==1 and 0<=(cut-d).days<=7]
        if valid:
            d=max(valid);return d,next(iter(h[d]))
    return None
def reusable_monthly_target(ticker, item, prior_row, current_row, cut, prior_session):
    """Recompute a valid prior monthly observation; never copy old points or close."""
    if (not prior_row or prior_row.get("ticker")!=ticker or current_row.get("ticker")!=ticker
            or not current_row.get("corp_code") or prior_row.get("corp_code")!=current_row.get("corp_code")
            or prior_row.get("name")!=current_row.get("name")
            or prior_row.get("financial_model")!=current_row.get("financial_model")
            or item.get("alternative_metric")!="published_monthly_target"):
        return None
    e=item.get("evidence") or {}
    a,b=day(e.get("prior_date")),day(e.get("current_date"))
    x,y=e.get("prior_target"),e.get("current_target")
    if (not a or not b or not a<b<=prior_session<=cut or not 0<=(cut-b).days<=7
            or not 20<=(b-a).days<=45 or not all(finite(v) and v>0 for v in (x,y))
            or e.get("source_ref")!=HOST+"/v3/company/c1010001.aspx?cmp_cd="+ticker):
        return None
    v=100*(y/x-1)
    if not finite(e.get("value")) or abs(v-e["value"])>1e-7:return None
    return {**e,"value":v,"archive_source_date":b.isoformat(),"archive_observed_session":prior_session.isoformat(),"archive_recomputed":True}

def main():
    before=read("prior-four/audit-unified-engine/summary.json");stamp=before["asof"];cut=date.fromisoformat(stamp);year=cut.year-1
    rows=read("prior-four/audit-unified-engine/records.json");ledger={x["ticker"]:x for x in read("prior-four/audit-unified-engine/source_ledger.json")}
    assert 1<=len(rows)==len(ledger)<=300
    assert len({x["corp_code"] for x in rows})==len(rows)
    by={x["ticker"]:x for x in rows};ids=set(by);wics={x["ticker"]:x for x in read("wics/raw_records.json")}
    md={x["ticker"]:x for x in read("audit-fresh-dart/records.json")}
    current={x["ticker"]:x for x in read("audit-fresh-evaluation/raw_market_all.json")}
    assert read("audit-fresh-evaluation/summary.json")["asof"]==stamp
    counts=Counter();errors=Counter();values=defaultdict(dict);pools=defaultdict(dict);new=defaultdict(dict);retrieved=datetime.now(KST).isoformat()
    def add(t,k,e,q,alt=None,f="base"):
        if not missing(by[t],k,f) or not finite(e.get("value")) or not finite(q) or not 0<=q<=1 or not e.get("source_ref"):return
        z=by[t][f]["detail"][k]
        z.update(points=round(z["weight"]*q,6),policy_zero=False,policy_points=None,status="current raw-source recovery diagnostic",source_ref=e["source_ref"],evidence=e)
        if alt:z["alternative_metric"]=alt
        new[t][f+"|"+k]={"evidence":e,"fraction":q,"alternative_metric":alt}
        counts[f+"|"+k]+=1
    def evidence(v,basis,ref,scope,period,**kw):
        d=receipt_day(ref)
        return {"value":v,"basis":basis,"source_ref":"OpenDART receipt "+ref,"receipt":ref,"scope":scope,"asof":period,"available_on":d.isoformat(),"retrieved_at":retrieved,**kw}
    # Restore the omitted current trading-value base slot from four-slot KRX
    # archive, not the turnover-growth score. Identical raw session and KRW.
    krx=read("prior-four/audit-unified-four/krx_raw.json")
    if krx.get("asof")==stamp and krx.get("calendar_ok"):
        vv={t:v for t,v in krx["trading_value"][cut.strftime("%Y%m%d")].items() if t in ids and finite(v) and v>=0}
        for t,v in vv.items():
            q=percentile(v,list(vv.values()),False,5)
            if q is not None:add(t,"trading_value",{"value":v,"source_ref":"KRX same session ACC_TRDVAL","basis":"daily trading value KRW","asof":stamp,"available_on":stamp,"peer_count":len(vv),"retrieved_at":krx.get("retrieved_at")},q)
    # Annual current targets plus documented comparison-only peer raw filings.
    # Keep accounting scope, model, period and valuation metric separate.
    archive=Path("reuse-peers/audit-wider-peers");pm={x["ticker"]:x for x in read(archive/"peers.json")}
    o=read("observations/observations.json");oldpeer={x["ticker"]:x for x in o.get("comparison_peers",[])}
    def groups(t,m,scope,code,w):
        gs=[]
        if code:gs.append(("exact",str(code),m,scope))
        if w:gs.append(("wics",w,m,scope))
        # Existing approved staged relative financial comparisons permit
        # parent KSIC, not industry-earnings economic similarity inference.
        if str(code).isdigit() and len(str(code))>=2:gs.append(("parent",str(code)[:2],m,scope))
        return gs
    groups_by={};meta={}
    for t in sorted(ids|set(pm)):
        peer=t not in ids
        if peer and (t not in oldpeer or t not in current or oldpeer[t].get("excluded") or current[t].get("name")!=oldpeer[t].get("name")):continue
        m=oldpeer[t].get("financial_model") if peer else by[t]["financial_model"]
        d=pm[t] if peer else md[t];corp=d.get("corp_code");scope=d.get("scope") or ("CFS" if peer else None)
        p=(archive/"source-rows" if peer else Path("audit-fresh-dart/raw"))/(t+".json")
        if not p.exists():continue
        raw=read(p);ref=d.get("receipt")
        if peer:
            refs=d.get("receipts",[])
            if len(refs)!=1:continue
            ref=refs[0]
        if not annual_valid(raw,corp,scope,year,cut,ref):continue
        if not peer and corp!=by[t]["corp_code"]:continue
        cap=current.get(t,{}).get("market_cap")
        if not finite(cap) or cap<=0:continue
        code=oldpeer[t].get("industry_code") if peer else by[t].get("industry_code")
        w=wics.get(t,{}).get("wics",{}).get("code")
        gs=groups(t,m,scope,code,w);groups_by[t]=gs;meta[t]=(corp,scope,m,ref)
        vals=derive(raw,year,scope,cap,m)
        if m not in ("reit","investment_holding"):
            for k in ("per","pbr","psr"):
                z=vals.get(k,{})
                if finite(z.get("value")) and z["value"]>0:
                    values[t][k]=evidence(z["value"],"annual "+k+"; latest KRX market cap",ref,scope,stamp,metric_id=k,market_cap=cap,denominator_available_on=receipt_day(ref).isoformat(),account_ids=z.get("account_ids"))
                    values[t][k]["available_on"]=stamp
            if m in ORDINARY:
                z=ev_ebitda(raw,cap,scope)
                if z:values[t]["ev_ebitda"]={**evidence(z["value"],z["basis"],ref,scope,stamp,metric_id="ev_ebitda",market_cap=cap),**z,"available_on":stamp}
        if m in ORDINARY:
            for k,v in industrial(raw).items():
                if finite(v):values[t][k]=evidence(v,k,ref,scope,f"{year}-12-31",metric_id=k)
        if m in ("bank_group","direct_bank"):
            z=bank_ratio(raw,year,scope)
            if z:values[t]["net_interest_assets_pct"]={**evidence(z["value"],"annual net interest / average assets",ref,scope,f"{year}-12-31"),**z}
            n=pick(raw,("IS","CIS","BS"),("dart_NetInterestMargin",),("순이자마진","순이자마진(NIM)"))
            v=number(n,"thstrm_amount")
            if isinstance(n,dict) and str(n.get("currency") or "").strip() in ("%","percent") and finite(v) and 0<=v<=20:values[t]["nim_pct"]=evidence(v,"explicit annual NIM percentage",ref,scope,f"{year}-12-31")
        if finite(vals.get("sales_cagr",{}).get("value")):values[t]["two_year_cagr"]=evidence(vals["sales_cagr"]["value"],"two elapsed annual years",ref,scope,f"{year}-12-31")
        # Prior annual filings must share exact issuer, account and scope.
        old=Path("prior/recovered-prior")/(t+".json")
        if not peer and old.exists():
            p2=read(old)
            if annual_valid(p2,corp,scope,year-1,cut):
                a,b=select(raw,"sales"),select(p2,"sales")
                if account_check([a,b]) and str(a["account_id"]).replace("ifrs-full_","").replace("ifrs_","")==str(b["account_id"]).replace("ifrs-full_","").replace("ifrs_",""):
                    x,y=number(a,"thstrm_amount"),number(b,"bfefrmtrm_amount")
                    if all(finite(v) and v>0 for v in (x,y)):values[t]["three_year_cagr"]=evidence(100*((x/y)**(1/3)-1),"three elapsed annual years",ref,scope,f"{year}-12-31",prior_receipt=str(b["rcept_no"]),sales_end=x,sales_start=y)
        for k,e in values[t].items():
            for g in gs:pools[k,g][t]=e["value"]
            if k in ("stability","cash","net_interest_assets_pct","nim_pct"):pools[k,("all",m,scope)][t]=e["value"]
        counts["peer_raw" if peer else "target_raw"]+=1
    for t in ids:
        if t not in meta:continue
        corp,scope,m,ref=meta[t];vv=values[t];gs=groups_by[t]
        for k,choices in (("earnings_value",(hierarchy(vv),)),("book_value",("pbr",)),("sales_cagr",("three_year_cagr","two_year_cagr")),("operating_return_on_assets",("operating_return_on_assets",)),("asset_turnover",("asset_turnover",)),("cash_assets_return_pct",("cash_assets_return_pct",)),("margin_stability",("margin_stability",)),("stability",("stability",)),("cash",("cash",)),("net_interest_assets_pct",("net_interest_assets_pct","nim_pct"))):
            if not missing(by[t],k):continue
            for metric in choices:
                e=vv.get(metric)
                if not e:continue
                group_order=[("all",m,scope)] if k in ("stability","cash","net_interest_assets_pct") else gs
                if k in ("earnings_value","book_value") and m not in ORDINARY:group_order=gs
                for g in group_order:
                    pool=pools[metric,g]
                    lower=k in ("earnings_value","book_value","margin_stability","stability")
                    q=percentile(e["value"],list(pool.values()),lower,5 if k in ("stability","cash") else 3)
                    if q is None:continue
                    add(t,k,{**e,"peer_values":pool,"peer_group":g,"peer_count":len(pool)},q,metric if metric!=k else None);break
                if not missing(by[t],k):break
    # Actual monthly target chart with its original dates; latest KRX close
    # used for upside, not stale chart close. New publication retrieval date
    # explicitly retained for separate official release audit.
    four=read("prior-four/audit-unified-four/records.json")
    for t in ids:
        z=four.get(t,{}).get("target_consensus_monthly_revision",{})
        if z.get("alternative_metric")!="published_monthly_target":continue
        e=z["evidence"];target=e.get("current_target");d=day(e.get("current_date"))
        if not d or not 0<=(cut-d).days<=7 or not finite(target) or target<=0:continue
        add(t,"target_revision",e,0 if e["value"]==0 else curve("target_revision",e["value"]),"published_monthly_target")
        close=ledger[t].get("close")
        if finite(close) and close>0:
            v=100*(target/close-1)
            add(t,"upside",{**e,"value":v,"target":target,"close":close,"market_date":stamp,"source_ref":e["source_ref"]+"; KRX close"},0 if v<=0 else curve("upside",v),"published_target_vs_current_close")
    # A prior direct Naver monthly series remains valid for the same seven-day
    # window as a newly fetched series. Use only for missing slots; retain
    # actual observation dates and compute upside from today's selected close.
    prior_dir=Path("incremental-monthly")
    if (prior_dir/"provenance.json").is_file():
        meta=read(prior_dir/"provenance.json")
        prior_stamp=day(meta.get("asof"))
        old_four=read(prior_dir/"audit-unified-four/records.json")
        old_rows={r["ticker"]:r for r in read(prior_dir/"audit-unified-engine/records.json")}
        assert prior_stamp and prior_stamp<=cut and read(prior_dir/"audit-unified-four/summary.json")["asof"]==meta["asof"]
        for t in sorted(ids):
            if not (missing(by[t],"target_revision") or missing(by[t],"upside")):continue
            e=reusable_monthly_target(t,old_four.get(t,{}).get("target_consensus_monthly_revision",{}),old_rows.get(t),by[t],cut,prior_stamp)
            if e is None:continue
            e={**e,"source_archive_run":meta["run_id"]}
            add(t,"target_revision",e,0 if e["value"]==0 else curve("target_revision",e["value"]),"published_monthly_target")
            close=ledger[t].get("close")
            if finite(close) and close>0:
                v=100*(e["current_target"]/close-1)
                add(t,"upside",{**e,"value":v,"target":e["current_target"],"close":close,"market_date":stamp,"source_ref":e["source_ref"]+"; KRX close"},0 if v<=0 else curve("upside",v),"published_target_vs_current_close")
            counts["prior_monthly_source_reused"]+=1
    # Reuse actual verified report ledger, latest per broker, with direct
    # numeric net-income parser first. Reports only as fallback.
    reports=defaultdict(lambda:defaultdict(list));extracted=defaultdict(list)
    for p in ("data/analyst_reports.json","roadmap/reports-2026-11-27.json"):
        if not Path(p).exists():continue
        xs=read(p);xs=xs.get("reports",[]) if isinstance(xs,dict) else xs
        for x in xs:
            t=x.get("ticker");b=broker_key(x.get("broker"));d=day(x.get("published_at"));src=x.get("source_url") or x.get("detail_url")
            if t in ids and b and d and 0<=(cut-d).days<=90 and str(src or "").startswith("https://stock.naver.com/research/company/"):reports[t][b].append({**x,"source_url":src})
    for e in read("reports/extracted_values.json"):
        if e.get("ticker") in ids:extracted[e["ticker"]].append(e)
    s=requests.Session();s.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/json","Referer":"https://stock.naver.com/"});stop=False
    def get(path,params,ref):
        nonlocal stop
        if stop:return None
        try:
            h=s.get(HOST+path,params=params,headers={"Referer":ref},timeout=(5,15),allow_redirects=False);counts["naver_http_"+str(h.status_code)]+=1
            if h.status_code in (401,403,429):stop=True;return None
            if h.status_code!=200 or len(h.content)>5*1024*1024:return None
            return h.content
        except requests.RequestException as e:errors[type(e).__name__]+=1;return None
        finally:time.sleep(.7)
    for i,t in enumerate(sorted(ids),1):
        if missing(by[t],"rating"):
            raw=get("/v3/company/c1010001.aspx",{"cmp_cd":t},"https://stock.naver.com/")
            if raw:
                soup=BeautifulSoup(raw,"html.parser")
                if page_identity_ok(defaults(soup,"hidCMP_CD"),t):
                    r=series_latest(soup,"deg",cut)
                    if r and 1<=r[1]<=5:
                        v=.75*(r[1]-1)
                        add(t,"rating",{"value":v,"provider_rating":r[1],"date":r[0].isoformat(),"retrieved_at":datetime.now(KST).isoformat(),"source_ref":HOST+"/v3/company/c1010001.aspx?cmp_cd="+t,"basis":"published 1-5 mapped to 0-3"},curve("rating",v))
            if missing(by[t],"rating"):
                ev=[]
                for b,rs in reports[t].items():
                    d=max(x["published_at"] for x in rs);top=[x for x in rs if x["published_at"]==d];v={RATINGS.get(x.get("rating")) for x in top}
                    if len(v)==1 and None not in v:ev.append({"broker":b,"value":next(iter(v)),"date":d,"source_ref":top[0]["source_url"]})
                if ev:
                    v=median(x["value"] for x in ev);add(t,"rating",{"value":v,"reports":ev,"source_ref":"verified Naver published report ratings","date":stamp},curve("rating",v),"actual_report_rating")
        if missing(by[t],"earnings_revision"):
            page="/v3/company/c1050001.aspx";ref=HOST+page+"?cmp_cd="+t;raw=get(page,{"cmp_cd":t},"https://stock.naver.com/")
            if raw:
                soup=BeautifulSoup(raw,"html.parser");provider=defaults(soup,"hidDT");scope=defaults(soup,"conGubun3")
                opt=soup.find(id="itemSupItem");opt=opt.find("option",value="122700") if opt else None
                provider=preferred_date(provider,cut)
                scope=scope or defaults(soup,"conGubun1")
                if page_identity_ok(defaults(soup,"hidCMP_CD"),t) and scope:
                    # Use earlier same-date annual contract if present.
                    p=Path("audit-unified-sources/raw")/(t+"-industry_annual.json");a=None
                    if p.exists():
                        x=read(p);pa=x.get("params",{})
                        if pa.get("cmp_cd")==t and pa.get("sDT")==provider and pa.get("finGubun")==scope:a=x["payload"]
                    params={"cmp_cd":t,"sDT":provider,"finGubun":scope,"frq":0,"chartType":"svg"};ep="/v3/company/ajax/c1050001_data.aspx"
                    try:
                        if a is None:
                            raw=get(ep,{**params,"flag":"2"},ref);a=json.loads(raw) if raw else None
                        raw=get(ep,{**params,"flag":"5","acc_cd":"122700"},ref);b=json.loads(raw) if raw else None
                        if b is not None:write(OUT/"raw"/(t+"-net.json"),{"params":params,"annual":a,"net":b,"retrieved_at":datetime.now(KST).isoformat()})
                        z,why=net_revision(b,a,cut)
                        z=z or chart_revision(b,cut,net=True)
                        if z:add(t,"earnings_revision",{**z,"date":stamp,"source_ref":HOST+ep+"?cmp_cd="+t+"&flag=5&acc_cd=122700","retrieved_at":datetime.now(KST).isoformat()},forecast_fraction("earnings_revision",z["value"],"broker_consensus"))
                        elif why:errors["net_"+why]+=1
                    except (ValueError,TypeError,KeyError):errors["net_parse_error"]+=1
                else:errors["net_page_contract"]+=1
            if missing(by[t],"earnings_revision"):
                latest={b:max(x["published_at"] for x in rs) for b,rs in reports[t].items()}
                # Refuse to silently use an old PDF where a newer report exists.
                eligible=[e for e in extracted[t] if broker_key(e.get("broker")) in latest and str(e.get("period_end"))==f"{cut.year}-12-31" and day(e.get("published_at")) and day(e["published_at"])<=cut]
                z=report_revision(eligible,cut,latest) if eligible else None
                if z:add(t,"earnings_revision",{k:v for k,v in z.items() if k!="points_out_of_2"}|{"source_ref":"published annual net income report revisions","date":stamp},forecast_fraction("earnings_revision",z["value"],z["source_kind"]),"actual_report_revision")
        if i%25==0:
            write(OUT/"partial.json",dict(new));print("BASE RECOVERY PROGRESS",i,len(ids),dict(counts),flush=True)
    # Recalculate actual vs policy coverage from slot details, not an average
    # of historical percentages. Verify leading slots untouched.
    for r in rows:
        r["base"]=aggregate(r["base"]["detail"]);r["leading"]=aggregate(r["leading"]["detail"]);r["combined"]=combine(r["base"],r["leading"])
    slots=defaultdict(Counter)
    for r in rows:
        for f in ("base","leading"):
            for k,z in r[f]["detail"].items():
                q=slots[f+"|"+k];q["total"]+=1;q["actual"]+=int(finite(z["points"]));q["policy_zero"]+=int(z["policy_zero"])
    actual={f:mean(r[f]["coverage"] for r in rows) for f in FAMILIES}
    policy={f:mean(r[f]["policy_coverage"] for r in rows) for f in FAMILIES}
    assert abs(actual["leading"]-before["actual_coverage"]["leading"])<1e-8
    result={"asof":stamp,"universe":len(rows),"before":before["actual_coverage"],"actual_coverage":actual,"policy_coverage":policy,"actual_complete":{f:len(rank_and_grade(rows,f)) for f in FAMILIES},"counts":dict(counts),"errors":dict(errors),"naver_stopped":stop,"slots":dict(slots),"official_ranking":False,"official_rank_count":0,"blocking":["issuer guidance and own forecast qualification not yet connected","remaining quarterly/TTM and holding regulatory gaps","leading fallback gaps and archived parity","publication timing and performance archive"],"note":"Previous current B run preserved. All added scores recomputed from observed values; no frozen points copied."}
    write(OUT/"new_evidence.json",dict(new));write(OUT/"records.json",rows);write(OUT/"summary.json",result)
    print("B BASE RECOVERY SUMMARY",json.dumps({k:v for k,v in result.items() if k!="slots"},ensure_ascii=False),flush=True)
    print("B BASE RECOVERY SLOTS",json.dumps(dict(slots),ensure_ascii=False),flush=True)
if __name__=="__main__":main()

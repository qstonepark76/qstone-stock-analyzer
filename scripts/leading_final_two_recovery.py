"""User-approved final two alternative metrics. Candidate-only archived replay.
Retain original slots, explicit source evidence and independent missing states.
"""
import json,re,time,requests,fitz
from pathlib import Path
from collections import Counter,defaultdict
from datetime import date,timedelta
from statistics import median
from final_leading_model import finite
from leading_industry_consensus_cd import read,write
from leading_approved_alternatives import add,summarize_rows,slots_report
from leading_final_coverage_audit import report
from fundamental_candidate import select,number,profit_change
from metric_quality import source_check,account_check
from leading_fundamental_inputs import receipt_day
from leading_true_cagr import fetch
from collect import DART_KEY,download_corp_map
from outlook_candidate import broker_key,RATINGS
from leading_report_earnings_revision import same_report,safe_pdf,Page
OUT=Path("audit-leading-final-two")
LABELS={"target_consensus_monthly_revision":"증권사 전망 변화지수","industry_earnings_revision":"업종 이익 개선지수"}
def day(v):
    try:return date.fromisoformat(str(v)[:10])
    except (ValueError,TypeError):return None
def direction(text):
    # Explicit statements, not inference from Buy/Hold or a target level.
    # Withhold ambiguous, prospective and conditional claims.
    result=defaultdict(list)
    for line in str(text or "").splitlines():
        line=re.sub(r"\s+"," ",line).strip()
        if not line or len(line)>350:continue
        for m in re.finditer(r"(목표\s*(?:주가|가)|투자\s*의견)\s*(?:을|를|은|는|[:：])?\s*(?:(?:매수|중립|보유|비중확대|비중축소|매도|BUY|HOLD|SELL)\s*(?:로|으로)?\s*[,，:]?\s*)?(?:(?:기존|종전)\s*대비\s*)?(?:[\d,]+\s*원\s*(?:으로|으로의|로)?\s*)?(상향|하향|유지)",line,re.I):
            suffix=line[m.end():m.end()+20]
            if re.match(r"\s*(?:가능|예상|전망|여지|필요|여부|기대|검토|될|할|하지|될지|보류|않)",suffix):continue
            if re.search(r"(?:가능성|예상|예정|필요|여부|가능할|않는다|하지 않)",line):continue
            kind="target" if m[1].startswith("목표") else "rating"
            result[kind].append({"direction":m[2],"excerpt":m[0]})
    return {k:vs[0] for k,vs in result.items() if len({v["direction"] for v in vs})==1}
def annual(raw,y,scope,cutoff,corp):
    if not source_check(raw,y,scope):return {}
    if any(str(r.get("corp_code") or corp)!=corp for r in raw):return {}
    ref=str(raw[0]["rcept_no"]);d=receipt_day(ref)
    if not d or not date(y,12,31)<=d<=cutoff:return {}
    op,sales=select(raw,"op"),select(raw,"sales")
    if not account_check([op]):return {}
    keys=("thstrm_amount","frmtrm_amount","bfefrmtrm_amount")
    p=[number(op,k) for k in keys];out={}
    if all(finite(x) for x in p):
        a,b=profit_change(p[0],p[1]),profit_change(p[1],p[2])
        if all(finite(x) for x in (a,b)):out["annual_profit_acceleration"]={"value":a-b,"annual_op":p}
    if account_check([op,sales]):
        s=[number(sales,k) for k in keys]
        if all(finite(x) for x in p+s) and min(s)>0:
            m=[100*x/z for x,z in zip(p,s)]
            out["annual_margin_acceleration"]={"value":m[0]-2*m[1]+m[2],"annual_margins":m}
    return {k:{**v,"scope":scope,"year":y,"date":cutoff.isoformat(),"source_ref":"OpenDART receipt "+ref,"receipt":ref,"op_account":op["account_id"],"currency":op["currency"]} for k,v in out.items()}
def main():
    OUT.mkdir(exist_ok=True)
    rows=read("previous/candidates.json");obs=read("observations/observations.json");cutoff=day(obs["asof"]);assert len(rows)==290
    meta=read("replay-source/report.json");year=int(meta["year"]);md={r["ticker"]:r for r in meta["records"]}
    wrows=read("wics/raw_records.json");w={r["ticker"]:r.get("wics",{}).get("code") for r in wrows};wr={r["ticker"]:r for r in wrows}
    by={r["ticker"]:r for r in obs["stocks"]};models={r["ticker"]:r.get("financial_model") for r in rows}
    ids=set(models);before=report(rows);counts=Counter();added=Counter();conditional=defaultdict(dict)
    def missing(r,k):return not finite(r["leading"]["detail"][k].get("points"))
    def groups(t,m,scope,code):
        return [(kind,c,m,scope) for kind,c in (("WICS",w.get(t)),("KSIC",str(code) if str(code).isdigit() and len(str(code))>=3 else None)) if c and scope in ("CFS","OFS")]
    need={g for r in rows if missing(r,"industry_earnings_revision") for g in groups(r["ticker"],models[r["ticker"]],md.get(r["ticker"],{}).get("scope"),by[r["ticker"]].get("industry_code"))}
    pools=defaultdict(dict);annual_records={};s=requests.Session();stopped=False;corpmap={}
    pd=Path("reuse-peers/audit-wider-peers");pm={r["ticker"]:r for r in read(pd/"peers.json")}
    peers={r["ticker"]:r for r in obs.get("comparison_peers",[]) if r["ticker"] not in ids}
    # Additional exact WICS members only when the archived model is explicitly known.
    for t,r in wr.items():
        if t not in ids and r.get("peer_only") and t not in peers and "financial_model" in r:peers[t]=r
    def load(t,row,peer):
        nonlocal stopped,corpmap
        m=pm.get(t,{}) if peer else md.get(t,{})
        model=row.get("financial_model") if peer else models[t];scope="CFS" if peer else m.get("scope")
        g=groups(t,model,scope,row.get("industry_code"))
        if not any(k in need for k in g):return
        p=(pd/"source-rows" if peer else Path("replay-source/source-rows"))/(t+".json")
        corp=m.get("corp_code")
        raw=read(p) if p.exists() else None
        if raw and not corp:corp=str(raw[0].get("corp_code") or "")
        vals=annual(raw,year,scope,cutoff,corp) if raw and corp else {}
        if vals and m.get("receipts") and any([v["receipt"]]!=m["receipts"] for v in vals.values()):vals={}
        if not vals and DART_KEY and not stopped and counts["dart_requests"]<140:
            try:
                if not corp:
                    if not corpmap:corpmap=download_corp_map()
                    corp=corpmap.get(t)
                if corp:
                    counts["dart_requests"]+=1
                    raw,err=fetch(s,corp,year,scope);stopped=err=="stop"
                    if raw:vals=annual(raw,year,scope,cutoff,corp)
            except (requests.RequestException,ValueError,TypeError,KeyError,RuntimeError):counts["dart_error"]+=1
            finally:time.sleep(.3)
        if not vals:return
        annual_records[t]=vals;counts["peer_annual" if peer else "target_annual"]+=1
        for k,v in vals.items():
            for key in g:
                if key in need:pools[k,key][t]=v
    for t in sorted(ids):load(t,by[t],False)
    for t,r in sorted(peers.items()):load(t,r,True)
    for r in rows:
        t=r["ticker"];l=r["leading"]["detail"]
        if not missing(r,"industry_earnings_revision"):continue
        g=groups(t,models[t],md.get(t,{}).get("scope"),by[t].get("industry_code"))
        for metric,limit in (("annual_profit_acceleration",40),("annual_margin_acceleration",5)):
            found=False
            for key in g:
                pool=pools[metric,key]
                if len(pool)<5:continue
                v=median(x["value"] for x in pool.values());q=max(0,min(1,.5+v/(2*limit)))
                ev={"value":v,"date":cutoff.isoformat(),"year":year,"scope":key[-1],"peer_tickers":sorted(pool),"peer_evidence":pool,"source_ref":"OpenDART annual actuals; same "+key[0]+" and financial model; min5","basis":metric}
                if add(l["industry_earnings_revision"],7*q,ev,metric):added["industry_earnings_revision"]+=1;counts[metric]+=1
                found=True;break
            if found:break
    # Use only latest eligible report per broker; current Buy/Hold alone is not change.
    reports=read("data/analyst_reports.json").get("reports",[])
    wanted={r["ticker"] for r in rows if missing(r,"target_consensus_monthly_revision")}
    ledger=defaultdict(lambda:defaultdict(list))
    for x in reports:
        t=x.get("ticker");b=broker_key(x.get("broker"));d=day(x.get("published_at"))
        if t in wanted and b and d and 0<=(cutoff-d).days<=120 and x.get("verification_method") and x.get("verified_at") and str(x.get("source_url","")).startswith("https://stock.naver.com/research/company/"):
            ledger[t][b].append(x)
    # KIS provides independent dated rating transitions, not a fabricated opinion.
    kis={x["ticker"]:x for x in read("kis/raw_candidates.json")}
    from verify_broker_reports import normalize_rating
    s.headers.update({"User-Agent":"Mozilla/5.0","Referer":"https://stock.naver.com/"})
    report_stop=False;broker_evidence={}
    def explicit(x):
        nonlocal report_stop
        z=direction(x.get("title"))
        if "target" in z:return z
        nid=str(x.get("research_id") or "")
        if not nid.isdigit() or report_stop or counts["report_requests"]>=100:return z
        try:
            url="https://stock.naver.com/api/stockSecurity/researches/v2/company/"+nid
            h=s.get(url,timeout=(5,12),allow_redirects=False,headers={"Accept":"application/json"});counts["report_requests"]+=1
            if h.status_code in (401,403,429):report_stop=True;return z
            h.raise_for_status();detail=h.json()
            if not same_report(detail,x):counts["identity_missing"]+=1;return z
            p=Page();p.feed(str(detail.get("content") or ""));body=direction("\n".join(p.parts));z.update({k:v for k,v in body.items() if k not in z})
            link=detail.get("attachUrl")
            if "target" not in z and isinstance(link,str) and safe_pdf(link):
                with s.get(link,timeout=(5,20),allow_redirects=False,stream=True) as pdf:
                    if pdf.status_code in (401,403,429):report_stop=True;return z
                    pdf.raise_for_status();buf=bytearray()
                    for chunk in pdf.iter_content(65536):
                        buf.extend(chunk)
                        if len(buf)>15_000_000:break
                    if len(buf)<=15_000_000 and buf.startswith(b"%PDF"):
                        counts["pdf_read"]+=1
                        with fitz.open(stream=bytes(buf),filetype="pdf") as doc:
                            if len(doc):
                                page=direction(doc[0].get_text("text",sort=True))
                                for k,v in page.items():
                                    if k not in z:z[k]={**v,"pdf_url":link,"page":1}
        except (requests.RequestException,ValueError,TypeError,KeyError,RuntimeError,AttributeError):counts["report_error"]+=1
        finally:time.sleep(.4)
        return z
    for r in rows:
        t=r["ticker"];l=r["leading"]["detail"]
        if t not in wanted:continue
        ev=defaultdict(list);latest={}
        for b,rs in sorted(ledger[t].items()):
            rs=sorted(rs,key=lambda x:x["published_at"],reverse=True);dd=day(rs[0]["published_at"])
            if (cutoff-dd).days>90:continue
            latest[b]=dd;top=[x for x in rs if day(x["published_at"])==dd]
            dirs=defaultdict(list)
            for x in top:
                for k,v in explicit(x).items():dirs[k].append({**v,"broker":b,"date":dd.isoformat(),"source_ref":x["source_url"]})
            for k,vs in dirs.items():
                if len({v["direction"] for v in vs})==1:ev[k].append(vs[0])
            if not dirs.get("rating"):
                ratings={RATINGS.get(x.get("rating")) for x in top};prior=[x for x in rs if day(x["published_at"])<dd]
                if len(ratings)==1 and None not in ratings and prior:
                    pd=day(prior[0]["published_at"]);old={RATINGS.get(x.get("rating")) for x in prior if day(x["published_at"])==pd}
                    if len(old)==1 and None not in old:
                        a,bv=next(iter(old)),next(iter(ratings))
                        ev["rating"].append({"direction":"상향" if bv>a else "하향" if bv<a else "유지","broker":b,"date":dd.isoformat(),"prior_date":pd.isoformat(),"source_ref":top[0]["source_url"],"prior_source_ref":prior[0]["source_url"],"basis":"actual same broker dated opinion pair"})
        # Include KIS pairs only when not stale relative to latest Naver report.
        groups2=defaultdict(lambda:defaultdict(set))
        for x in kis.get(t,{}).get("invest-opinion",{}).get("date_checked_candidates",[]):
            b=broker_key(x.get("broker"));d=day(x.get("report_date"));v=RATINGS.get(normalize_rating({"source_opinion_text":x.get("opinion")}))
            if b and d and 0<=(cutoff-d).days<=120 and finite(v):groups2[b][d].add(v)
        existing={x["broker"] for x in ev["rating"]}
        for b,ds in groups2.items():
            dates=sorted(ds,reverse=True)
            if b in existing or len(dates)<2 or (cutoff-dates[0]).days>90 or dates[0]<latest.get(b,date.min):continue
            a,z=dates[1],dates[0]
            if len(ds[a])==len(ds[z])==1:
                x,y=next(iter(ds[a])),next(iter(ds[z]))
                ev["rating"].append({"direction":"상향" if y>x else "하향" if y<x else "유지","broker":b,"date":z.isoformat(),"prior_date":a.isoformat(),"source_ref":"KIS invest-opinion actual same broker dated rating pair","prior_rating":x,"current_rating":y})
        for k,points in (("target",{"상향":5,"유지":3,"하향":1}),("rating",{"상향":4.5,"유지":3,"하향":1.5})):
            if not ev[k]:continue
            v=median(points[x["direction"]] for x in ev[k])
            evidence={"value":v,"date":cutoff.isoformat(),"direction_evidence":ev[k],"source_ref":"actual dated broker direction or paired rating observations","basis":"direction score, not monthly percentage"}
            if add(l["target_consensus_monthly_revision"],v,evidence,"broker "+k+" direction"):added["target_consensus_monthly_revision"]+=1;counts["broker_"+k]+=1;broker_evidence[t]=evidence
            break
    for r in rows:
        for k,label in LABELS.items():r["leading"]["detail"][k]["display_label"]=label
    summarize_rows(rows)
    result={"universe":len(rows),"cutoff":cutoff.isoformat(),"before":before,"after":report(rows),"details":slots_report(rows),"added":dict(added),"counts":dict(counts),"labels":LABELS,"remaining":{k:[r["ticker"] for r in rows if missing(r,k)] for k in LABELS},"official_integrated":False,"note":"Candidate coverage, not forecast skill. Same exact industry annual actuals and explicit dated broker directions; parent economic similarity still unverified. Mixed archived observation dates; no production ranking."}
    write(OUT/"summary.json",result);write(OUT/"candidates.json",rows);write(OUT/"annual_evidence.json",annual_records);write(OUT/"broker_evidence.json",broker_evidence)
    print("LEADING FINAL TWO SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()

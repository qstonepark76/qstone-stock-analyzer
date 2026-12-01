"""Final eight: real Naver analyst evidence and forecast direction recovery.
Direct source acceptance; current candidate snapshots are not a common-date rank.
No synthetic analyst recommendations or target prices.
"""
import json,re,time,requests,fitz
from pathlib import Path
from collections import defaultdict,Counter
from datetime import date,timedelta
from statistics import median
from final_leading_model import finite,curve
from leading_industry_consensus_cd import read,write
from leading_approved_alternatives import add,summarize_rows,slots_report
from leading_final_coverage_audit import report
from forecast_score_policy import forecast_fraction
from outlook_candidate import broker_key,RATINGS
from leading_report_earnings_revision import same_report,safe_pdf,Page
OUT=Path("audit-final-eight-outlook")
def day(s):
    try:return date.fromisoformat(str(s)[:10])
    except (ValueError,TypeError):return None
def profit_direction(s,year):
    # Explicit current-year estimate change, not actual YoY growth or future possibility.
    out=defaultdict(list)
    for line in str(s or "").splitlines():
        line=re.sub(r"\s+"," ",line).strip()
        if len(line)>350 or re.search(r"가능성|예상된다|예정|필요|여부|검토|하지 않",line):continue
        pat=rf"(?:{year}|{str(year)[-2:]})\s*년(?:도)?\s*(?:연간\s*)?(매출액|매출|영업이익|지배주주순이익|당기순이익|순이익)\s*(?:전망치|추정치|예상치|전망|추정)\s*(?:을|를|은|는)?\s*(?:기존\s*대비\s*)?(?:[\d.]+\s*%\s*)?(상향|하향|유지)"
        for m in re.finditer(pat,line):
            if re.match(r"\s*(?:가능|예상|전망|여지|필요|검토|될|할|하지|않)",line[m.end():]):continue
            k="sales" if m[1].startswith("매출") else "op" if m[1]=="영업이익" else "net"
            out[k].append({"direction":m[2],"metric":k,"excerpt":m[0]})
    return {k:vs[0] for k,vs in out.items() if len({v["direction"] for v in vs})==1}
def main():
    OUT.mkdir(exist_ok=True);rows=read("previous/candidates.json");obs=read("observations/observations.json")
    cutoff=day(obs["asof"]);before=report(rows);counts=Counter();added=Counter();by={r["ticker"]:r for r in rows}
    def missing(r,f,k):
        z=r[f]["detail"][k];return not finite(z.get("points")) or z.get("policy_zero")
    def admit(r,f,k,p,e,label):
        if add(r[f]["detail"][k],p,e,label):added[f+"|"+k]+=1;return True
        return False
    # Reuse completed current Naver source batch, dated and separate from frozen snapshot.
    nsum=read("naver/summary.json");stamp=nsum["market_date"];asof=day(stamp)
    assert asof and asof>=cutoff
    for x in read("naver/records.json"):
        t=x["ticker"];r=by.get(t)
        if not r:continue
        for k,e in x.get("base",{}).items():
            if k not in ("rating","upside","target_revision","op_forecast_growth") or not missing(r,"base",k) or e.get("date")!=stamp or not finite(e.get("value")):continue
            admit(r,"base",k,2*curve(k,e["value"]),{**e,"source_kind":"Naver published direct","source_ref":e["source_ref"]},"direct Naver dated "+k)
        e=x.get("base",{}).get("target_revision")
        if e and e.get("date")==stamp and finite(e.get("value")) and missing(r,"leading","target_consensus_monthly_revision"):
            admit(r,"leading","target_consensus_monthly_revision",6*curve("target_revision_30d",e["value"]),e,"published monthly consensus target")
    # The separate dated consensus industry run is never blended inside a peer calculation.
    fresh=read("industry/fresh_summary.json");ind=read("industry/fresh_revisions.json")
    w={x["ticker"]:x.get("wics",{}).get("code") for x in read("wics/raw_records.json")}
    from leading_industry_consensus_cd import evaluate_industry
    if fresh.get("date")==stamp:
        for t,e in evaluate_industry(by,ind,w,stamp).items():
            if missing(by[t],"leading","industry_earnings_revision"):
                admit(by[t],"leading","industry_earnings_revision",7*forecast_fraction("industry_earnings_revision",e["value"],"broker_consensus"),e,"fresh exact WICS published earnings consensus")
    # Actual verified Naver report metadata. No second provider check.
    ledger=defaultdict(lambda:defaultdict(list))
    reports=read("data/analyst_reports.json").get("reports",[])
    road=read("roadmap/reports-2026-11-27.json")
    for x in reports+road:
        t=x.get("ticker");b=broker_key(x.get("broker"));d=day(x.get("published_at"));src=x.get("source_url") or x.get("detail_url")
        if t not in by or not b or not d or not 0<=(asof-d).days<=90 or not str(src or "").startswith("https://stock.naver.com/research/company/"):continue
        ledger[t][b].append({**x,"source_url":src})
    for r in rows:
        t=r["ticker"]
        if not missing(r,"base","rating"):continue
        ev=[]
        for b,rs in ledger[t].items():
            d=max(x["published_at"] for x in rs)
            top=[x for x in rs if x["published_at"]==d and x.get("verification_method") and x.get("verified_at")]
            vals={RATINGS.get(x.get("rating")) for x in top}
            if len(vals)==1 and None not in vals:ev.append({"broker":b,"value":next(iter(vals)),"date":d,"source_ref":top[0]["source_url"]})
        if ev:
            v=median(x["value"] for x in ev)
            admit(r,"base","rating",2*curve("rating",v),{"value":v,"date":stamp,"source_ref":"Naver actual broker report opinions","reports":ev},"actual dated analyst rating")
    # Reuse explicit numerical annual net income revisions parsed from report PDFs.
    from leading_report_earnings_revision import score
    vals=defaultdict(list)
    for e in read("reports/extracted_values.json"):
        if e.get("ticker") in by:vals[e["ticker"]].append(e)
    for r in rows:
        t=r["ticker"]
        if missing(r,"base","earnings_revision"):
            latest={b:max(x["published_at"] for x in rs) for b,rs in ledger[t].items()}
            z=score(vals[t],asof,latest or None)
            if z:admit(r,"base","earnings_revision",z["points_out_of_2"],{**z,"date":stamp,"source_ref":"Naver published annual earnings revisions"},"actual report earnings revision")
    # Explicit broker forecast direction: sales only if an independent report
    # is not reused for the operating or net profit revision slots. Profit-based
    # directional candidates are withheld if overlap cannot be ruled out.
    s=requests.Session();s.headers.update({"User-Agent":"Mozilla/5.0","Referer":"https://stock.naver.com/"});stopped=False
    evidence=defaultdict(dict);conditional={}
    for t,r in by.items():
        if not missing(r,"leading","target_consensus_monthly_revision"):continue
        directions=defaultdict(list)
        for b,rs in sorted(ledger[t].items()):
            d=max(x["published_at"] for x in rs)
            top={str(x.get("research_id") or ""):x for x in rs if x["published_at"]==d}
            for nid,x in top.items():
                if stopped or counts["report_requests"]>=120 or not nid.isdigit():continue
                try:
                    h=s.get("https://stock.naver.com/api/stockSecurity/researches/v2/company/"+nid,timeout=(5,15),allow_redirects=False);counts["report_requests"]+=1
                    if h.status_code in (401,403,429):stopped=True;continue
                    h.raise_for_status();j=h.json()
                    if not same_report(j,x):counts["identity_missing"]+=1;continue
                    p=Page();p.feed(str(j.get("content") or ""))
                    z=profit_direction("\n".join(p.parts),asof.year)
                    link=j.get("attachUrl")
                    if "sales" not in z and isinstance(link,str) and safe_pdf(link):
                        with s.get(link,timeout=(5,20),allow_redirects=False,stream=True) as pdf:
                            if pdf.status_code in (401,403,429):stopped=True;continue
                            pdf.raise_for_status();buf=bytearray()
                            for chunk in pdf.iter_content(65536):
                                buf.extend(chunk)
                                if len(buf)>15_000_000:break
                            if len(buf)<=15_000_000 and buf.startswith(b"%PDF"):
                                with fitz.open(stream=bytes(buf),filetype="pdf") as doc:
                                    if len(doc):
                                        for k,v in profit_direction(doc[0].get_text("text",sort=True),asof.year).items():z.setdefault(k,{**v,"pdf_url":link,"page":1})
                                counts["pdf_read"]+=1
                    for k,v in z.items():directions[k].append({**v,"broker":b,"date":d,"source_ref":x["source_url"]})
                except (requests.RequestException,ValueError,TypeError,KeyError,RuntimeError,AttributeError):counts["report_error"]+=1
                finally:time.sleep(.3)
        clean=[]
        for b in {x["broker"] for x in directions["sales"]}:
            v=[x for x in directions["sales"] if x["broker"]==b]
            if len({x["direction"] for x in v})==1:clean.append(v[0])
        if clean:
            p=median({"상향":4.5,"유지":3,"하향":1.5}[x["direction"]] for x in clean)
            ev={"value":p,"date":stamp,"source_ref":"actual Naver broker annual sales estimate direction","direction_evidence":clean,"basis":"independent sales forecast direction; not target price or operating profit revision"}
            if admit(r,"leading","target_consensus_monthly_revision",p,ev,"broker annual sales forecast direction"):evidence[t]=ev
        elif directions["op"] or directions["net"]:conditional[t]={"reason":"profit revision overlap with other model slots not excluded","directions":dict(directions)}
    summarize_rows(rows);result={"before":before,"after":report(rows),"details":slots_report(rows),"added":dict(added),"counts":dict(counts),"conditional_profit_direction":len(conditional),"official_integrated":False,"note":"Direct Naver report and consensus values; no cross-provider match. Numerical target revisions retain documented date basis. Profit directions with unresolved double-counting are withheld. No own target prices or analyst opinions."}
    write(OUT/"summary.json",result);write(OUT/"candidates.json",rows);write(OUT/"conditional.json",conditional);write(OUT/"evidence.json",evidence)
    print("FINAL EIGHT OUTLOOK SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()

"""Final eight: published financial regulatory and bank ratio tables.
Use direct DART annual report documents; no cross-provider matching.
No subsidiary values for holdings; ambiguous document rows remain missing.
"""
import json,io,zipfile,re,time,requests
from pathlib import Path
from collections import defaultdict,Counter
from datetime import date
from bs4 import BeautifulSoup
from final_leading_model import finite,percentile
from leading_industry_consensus_cd import read,write
from leading_approved_alternatives import add,summarize_rows,slots_report
from leading_final_coverage_audit import report
from leading_fundamental_inputs import receipt_day
from leading_approved_classification_v4_rules import HOLDING_SECURITIES
from leading_specialist_expanded_replay import parse,norm
from fisis_auto import DIRECT
from collect import DART_KEY
OUT=Path("audit-final-eight-regulatory")
LABELS={"순자본비율":"ncr_pct","순자본비율(%)":"ncr_pct","레버리지비율":"regulatory_leverage_pct","레버리지비율(%)":"regulatory_leverage_pct","이중레버리지비율":"double_leverage","이중레버리지비율(%)":"double_leverage","그룹자본적정성비율":"group_capital","그룹자본적정성비율(%)":"group_capital","순이자마진(NIM)":"nim_pct","순이자마진(NIM)(%)":"nim_pct","순이자마진(%)":"nim_pct","NIM(%)":"nim_pct"}
def compact(s):return re.sub(r"\s+","",str(s or ""))
def val(s,unit):
    s=compact(s).replace(",","")
    if not re.fullmatch(r"-?\d+(?:\.\d+)?%?",s):return None
    if not s.endswith("%") and not unit:return None
    v=float(s.rstrip("%"));return v if finite(v) else None
def table_values(soup,year,holding):
    out=defaultdict(list)
    for table in soup.find_all("table"):
        # Only explicit year-end columns; do not guess the first numeric column.
        trs=table.find_all("tr",recursive=True)
        lines=[[compact(x.get_text(" ",strip=True)) for x in tr.find_all(["td","th"],recursive=False)] for tr in trs]
        if not lines:continue
        tabletext=compact(table.get_text(" ",strip=True))
        # Parent/company-wide ratios only. Subsidiary tables remain conditional.
        prev=table.find_previous_sibling()
        heading=compact(prev.get_text(" ",strip=True)) if prev else ""
        context=(heading+" "+tabletext[:240])
        if holding:
            if not any(x in context for x in ("지주회사","금융지주","그룹자본적정성","이중레버리지")):continue
        if any(x in heading for x in ("자회사별","종속회사별","주요종속회사","자회사현황")):continue
        unit=any(x in context for x in ("단위:%","단위：%","단위:백분율","단위(%)"))
        header=[]
        for i,line in enumerate(lines[:7]):
            for j,x in enumerate(line):
                if x in (f"{year}년12월31일",f"{year}.12.31",f"{year}-12-31",f"{year}년말",f"{year}년12월말",f"{year}.12말",f"{year}년",f"{year}.12"):
                    header.append((i,j,len(line)))
        if len(header)!=1:continue
        i,j,n=header[0]
        for line in lines[i+1:]:
            if len(line)!=n or not line or j>=len(line):continue
            label=next((x for x in line[:j] if x in LABELS),None)
            if not label:continue
            k=LABELS[label]
            if holding and k not in ("group_capital","double_leverage"):continue
            if not holding and k in ("group_capital","double_leverage"):continue
            v=val(line[j],unit or label.endswith("(%)"))
            if v is None or (k=="nim_pct" and not 0<=v<=20) or (k!="nim_pct" and not -1000<=v<=100000):continue
            # Group capital definition must be explicit in the same table.
            if k=="group_capital" and not ("필요자본" in tabletext and ("자기자본" in tabletext or "가용자본" in tabletext)):continue
            out[k].append({"value":v,"label":label,"header":lines[i][j],"context":heading[:180],"basis":"published annual DART percentage table"})
    return {k:vs[0] for k,vs in out.items() if len({v["value"] for v in vs})==1}
def main():
    OUT.mkdir(exist_ok=True);rows=read("previous/candidates.json");meta=read("replay-source/report.json");year=int(meta["year"])
    obs=read("observations/observations.json");cutoff=date.fromisoformat(obs["asof"])
    md={r["ticker"]:r for r in meta["records"]};before=report(rows);counts=Counter();added=Counter();evidence=defaultdict(dict);pools=defaultdict(dict)
    def missing(r,k):
        z=r["base"]["detail"].get(k);return z is not None and not finite(z.get("points"))
    securities=[r for r in rows if r.get("financial_model")=="securities"]
    banks=[r for r in rows if r.get("financial_model") in ("bank_group","direct_bank")]
    def receipt(t):
        m=md.get(t,{});refs=m.get("receipts",[])
        if len(refs)!=1:return None
        d=receipt_day(refs[0]);return refs[0] if d and date(year,12,31)<=d<=cutoff else None
    s=requests.Session();stopped=False
    # For securities use existing FISIS exact-entity peers as like-defined data only.
    for x in read("expanded/records.json"):
        z=parse(x,str(year)+"12")
        if z and z["model"]=="securities":
            pools[z["metric"]]["FISIS:"+z["company"]]=z["value"]
            for r in securities:
                t=r["ticker"]
                if t in HOLDING_SECURITIES:continue
                direct=DIRECT.get(z["company"])
                if norm(z["name"])==norm(r.get("name")) or (direct and direct[:2]==(t,"securities") and norm(direct[2])==norm(z["name"])):
                    if z["metric"] in evidence[t] and evidence[t][z["metric"]]["value"]!=z["value"]:counts["fisis_conflict"]+=1;evidence[t].pop(z["metric"],None)
                    else:evidence[t][z["metric"]]={**z,"peer_id":"FISIS:"+z["company"],"date":cutoff.isoformat()}
    # DART report table peers are scored separately; no mixing legal entity definitions.
    docpool=defaultdict(dict)
    for r in securities+banks:
        t=r["ticker"];ref=receipt(t)
        if not DART_KEY or stopped or not ref:continue
        try:
            h=s.get("https://opendart.fss.or.kr/api/document.xml",params={"crtfc_key":DART_KEY,"rcept_no":ref},timeout=(8,45),allow_redirects=False);counts["document_requests"]+=1
            if h.status_code in (401,403,429):stopped=True;continue
            h.raise_for_status()
            if not h.content.startswith(b"PK") or len(h.content)>35_000_000:counts["document_unavailable"]+=1;continue
            with zipfile.ZipFile(io.BytesIO(h.content)) as z:
                files=[x for x in z.infolist() if x.filename.lower().endswith(".xml") and x.file_size<=80_000_000]
                if not files:continue
                # Main report only, not subsidiary audit attachments.
                f=next((x for x in files if Path(x.filename).stem==ref),None)
                if f is None:counts["main_document_missing"]+=1;continue
                soup=BeautifulSoup(z.read(f),"html.parser")
                vals=table_values(soup,year,t in HOLDING_SECURITIES)
            for k,v in vals.items():
                if r in banks and k!="nim_pct":continue
                if r in securities and k=="nim_pct":continue
                scope=md.get(t,{}).get("scope")
                sig=(k,r.get("financial_model"),"holding" if t in HOLDING_SECURITIES else "direct",scope)
                # A holding-specific peer pool remains separate; two entities cannot satisfy min3.
                e={**v,"source_ref":"OpenDART annual report "+ref,"receipt":ref,"date":cutoff.isoformat(),"period":str(year)+"-12","scope":scope,"peer_group":sig}
                evidence[t]["dart_"+k]=e;docpool[sig][t]=v["value"];counts["dart_"+k]+=1
        except (requests.RequestException,ValueError,RuntimeError,KeyError,zipfile.BadZipFile,MemoryError):counts["document_error"]+=1
        finally:time.sleep(.35)
    for r in securities+banks:
        t=r["ticker"];b=r["base"]["detail"]
        for slot,metric in (("ncr_pct","group_capital" if t in HOLDING_SECURITIES else "ncr_pct"),("regulatory_leverage_pct","double_leverage" if t in HOLDING_SECURITIES else "regulatory_leverage_pct"),("net_interest_assets_pct","nim_pct")):
            if not missing(r,slot):continue
            z=b[slot];e=evidence[t].get(slot)
            if e and t not in HOLDING_SECURITIES:
                pool=pools[slot];q=percentile(e["value"],list(pool.values()),slot=="regulatory_leverage_pct",3)
                if q is not None and add(z,z["weight"]*q,{**e,"peer_count":len(pool)},slot+" FISIS exact legal entity"):added[slot]+=1
            if not missing(r,slot):continue
            e=evidence[t].get("dart_"+metric)
            if not e:continue
            pool=docpool[tuple(e["peer_group"])];q=percentile(e["value"],list(pool.values()),metric in ("double_leverage","regulatory_leverage_pct"),3)
            # NIM is not the same denominator. Keep as a distinct alternate.
            if q is not None and add(z,z["weight"]*q,{**e,"peer_tickers":sorted(pool)},metric+" direct DART"):added[slot]+=1
    summarize_rows(rows)
    remaining=[{"ticker":r["ticker"],"name":r.get("name"),"slots":[k for k in ("ncr_pct","regulatory_leverage_pct","net_interest_assets_pct") if missing(r,k)]} for r in securities+banks if any(missing(r,k) for k in ("ncr_pct","regulatory_leverage_pct","net_interest_assets_pct"))]
    result={"before":before,"after":report(rows),"details":slots_report(rows),"added":dict(added),"counts":dict(counts),"remaining":remaining,"official_integrated":False,"note":"DART directly published ratio tables require explicit annual header and unit. No subsidiary ratio mapped to group; insufficient holding peers remain missing. No cross-provider check."}
    write(OUT/"summary.json",result);write(OUT/"candidates.json",rows);write(OUT/"evidence.json",evidence)
    print("FINAL EIGHT REGULATORY SUMMARY",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()

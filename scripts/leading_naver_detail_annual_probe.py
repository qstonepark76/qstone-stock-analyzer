"""Read the publicly declared annual detailed-investment analysis endpoint.
Use only page-supplied parameters; no fabricated tokens, no access bypass.
Inspect actual schema and report labels before admitting any scores.
"""
import json,re,time
from pathlib import Path
from datetime import datetime
from collections import Counter
import requests
from bs4 import BeautifulSoup
from leading_naver_ajax_contract import HOST,KST
from leading_naver_direct_ajax_probe import defaults,shape
OUT=Path("audit-detail-annual")
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def main():
    OUT.mkdir(exist_ok=True);counts=Counter();errors=Counter();s=requests.Session();s.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/json"})
    stop=False
    def get(url,params,ref,kind):
        nonlocal stop
        if stop:return None
        try:
            with s.get(url,params=params,headers={"Referer":ref},timeout=(5,15),allow_redirects=False,stream=True) as r:
                counts[kind+"|http_"+str(r.status_code)]+=1
                if r.status_code in (401,403,429):stop=True;return None
                if r.status_code!=200:return None
                b=bytearray()
                for c in r.iter_content(65536):
                    b.extend(c)
                    if len(b)>5*1024*1024:errors["size_limit"]+=1;return None
                return bytes(b)
        except requests.RequestException as e:errors[kind+"|"+type(e).__name__]+=1;return None
        finally:time.sleep(.7)
    for ticker in ("005930","000660","035420"):
        for kind,path,ep in (("indicators","c1040001.aspx","cF4002.aspx"),("financial","c1030001.aspx","cF3002.aspx")):
            page=HOST+"/v3/company/"+path;ref=page+"?cmp_cd="+ticker
            data=get(page,{"cmp_cd":ticker},"https://stock.naver.com/","page_"+kind)
            if data is None:continue
            soup=BeautifulSoup(data,"html.parser")
            if defaults(soup,"hidCMP_CD")!=ticker:errors[kind+"|ticker_mismatch"]+=1;continue
            scripts="\n".join(x.string or x.get_text() for x in soup.find_all("script"))
            # The user-selectable annual and MAIN controls are declared on the page.
            select=soup.find(id="finGubun");radio=soup.find(id="frqTyp0")
            if not select or not select.find("option",value="MAIN") or not radio or radio.get("value")!="0":errors[kind+"|annual_control"]+=1;continue
            # Inspect declared parameter blocks. Do not expose opaque parameter value in logs.
            blocks=[]
            for m in re.finditer(r"\bvar\s+param\s*=\s*\{([^}]+)\}",scripts,re.S):
                block=m.group(1);after=scripts[m.end():m.end()+1800]
                if ep not in after:continue
                rpt=re.search(r"\brpt\s*:\s*(\d+)\b",block)
                opaque=re.search(r"\bencparam\s*:\s*['\"]([^'\"]+)['\"]",block)
                if not opaque:continue
                blocks.append((rpt.group(1) if rpt else None,opaque.group(1)))
            handlers=[]
            for tag in soup.find_all(onclick=True):
                event=str(tag.get("onclick",""))
                if re.search(r"financial|finance|ratio|rpt|analysis",event,re.I):
                    handlers.append({"text":tag.get_text(" ",strip=True)[:80],"handler":event[:180]})
            # Financial idStr is not assumed; only a literal report selector
            # found in the page's own call is admissible.
            summary={"ticker":ticker,"kind":kind,"literal_rpt":[x[0] for x in blocks],"handlers":handlers[:30]}
            print("DETAIL ANNUAL CONTRACT",json.dumps(summary,ensure_ascii=False),flush=True)
            write(OUT/(ticker+"-"+kind+"-contract.json"),summary)
            if kind=="financial" and not any(r for r,_ in blocks):
                errors["financial|report_selector_not_literal"]+=1;continue
            for rpt,opaque in blocks:
                if rpt is None:continue
                # Normal browser-declared request; no secret is stored or printed.
                params={"cmp_cd":ticker,"frq":"0","rpt":rpt,"finGubun":"MAIN","frqTyp":"0","cn":"","encparam":opaque}
                raw=get(HOST+"/v3/company/"+ep,params,ref,kind+"_ajax")
                if raw is None:continue
                try:obj=json.loads(raw)
                except (ValueError,UnicodeError):errors[kind+"|not_json"]+=1;continue
                write(OUT/(ticker+"-"+kind+"-"+rpt+".json"),{"source":HOST+"/v3/company/"+ep,"ticker":ticker,"rpt":rpt,"scope":"MAIN","frequency":"annual","observed_at":datetime.now(KST).isoformat(),"payload":obj})
                counts[kind+"|json"]+=1
                print("DETAIL ANNUAL RESPONSE",json.dumps({"ticker":ticker,"kind":kind,"rpt":rpt,"shape":shape(obj)},ensure_ascii=False)[:10000],flush=True)
    write(OUT/"summary.json",{"counts":dict(counts),"errors":dict(errors),"stopped":stop,"score_integrated":False})
    print("DETAIL ANNUAL SUMMARY",json.dumps({"counts":dict(counts),"errors":dict(errors),"stopped":stop,"score_integrated":False},ensure_ascii=False),flush=True)
if __name__=="__main__":main()

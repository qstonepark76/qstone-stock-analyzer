"""Read public page-defined loading contracts and embedded chart values.
No endpoint guessing, no credentials, no access-control bypass.
"""
import json,re,time
from datetime import datetime,timezone,timedelta
from pathlib import Path
import requests
from bs4 import BeautifulSoup
HOST="https://navercomp.wisereport.co.kr"
KST=timezone(timedelta(hours=9))
PATHS=("c1040001.aspx","c1030001.aspx","c1050001.aspx","c1060001.aspx","c1010001.aspx")
PAT=re.compile(r"cF4002\.aspx|cF3002\.aspx|c1050001_data\.aspx|cF500[12]\.aspx|cF600[12]\.aspx|c1030001\.aspx|target_price")
def embedded(soup):
    found=[]
    for script in soup.find_all("script"):
        src=script.string or script.get_text()
        for m in re.finditer(r"\b(?:var|let|const)\s+([\w$]+)\s*=\s*(?=\{)",src):
            try:v,end=json.JSONDecoder().raw_decode(src[m.end():])
            except ValueError:continue
            if isinstance(v,dict) and ("target_price" in v or "opinion" in v):
                series={}
                for k,a in v.items():
                    if not isinstance(a,list):continue
                    rows=[]
                    for z in a:
                        if not isinstance(z,dict):continue
                        x,y=z.get("x"),z.get("y")
                        if not isinstance(x,(int,float)) or not isinstance(y,(int,float)):continue
                        try:d=datetime.fromtimestamp(x/1000,timezone.utc).date().isoformat()
                        except (ValueError,OverflowError,OSError):continue
                        rows.append({"date":d,"value":y})
                    if rows:series[k]=rows
                if series:found.append({"variable":m.group(1),"series":series})
    return found
def main():
    out=Path("audit-naver-ajax-contract");out.mkdir(exist_ok=True)
    session=requests.Session();session.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/xhtml+xml","Referer":"https://stock.naver.com/"})
    for ticker in ("005930","000660","035420"):
        for path in PATHS if ticker=="005930" else ("c1010001.aspx",):
            try:
                url=HOST+"/v3/company/"+path+"?cmp_cd="+ticker
                with session.get(url,timeout=(5,20),allow_redirects=False,stream=True) as r:
                    if r.status_code in (401,403,429):print("CONTRACT STOP",r.status_code);return
                    if r.status_code!=200:print("CONTRACT HTTP",path,r.status_code);continue
                    data=bytearray()
                    for b in r.iter_content(65536):
                        data.extend(b)
                        if len(data)>5*1024*1024:break
                    if len(data)>5*1024*1024:continue
                soup=BeautifulSoup(bytes(data),"html.parser")
                contracts=[]
                for node in soup.find_all("script"):
                    lines=(node.string or node.get_text()).splitlines()
                    for i,line in enumerate(lines):
                        if PAT.search(line) and "gtag(" not in line and len(line)<1500:
                            contracts.append({"line":i,"context":[x.strip()[:500] for x in lines[max(0,i-4):i+16]]})
                controls=[]
                for node in soup.find_all(["select","input"]):
                    key=node.get("id") or node.get("name")
                    if not key or re.search(r"token|password|viewstate|eventvalidation",key,re.I):continue
                    if node.name=="select":controls.append({"id":key,"options":[{"value":o.get("value"),"label":o.get_text(strip=True),"selected":o.has_attr("selected")} for o in node.find_all("option")][:40]})
                    elif re.search(r"cmp|date|dt|frq|rpt|gubun|acc|sec|term",key,re.I):controls.append({"id":key,"value":str(node.get("value",""))[:80]})
                charts=embedded(soup)
                surprise=[]
                for tb in soup.find_all("table"):
                    rows=[[c.get_text(" ",strip=True) for c in tr.find_all(["th","td"],recursive=False)] for tr in tb.find_all("tr") if tr.find_parent("table") is tb]
                    if any(any(re.search(r"surprise|어닝서프라이즈",c,re.I) for c in r) for r in rows):surprise.append(rows[:25])
                obj={"ticker":ticker,"page":path,"observed_at":datetime.now(KST).isoformat(),"contracts":contracts[:35],"controls":controls[:60],"charts":charts,"surprise_tables":surprise}
                (out/(ticker+"-"+path+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
                print("AJAX CONTRACT",json.dumps({"ticker":ticker,"page":path,"contracts":contracts[:12] if path!="c1010001.aspx" else contracts[:4],"controls":controls[:30],"charts":[{"variable":z["variable"],"series":{k:{"count":len(a),"first":a[0],"last":a[-1]} for k,a in z["series"].items()}} for z in charts],"surprise_tables":surprise[:2]},ensure_ascii=False),flush=True)
            except requests.RequestException as e:print("CONTRACT ERROR",path,type(e).__name__,str(e)[:200],flush=True)
            finally:time.sleep(.7)
if __name__=="__main__":main()

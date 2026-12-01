"""Inspect public HTML references without guessing or calling undocumented endpoints."""
import json,re
from pathlib import Path
from urllib.parse import urljoin,urlsplit
import requests
from bs4 import BeautifulSoup
HOST="https://navercomp.wisereport.co.kr"
PAGES=("c1040001.aspx","c1030001.aspx","c1010001.aspx","c1050001.aspx","c1060001.aspx")
out=Path("audit-naver-schema");out.mkdir(exist_ok=True)
s=requests.Session()
s.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/xhtml+xml","Referer":"https://stock.naver.com/"})
for page in PAGES:
    url=HOST+"/v3/company/"+page+"?cmp_cd=005930"
    try:
        with s.get(url,timeout=(5,20),allow_redirects=False,stream=True) as r:
            print("PUBLIC SCHEMA STATUS",page,r.status_code,flush=True)
            if r.status_code in (401,403,429):break
            if r.status_code!=200:continue
            data=bytearray()
            for x in r.iter_content(65536):
                data.extend(x)
                if len(data)>5*1024*1024:break
            if len(data)>5*1024*1024:continue
        soup=BeautifulSoup(bytes(data),"html.parser")
        scripts=[];lines=[]
        for node in soup.find_all("script"):
            src=node.get("src")
            if src:
                resolved=urljoin(url,src);p=urlsplit(resolved)
                if p.scheme=="https" and p.hostname=="navercomp.wisereport.co.kr":scripts.append(p.path)
            else:
                for line in (node.string or node.get_text()).splitlines():
                    if re.search(r"ajax|\.load\(|fetch\(|\.aspx|\.ashx|\.asmx|consensus|surprise|chart|GetData|GetTable|finance",line,re.I):
                        lines.append(line.strip()[:240])
        d={"page":page,"scripts":sorted(set(scripts)),"inline_references":lines[:100],"table_ids":[t.get("id") for t in soup.find_all("table")],"div_ids":[t.get("id") for t in soup.find_all("div") if t.get("id")][:80]}
        (out/(page+".json")).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf-8")
        print("PUBLIC SCHEMA",json.dumps(d,ensure_ascii=False),flush=True)
    except requests.RequestException as e:print("PUBLIC SCHEMA ERROR",page,type(e).__name__,str(e)[:250],flush=True)

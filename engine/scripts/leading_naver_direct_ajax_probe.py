"""First actual read of page-declared public data URLs; no cross-provider check.
Keep raw response and explicit field definitions; never invent missing values.
"""
import json,re,time
from pathlib import Path
from datetime import date,datetime,timedelta
from collections import Counter
import requests
from bs4 import BeautifulSoup
from leading_naver_ajax_contract import embedded,HOST,KST
OUT=Path("audit-naver-direct-ajax");OUT.mkdir(exist_ok=True)
def save(name,obj):(OUT/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def shape(obj,depth=0):
    if depth>3:return type(obj).__name__
    if isinstance(obj,dict):return {str(k):shape(v,depth+1) for k,v in list(obj.items())[:30]}
    if isinstance(obj,list):return {"length":len(obj),"first":shape(obj[0],depth+1) if obj else None}
    return str(obj)[:160] if isinstance(obj,str) else obj
def defaults(soup,key):
    node=soup.find(id=key)
    if not node:return None
    if node.name=="select":
        opt=node.find("option",selected=True) or node.find("option")
        return opt.get("value") if opt else None
    return node.get("value")
def main():
    s=requests.Session();s.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html,application/json","Referer":"https://stock.naver.com/"})
    counts=Counter();errors=Counter();records=[];stop=False
    def get(path,params,referer,kind):
        nonlocal stop
        if stop:return None
        try:
            with s.get(HOST+path,params=params,headers={"Referer":referer},timeout=(5,20),allow_redirects=False,stream=True) as r:
                counts[kind+"|http_"+str(r.status_code)]+=1
                if r.status_code in (401,403,429):stop=True;return None
                if r.status_code!=200:return None
                data=bytearray()
                for b in r.iter_content(65536):
                    data.extend(b)
                    if len(data)>5*1024*1024:errors["size_limit"]+=1;return None
                return bytes(data)
        except requests.RequestException as e:errors[kind+"|"+type(e).__name__]+=1;return None
        finally:time.sleep(.7)
    def jsonget(t,key,path,params,referer):
        raw=get(path,params,referer,key)
        if raw is None:return None
        try:v=json.loads(raw)
        except (ValueError,UnicodeError):errors[key+"|not_json"]+=1;return None
        save(t+"-"+key,{"source":HOST+path,"params":params,"observed_at":datetime.now(KST).isoformat(),"payload":v})
        counts[key+"|json"]+=1
        print("DIRECT AJAX RESPONSE",json.dumps({"ticker":t,"kind":key,"shape":shape(v)},ensure_ascii=False)[:9000],flush=True)
        return v
    for t in ("005930","000660","035420"):
        if stop:break
        item={"ticker":t,"candidate":{}}
        path="/v3/company/c1010001.aspx";ref=HOST+path+"?cmp_cd="+t
        raw=get(path,{"cmp_cd":t},"https://stock.naver.com/","overview")
        if raw:
            soup=BeautifulSoup(raw,"html.parser")
            charts=embedded(soup);save(t+"-overview-charts",charts)
            for chart in charts:
                ss=chart["series"]
                if not {"target_price","close_price","deg"}<=set(ss):continue
                v={k:{r["date"]:r["value"] for r in ss[k]} for k in ("target_price","close_price","deg")}
                common=sorted(set(v["target_price"])&set(v["close_price"])&set(v["deg"]))
                if not common:continue
                d=common[-1];target,close,rating=[v[k][d] for k in ("target_price","close_price","deg")]
                if target>0 and close>0 and 1<=rating<=5:
                    item["candidate"].update({"date":d,"target":target,"close":close,"rating_raw":rating,"upside_pct":100*(target/close-1)})
                    counts["overview|dated_target_rating_close"]+=1
                    # Monthly series comparison is a basic outlook candidate,
                    # not an exact 30-day or matched-broker leading observation.
                    if len(common)>1 and v["target_price"][common[-2]]>0:
                        old=common[-2];item["candidate"]["monthly_target_revision_pct"]=100*(target/v["target_price"][old]-1);item["candidate"]["prior_date"]=old
                        counts["overview|monthly_target_revision"]+=1
                break
        path="/v3/company/c1050001.aspx";ref=HOST+path+"?cmp_cd="+t
        raw=get(path,{"cmp_cd":t},"https://stock.naver.com/","consensus_page")
        if raw:
            soup=BeautifulSoup(raw,"html.parser");d=defaults(soup,"hidDT")
            if not d or not re.fullmatch(r"20\d{6}",d):errors["consensus_date_missing"]+=1
            else:
                base={"cmp_cd":t,"sDT":d,"chartType":"svg","finGubun":defaults(soup,"conGubun1"),"frq":0}
                ep="/v3/company/ajax/c1050001_data.aspx"
                for flag in ("1","2","3"):
                    if base["finGubun"]:jsonget(t,"consensus_flag"+flag,ep,{**base,"flag":flag},ref)
                sup=defaults(soup,"conGubun3")
                # Account code 121500 was explicitly labelled operating profit in the page.
                options=soup.find(id="itemSupItem")
                if sup and options and options.find("option",value="121500"):
                    jsonget(t,"surprise_annual",ep,{**base,"flag":"5","finGubun":sup,"acc_cd":"121500"},ref)
                    jsonget(t,"surprise_quarterly",ep,{**base,"flag":"5","finGubun":sup,"acc_cd":"121500","frq":1},ref)
        for name,p in (("indicators","c1040001.aspx"),("financial","c1030001.aspx")):
            path="/v3/company/"+p;ref=HOST+path+"?cmp_cd="+t
            raw=get(path,{"cmp_cd":t},"https://stock.naver.com/",name+"_page")
            if not raw:continue
            soup=BeautifulSoup(raw,"html.parser")
            # Extract actual param definitions and display templates. Do not
            # guess rpt/frq arguments absent from the recorded contract.
            snippets=[]
            for node in soup.find_all("script"):
                src=node.string or node.get_text()
                for m in re.finditer(r"\b(?:var\s+)?param\s*=\s*\{",src):
                    snippets.append(src[m.start():m.start()+1000])
            templates=[]
            for node in soup.find_all("script",id=True):
                if node["id"]=="tmpl-list":templates.append((node.string or node.get_text())[:10000])
            save(t+"-"+name+"-contract",{"param_snippets":snippets,"templates":templates})
            print("DETAIL PARAM CONTRACT",json.dumps({"ticker":t,"kind":name,"params":snippets[:6],"template":templates[:1]},ensure_ascii=False)[:12000],flush=True)
        records.append(item)
        print("DIRECT OVERVIEW CANDIDATE",json.dumps(item,ensure_ascii=False),flush=True)
    save("summary",{"counts":dict(counts),"errors":dict(errors),"records":records,"official_integrated":False,"note":"Three-issuer live public endpoint test; monthly target series not an exact 30-day signal. Raw consensus JSON only until field semantics mapped. No cross-check or inferred coverage."})
    print("NAVER DIRECT AJAX SUMMARY",json.dumps({"counts":dict(counts),"errors":dict(errors),"records":records,"official_integrated":False},ensure_ascii=False),flush=True)
if __name__=="__main__":main()

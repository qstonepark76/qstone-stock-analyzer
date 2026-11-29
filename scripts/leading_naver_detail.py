"""Naver-linked WiseReport v3 direct detailed data, read-only bounded pilot.
No provider cross-check. Actual annual periods only, preserve source scope.
All 4 model families retain existing weights. No production ranking.
"""
import json,re,time,os
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
from statistics import pstdev
import requests
from bs4 import BeautifulSoup
from final_leading_model import finite,percentile
from leading_direct_financial import number
from fundamental_candidate import profit_change
HOST="https://navercomp.wisereport.co.kr/v3/company/"
PATHS={"indicators":"c1040001.aspx","financial":"c1030001.aspx"}
KST=timezone(timedelta(hours=9))
LABELS={
 "ROE":"roe","자기자본이익률":"roe","ROA":"roa","총자산이익률":"roa","영업이익률":"margin","부채비율":"stability",
 "매출액증가율":"sales_growth","매출액성장률":"sales_growth","영업이익증가율":"op_growth","영업이익성장률":"op_growth",
 "지배주주순이익증가율":"net_growth","지배주주지분순이익증가율":"net_growth","순이익증가율":"net_growth_unspecified","당기순이익증가율":"net_growth_unspecified",
 "총자산회전율":"asset_turnover","PER":"earnings_value","PBR":"book_value",
 "매출액":"sales","매출액(수익)":"sales","영업수익":"sales","영업이익":"op","자산총계":"assets","영업활동현금흐름":"cfo","영업활동으로인한현금흐름":"cfo",
 "지배주주순이익":"owner_net","지배주주지분순이익":"owner_net","지배기업소유주지분순이익":"owner_net",
 "부채총계":"liabilities","자본총계":"equity"
}
WEIGHTS={"roe":5,"roa":3,"margin":4,"stability":4,"cash":4,"sales_growth":5,"op_growth":7,"net_growth":5,"sales_cagr":3,
 "operating_return_on_assets":3,"asset_turnover":3,"cash_conversion":2,"margin_stability":2,"earnings_value":5,"book_value":5}
AMOUNTS={"sales","op","assets","cfo","owner_net","liabilities","equity"}
INDUSTRY={"operating_return_on_assets","asset_turnover","cash_conversion","margin_stability"}
VALUE={"earnings_value","book_value"}
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def norm(x):return re.sub(r"\s+","",x).replace("（","(").replace("）",")")
def label(x):
    x=re.sub(r"\((?:%|배|원|억원|백만원|천원|십억원)\)$","",norm(x))
    return LABELS.get(x)
def period(x):
    # Only explicit year/month actual columns, no forecast or quarterly fields.
    s=norm(x)
    m=re.fullmatch(r"(20\d{2})[./-]12(?:\(A\)|\(실적\))?",s)
    return int(m.group(1)) if m else None
def grid(table):
    # Refuse complex spans rather than shifting numeric columns silently.
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:continue
        cells=tr.find_all(["td","th"],recursive=False)
        if not cells:continue
        yield [(c.get_text(" ",strip=True),int(c.get("colspan",1)),int(c.get("rowspan",1))) for c in cells]
def parse(html,year,ticker,kind):
    soup=BeautifulSoup(html,"html.parser");out=defaultdict(list);diagnostics=[]
    for i,table in enumerate(soup.find_all("table")):
        rows=list(grid(table))
        if not rows:continue
        diag={"index":i,"id":table.get("id"),"summary":table.get("summary"),"rows":len(rows),"sample":[[x[0] for x in r] for r in rows[:4]]}
        diagnostics.append(diag)
        # Explicit period header of matching width; reject duplicate years.
        headers=[]
        for j,r in enumerate(rows):
            if any(a!=1 or b!=1 for _,a,b in r):continue
            ys={n:period(x) for n,(x,_,_) in enumerate(r) if period(x)}
            if year in ys.values() and len(set(ys.values()))==len(ys):headers.append((j,r,ys))
        if len(headers)!=1:continue
        j,h,ys=headers[0]
        text=" ".join(str(table.get(x) or "") for x in ("summary","id","class"))
        caption=table.find("caption")
        if caption:text+=" "+caption.get_text(" ",strip=True)
        text+=" "+" ".join(x for x,_,_ in h)
        scope="CFS" if re.search(r"연결|IFRS-C",text,re.I) and not re.search(r"별도|IFRS-S",text,re.I) else "OFS" if re.search(r"별도|IFRS-S",text,re.I) and not re.search(r"연결|IFRS-C",text,re.I) else "provider_scope_unspecified"
        units=set(re.findall(r"(?:단위\s*[:：]?\s*|\()\s*(십억원|억원|백만원|천원|원)(?=\s|[,)/]|$)",text))
        unit=next(iter(units)) if len(units)==1 else None
        for r in rows[j+1:]:
            if len(r)!=len(h) or any(a!=1 or b!=1 for _,a,b in r):continue
            k=label(r[0][0])
            if not k:continue
            vals={str(y):number(r[n][0]) for n,y in ys.items()}
            vals={y:v for y,v in vals.items() if finite(v)}
            if not vals:continue
            # Amounts require explicit common monetary unit to combine.
            row_units=set(re.findall(r"\((십억원|억원|백만원|천원|원)\)",r[0][0]))
            row_unit=next(iter(row_units)) if len(row_units)==1 else unit
            out[k].append({"values":vals,"label":r[0][0],"scope":scope,"unit":row_unit if k in AMOUNTS else "times" if k in VALUE|{"asset_turnover"} else "percent",
                           "source_ref":HOST+PATHS[kind]+"?cmp_cd="+ticker,"table":i})
    # Withhold conflicting values/scopes; identical repeated tables are harmless.
    accepted={}
    for k,rs in out.items():
        sig={(json.dumps(r["values"],sort_keys=True),r["scope"],r["unit"]) for r in rs}
        if len(sig)==1:accepted[k]=rs[0]
    return accepted,diagnostics
def derive(fields,year,model):
    y=str(year);prev=str(year-1);out={}
    def add(k,v,rows,definition):
        if finite(v):
            out[k]={"value":v,"definition":definition,"scope":rows[0]["scope"],"period":f"{year}-12-31",
                    "source_ref":"; ".join(sorted({r["source_ref"] for r in rows}))}
    def same(*keys):
        rs=[fields.get(k) for k in keys]
        if not all(rs) or len({r["scope"] for r in rs})!=1 or len({r["unit"] for r in rs})!=1 or not rs[0]["unit"]:return []
        # Unknown table scope is acceptable for standalone ratios, but amounts
        # from different tables need known scope or same source table.
        if rs[0]["scope"]=="provider_scope_unspecified" and len({(r["source_ref"],r["table"]) for r in rs})!=1:return []
        return rs
    def value(k,yr=y):return fields.get(k,{}).get("values",{}).get(yr)
    industrial=model in (None,"operating_holding")
    for k in WEIGHTS:
        if k not in fields or k in {"cash","operating_return_on_assets","cash_conversion","margin_stability","sales_cagr"}:continue
        if k in {"stability","asset_turnover"} and not industrial:continue
        v=value(k)
        if k in VALUE and (not finite(v) or v<=0):continue
        if k=="stability" and (not finite(v) or v<0):continue
        # Annual historic PER/PBR are NOT current valuation. Preserve as raw
        # evidence only; current provider integration values remain preferred.
        if k in VALUE:continue
        add(k,v,[fields[k]],"published_"+k)
    for k,a,b in (("cash","cfo","sales"),("cash_conversion","cfo","op"),("stability","liabilities","equity")):
        if not industrial or k in out:continue
        rs=same(a,b);x,z=value(a),value(b)
        if rs and finite(x) and finite(z) and z>0 and (k!="stability" or x>=0):add(k,100*x/z,rs,"derived_"+k)
    rs=same("op","assets");a,b,c=value("op"),value("assets"),value("assets",prev)
    if industrial and rs and all(finite(x) for x in (a,b,c)) and min(b,c)>0:add("operating_return_on_assets",100*a/((b+c)/2),rs,"op_over_average_assets")
    if industrial and "asset_turnover" not in out:
        rs=same("sales","assets");a=value("sales")
        if rs and all(finite(x) for x in (a,b,c)) and min(b,c)>0 and a>=0:add("asset_turnover",a/((b+c)/2),rs,"sales_over_average_assets")
    for k,a in (("sales_growth","sales"),("op_growth","op"),("net_growth","owner_net")):
        if k in out:continue
        x,z=value(a),value(a,prev)
        if finite(x) and finite(z):
            v=100*(x/z-1) if k=="sales_growth" and z>0 and x>=0 else profit_change(x,z) if k!="sales_growth" else None
            add(k,v,[fields[a]],"derived_"+k)
    s=[value("sales",str(i)) for i in range(year-3,year+1)]
    if all(finite(v) and v>0 for v in s):add("sales_cagr",100*((s[-1]/s[0])**(1/3)-1),[fields["sales"]],"four_actual_annual_sales")
    m=[value("margin",str(i)) for i in range(year-2,year+1)]
    if industrial and all(finite(v) for v in m):add("margin_stability",pstdev(m),[fields["margin"]],"three_actual_annual_margin_pstdev")
    return out
def main():
    out=Path("audit-leading-naver-detail");out.mkdir(exist_ok=True)
    p=read("base/observations.json");targets=[r for r in p["stocks"] if not r.get("excluded")]
    year=2025;limit=min(len(targets),int(os.getenv("DETAIL_LIMIT","40")))
    # Broad deterministic sample, not just mega-cap names.
    ordered=sorted(targets,key=lambda r:r["ticker"]);first=[ordered[i*len(ordered)//limit] for i in range(limit)]
    session=requests.Session();session.headers.update({"User-Agent":"Mozilla/5.0","Accept":"text/html","Referer":"https://stock.naver.com/"})
    errors=Counter();counts=Counter();records=[];stopped=False;rawdir=out/"tables";rawdir.mkdir(exist_ok=True)
    for i,r in enumerate(first,1):
        t=r["ticker"];fields={};detail={};stamp=None
        if not re.fullmatch(r"\d{6}",t):errors["invalid_ticker"]+=1;continue
        for kind,path in PATHS.items():
            if stopped:break
            try:
                res=session.get(HOST+path,params={"cmp_cd":t},timeout=(5,15),allow_redirects=False,stream=True)
                with res:
                    if res.status_code in (401,403,429):errors["http_"+str(res.status_code)]+=1;stopped=True;continue
                    if 300<=res.status_code<400:errors["redirect"]+=1;continue
                    res.raise_for_status();buf=bytearray()
                    for part in res.iter_content(65536):
                        buf.extend(part)
                        if len(buf)>5*1024*1024:break
                    if len(buf)>5*1024*1024:errors["size_limit"]+=1;continue
                stamp=datetime.now(KST).isoformat();res.encoding=res.encoding or "utf-8"
                vals,diag=parse(bytes(buf),year,t,kind)
                detail[kind]={"observed_at":stamp,"tables":diag,"raw_fields":vals}
                counts[kind+"_received"]+=1
                if not vals:errors[kind+"_no_labelled_annual_values"]+=1
                # Detailed indicators preferred over financial-table duplicates.
                for k,v in vals.items():
                    if k not in fields:fields[k]=v
            except (requests.RequestException,ValueError,TypeError) as e:errors[kind+"|"+type(e).__name__]+=1
            finally:time.sleep(.7)
        vals=derive(fields,year,r.get("financial_model"))
        for k in fields:counts["raw|"+k]+=1
        for k in vals:counts["usable|"+k]+=1
        records.append({"ticker":t,"model":r.get("financial_model"),"industry_code":r.get("industry_code"),"observed_at":stamp,"fields":fields,"values":vals})
        write(rawdir/(t+".json"),detail)
        if i%10==0:print("NAVER DETAIL PROGRESS",i,"/",limit,flush=True)
        if stopped:break
    summary={"target_universe":len(targets),"pilot_target":limit,"processed":len(records),"counts":dict(counts),"errors":dict(errors),"official_integrated":False,
             "note":"Direct published indicators and labelled actual annual financial tables. Annual PER/PBR raw evidence only; current price-date valuation required. No cross-provider checks. Dynamic tabs not assumed accessible; inspect table diagnostics before expansion. No extrapolated coverage."}
    write(out/"records.json",records);write(out/"summary.json",summary);print("NAVER DETAIL SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()

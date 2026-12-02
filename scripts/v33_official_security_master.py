"""Current direct KRX security-master intake. Audit only; no guessed share classes."""
import json
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone,timedelta
import requests
from collect import KRX_KEY,parse_rows,txt
ROOT=Path("audit-fresh-evaluation")
BASE={"KOSPI":"stk_isu_base_info","KOSDAQ":"ksq_isu_base_info"}
def read(p):return json.loads(p.read_text(encoding="utf-8"))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def main():
    meta=read(ROOT/"summary.json");asof=meta.get("asof")
    if not asof:raise SystemExit("no market snapshot")
    top=read(ROOT/"raw_market_top300.json");master={};errors={}
    for market,path in BASE.items():
        try:
            r=requests.get("https://data-dbg.krx.co.kr/svc/apis/sto/"+path,headers={"AUTH_KEY":KRX_KEY},params={"basDd":asof.replace("-","")},timeout=(5,20),allow_redirects=False)
            r.raise_for_status();rows=parse_rows(r.json())
            if not isinstance(rows,list) or len(rows)<300:raise ValueError("master response short")
            for row in rows:
                t=txt(row,"ISU_SRT_CD");isin=txt(row,"ISU_CD")
                if not t or not isin:continue
                if t in master:raise ValueError("duplicate master")
                master[t]={"ticker":t,"isin":isin,"market":market,"legal_label":txt(row,"ISU_NM"),"short_name":txt(row,"ISU_ABBRV"),"listed_on":txt(row,"LIST_DD"),"security_group":txt(row,"SECUGRP_NM"),"share_type":txt(row,"KIND_STKCERT_TP_NM")}
        except (requests.RequestException,ValueError,TypeError) as e:
            errors[market]=type(e).__name__+(" HTTP "+str(e.response.status_code) if isinstance(e,requests.HTTPError) and e.response is not None else "")
    rows=[]
    for x in top:
        m=master.get(x["ticker"],{});status="master_missing"
        if m:
            status="market_mismatch" if m["market"]!=x["market"] else "share_type_missing" if not m["share_type"] else "master_received"
        rows.append({"market_record":x,"master":m,"status":status})
    result={"asof":asof,"retrieved_at":datetime.now(timezone(timedelta(hours=9))).isoformat(),"count":len(rows),"status_counts":dict(Counter(x["status"] for x in rows)),"share_types":dict(Counter(x["master"].get("share_type","missing") for x in rows)),"errors":errors,"official_ranking":False,"note":"KRX security type audit only. Apply existing exclusion/issuer uniqueness rules before official scoring."}
    write(ROOT/"security_master_audit.json",rows);write(ROOT/"security_master_summary.json",result);print("FRESH SECURITY MASTER",json.dumps(result,ensure_ascii=False),flush=True)
if __name__=="__main__":main()

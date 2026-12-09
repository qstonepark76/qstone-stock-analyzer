"""Read-only source qualification. Counts and schema only; no prices or credentials."""
import json, os, re, time
from collections import Counter
from datetime import date
import requests

ORDER=("NAVER","KIS","KRX")
TARGET="2026-12-07"
OLD="2026-12-04"
S=requests.Session()
S.headers.update({"User-Agent":"QStonePark-StockAnalyzer/3.3", "Accept":"application/json"})
def emit(source, **fields):
    print("MARKET SOURCE DIAGNOSTIC",json.dumps(dict(source=source,**fields),ensure_ascii=False),flush=True)
def get(url,params,headers=None):
    h=S.get(url,params=params,headers=headers or {},timeout=(5,15),allow_redirects=False)
    try: payload=h.json()
    except ValueError: payload=None
    return h.status_code,payload,h.headers.get("tr_cont","")
def rows(payload):
    if isinstance(payload,list):
        if payload and isinstance(payload[0],dict): return payload
        return []
    if isinstance(payload,dict):
        for k in ("OutBlock_1","output","stocks","stockList","items","data","result"):
            if k in payload:
                a=rows(payload[k])
                if a:return a
        for v in payload.values():
            if isinstance(v,(dict,list)):
                a=rows(v)
                if a:return a
    return []
def shape(payload):
    return sorted(payload.keys()) if isinstance(payload,dict) else [type(payload).__name__]
def field(r,*names):
    for name in names:
        if r.get(name) not in (None,""):return str(r[name])
    return ""
def positive(v):
    try:return float(str(v).replace(",",""))>0
    except (ValueError,TypeError):return False
def krx_qualify(raw,day):
    rejected=Counter(); codes=set()
    for r in raw:
        if not isinstance(r,dict):rejected["not_object"]+=1;continue
        if field(r,"BAS_DD","basDd","date").replace("-","")!=day.replace("-",""):rejected["date_mismatch_or_missing"]+=1;continue
        code=field(r,"ISU_CD","isuCd","isu_cd")
        if not re.fullmatch(r"[0-9A-Z]{6}",code):rejected["bad_code"]+=1;continue
        if not field(r,"ISU_NM","isuNm","isu_nm"):rejected["missing_name"]+=1;continue
        if not positive(field(r,"MKTCAP","mkcap","market_cap")):rejected["bad_cap"]+=1;continue
        if code in codes:rejected["duplicate"]+=1;continue
        codes.add(code)
    return len(codes),dict(rejected)
def keys(raw):
    return sorted({k for r in raw if isinstance(r,dict) for k in r.keys()})
def dates(raw):
    out=Counter()
    for r in raw:
        if not isinstance(r,dict):continue
        for k,v in r.items():
            if re.search(r"date|tradedAt|bas_dd|stck_bsop_date|bsop_date",k,re.I):
                m=re.match(r"^(\d{4}-\d{2}-\d{2}|\d{8})",str(v))
                if m:out[k+":"+m.group(1)]+=1
    return dict(out)
def naver():
    url="https://m.stock.naver.com/front-api/stock/domestic/stockList"
    allrows=[]; seen=set(); status=None
    for page in range(1,21):
        status,p,_=get(url,{"sortType":"marketValue","category":"KOSPI","page":page,"pageSize":50})
        a=rows(p)
        if page==1:emit("NAVER",http=status,root_keys=shape(p),row_keys=keys(a),first_page_rows=len(a))
        if status!=200 or not a:break
        before=len(seen)
        for r in a:
            c=field(r,"itemCode","stockCode","code","symbolCode")
            if c:seen.add(c)
        allrows+=a
        if len(seen)==before or len(seen)>=300:break
        time.sleep(.6)
    emit("NAVER",raw_count=len(allrows),unique_codes=len(seen),date_fields=dates(allrows),row_keys=keys(allrows),exact_session_certified=False,reason="rank snapshot requires dated regular-session cap, price, scope and complete 300; no historical date parameter")
def kis():
    key=os.getenv("KIS_APP_KEY","").strip(); secret=os.getenv("KIS_APP_SECRET","").strip()
    if not key or not secret:emit("KIS",reason="credentials_missing");return
    base="https://openapi.koreainvestment.com:9443"
    h=S.post(base+"/oauth2/tokenP",json={"grant_type":"client_credentials","appkey":key,"appsecret":secret},timeout=(5,15))
    try:p=h.json()
    except ValueError:p={}
    token=p.get("access_token")
    emit("KIS",stage="token",http=h.status_code,token_present=bool(token))
    if not token:return
    headers={"authorization":"Bearer "+token,"appkey":key,"appsecret":secret,"tr_id":"FHPST01740000","custtype":"P"}
    params={"fid_input_price_2":"","fid_cond_mrkt_div_code":"J","fid_cond_scr_div_code":"20174","fid_div_cls_code":"0","fid_input_iscd":"0001","fid_trgt_cls_code":"0","fid_trgt_exls_cls_code":"0","fid_input_price_1":"","fid_vol_cnt":""}
    seen=set(); a=[]; raw=[]; continuation=""
    for i in range(12):
        if i:headers["tr_cont"]="N"
        status,p,continuation=get(base+"/uapi/domestic-stock/v1/ranking/market-cap",params,headers)
        a=rows(p);before=len(seen)
        for r in a:
            c=field(r,"mksc_shrn_iscd","stck_shrn_iscd","stck_shrn_cd")
            if c:seen.add(c)
        raw+=a
        if i==0:emit("KIS",stage="rank",http=status,root_keys=shape(p),first_page_rows=len(a),row_keys=keys(a),continuation=continuation,rt_cd=str(p.get("rt_cd","")) if isinstance(p,dict) else "")
        if status!=200 or continuation!="M" or len(seen)==before or len(seen)>=300:break
        time.sleep(1)
    emit("KIS",raw_count=len(raw),unique_codes=len(seen),date_fields=dates(raw),row_keys=keys(raw),exact_session_certified=False,reason="rank endpoint does not accept historical date; must establish dated exact session cap and full universe before fallback")
def krx():
    key=os.getenv("KRX_AUTH_KEY","").strip()
    if not key:emit("KRX",reason="credentials_missing");return
    base="https://data-dbg.krx.co.kr/svc/apis/"
    for day in (OLD,TARGET):
        for endpoint in ("sto/stk_bydd_trd","idx/kospi_dd_trd"):
            status,p,_=get(base+endpoint,{"basDd":day.replace("-","")},{"AUTH_KEY":key,"Content-Type":"application/json"})
            a=rows(p);count,rej=krx_qualify(a,day) if endpoint.startswith("sto/") else (None,{})
            emit("KRX",requested_date=day,endpoint=endpoint,http=status,root_keys=shape(p),raw_count=len(a),accepted_count=count,rejections=rej,row_keys=keys(a),date_fields=dates(a))
            time.sleep(.6)
def selftest():
    r={"BAS_DD":"20261207","ISU_CD":"005930","ISU_NM":"sample","MKTCAP":"1000"}
    assert krx_qualify([r],TARGET)==(1,{})
    assert krx_qualify([r,r],TARGET)==(1,{"duplicate":1})
    assert krx_qualify([dict(r,BAS_DD="20261204")],TARGET)==(0,{"date_mismatch_or_missing":1})
    assert krx_qualify([dict(r,MKTCAP="0")],TARGET)==(0,{"bad_cap":1})
    assert rows({"result":{"stocks":[r]}})==[r]
    assert dates([r])=={"BAS_DD:20261207":1}
    print("SOURCE DIAGNOSTIC SELFTEST PASS",flush=True)
if __name__=="__main__":
    selftest()
    for name,fn in zip(ORDER,(naver,kis,krx)):
        try:fn()
        except Exception as e:emit(name,error_type=type(e).__name__)
    print("SOURCE QUALIFICATION OBSERVATION COMPLETE; not a production acceptance",flush=True)

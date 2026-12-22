"""User-approved final thirteen mappings. Classification does not imply data coverage."""
from collections import defaultdict
from pathlib import Path
import json
from final_leading_model import finite,percentile
from fundamental_candidate import number
from metric_quality import source_check,account_check
from leading_approved_special_v2 import ratio,pick,yield_rows
from leading_specialist_expanded_replay import norm,parse
APPROVED_13={
 "402340":("01596425","operating_holding"),
 "138040":("00860332","securities"),
 "024110":("00149646","direct_bank"),
 "323410":("01133217","direct_bank"),
 "0126Z0":("01965324","operating_holding"),
 "071050":("00432102","securities"),
 "377300":("01244601",None),
 "031210":("00112998","nonlife_insurance"),
 "279570":("01203312","direct_bank"),
 "003690":("00113191","nonlife_insurance"),
 "003530":("00148610","securities"),
 "000400":("00113562","nonlife_insurance"),
 "003470":("00117601","securities"),
}
HOLDING_SECURITIES={"138040","071050"}
# Legal names identified in archived FISIS source, not subsidiary tickers.
LEGAL={"024110":"중소기업은행","323410":"주식회사 카카오뱅크","279570":"주식회사 케이뱅크","031210":"서울보증보험주식회사","003690":"코리안리재보험주식회사","000400":"롯데손해보험주식회사","003530":"한화투자증권주식회사","003470":"유안타증권주식회사"}
def extend_regulatory_rules(rules):
    rules.update({
     ("A","SA014","A"):("direct_bank","bis_total_capital_pct","BIS기준 자기자본비율","값"),
     ("A","SA014","A2"):("direct_bank","cet1_pct","보통주자본비율","값"),
     ("A","SA015","C"):("direct_bank","npl_pct","고정이하여신비율","값"),
    })
def bank_ratio(rows,year,scope):
    if not source_check(rows,year,scope):return None
    n=pick(rows,("IS","CIS"),("ifrs-full_InterestRevenueExpense","dart_NetInterestIncome","ifrs-full_NetInterestIncome"),("순이자이익","순이자손익","이자손익"))
    assets=pick(rows,("BS",),("ifrs-full_Assets","ifrs_Assets"))
    fields=[n,assets]
    if n is not None:
        v=number(n,"thstrm_amount")
    else:
        revenue=pick(rows,("IS","CIS"),("ifrs-full_RevenueFromInterest",))
        expense=pick(rows,("IS","CIS"),("ifrs-full_InterestExpense",))
        fields=[revenue,expense,assets]
        x,y=number(revenue,"thstrm_amount"),number(expense,"thstrm_amount")
        # Explicit gross interest expense positive amount; negative sign convention
        # cannot be inferred without a reported net account.
        v=x-y if finite(x) and finite(y) and y>=0 else None
    a,b=number(assets,"thstrm_amount"),number(assets,"frmtrm_amount")
    if not account_check(fields) or not all(finite(x) for x in (v,a,b)) or min(a,b)<=0:return None
    return {"value":100*v/((a+b)/2),"metric":"net_interest_assets_pct","scope":scope,"period":str(year)+"-12","source_ref":"OpenDART receipt "+str(assets["rcept_no"]),"account_ids":[x["account_id"] for x in fields]}
def new_specialty(models,targets,source,year,raw,regs):
    out={};pool=defaultdict(dict);accounting={}
    for t,m in models.items():
        if m not in ("direct_bank","nonlife_insurance"):continue
        meta=source.get(t,{});scope=meta.get("scope");p=Path("replay-source/source-rows")/(t+".json")
        if not p.exists():continue
        rows=json.loads(p.read_text())
        if sorted({str(x.get("rcept_no")) for x in rows})!=meta.get("receipts"):continue
        z=bank_ratio(rows,year,scope) if m=="direct_bank" else ratio(rows,year,scope,m)[0]
        if not z:continue
        k=z["metric"];key=(m,k,scope,year);pool[key][t]=z["value"];accounting[t,k]=(key,z)
    for (t,k),(key,z) in accounting.items():
        if t not in APPROVED_13:continue
        vals=pool[key];q=percentile(z["value"],list(vals.values()),False,3)
        if q is not None:out[t,k]={**z,"fraction":q,"peer_count":len(vals),"peer_tickers":list(vals)}
    for (m,k),vs in regs.items():
        if m!="direct_bank" or k not in ("cet1_pct","npl_pct"):continue
        for t,(_,model) in APPROVED_13.items():
            if model!=m:continue
            matches=[v for v in vs.values() if norm(v["name"])==norm(LEGAL[t])]
            if len(matches)!=1:continue
            z=matches[0];q=percentile(z["value"],[x["value"] for x in vs.values()],k=="npl_pct",3)
            if q is not None:out[t,k]={**z,"fraction":q,"peer_count":len(vs)}
    raw_groups=defaultdict(dict)
    for r in raw:
        z=parse(r,"202512")
        if z:raw_groups[z["model"],z["metric"]][z["company"]]=z
    raw_groups["nonlife_insurance","investment_yield_pct"]=yield_rows(raw)
    for (m,k),vs in raw_groups.items():
        if k not in ("kics_pct","ncr_pct","regulatory_leverage_pct","investment_yield_pct"):continue
        for t,(_,model) in APPROVED_13.items():
            if model!=m or t in HOLDING_SECURITIES or t not in LEGAL:continue
            matches=[z for z in vs.values() if norm(z["name"])==norm(LEGAL[t])]
            if len(matches)!=1:continue
            z=matches[0];q=percentile(z["value"],[x["value"] for x in vs.values()],k=="regulatory_leverage_pct",3)
            if q is not None:out[t,k]={**z,"fraction":q,"peer_count":len(vs)}
    return out

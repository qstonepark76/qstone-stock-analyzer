"""Official v3.3 score aggregation contract. No source points are invented.
Frozen historical experiment is immutable; normalize its representation in memory.
Grade C is a screening grade, not a return probability.
"""
import math
from collections import Counter
POLICY_SLOTS={"rating","upside","target_revision"}
# Outlook slots without a broker source hold neutral points (at most half) since the
# 2026-12-22 scoring update. They count in the score, never in the coverage.
OUTLOOK_SLOTS=("rating","upside","target_revision","op_forecast_growth","earnings_revision")
SCORING_VERSION="2026-12-22"  # rules of v33_scoring_update; marks scores and recommendations
FAMILIES=("base","leading","combined")
GRADES=(("S",70,.05),("A",60,.15),("B",50,.40),("C",40,.70))
def finite(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def normalize_slot(k,z):
    s=dict(z);p=s.get("points")
    if s.get("policy_zero"):
        if k not in OUTLOOK_SLOTS or (p is not None and (not finite(p) or p!=0)):raise ValueError("invalid policy zero: "+k)
        v=s.get("policy_points",0)
        if v is None:v=0
        if not finite(v) or not 0<=v<=s["weight"]/2+1e-6:raise ValueError("invalid policy points: "+k)
        s.update(points=None,policy_zero=True,policy_points=v)
    else:
        if p is not None and (not finite(p) or not 0<=p<=s["weight"]+1e-6):raise ValueError("invalid points: "+k)
        # A recovered real observation supersedes the older zero marker. Only
        # an explicit zero on an approved outlook slot may be removed.
        if s.get("policy_points") is not None and not (k in POLICY_SLOTS and finite(p) and finite(s["policy_points"]) and s["policy_points"]==0):raise ValueError("unexpected policy points: "+k)
        s.update(policy_zero=False,policy_points=None)
    return s
def aggregate(detail):
    d={k:normalize_slot(k,z) for k,z in detail.items()}
    if sum(z["weight"] for z in d.values())!=100:raise ValueError("weight total")
    actual=sum(z["weight"] for z in d.values() if finite(z["points"]))
    policy=actual+sum(z["weight"] for z in d.values() if z["policy_zero"])
    observed=sum(z["points"] for z in d.values() if finite(z["points"]))+sum(z["policy_points"] for z in d.values() if z["policy_zero"])
    return {"detail":d,"coverage":actual,"policy_coverage":policy,"score":observed if actual==100 else None,"policy_score":observed if policy==100 else None,"observed_points":observed if actual else None}
def combine(a,b):
    return {"coverage":.6*a["coverage"]+.4*b["coverage"],"policy_coverage":.6*a["policy_coverage"]+.4*b["policy_coverage"],"score":.6*a["score"]+.4*b["score"] if a["score"] is not None and b["score"] is not None else None,"policy_score":.6*a["policy_score"]+.4*b["policy_score"] if a["policy_score"] is not None and b["policy_score"] is not None else None}
def grade(score,top_share):
    if not finite(score) or not finite(top_share):return None
    return next((g for g,s,p in GRADES if score>=s and top_share<=p+1e-12),"D")
def rank_and_grade(rows,family):
    eligible=[r for r in rows if not r.get("excluded") and r[family]["coverage"]==100 and finite(r[family]["score"])]
    eligible.sort(key=lambda r:(-r[family]["score"],r["ticker"]))
    n=len(eligible);better=0;last=None;out=[]
    for i,r in enumerate(eligible,1):
        v=r[family]["score"]
        if last is None or v!=last:better=i;last=v
        # Equal scores receive the same grade; ticker only breaks display ties.
        share=better/n
        out.append({"ticker":r["ticker"],"name":r.get("name"),"rank":i,"score":v,"top_pct":100*share,"grade":grade(v,share)})
    return out
def normalize_rows(rows):
    out=[]
    for r in rows:
        a=aggregate(r["base"]["detail"]);b=aggregate(r["leading"]["detail"])
        out.append({**r,"base":a,"leading":b,"combined":combine(a,b)})
    return out

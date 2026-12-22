"""Archive actual evaluation ledgers by date; never fabricate official recommendation history."""
import argparse,json,math
from pathlib import Path
from datetime import date
def finite(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def main():
    p=argparse.ArgumentParser();p.add_argument("--dashboard",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    d=json.loads(a.dashboard.read_text());assert d["schema"]=="qstone-v33-design05-engine-1"
    stamp=date.fromisoformat(d["market_asof"]).isoformat();assert len(d["records"])==d["count"]==len({r["ticker"] for r in d["records"]})
    assert all(finite(d["actual"][f]) and 90 < d["actual"][f] <= 100 for f in ("base","leading","combined")), "coverage must exceed 90 percent"
    rows={r["ticker"]:{"scores":{k:v for k,v in r["scores"].items() if finite(v)},"sector":r.get("sector")} for r in d["records"]}
    ranks={k:{x["ticker"]:x["rank"] for x in items} for k,items in d["top"].items()}
    ranks.update({"sector:"+k:{x["ticker"]:x["sector_rank"] for x in g["top5"]} for k,g in d["sectors"].items()})
    s={"date":stamp,"rows":rows,"ranks":ranks,"model":"v3.3-design05-engine-1","source":d["validation"]["source_sha256"],"official_publication":False if not d.get("production_published") else True}
    if d.get("scoring_version"):s["scoring_version"]=d["scoring_version"]
    history=json.loads(a.out.read_text()) if a.out.exists() else {"schema":"qstone-v33-evaluation-history-1","snapshots":[]}
    by={x["date"]:x for x in history["snapshots"]};prev=by.get(stamp)
    if prev and prev!=s:raise ValueError("same-date evaluation archive conflict; retain immutable previous snapshot")
    by[stamp]=s;history["snapshots"]=[by[k] for k in sorted(by)];a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(history,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    print("EVALUATION HISTORY",stamp,len(rows),len(history["snapshots"]))
if __name__=="__main__":main()

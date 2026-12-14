"""Build an immutable, data-only publication bundle after a successful daily rehearsal.
No source re-verification, scoring, ranking or HTML changes.
The live branch is not modified by this script.
"""
import argparse,hashlib,json,math,shutil
from pathlib import Path
from datetime import date

BASE_FILES=("index.html","data/v33-dashboard.json","data/v33-chart-history.json","data/v33-performance-panel.json","data/v33-evaluation-history.json")
SNAPSHOT_DIR="data/v33_official_recommendations"
FAMILIES=("base","leading","combined")
def read(p):return json.loads(Path(p).read_text(encoding="utf-8"))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def require(condition,message):
    if not condition:raise ValueError(message)
def build(candidate,previous,out,run_id):
    c,p,o=map(Path,(candidate,previous,out))
    prior=read(p/"manifest.json")
    require(prior["schema"]=="qstone-v33-public-site-1","previous manifest schema")
    prior_snapshots=sorted((p/SNAPSHOT_DIR).glob("*.json")) if (p/SNAPSHOT_DIR).exists() else []
    prior_files=(*BASE_FILES,*(x.relative_to(p).as_posix() for x in prior_snapshots))
    require(set(prior["files"])==set(prior_files),"previous manifest file contract")
    for f in prior_files:require(sha(p/f)==prior["files"][f],"prior artifact integrity: "+f)
    d=read(c/"data/v33-dashboard.json")
    ch=read(c/"data/v33-chart-history.json")
    panel=read(c/"data/v33-performance-panel.json")
    oldh=read(p/"data/v33-evaluation-history.json")
    h=read(c/"data/v33-evaluation-history.json")
    stamp=d["market_asof"]
    require(date.fromisoformat(stamp)>date.fromisoformat(prior["market_asof"]),"no new trading session")
    require(d["schema"]=="qstone-v33-design05-engine-1","dashboard schema")
    require(d["snapshot_status"]=="official_recommendation_published" and d["production_published"] is True,"official recommendation publication status")
    require(ch["asof"]==panel["asof"]==stamp,"internal session mismatch")
    ids={r["ticker"] for r in d["records"]}
    require(len(ids)==len(d["records"])==d["count"]==ch["record_count"]<=300,"invalid universe")
    require(set(ch["records"])==ids,"chart identity mismatch")
    require(all(math.isfinite(d["actual"][f]) and 90<d["actual"][f]<=100 for f in FAMILIES),"coverage must exceed 90 percent")
    for f in FAMILIES:
        items=d["top"][f]
        require(len(items)==15 and len({r["ticker"] for r in items})==15 and all(r["ticker"] in ids for r in items),"ranking shape")
        require([r["rank"] for r in items]==list(range(1,16)),"ranking positions")
    require(h["schema"]==oldh["schema"]=="qstone-v33-evaluation-history-1","history schema")
    require(h["snapshots"][:-1]==oldh["snapshots"],"previous evaluation history changed")
    require(h["snapshots"][-1]["date"]==stamp and h["snapshots"][-1]["source"]==d["validation"]["source_sha256"],"history does not match current evaluation")
    require(set(h["snapshots"][-1]["rows"])==ids,"history universe")
    # Preserve the already published DESIGN 05 byte for byte.
    require(sha(c/"index.html")==sha(p/"index.html"),"approved DESIGN 05 changed")
    o.mkdir(parents=True,exist_ok=False)
    for f in BASE_FILES:
        dest=o/f;dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(c/f,dest)
    snapshot_src=c/SNAPSHOT_DIR
    require(snapshot_src.is_dir(),"official recommendation archive missing")
    snapshot_paths=sorted(snapshot_src.glob("*.json"))
    require(snapshot_paths,"official recommendation snapshot required")
    for src in snapshot_paths:
        dest=o/SNAPSHOT_DIR/src.name;dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,dest)
    exported_files=(*BASE_FILES,*(x.relative_to(o).as_posix() for x in sorted((o/SNAPSHOT_DIR).glob("*.json"))))
    manifest={"schema":"qstone-v33-public-site-1","market_asof":stamp,"validated_run":int(run_id),"count":d["count"],"coverage":d["actual"],"files":{f:sha(o/f) for f in exported_files}}
    (o/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    return manifest
if __name__=="__main__":
    ap=argparse.ArgumentParser()
    for name in ("candidate","previous","out"):ap.add_argument("--"+name,type=Path,required=True)
    ap.add_argument("--run-id",type=int,required=True)
    a=ap.parse_args()
    print("DAILY EXPORT READY",json.dumps(build(a.candidate,a.previous,a.out,a.run_id),ensure_ascii=False))

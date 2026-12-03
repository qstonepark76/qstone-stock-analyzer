"""Reparse saved direct forecast observations only when explicit same-period
consolidated chart contract is satisfied. Reuse source bytes, not scores.
"""
from datetime import date
from pathlib import Path
from collections import Counter
from v33_unified_sources import read,write
from leading_industry_consensus_cd import parse_revision
from v33_stage8_audit import close
def main():
    p=Path("audit-unified-sources");s=read(p/"summary.json");stamp=s["asof"];cut=date.fromisoformat(stamp)
    assert read("audit-fresh-evaluation/summary.json")["asof"]==stamp
    records=read(p/"records.json");revs=read(p/"industry.json");counts=Counter()
    for t,r in records.items():
        if "op_revision_30d" in r["leading"]:continue
        a=p/"raw"/(t+"-industry_annual.json");b=p/"raw"/(t+"-op_revision.json")
        if not a.exists() or not b.exists():continue
        annual,chart=read(a),read(b);pa,pb=annual["params"],chart["params"]
        if any(x.get("cmp_cd")!=t or x.get("sDT")!=stamp.replace("-","") for x in (pa,pb)) or str(pa.get("finGubun"))!=str(pb.get("finGubun")) or str(pa.get("flag"))!="2" or str(pb.get("flag"))!="5" or str(pb.get("acc_cd"))!="121500":continue
        z,why=parse_revision(annual["payload"],chart["payload"],pb["finGubun"],t,cut)
        original=revs.get(t,{})
        if why or not z or not all(z.get(k)==original.get(k) for k in ("value","scope","period_end","prior_date","current_date","prior","current")):continue
        if not annual.get("retrieved_at") or not chart.get("retrieved_at"):continue
        r["leading"]["op_revision_30d"]={**z,"date":stamp,"retrieved_at":max(annual["retrieved_at"],chart["retrieved_at"]),"source_archive_run":47036284492,"source_files":[str(a),str(b)],"basis":"published same-period consolidated operating-profit consensus, symmetric percent, dated vintages"}
        counts["reparsed_operating_revision"]+=1
    write(p/"records.json",records);s["reparse_counts"]=dict(counts);write(p/"summary.json",s)
    print("FRESH FORECAST REPARSE",dict(counts),flush=True)
if __name__=="__main__":main()

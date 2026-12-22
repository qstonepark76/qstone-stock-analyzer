import sys,unittest,tempfile
from pathlib import Path
from datetime import date,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from v33_forward_performance import *
def sample():
    ds=[(date(2026,1,2)+timedelta(days=i)).isoformat() for i in range(121)]
    items=[{"ticker":str(i).zfill(6),"rank":i+1,"coverage_pct":100,"score":80-i,"signal_close":100} for i in range(15)]
    s={"model_version":VERSION,"official_ranking":True,"point_in_time_verified":True,"asof":ds[0],"published_at":ds[0]+"T19:00:00+09:00","source_ledger_sha256":"a"*64,"strategies":{k:items for k in STRATEGIES}}
    p={"verified":True,"basis":"corporate_action_adjusted_close","source_ref":"synthetic fixture only","asof":ds[-1],"sessions":ds,"benchmark":{d:100+i/10 for i,d in enumerate(ds)},"prices":{r["ticker"]:{d:100+i for i,d in enumerate(ds)} for r in items}}
    return s,p
class ForwardTests(unittest.TestCase):
    def test_horizons(self):
        s,p=sample();v=performance([{"snapshot":s,"sha256":digest(s)}],p)
        self.assertEqual(len(v["cohorts"]),12);self.assertEqual(v["status"],"evaluated")
        self.assertAlmostEqual(v["summary"]["base_top15"]["6m"]["return_pct"],120)
        self.assertAlmostEqual(v["summary"]["base_top15"]["6m"]["excess_pct"],108)
    def test_missing(self):
        s,p=sample();p["prices"].pop("000000")
        v=performance([{"snapshot":s,"sha256":digest(s)}],p)
        self.assertTrue(all(x["status"]=="missing_constituent_or_delisting" for x in v["cohorts"]))
        self.assertIsNone(v["summary"]["base_top15"]["1w"]["return_pct"])
    def test_candidate_rejected(self):
        s,p=sample();s["official_ranking"]=False
        with self.assertRaises(ValueError):performance([{"snapshot":s,"sha256":digest(s)}],p)
    def test_immutable(self):
        s,p=sample()
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(archive(s,t),archive(s,t))
            s["published_at"]=s["asof"]+"T19:10:00+09:00"
            with self.assertRaises(ValueError):archive(s,t)
    def test_no_history(self):
        s,p=sample();v=performance([],p)
        self.assertEqual(v["snapshot_count"],0);self.assertEqual(v["status"],"no_official_snapshots")
    def test_coverage_of_90_or_less_not_admitted(self):
        s,p=sample();s["strategies"]["base_top15"][0]["coverage_pct"]=90
        with self.assertRaises(ValueError):validate(s)
    def test_morning_publication(self):
        s,p=sample();s["published_at"]=p["sessions"][1]+"T07:00:00+09:00"
        v=performance([{"snapshot":s,"sha256":digest(s)}],p)
        row=v["cohorts"][0];self.assertEqual(row["performance_start"],p["sessions"][1])
        self.assertAlmostEqual(row["return_pct"],100*(106/101-1))
        self.assertEqual(v["cohorts"][3]["status"],"not_mature")
    def test_immature(self):
        s,p=sample();p["sessions"]=p["sessions"][:5]
        v=performance([{"snapshot":s,"sha256":digest(s)}],p)
        self.assertTrue(all(x["status"]=="not_mature" for x in v["cohorts"]))
if __name__=="__main__":unittest.main()

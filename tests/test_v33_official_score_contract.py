import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from v33_official_score_contract import *
class ContractTests(unittest.TestCase):
    def test_policy(self):
        for p in (0,None):
            d=aggregate({"rating":{"weight":2,"points":p,"policy_zero":True},"other":{"weight":98,"points":70}})
            self.assertEqual(d["coverage"],98);self.assertEqual(d["policy_coverage"],100);self.assertIsNone(d["score"]);self.assertEqual(d["policy_score"],70)
            self.assertIsNone(d["detail"]["rating"]["points"]);self.assertEqual(d["detail"]["rating"]["policy_points"],0)
    def test_actual_zero(self):
        d=aggregate({"rating":{"weight":2,"points":0},"other":{"weight":98,"points":70}})
        self.assertEqual(d["coverage"],100);self.assertEqual(d["score"],70)
    def test_recovered_policy_metadata(self):
        z=normalize_slot("target_revision",{"weight":2,"points":1.3,"policy_zero":False,"policy_points":0})
        self.assertEqual(z["points"],1.3);self.assertIsNone(z["policy_points"])
        with self.assertRaises(ValueError):normalize_slot("target_revision",{"weight":2,"points":1.3,"policy_zero":False,"policy_points":1})
    def test_missing(self):
        d=aggregate({"rating":{"weight":2,"points":None},"other":{"weight":98,"points":70}})
        self.assertEqual(d["policy_coverage"],98);self.assertIsNone(d["policy_score"])
    def test_bad_policy(self):
        for k,p in (("rating",1),("other",0)):
            with self.assertRaises(ValueError):normalize_slot(k,{"weight":2,"points":p,"policy_zero":True})
    def test_grade(self):
        for v,p,g in [(70,.05,"S"),(69.9,.05,"A"),(60,.15,"A"),(59,.15,"B"),(50,.4,"B"),(40,.7,"C"),(80,.71,"D"),(39,.01,"D")]:
            self.assertEqual(grade(v,p),g)
    def test_combined(self):
        a=aggregate({"other":{"weight":100,"points":60}});b=aggregate({"other":{"weight":100,"points":70}})
        self.assertEqual(combine(a,b)["score"],64)
        self.assertIsNone(combine(a,aggregate({"other":{"weight":100,"points":None}}))["score"])
    def test_ties(self):
        rows=[{"ticker":str(i),"base":{"coverage":100,"score":70 if i<2 else 50}} for i in range(20)]
        rows.append({"ticker":"excluded","base":{"coverage":98,"score":100}})
        rr=rank_and_grade(rows,"base")
        self.assertEqual(len(rr),20);self.assertEqual([x["grade"] for x in rr[:2]],["S","S"])
        self.assertEqual([x["top_pct"] for x in rr[:2]],[5,5])
if __name__=="__main__":unittest.main()

import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from final_leading_model import evaluate
from test_final_leading_model import fixture,obs
class ApprovedPolicy(unittest.TestCase):
    def test_three_peer_same_industry(self):
        p=fixture();p["staged_peer_policy"]=True;p["stocks"]=p["stocks"][:3]
        z=evaluate(p)["records"][0]["base"]["detail"]
        self.assertIsNotNone(z["earnings_value"]["points"])
        self.assertIsNone(z["roe"]["points"])
    def test_wics_fallback(self):
        p=fixture();p["staged_peer_policy"]=True
        for i,r in enumerate(p["stocks"]):
            r["industry_code"]=str(100+i*100);r["wics_code"]="G453010"
        z=evaluate(p)["records"][0]["base"]["detail"]["earnings_value"]
        self.assertEqual(z["peer_level"],"wics")
        self.assertEqual(z["peer_count"],5)
    def test_missing_rating_not_real_coverage(self):
        p=fixture();p["outlook_zero_policy"]=True
        p["stocks"][0]["metrics"].pop("rating")
        p["stocks"][0]["metrics"]["target_revision"]=obs(0)
        z=evaluate(p)["records"][0]["base"]
        self.assertEqual(z["detail"]["rating"]["points"],0)
        self.assertTrue(z["detail"]["rating"]["policy_zero"])
        self.assertEqual(z["detail"]["target_revision"]["points"],0)
        self.assertEqual(z["coverage_pct"],98)
        self.assertEqual(z["policy_coverage_pct"],100)
        self.assertTrue(z["complete"])
if __name__=="__main__":unittest.main()

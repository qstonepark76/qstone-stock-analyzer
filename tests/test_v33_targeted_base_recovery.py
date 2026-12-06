import unittest
from v33_targeted_base_recovery import recover
from v33_official_readiness import expected
from v33_official_score_contract import aggregate,combine
class RecoveryTests(unittest.TestCase):
    def test_missing_source_stays_missing(self):
        row={"ticker":"000001","name":"A","financial_model":None,"share_type":"보통주","industry_code":"10"}
        for f in ("base","leading"):
            row[f]=aggregate({k:{"factor":g,"weight":w,"points":None,"policy_zero":False} for g,ss in expected(None,f).items() for k,w in ss.items()})
        row["combined"]=combine(row["base"],row["leading"])
        out=recover([row],[],{"comparison_peers":[],"stocks":[]},{},"2026-12-04")
        self.assertEqual(out["filled_slots"],0)
        self.assertEqual(row["base"]["coverage"],0)
if __name__=="__main__":unittest.main()

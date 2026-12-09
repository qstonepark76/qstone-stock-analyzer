import sys,unittest
from pathlib import Path
from datetime import date
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from v33_unified_base_recovery import reusable_monthly_target,HOST

class MonthlyReuseTests(unittest.TestCase):
    def setUp(self):
        self.r={"ticker":"005930","corp_code":"00126380","name":"삼성전자","financial_model":None}
        self.z={"alternative_metric":"published_monthly_target","evidence":{"prior_date":"2026-11-07","current_date":"2026-12-07","prior_target":100,"current_target":110,"value":100*(110/100-1),"source_ref":HOST+"/v3/company/c1010001.aspx?cmp_cd=005930"}}
    def call(self,z=None,r=None,cut=date(2026,12,8)):
        return reusable_monthly_target("005930",self.z if z is None else z,self.r,self.r if r is None else r,cut,date(2026,12,7))
    def test_valid_source_recomputed(self):
        e=self.call()
        self.assertAlmostEqual(e["value"],10)
        self.assertEqual(e["archive_source_date"],"2026-12-07")
        self.assertNotIn("points",e)
    def test_stale_or_wrong_identity_rejected(self):
        self.assertIsNone(self.call(cut=date(2026,12,15)))
        self.assertIsNone(self.call(r={**self.r,"corp_code":"wrong"}))
    def test_wrong_value_or_wrong_method_rejected(self):
        self.assertIsNone(self.call(z={**self.z,"evidence":{**self.z["evidence"],"value":50}}))
        self.assertIsNone(self.call(z={**self.z,"alternative_metric":"broker_rating_direction"}))

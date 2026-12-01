import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from final_leading_model import group_weights,APPROVED_INDUSTRIAL_V3,APPROVED_SPECIAL_V2
from leading_approved_industrial_v3 import industrial
class IndustrialV3(unittest.TestCase):
    def test_weights(self):
        for m in (None,"operating_holding"):
            w=group_weights({"financial_model":m,"approved_industrial_v3":True})
            self.assertEqual(w["industry_relative"],APPROVED_INDUSTRIAL_V3)
            self.assertEqual(sum(w["industry_relative"].values()),10)
            self.assertNotIn("cash_conversion",w["industry_relative"])
        for m,s in APPROVED_SPECIAL_V2.items():
            self.assertEqual(group_weights({"financial_model":m,"approved_industrial_v3":True,"approved_special_v2":True})["industry_relative"],s)
    def test_negative_profit(self):
        def row(k,sec,c,p=None):
            return {"account_id":k,"sj_div":sec,"account_detail":"-","currency":"KRW","thstrm_amount":str(c),"frmtrm_amount":str(p),"rcept_no":"20260331000001","bsns_year":"2025","reprt_code":"11011"}
        rows=[row("ifrs-full_Assets","BS",200,100),row("ifrs-full_Revenue","IS",300,200),row("dart_OperatingIncomeLoss","IS",-10,-5),row("ifrs-full_CashFlowsFromUsedInOperatingActivities","CF",-15)]
        a=industrial(rows)
        self.assertEqual(a["cash_assets_return_pct"],-10)
        self.assertEqual(a["asset_turnover"],2)
if __name__=="__main__":unittest.main()

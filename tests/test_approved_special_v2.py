import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from final_leading_model import group_weights,APPROVED_SPECIAL_V2,SIMPLIFIED_SPECIAL
class SpecialistV2(unittest.TestCase):
    def test_weights_and_no_removed_metrics(self):
        for model,spec in APPROVED_SPECIAL_V2.items():
            self.assertEqual(sum(spec.values()),10)
            self.assertEqual(group_weights({"financial_model":model,"approved_special_v2":True})["industry_relative"],spec)
            self.assertEqual(group_weights({"financial_model":model,"simplified_industry_policy":True})["industry_relative"],SIMPLIFIED_SPECIAL[model])
        self.assertNotIn("nim_pct",APPROVED_SPECIAL_V2["bank_group"])
        self.assertNotIn("cir_pct",APPROVED_SPECIAL_V2["securities"])
        self.assertNotIn("credit_cost_pct",APPROVED_SPECIAL_V2["card_capital"])
if __name__=="__main__":unittest.main()

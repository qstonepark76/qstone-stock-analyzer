import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from v33_official_fresh_dart import resolve_reviewed_common
from v33_reviewed_wics_overrides import apply_overrides

class SteelHoldingTests(unittest.TestCase):
    def test_exact_issuer_only(self):
        m={"status":"master_received","master":{"ticker":"003030","market":"KOSPI","share_type":"보통주","short_name":"세아제강지주"},"market_record":{"ticker":"003030","market":"KOSPI","name":"세아제강지주"}}
        a=resolve_reviewed_common("003030","00124197","세아제강지주",m)
        self.assertIsNone(a["financial_model"])
        self.assertEqual(a["industry_code"],"64992")
        self.assertIsNone(resolve_reviewed_common("003030","99999999","세아제강지주",m))
        bad={**m,"master":{**m["master"],"share_type":"우선주"}}
        self.assertIsNone(resolve_reviewed_common("003030","00124197","세아제강지주",bad))
    def test_steel_sector_only_on_real_target(self):
        old=[{"ticker":"005490","wics":{"code":"G151050","name":"[WICS] 철강"}},{"ticker":"003030","wics":{},"raw":{"x":1}}]
        new=apply_overrides(old)
        self.assertEqual(new[0],old[0])
        self.assertEqual(new[1]["wics"]["code"],"G151050")
        self.assertEqual(new[1]["wics"]["name"],"[WICS] 철강")
        self.assertEqual(new[1]["raw"],old[1]["raw"])
        self.assertEqual(apply_overrides(new),new)

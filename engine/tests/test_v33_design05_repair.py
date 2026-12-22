import json,tempfile,unittest
from pathlib import Path
from v33_forward_price_panel import build_panel
from v33_forward_performance import performance
from v33_design05_supplemental_data import build_broker_report_history
class Repair(unittest.TestCase):
    def test_real_code_shape_and_empty_history(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);a=p/"market";b=p/"index";a.mkdir();b.mkdir()
            (a/"20261203.json").write_text('[{}]')
            (b/"20261203.json").write_text('{"date":"2026-12-03","close":3000}')
            market={"basis":"FID_ORG_ADJ_PRC=0","asof":"2026-12-03","records":{t:{"history":{"price":[{"date":"2026-12-03","close":100}]}} for t in ("0126Z0","00680K","0220W0","00104K","005930")}}
            panel=build_panel(market,a,b)
            self.assertEqual(set(panel["prices"]),set(market["records"]))
            out=performance([],panel)
            self.assertEqual(out["status"],"no_official_snapshots")
            self.assertEqual(out["snapshot_count"],0)
    def test_alphanumeric_report(self):
        rows=[{"ticker":"0126Z0","broker":"Broker","published_at":"2026-12-03","source_url":"https://stock.naver.com/research/company/1","target_price":100}]
        result,policy=build_broker_report_history(rows,{"0126Z0":"Company"},"2026-12-03")
        self.assertEqual(result["0126Z0"]["target_count"],1)
if __name__=="__main__":unittest.main()

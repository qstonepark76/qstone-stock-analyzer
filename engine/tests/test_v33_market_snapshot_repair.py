import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
from collections import Counter
from v33_unified_priority_four import staged_calendar,turnover
from v33_market_snapshot_repair import recover
from v33_official_readiness import expected
from v33_official_score_contract import aggregate,combine

def row(t):
    a={}
    for family in ("base","leading"):
        a[family]=aggregate({k:{"factor":g,"weight":w,"points":None,"policy_zero":False} for g,ss in expected(None,family).items() for k,w in ss.items()})
    return {"ticker":t,**a,"combined":combine(a["base"],a["leading"])}

class MarketRepairTests(unittest.TestCase):
    def test_fill_only_missing_and_preserve_weights(self):
        rows=[row(str(i)) for i in range(5)];stamp="2026-12-04"
        rows[0]["leading"]["detail"]["turnover_growth"]["points"]=1
        ev={"source_cutoff":stamp,"value":10,"source_ref":"KRX actual"}
        four={r["ticker"]:{"turnover_growth":{"evidence":ev},"industry_relative_return":{"evidence":ev}} for r in rows}
        krx={"asof":stamp,"calendar_ok":True,"retrieved_at":"2026-12-06T00:00:00+09:00","trading_value":{"20261204":{str(i):100+i for i in range(5)}}}
        counts=recover(rows,krx,four,stamp)
        self.assertEqual(counts,{"trading_value":5,"industry_relative_return":5,"turnover_growth":4})
        self.assertEqual(rows[0]["leading"]["detail"]["turnover_growth"]["points"],1)
        self.assertEqual(rows[0]["leading"]["coverage"],15)
        self.assertEqual(rows[0]["base"]["coverage"],1)
    def test_turnover_missing_stays_missing(self):
        self.assertIsNone(turnover([10]*24+[None]))
        self.assertAlmostEqual(turnover([10]*20+[20]*5),100)
    def test_invalid_calendar_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"history").mkdir();(p/"calendar_audit.json").write_text(json.dumps({"asof":"2026-12-03"}))
            with self.assertRaises(ValueError):staged_calendar(p,"2026-12-04",set(),Counter(),Counter())
if __name__=="__main__":unittest.main()

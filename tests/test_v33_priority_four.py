import unittest
from datetime import date
from v33_unified_priority_four import turnover,matched_gap,pairs_for,rating_pairs
class FourTests(unittest.TestCase):
    def test_turnover(self):
        self.assertAlmostEqual(turnover([100]*20+[150]*5),50)
        self.assertIsNone(turnover([100]*24))
        self.assertIsNone(turnover([0]*20+[150]*5))
        self.assertIsNone(turnover([100]*24+[None]))
    def test_gap_exact_dates(self):
        r={"prior_date":"2026-11-02","current_date":"2026-12-01","value":10,"source_ref":"actual consensus"}
        self.assertAlmostEqual(matched_gap(r,{"20261102":100,"20261201":105},date(2026,12,1))["value"],5)
        self.assertIsNone(matched_gap(r,{"20261103":100,"20261201":105},date(2026,12,1)))
        self.assertIsNone(matched_gap(r,{"20261102":100,"20261201":105},date(2026,11,30)))
    def test_target_pairs(self):
        rows=[{"broker":"테스트증권","report_date":d,"target_price_candidate":v} for d,v in (("2026-11-01",100),("2026-12-01",110))]
        v=list(pairs_for(rows,date(2026,12,1)))
        self.assertEqual(v[0][0],30)
        self.assertAlmostEqual(v[0][1][0]["value"],10)
        self.assertEqual(list(pairs_for(rows[:1],date(2026,12,1))),[])
if __name__=="__main__":unittest.main()

import copy
import unittest

from v33_official_score_contract import aggregate, combine
from v33_report_upside import recover
from v33_stage8_audit import check_slot


def row(policy=True, value=None):
    up = {"factor": "outlook", "weight": 2, "points": None if policy else 1.0, "policy_zero": policy, "policy_points": 0 if policy else None}
    if value is not None:
        up["evidence"] = {"value": value}
    d = {"upside": up, "rest": {"factor": "x", "weight": 98, "points": 49.0}}
    a, b = aggregate(d), aggregate({"y": {"factor": "x", "weight": 100, "points": 40.0}})
    return {"ticker": "000640", "name": "n", "close": 100.0, "base": a, "leading": b, "combined": combine(a, b)}


def report(day, target, broker="A", ticker="000640"):
    return {"ticker": ticker, "broker": broker, "published_at": day, "target_price": target, "rating": "매수", "source_url": "https://stock.naver.com/research/company/1"}


class ReportUpside(unittest.TestCase):
    def test_missing_upside_is_scored_and_passes_the_formula_audit(self):
        r = row()
        self.assertEqual(len(recover([r], [report("2026-12-01", 125.0)], "2026-12-21")), 1)
        z = r["base"]["detail"]["upside"]
        self.assertAlmostEqual(z["value"], 25)
        self.assertEqual(z["points"], 1.0)
        self.assertEqual(check_slot("upside", z, None)[0], 1.0)
        self.assertEqual((r["base"]["coverage"], r["base"]["score"]), (100, 50.0))

    def test_only_the_last_90_days_and_the_latest_target_per_broker(self):
        self.assertEqual(recover([row()], [report("2026-09-21", 150.0)], "2026-12-21"), [])
        r = row()
        recover([r], [report("2026-09-22", 200.0), report("2026-12-15", 110.0), report("2026-12-22", 300.0)], "2026-12-21")
        self.assertAlmostEqual(r["base"]["detail"]["upside"]["value"], 10)

    def test_target_below_close_scores_zero_and_consensus_is_kept(self):
        r = row()
        recover([r], [report("2026-12-01", 80.0)], "2026-12-21")
        self.assertEqual(r["base"]["detail"]["upside"]["points"], 0)
        kept = row(policy=False)
        before = copy.deepcopy(kept)
        self.assertEqual(recover([kept], [report("2026-12-01", 150.0)], "2026-12-21"), [])
        self.assertEqual(kept, before)


if __name__ == "__main__":
    unittest.main()

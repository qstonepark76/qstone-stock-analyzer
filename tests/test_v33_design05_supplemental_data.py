import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from v33_design05_supplemental_data import build_broker_report_history, build_investment_profile


class SupplementalDataTests(unittest.TestCase):
    def report(self, **changes):
        row = {
            "ticker": "005930",
            "company": "삼성전자",
            "broker": "증권사A",
            "published_at": "2026-11-25",
            "rating": "매수",
            "target_price": 120000,
            "previous_target_price": 100000,
            "source_url": "https://stock.naver.com/research/company/12345",
            "title": "테스트 리포트",
        }
        row.update(changes)
        return row

    def test_single_external_broker_is_eligible_without_crosscheck_flags(self):
        result, policy = build_broker_report_history(
            [self.report()], {"005930": "삼성전자"}, date(2026, 12, 3)
        )
        item = result["005930"]
        self.assertEqual(item["status"], "기본 적격")
        self.assertEqual(item["report_count"], 1)
        self.assertEqual(item["broker_count"], 1)
        self.assertFalse(item["independent_crosscheck_required"])
        self.assertEqual(item["target_observations"][0]["target_revision_pct"], 20.0)
        self.assertEqual(policy["eligible_records"], 1)
        self.assertEqual(policy["minimum_broker_count"], 1)

    def test_future_date_and_invalid_source_url_are_rejected(self):
        result, policy = build_broker_report_history(
            [
                self.report(published_at="2026-12-04"),
                self.report(broker="증권사B", source_url="http://example.com/report"),
            ],
            {"005930": "삼성전자"},
            date(2026, 12, 3),
        )
        self.assertEqual(result["005930"]["report_count"], 0)
        self.assertEqual(policy["rejected_records"], 2)
        self.assertEqual(policy["rejected_reasons"]["future_date"], 1)
        self.assertEqual(policy["rejected_reasons"]["invalid_source_url"], 1)

    def test_invalid_numeric_field_does_not_disqualify_valid_report_metadata(self):
        result, policy = build_broker_report_history(
            [self.report(target_price="오류")], {"005930": "삼성전자"}, date(2026, 12, 3)
        )
        self.assertEqual(result["005930"]["report_count"], 1)
        self.assertEqual(result["005930"]["target_count"], 0)
        self.assertEqual(policy["invalid_numeric_fields"], 1)

    def test_conflicting_duplicate_key_is_withheld(self):
        result, policy = build_broker_report_history(
            [
                self.report(),
                self.report(target_price=130000),
            ],
            {"005930": "삼성전자"},
            date(2026, 12, 3),
        )
        self.assertEqual(result["005930"]["report_count"], 0)
        self.assertEqual(policy["conflicting_duplicate_keys"], 1)

    def test_exact_duplicate_is_deduplicated(self):
        result, policy = build_broker_report_history(
            [self.report(), self.report()], {"005930": "삼성전자"}, date(2026, 12, 3)
        )
        self.assertEqual(result["005930"]["report_count"], 1)
        self.assertEqual(policy["duplicate_records"], 1)

    def test_partial_profile_uses_available_metrics_and_reports_coverage(self):
        base = {
            "detail": {
                "roe": {"factor": "financial", "weight": 5, "points": 4, "policy_zero": False},
                "stability": {"factor": "financial", "weight": 5, "points": None, "policy_zero": False},
                "earnings_value": {"factor": "valuation", "weight": 5, "points": 2.5, "policy_zero": False},
                "book_value": {"factor": "valuation", "weight": 5, "points": 4, "policy_zero": False},
                "volatility_20d": {"factor": "momentum", "weight": 2, "points": 0.5, "policy_zero": False},
            }
        }
        leading = {"detail": {}}
        profile = build_investment_profile(base, leading)
        self.assertEqual(profile["attractiveness"]["score"], 65.0)
        self.assertLess(profile["attractiveness"]["coverage_pct"], 100)
        self.assertEqual(profile["risk"]["components"][0]["score"], None)
        self.assertEqual(profile["risk"]["components"][2]["score"], 75.0)
        self.assertEqual(profile["version"], "design05-supplemental-v1")


if __name__ == "__main__":
    unittest.main()

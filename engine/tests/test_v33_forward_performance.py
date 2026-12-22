import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from v33_forward_performance import (
    HORIZONS,
    STRATEGIES,
    VERSION,
    archive,
    digest,
    performance,
    validate,
)


def make_snapshot(asof="2026-01-05", published_at="2026-01-05T16:00:00+09:00"):
    strategies = {}
    for strategy in STRATEGIES:
        strategies[strategy] = [
            {
                "ticker": f"{i:06d}",
                "rank": i,
                "score": 100 - i,
                "coverage_pct": 100,
                "signal_close": 100.0,
            }
            for i in range(1, 16)
        ]
    return {
        "model_version": VERSION,
        "asof": asof,
        "published_at": published_at,
        "official_ranking": True,
        "point_in_time_verified": True,
        "source_ledger_sha256": "a" * 64,
        "strategies": strategies,
    }


def make_panel(start="2026-01-05", count=67):
    first = date.fromisoformat(start)
    sessions = [(first + timedelta(days=i)).isoformat() for i in range(count)]
    prices = {}
    for i in range(1, 16):
        ticker = f"{i:06d}"
        prices[ticker] = {day: 100.0 + offset for offset, day in enumerate(sessions)}
    benchmark = {day: 1000.0 + 2.0 * offset for offset, day in enumerate(sessions)}
    return {
        "verified": True,
        "basis": "corporate_action_adjusted_close",
        "source_ref": "KIS adjusted-close test fixture",
        "asof": sessions[-1],
        "sessions": sessions,
        "benchmark": benchmark,
        "prices": prices,
    }


class V33ForwardPerformanceTests(unittest.TestCase):
    def test_official_snapshot_contract_requires_exact_top15_and_over_90_coverage(self):
        snapshot = make_snapshot()
        validate(snapshot)
        snapshot["strategies"]["combined_top15"][0]["coverage_pct"] = 90
        with self.assertRaises(ValueError):
            validate(snapshot)

    def test_same_day_after_close_snapshot_uses_signal_day_close(self):
        snapshot = make_snapshot()
        panel = make_panel(start=snapshot["asof"], count=67)
        result = performance([{"sha256": digest(snapshot), "snapshot": snapshot}], panel)
        cohort = next(
            x for x in result["cohorts"]
            if x["strategy"] == "combined_top15" and x["horizon"] == "1w"
        )
        self.assertEqual(cohort["performance_start"], snapshot["asof"])
        self.assertEqual(cohort["status"], "evaluated")

    def test_one_week_one_month_three_month_returns_and_kospi_excess(self):
        snapshot = make_snapshot()
        panel = make_panel(start=snapshot["asof"], count=67)
        result = performance([{"sha256": digest(snapshot), "snapshot": snapshot}], panel)
        expected = {"1w": (5.0, 1.0, 4.0), "1m": (20.0, 4.0, 16.0), "3m": (60.0, 12.0, 48.0)}
        for strategy in STRATEGIES:
            for horizon, (stock_return, benchmark_return, excess_return) in expected.items():
                row = next(
                    x for x in result["cohorts"]
                    if x["strategy"] == strategy and x["horizon"] == horizon
                )
                self.assertEqual(row["status"], "evaluated")
                self.assertEqual(row["evaluated"], 15)
                self.assertAlmostEqual(row["return_pct"], stock_return)
                self.assertAlmostEqual(row["benchmark_pct"], benchmark_return)
                self.assertAlmostEqual(row["excess_pct"], excess_return)
                self.assertEqual(row["win_rate_pct"], 100.0)
                self.assertEqual(row["market_win_rate_pct"], 100.0)

    def test_morning_publication_uses_first_post_publication_close(self):
        snapshot = make_snapshot(
            asof="2026-01-05",
            published_at="2026-01-06T08:00:00+09:00",
        )
        panel = make_panel(start="2026-01-05", count=68)
        result = performance([{"sha256": digest(snapshot), "snapshot": snapshot}], panel)
        row = next(
            x for x in result["cohorts"]
            if x["strategy"] == "base_top15" and x["horizon"] == "1w"
        )
        self.assertEqual(row["performance_start"], "2026-01-06")
        self.assertEqual(row["status"], "evaluated")

    def test_unmatured_horizons_are_not_counted_as_zero_or_failure(self):
        snapshot = make_snapshot()
        panel = make_panel(start=snapshot["asof"], count=4)
        result = performance([{"sha256": digest(snapshot), "snapshot": snapshot}], panel)
        rows = [x for x in result["cohorts"] if x["horizon"] == "1w"]
        self.assertTrue(all(x["status"] == "not_mature" for x in rows))
        self.assertTrue(all(x["evaluated"] == 0 for x in rows))
        self.assertIsNone(result["summary"]["combined_top15"]["1w"]["return_pct"])
        self.assertEqual(result["status"], "no_mature_official_cohorts")

    def test_missing_constituent_is_withheld_not_zero_filled(self):
        snapshot = make_snapshot()
        panel = make_panel(start=snapshot["asof"], count=67)
        target_day = panel["sessions"][5]
        del panel["prices"]["000015"][target_day]
        result = performance([{"sha256": digest(snapshot), "snapshot": snapshot}], panel)
        row = next(
            x for x in result["cohorts"]
            if x["strategy"] == "combined_top15" and x["horizon"] == "1w"
        )
        self.assertEqual(row["status"], "missing_constituent_or_delisting")
        self.assertEqual(row["evaluated"], 14)
        self.assertNotIn("return_pct", row)

    def test_missing_benchmark_is_withheld(self):
        snapshot = make_snapshot()
        panel = make_panel(start=snapshot["asof"], count=67)
        del panel["benchmark"][panel["sessions"][5]]
        result = performance([{"sha256": digest(snapshot), "snapshot": snapshot}], panel)
        row = next(
            x for x in result["cohorts"]
            if x["strategy"] == "base_top15" and x["horizon"] == "1w"
        )
        self.assertEqual(row["status"], "missing_benchmark")
        self.assertNotIn("return_pct", row)

    def test_snapshot_archive_is_immutable_and_idempotent(self):
        snapshot = make_snapshot()
        with tempfile.TemporaryDirectory() as tmp:
            path = archive(snapshot, tmp)
            self.assertTrue(path.exists())
            self.assertEqual(archive(snapshot, tmp), path)
            changed = make_snapshot()
            changed["strategies"]["combined_top15"][0]["score"] -= 1
            with self.assertRaises(ValueError):
                archive(changed, tmp)

    def test_invalid_publication_timezone_is_rejected(self):
        snapshot = make_snapshot(published_at="2026-01-05T16:00:00+00:00")
        with self.assertRaises(ValueError):
            validate(snapshot)


if __name__ == "__main__":
    unittest.main()

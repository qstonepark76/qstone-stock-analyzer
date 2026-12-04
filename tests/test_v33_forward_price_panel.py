import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from v33_forward_price_panel import build_panel


def fixture(root, count=61):
    market_days = root / "history"
    index_days = root / "index_history"
    market_days.mkdir()
    index_days.mkdir()
    first = date(2026, 1, 5)
    sessions = [(first + timedelta(days=i)).strftime("%Y%m%d") for i in range(count)]
    for i, day in enumerate(sessions):
        (market_days / f"{day}.json").write_text(
            json.dumps([{"ticker": "000001", "close": 100 + i}]),
            encoding="utf-8",
        )
        (index_days / f"{day}.json").write_text(
            json.dumps({"date": f"{day[:4]}-{day[4:6]}-{day[6:]}", "close": 1000 + i}),
            encoding="utf-8",
        )
    market = {
        "asof": f"{sessions[-1][:4]}-{sessions[-1][4:6]}-{sessions[-1][6:]}",
        "basis": "KIS exact sessions; adjusted price FID_ORG_ADJ_PRC=0; direct source",
        "records": {
            "000001": {
                "history": {
                    "price": [
                        {"date": day, "close": 100.0 + i}
                        for i, day in enumerate(sessions)
                    ]
                }
            },
            "000002": {
                "history": {
                    "price": [
                        {"date": day, "close": 200.0 + i}
                        for i, day in enumerate(sessions[:-1])
                    ]
                }
            },
        },
    }
    return market, market_days, index_days, sessions


class ForwardPricePanelTests(unittest.TestCase):
    def test_builds_exact_sessions_and_adjusted_price_panel(self):
        with tempfile.TemporaryDirectory() as tmp:
            market, market_days, index_days, sessions = fixture(Path(tmp))
            panel = build_panel(market, market_days, index_days)
            self.assertTrue(panel["verified"])
            self.assertEqual(panel["basis"], "corporate_action_adjusted_close")
            self.assertEqual(panel["sessions"][0], "2026-01-05")
            self.assertEqual(panel["sessions"][-1], market["asof"])
            self.assertEqual(panel["prices"]["000001"][market["asof"]], 160.0)
            self.assertEqual(panel["benchmark"][market["asof"]], 1060.0)
            self.assertFalse(panel["provenance"]["independent_cross_validation"])

    def test_missing_stock_prices_are_not_filled(self):
        with tempfile.TemporaryDirectory() as tmp:
            market, market_days, index_days, sessions = fixture(Path(tmp))
            panel = build_panel(market, market_days, index_days)
            self.assertNotIn(market["asof"], panel["prices"]["000002"])
            self.assertEqual(len(panel["prices"]["000002"]), 60)

    def test_missing_benchmark_session_is_preserved_as_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            market, market_days, index_days, sessions = fixture(Path(tmp))
            (index_days / f"{sessions[10]}.json").unlink()
            panel = build_panel(market, market_days, index_days)
            self.assertIn(f"{sessions[10][:4]}-{sessions[10][4:6]}-{sessions[10][6:]}", panel["sessions"])
            self.assertNotIn(f"{sessions[10][:4]}-{sessions[10][4:6]}-{sessions[10][6:]}", panel["benchmark"])

    def test_rejects_non_adjusted_price_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            market, market_days, index_days, _ = fixture(Path(tmp))
            market["basis"] = "unadjusted daily close"
            with self.assertRaises(ValueError):
                build_panel(market, market_days, index_days)

    def test_rejects_market_window_without_latest_asof_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            market, market_days, index_days, sessions = fixture(Path(tmp))
            (market_days / f"{sessions[-1]}.json").unlink()
            with self.assertRaises(ValueError):
                build_panel(market, market_days, index_days)

    def test_rejects_conflicting_duplicate_adjusted_prices(self):
        with tempfile.TemporaryDirectory() as tmp:
            market, market_days, index_days, sessions = fixture(Path(tmp))
            market["records"]["000001"]["history"]["price"].append(
                {"date": sessions[0], "close": 999.0}
            )
            with self.assertRaises(ValueError):
                build_panel(market, market_days, index_days)


if __name__ == "__main__":
    unittest.main()

import os
import unittest
from datetime import date, datetime, timedelta, timezone

import v33_alert
import v33_data_quality as quality
import v33_health
import v33_sectors as sectors
from leading_naver_consensus_expand import annual_revision
from v33_fiscal_year import annual_year, forecast_years
from v33_preferred_sources import chart_revision, mobile_forecast


class FiscalYear(unittest.TestCase):
    def test_december_results_are_unchanged(self):
        self.assertEqual((annual_year(date(2026, 12, 30)), forecast_years(date(2026, 12, 30))), (2025, (2026,)))

    def test_new_year_keeps_the_last_complete_report_until_april(self):
        for d in (date(2027, 1, 4), date(2027, 3, 31)):
            self.assertEqual((annual_year(d), forecast_years(d)), (2025, (2026, 2027)))
        self.assertEqual((annual_year(date(2027, 4, 1)), forecast_years(date(2027, 4, 1))), (2026, (2027,)))

    def test_january_forecast_uses_the_year_that_is_still_an_estimate(self):
        def page(actual_2026):
            t = [{"key": "202512", "isConsensus": "N"}, {"key": "202612", "isConsensus": "N" if actual_2026 else "Y"}, {"key": "202712", "isConsensus": "Y"}]
            return {"financeInfo": {"trTitleList": t, "rowList": [{"title": "영업이익", "columns": {"202512": {"value": "100"}, "202612": {"value": "150"}, "202712": {"value": "300"}}}]}}
        from leading_direct_financial import number
        raw = page(False)
        if number({"value": "100"}) is None:
            for r in raw["financeInfo"]["rowList"]:
                r["columns"] = {k: v["value"] for k, v in r["columns"].items()}
        pick = lambda p: next((x for y in forecast_years(date(2027, 1, 4)) if (x := mobile_forecast(p, y))), {})
        self.assertEqual(pick(raw)["period_end"], "2026-12-31")
        done = page(True)
        done["financeInfo"]["rowList"] = raw["financeInfo"]["rowList"]
        self.assertEqual(pick(done)["period_end"], "2027-12-31")

    def test_january_revision_accepts_last_years_estimate_only_while_current(self):
        cut = date(2027, 1, 4)

        def chart(year):
            return {"chartHeader": [{"CNS_FY1": f"{year}(E)"}], "chartData": {"data_yymm": [{"CNS_FY1": f"{year}12"}], "TRD_DT": ["2026/12/04", "2027/01/04"], "CNS_FY1": [100, 110]}}
        for y in (2026, 2027):
            self.assertEqual(annual_revision(chart(y), cut).get("period_end", chart_revision(chart(y), cut).get("period_end")), f"{y}-12-31")
        self.assertEqual(annual_revision(chart(2025), cut), {})
        self.assertEqual(chart_revision(chart(2025), cut), {})


class Sectors(unittest.TestCase):
    rows = lambda self: [{"ticker": "A", "name": "a", "wics": {"code": "G1", "label": "[WICS] 은행"}},
                         {"ticker": "B", "name": "b", "wics": {"code": "G1", "label": "[WICS] 은행"}},
                         {"ticker": "C", "name": "c", "wics": {"code": "G1", "label": "은행"}},
                         {"ticker": "D", "name": "d", "wics": {"code": "151050", "label": "[WICS] 철강"}}]

    def test_new_company_is_classified_or_kept_apart(self):
        pages = {"N": "<dt>WICS : 은행</dt>", "M": "<dt>none</dt>"}
        top = [{"ticker": t, "name": t} for t in ("A", "N", "M")]
        found = sectors.resolve(top, self.rows(), {}, pages.__getitem__)
        self.assertEqual(found["N"]["code"], "G1")
        self.assertEqual((found["M"]["code"], found["M"]["label"]), ("QSP_UNCLASSIFIED_M", "미분류"))
        self.assertNotIn("A", found)

    def test_one_label_and_code_format_per_industry(self):
        out = {r["ticker"]: r["wics"] for r in sectors.normalize(self.rows())}
        self.assertEqual({out[t]["label"] for t in "ABC"}, {"[WICS] 은행"})
        self.assertEqual(out["D"]["code"], "G151050")

    def test_user_review_wins_and_checks_identity(self):
        reviewed = {"A": {"name": "a", "code": "G9", "label": "x"}}
        out = sectors.apply(self.rows(), reviewed, {"A": {"name": "a", "code": "G2", "label": "y", "source": "s"}})
        self.assertEqual(out[0]["wics"]["code"], "G9")
        with self.assertRaises(ValueError):
            sectors.apply(self.rows(), {"A": {"name": "other", "code": "G9", "label": "x"}}, {})


class Quality(unittest.TestCase):
    def board(self, points=1.0, day="2026-12-22"):
        return {"market_asof": day, "records": [{"ticker": f"T{i}", "name": f"n{i}", "industry_code": "G1", "scores": {"base": 50, "leading": 40},
                "base": {"detail": {"x": {"points": points}}}, "leading": {"detail": {"y": {"points": 1}}}} for i in range(25)]}

    def chart(self, *closes):
        return {"records": {"T0": {"price": {"series": [{"date": f"202612{20+i}", "close": c} for i, c in enumerate(closes)]}}}}

    def test_quiet_when_normal(self):
        self.assertEqual(quality.inspect(self.board(), self.chart(100, 129, 130), self.board()), [])

    def test_empty_item_and_unadjusted_price(self):
        kinds = [w["kind"] for w in quality.inspect(self.board(None), self.chart(3530, 18360, 18360), self.board())]
        self.assertEqual(sorted(kinds), ["empty_item", "price_jump"])

    def test_suspended_after_the_step_is_not_repeated_every_day(self):
        self.assertEqual(quality.inspect(self.board(day="2026-12-25"), self.chart(3530, *[18360] * 5), self.board()), [])
        self.assertEqual(len(quality.inspect(self.board(day="2026-12-26"), self.chart(3530, *[18360] * 5, 18500), self.board())), 1)

    def test_scored_close_must_match_the_chart_close(self):
        board = self.board()
        board["records"][0]["close"] = 130
        self.assertEqual(quality.inspect(board, self.chart(100, 129, 130), self.board()), [])
        board["records"][0]["close"] = 131
        found = quality.inspect(board, self.chart(100, 129, 130), self.board())
        self.assertEqual([(w["kind"], w["tickers"]) for w in found], [("close_mismatch", ["T0"])])
        # An older bar is a different session, so only the stale price is reported.
        found = quality.inspect(board, self.chart(100, 129), self.board())
        self.assertEqual([w["kind"] for w in found], ["stale_price"])


class Health(unittest.TestCase):
    now = datetime(2026, 12, 23, 15, 40, tzinfo=timezone(timedelta(hours=9)))
    days = ["2026-12-23", "2026-12-22", "2026-12-21"]

    def test_only_a_missing_session_is_a_problem(self):
        far = self.now + timedelta(days=80)
        self.assertEqual(v33_health.problems(self.now, self.days, "2026-12-22", "2026-12-22", far), [])
        self.assertEqual(len(v33_health.problems(self.now, self.days, "2026-12-21", "2026-12-18", self.now + timedelta(days=9))), 3)

    def test_alert_opens_once_and_closes(self):
        issues, log = [], []

        def fake(method, path, data=None):
            log.append(method)
            if method == "GET":
                return [i for i in issues if i["state"] == "open"]
            if path == "/issues":
                issues.append({"number": 1, "state": "open", "title": data["title"], "body": data["body"]})
            elif method == "PATCH":
                issues[0].update(data)
        self.assertEqual([v33_alert.sync("t", b, fake) for b in ("a", "a", "b", "", "")], ["opened", "unchanged", "updated", "closed", "unchanged"])


if __name__ == "__main__":
    unittest.main()

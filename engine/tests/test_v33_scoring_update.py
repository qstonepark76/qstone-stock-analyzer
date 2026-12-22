import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from v33_official_score_contract import OUTLOOK_SLOTS, aggregate, combine, normalize_slot
from v33_official_readiness import expected
from v33_scoring_update import apply, filing_facts, high_gap, signed_rank, window_flows

DAYS = [f"2026{m:02d}{d:02d}" for m in (9, 10, 11) for d in range(1, 22)][:61]


def flow(f, i=0):
    return [{"date": d, "foreign_net_buy_qty": v, "institution_net_buy_qty": i, "volume": 100} for d, v in zip(DAYS, f)]


def make(n, **over):
    values = {"momentum_5d": n / 10, "momentum_20d": n / 5, "momentum_60d": n / 3, "volatility_20d": 2, "upside": 45, "target_revision": 0,
              "op_forecast_growth": n - 15, "earnings_revision": 1, "rating": 2.5, "foreign_acceleration": n - 20, "overheat": n / 5, **over}
    r = {"ticker": f"{n:06d}", "name": f"회사{n}", "financial_model": None, "wics_code": "G1"}
    for f in ("base", "leading"):
        d = {}
        for group, slots in expected(None, f).items():
            for k, w in slots.items():
                v = values.get(k, n)
                d[k] = {"factor": group, "weight": w, "points": None if v is None else w * .6, "source_ref": "x",
                        "evidence": None if v is None else {"value": v, "source_ref": "x", "asof": "2026-12-21"}}
        r[f] = aggregate(d)
    r["combined"] = combine(r["base"], r["leading"])
    return r


class ScoringUpdate(unittest.TestCase):
    def setUp(self):
        self.rows = [make(n) for n in range(1, 31)]
        self.rows[0] = make(1, rating=None, upside=None, target_revision=None, op_forecast_growth=None, earnings_revision=None)
        self.rows[1] = make(2, earnings_value=None)
        self.facts = {r["ticker"]: {"receipt": "20260310000001", "psr": i + 1, "per": i + 5, "pbr": i + 1, "loss": i == 1,
                                    "interest_coverage": i, "op_trend_2y": i * 2} for i, r in enumerate(self.rows)}
        del self.facts["000003"]["op_trend_2y"]
        self.history = {r["ticker"]: {"flow": flow([1] * 40 + [i] * 15 + [-5] * 5), "price": [{"date": d, "close": 100 + i} for d in DAYS]}
                        for i, r in enumerate(self.rows)}
        self.out, self.changed = apply(self.rows, self.facts, self.history, "2026-12-21")

    def slot(self, i, k, f="base"):
        return self.out[i][f]["detail"][k]

    def test_contract_and_input_unchanged(self):
        for a, b in zip(self.rows, self.out):
            for f in ("base", "leading"):
                self.assertEqual({k: (z["factor"], z["weight"]) for k, z in a[f]["detail"].items()}, {k: (z["factor"], z["weight"]) for k, z in b[f]["detail"].items()})
        self.assertEqual(self.rows[5]["base"]["detail"]["upside"]["points"], 1.2)
        self.assertEqual(apply(self.rows, self.facts, self.history, "2026-12-21")[0], self.out)

    def test_missing_outlook_is_neutral_without_coverage(self):
        self.assertTrue(all(self.slot(0, k)["policy_zero"] and self.slot(0, k)["policy_points"] == 1 for k in OUTLOOK_SLOTS))
        self.assertEqual(self.out[0]["base"]["coverage"], self.rows[0]["base"]["coverage"])

    def test_two_year_trend_replaces_net_growth(self):
        self.assertEqual(self.slot(9, "net_growth")["value"], 18)
        z, o = self.slot(2, "net_growth"), self.slot(2, "op_growth")
        self.assertEqual(z["alternative_metric"], "op_growth_one_year")
        self.assertAlmostEqual(z["points"] / z["weight"], o["points"] / o["weight"] / 2)
        rows = [make(n) for n in range(1, 31)]
        rows[2] = make(3, op_growth=None)
        z = apply(rows, self.facts, self.history, "2026-12-21")[0][2]["base"]["detail"]["net_growth"]
        self.assertIsNone(z["points"])
        self.assertGreater(self.slot(29, "net_growth")["points"], self.slot(9, "net_growth")["points"])

    def test_loss_maker_gets_at_most_half(self):
        z = self.slot(1, "earnings_value")
        self.assertEqual(z["alternative_metric"], "psr_loss_maker")
        self.assertTrue(0 < z["points"] <= z["weight"] / 2)

    def test_net_sellers_stay_in_the_lower_half(self):
        for i in range(30):
            z = self.slot(i, "foreign_acceleration", "leading")
            v = z["value"]
            self.assertTrue(z["points"] > 5 if v > 0 else z["points"] <= 5)

    def test_unchanged_target_is_not_below_a_cut(self):
        self.assertEqual(self.slot(4, "target_revision")["points"], 1)

    def test_helpers(self):
        w = window_flows({"flow": flow([1] * 41 + [3] * 15 + [9] * 5)})
        self.assertEqual((w["foreign_20d"], w["foreign_60d"]), (3, 1))
        self.assertEqual(window_flows({"flow": flow([1] * 10)}), {})
        self.assertAlmostEqual(high_gap({"price": [{"date": d, "close": 100} for d in DAYS[:60]] + [{"date": DAYS[60], "close": 90}]}), -10)
        self.assertIsNone(high_gap({"price": [{"date": d, "close": 100} for d in DAYS[:60]] + [{"date": DAYS[60], "close": 300}]}))
        self.assertLess(signed_rank(-1, [-1, -2, 3]), .5)

    def test_filing(self):
        def a(sj, account, now, two=1):
            return {"rcept_no": "20260310000001", "bsns_year": "2025", "reprt_code": "11011", "currency": "KRW", "sj_div": sj, "account_id": account,
                    "account_detail": "-", "thstrm_amount": str(now), "frmtrm_amount": "5", "bfefrmtrm_amount": str(two)}
        raw = [a("IS", "dart_OperatingIncomeLoss", 30, 10), a("IS", "ifrs-full_Revenue", 100), a("IS", "ifrs-full_FinanceCosts", 900),
               a("CF", "ifrs-full_InterestPaidClassifiedAsOperatingActivities", -10)]
        f = filing_facts(raw, 2025, "CFS", 200, None)
        self.assertEqual((f["interest_coverage"], f["op_trend_2y"], f["psr"]), (3, 100, 2))

    def test_neutral_limit(self):
        with self.assertRaises(ValueError):
            normalize_slot("rating", {"weight": 2, "points": None, "policy_zero": True, "policy_points": 1.5})


if __name__ == "__main__":
    unittest.main()

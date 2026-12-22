"""Scoring rules in use since 2026-12-22 (user decision).

Ten areas changed, three kept (industry relative, earnings forecast, industry leading).
Slot names and weights are the same as before; only the measurement of a slot changes.
Runs once, after every source has been collected and before the final audit. The audit
replays apply() on the saved input ledger, so the published points stay reproducible.

momentum      windows no longer overlap: last 5 / the 15 before / the 40 before that
foreign, institution flow   same three separate windows
financial     stability = debt ratio and interest coverage, half each (non-financial)
growth        the net profit slot (net_growth) now holds the two-year change of operating
              profit, which one-off gains from outside operations do not reach
valuation     loss makers: PSR in the sector, at most half; too few peers: wider group
outlook       wider upside scale, ranked forecast growth, missing slots are neutral
flows         zero is the midpoint; buyers and sellers are each ranked among themselves
price         distance from the 60-session high instead of the 20-session high
headroom      only a rise beyond the stock's own volatility counts as overheated
"""
import copy
import json
from datetime import date
from math import sqrt
from pathlib import Path
from statistics import mean

from final_leading_model import APPROVED_SPECIAL_V2, finite, percentile
from fundamental_candidate import derive, number, profit_change, select
from leading_market_inputs import continuous
from metric_quality import account_check
from v33_fiscal_year import annual_year
from v33_official_score_contract import FAMILIES, OUTLOOK_SLOTS, SCORING_VERSION as VERSION, aggregate, combine, rank_and_grade
from v33_unified_sources import read, write

FINANCIAL = {*APPROVED_SPECIAL_V2, "direct_bank"}
LOSS_CAP = .5
SHORT_HISTORY_CAP = .5
INTEREST = (  # interest only; finance costs also hold currency and valuation losses
    (("IS", "CIS"), ("ifrs-full_InterestExpense", "dart_InterestExpenseFinanceExpense")),
    (("CF",), ("ifrs-full_InterestPaidClassifiedAsOperatingActivities",)),
    (("CF",), ("ifrs-full_InterestPaidClassifiedAsFinancingActivities",)),
)
NO_PER = ("리츠", "리얼티", "인프라")  # need NAV or FFO


def linear(v, lo, hi):
    return max(0., min(1., (v - lo) / (hi - lo)))


def signed_rank(v, pool):
    """0 to .5 among the values at or below zero, .5 to 1 among those above."""
    if v == 0:
        return .5
    side = [x for x in pool if (x > 0) == (v > 0) and x != 0]
    q = percentile(v, side, False, 1)
    return .5 + q / 2 if v > 0 else q / 2


def interest_cost(raw):
    for sections, ids in INTEREST:
        for account in ids:
            found = {abs(number(a, "thstrm_amount")) for a in raw if a.get("sj_div") in sections and a.get("account_id") == account
                     and account_check([a]) and number(a, "thstrm_amount") is not None}
            if len(found) == 1 and next(iter(found)) > 0:
                return next(iter(found)), account
    return None, None


def filing_facts(raw, year, scope, cap, model):
    """Per, pbr, psr, loss state, interest coverage and operating trend of one annual filing."""
    d = derive(raw, year, scope, cap, model if model != "direct_bank" else "bank_group")
    out = {k: d[k]["value"] for k in ("per", "pbr", "psr") if k in d}
    if not d:
        return out
    out.update(loss=d.get("profit_state") == "loss", receipt=str(raw[0]["rcept_no"]))
    cost, account = interest_cost(raw)
    op = select(raw, "op")
    if model not in FINANCIAL and cost and op and number(op, "thstrm_amount") is not None:
        out.update(interest_coverage=number(op, "thstrm_amount") / cost, interest_account=account)
    if op:
        trend = profit_change(number(op, "thstrm_amount"), number(op, "bfefrmtrm_amount"))
        if finite(trend):
            out["op_trend_2y"] = trend
    return out


def window_flows(history):
    """Net buying as a share of volume over sessions 1-5, 6-20 and 21-60."""
    rows = sorted(history.get("flow") or [], key=lambda x: x["date"])[-60:]
    if len(rows) < 60 or any(not finite(x.get("volume")) or x["volume"] <= 0 for x in rows):
        return {}
    out = {}
    for name, field in (("foreign", "foreign_net_buy_qty"), ("institution", "institution_net_buy_qty")):
        for days, part in ((20, rows[-20:-5]), (60, rows[:-20])):
            out[f"{name}_{days}d"] = 100 * sum(x[field] for x in part) / sum(x["volume"] for x in part)
    return out


def high_gap(history):
    p = [x["close"] for x in sorted(history.get("price") or [], key=lambda x: x["date"])][-61:]
    return 100 * (p[-1] / max(p[:-1]) - 1) if len(p) == 61 and min(p) > 0 and continuous(p) else None


def apply(rows, facts, history, stamp):
    """Return new rows. facts: ticker -> filing_facts; history: ticker -> KIS history."""
    rows = copy.deepcopy(rows)
    base = {r["ticker"]: r["base"]["detail"] for r in rows}
    lead = {r["ticker"]: r["leading"]["detail"] for r in rows}
    row = {r["ticker"]: r for r in rows}
    changed = {}

    def scored(z):
        return finite(z.get("points")) and not z.get("policy_zero")

    def value(z):
        return (z.get("evidence") or {}).get("value", z.get("value"))

    def put(z, slot, fraction, v, note=None, ref=None, metric=None):
        e = {k: x for k, x in (z.get("evidence") or {}).items() if k not in ("peer_values", "peer_tickers", "peer_evidence", "archive_recomputed", "targeted_archive_recovery")}
        ref = ref or z.get("source_ref")
        e.update(value=v, source_ref=ref, fraction=fraction, scoring_update=VERSION)
        e.setdefault("asof", e.get("date") or stamp)
        if note:
            e["note"] = note
        z.update(points=round(z["weight"] * fraction, 6), value=v, evidence=e, source_ref=ref, policy_zero=False, policy_points=None, status="산출")
        if metric:
            z["alternative_metric"] = metric
        changed[slot] = changed.get(slot, 0) + 1

    def rerank(details, slot, values, score):
        """Score one market slot again for the stocks that had an observation."""
        pool = {t: v for t, v in values.items() if finite(v) and scored(details[t][slot])}
        if len(pool) < 20:
            return
        for t, v in pool.items():
            put(details[t][slot], slot, score(v, list(pool.values())), v)

    plain = lambda v, pool: percentile(v, pool)
    # Momentum: compound returns split into separate windows.
    m = {n: {t: value(d[f"momentum_{n}d"]) if scored(d[f"momentum_{n}d"]) else None for t, d in base.items()} for n in (5, 20, 60)}
    between = lambda long, short: 100 * ((1 + long / 100) / (1 + short / 100) - 1) if finite(long) and finite(short) else None
    rerank(base, "momentum_20d", {t: between(m[20][t], m[5][t]) for t in base}, plain)
    rerank(base, "momentum_60d", {t: between(m[60][t], m[20][t]) for t in base}, plain)
    # Investor flows: separate windows.
    flows = {t: window_flows(history.get(t, {})) for t in base}
    for slot in ("foreign_20d", "foreign_60d", "institution_20d", "institution_60d"):
        rerank(base, slot, {t: flows[t].get(slot) for t in base}, plain)
    # Leading flows and price position.
    for slot in ("foreign_acceleration", "institution_acceleration", "joint_buy"):
        rerank(lead, slot, {t: value(d[slot]) for t, d in lead.items()}, signed_rank)
    rerank(lead, "breakout", {t: high_gap(history.get(t, {})) for t in lead}, lambda v, _: linear(v, -40, 0))
    # Overheating against the stock's own volatility: up to one sigma is free, three is zero.
    for t, d in lead.items():
        z, vol = d["overheat"], base[t]["volatility_20d"]
        if scored(z) and finite(m[20][t]) and scored(vol) and value(vol) > 0:
            sigma = m[20][t] / (value(vol) * sqrt(20))
            put(z, "overheat", 1 - linear(sigma, 1, 3), value(z), f"20거래일 상승률이 평소 변동폭의 {max(0, sigma):.1f}배")
    # Financial stability: debt ratio and interest coverage.
    pool = [f["interest_coverage"] for t, f in facts.items() if t in base and finite(f.get("interest_coverage"))]
    for t, d in base.items():
        z, v = d["stability"], facts.get(t, {}).get("interest_coverage")
        if row[t]["financial_model"] in FINANCIAL or not scored(z) or not finite(v) or len(pool) < 20:
            continue
        put(z, "stability", (z["points"] / z["weight"] + percentile(v, pool)) / 2, value(z), f"부채비율 {value(z):.1f}% · 이자보상배율 {v:.1f}배")
        z["evidence"]["interest_coverage"] = v
    # Growth: operating profit against two years earlier, in place of net profit growth.
    # An issuer too young for it uses its one-year operating growth, at most half the
    # points: that growth already has a slot of its own.
    trend = {t: f["op_trend_2y"] for t, f in facts.items() if t in base and finite(f.get("op_trend_2y"))}
    if len(trend) >= 20:
        for t, d in base.items():
            z = d["net_growth"]
            z.pop("alternative_metric", None)
            if t in trend:
                z["evidence"] = {"receipt": facts[t]["receipt"], "basis": "operating profit, latest annual against two years earlier, symmetric percentage"}
                put(z, "net_growth", percentile(trend[t], list(trend.values())), trend[t], None, "OpenDART receipt " + facts[t]["receipt"])
            else:
                z.update(points=None, value=None, evidence=None, source_ref=None, policy_zero=False, policy_points=None, status="2년 전 영업이익 없음")
                o = d["op_growth"]
                if scored(o) and finite(value(o)):
                    z["evidence"] = {k: x for k, x in o["evidence"].items() if k in ("asof", "date", "available_on", "receipt")}
                    put(z, "net_growth", SHORT_HISTORY_CAP * o["points"] / o["weight"], value(o), "2년 전 영업이익 없음: 1년 영업이익 성장률로 대신하고 배점의 절반까지만 반영", o.get("source_ref"), "op_growth_one_year")
    # Valuation gaps.
    group = lambda t: row[t]["financial_model"] in FINANCIAL
    for t, d in base.items():
        f = facts.get(t, {})
        if any(x in (row[t].get("name") or "") for x in NO_PER):
            continue
        ref = "OpenDART receipt " + f.get("receipt", "") + " + KRX 시가총액"
        for slot, metric in (("earnings_value", "per"), ("book_value", "pbr")):
            z = d[slot]
            if finite(z.get("points")):
                continue
            if slot == "earnings_value" and f.get("loss") and finite(f.get("psr")) and not group(t):
                everyone = {u: x["psr"] for u, x in facts.items() if u in base and not group(u) and finite(x.get("psr"))}
                near = [v for u, v in everyone.items() if row[t].get("wics_code") and row[u].get("wics_code") == row[t]["wics_code"]]
                peers = near if len(near) >= 3 else list(everyone.values())
                q = percentile(f["psr"], peers, True, 3)
                if q is not None:
                    put(z, slot, LOSS_CAP * q, f["psr"], f"적자기업: PSR {f['psr']:.2f}배로 비교, 배점의 절반까지만 반영", ref, "psr_loss_maker")
            elif finite(f.get(metric)):
                peers = [x[metric] for u, x in facts.items() if u in base and group(u) == group(t) and finite(x.get(metric))]
                q = percentile(f[metric], peers, True)
                if q is not None:
                    put(z, slot, q, f[metric], f"같은 업종 비교기업 부족: {'금융업' if group(t) else '비금융업'} 전체와 {metric.upper()} 비교", ref, metric + "_wide_group")
    # Outlook.
    for d in base.values():
        z = d["upside"]
        if scored(z) and finite(value(z)):
            put(z, "upside", linear(value(z), 0, 100), value(z))
        z = d["target_revision"]
        if scored(z) and value(z) == 0:  # an unchanged target scored below a cut target
            put(z, "target_revision", .5, 0, "목표주가 유지: 중간 점수")
    direct = {t: d["op_forecast_growth"] for t, d in base.items() if not d["op_forecast_growth"].get("alternative_metric")}
    pool = {t: value(z) for t, z in direct.items() if scored(z) and finite(value(z))}
    if len(pool) >= 20:
        for t, v in pool.items():
            put(direct[t], "op_forecast_growth", signed_rank(v, list(pool.values())), v)
    for d in base.values():
        have = [d[k]["points"] / d[k]["weight"] for k in OUTLOOK_SLOTS if scored(d[k])]
        level = min(.5, mean(have)) if have else .5
        for k in OUTLOOK_SLOTS:
            z = d[k]
            if not scored(z):
                z.update(points=None, policy_zero=True, policy_points=round(z["weight"] * level, 6), status="증권사 자료 없음: 중립 점수")
                changed["neutral|" + k] = changed.get("neutral|" + k, 0) + 1
    for r in rows:
        r["base"], r["leading"] = aggregate(r["base"]["detail"]), aggregate(r["leading"]["detail"])
        r["combined"] = combine(r["base"], r["leading"])
    return rows, changed


def inputs(rows, stamp):
    year = annual_year(date.fromisoformat(stamp))
    dart = {r["ticker"]: r for r in read("audit-fresh-dart/records.json")}
    cap = {r["ticker"]: r["market_cap"] for r in read("audit-fresh-evaluation/raw_market_top300.json")}
    kis = read("audit-fresh-kis/market.json")
    assert kis["asof"] == stamp
    facts = {}
    for r in rows:
        p = Path("audit-fresh-dart/raw") / (r["ticker"] + ".json")
        scope = dart.get(r["ticker"], {}).get("scope")
        if p.exists() and scope:
            facts[r["ticker"]] = filing_facts(read(p), year, scope, cap.get(r["ticker"]), r["financial_model"])
    return facts, {t: x.get("history", {}) for t, x in kis["records"].items()}


def replay(root=Path("audit-unified-six")):
    """Rebuild the points from the saved input ledger, for the final audit."""
    stamp = read(root / "summary.json")["asof"]
    before = read(root / "records_before_update.json")
    return {r["ticker"]: r for r in apply(before, *inputs(before, stamp), stamp)[0]}


def main():
    root = Path("audit-unified-six")
    meta, rows = read(root / "summary.json"), read(root / "records.json")
    if meta.get("scoring_version"):
        raise ValueError("scoring update already applied")
    facts, history = inputs(rows, meta["asof"])
    out, changed = apply(rows, facts, history, meta["asof"])
    spread = lambda rr, f, k: [round(100 * sum(t(x) for x in v) / len(v)) for v in [[r[f]["detail"][k]["points"] / r[f]["detail"][k]["weight"] for r in rr if finite(r[f]["detail"][k].get("points"))] or [0]] for t in (lambda x: x < .001, lambda x: x > .999)]
    ends = {k: {"before": spread(rows, f, k), "after": spread(out, f, k)} for f, k in (("base", "upside"), ("base", "op_forecast_growth"), ("base", "target_revision"), ("leading", "foreign_acceleration"), ("leading", "institution_acceleration"), ("leading", "joint_buy"), ("leading", "breakout"), ("leading", "overheat"))}
    new = {r["ticker"]: r for r in out}
    log = {"scoring_version": VERSION, "changed": changed, "interest_coverage": sum("interest_coverage" in f for f in facts.values()),
           "filings": len(facts), "loss_makers": sum(bool(f.get("loss")) for f in facts.values()), "zero_and_full_share_pct": ends,
           "one_year_profit_growth": [r["name"] for r in out if r["base"]["detail"]["net_growth"].get("alternative_metric") == "op_growth_one_year"],
           "no_two_year_profit": [r["name"] for r in out if not finite(r["base"]["detail"]["net_growth"].get("points"))],
           "valuation_filled": [[r["name"], k, new[r["ticker"]]["base"]["detail"][k]["evidence"]["note"]] for r in rows for k in ("earnings_value", "book_value") if not finite(r["base"]["detail"][k].get("points")) and finite(new[r["ticker"]]["base"]["detail"][k].get("points"))]}
    for f in ("base", "leading"):
        log["mean_" + f] = [round(mean(r[f]["observed_points"] for r in rr), 2) for rr in (rows, out)]
    meta.update(scoring_version=VERSION, scoring_update=log, actual_coverage={f: mean(r[f]["coverage"] for r in out) for f in FAMILIES},
                policy_coverage={f: mean(r[f]["policy_coverage"] for r in out) for f in FAMILIES}, actual_complete={f: len(rank_and_grade(out, f)) for f in FAMILIES})
    write(root / "records_before_update.json", rows)
    write(root / "records.json", out)
    write(root / "summary.json", meta)
    print("SCORING UPDATE", json.dumps(log, ensure_ascii=False), flush=True)
    print("COVERAGE", json.dumps(meta["actual_coverage"]), flush=True)


if __name__ == "__main__":
    main()

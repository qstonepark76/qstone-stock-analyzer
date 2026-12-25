"""Look for silent data problems before publication. Warn, never change a score.

A warning is stored in the dashboard and raised as a repository issue. It does not
block publication: blocking rules live in the certification and export steps.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

DAILY_LIMIT = 31.0      # KRX daily price limit is 30%
COVERAGE_DROP = 20.0    # percentage points against the previous publication
SCORE_SHIFT = 3.0
CLOSE_GAP = 0.01        # percent; both sources quote the same session


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def coverage(d):
    n = defaultdict(lambda: [0, 0])
    for r in d["records"]:
        for f in ("base", "leading"):
            for k, z in r[f]["detail"].items():
                c = n[f, k]
                c[1] += 1
                c[0] += z.get("points") is not None and not z.get("policy_zero")
    return {k: (100 * a / b, b) for k, (a, b) in n.items()}


def inspect(new, chart, old=None, titles=None):
    titles = titles or {}
    out = []

    def warn(kind, message, tickers=()):
        out.append({"kind": kind, "message": message, "tickers": sorted(tickers)})
    label = lambda k: titles.get(k, k)
    now = coverage(new)
    before = coverage(old) if old else {}
    for (f, k), (pct, count) in sorted(now.items()):
        if pct == 0 and count >= 5:
            warn("empty_item", f"{label(k)} 항목이 {count}개 종목 전부 비어 있습니다.")
        elif (f, k) in before and count >= 20 and before[f, k][0] - pct >= COVERAGE_DROP:
            warn("coverage_drop", f"{label(k)} 자료 충족률이 {before[f, k][0]:.0f}%에서 {pct:.0f}%로 떨어졌습니다.")
    names = {r["ticker"]: r["name"] for r in new["records"]}
    for t, row in chart["records"].items():
        s = (row.get("price") or {}).get("series") or []
        for a, b in zip(s, s[1:]):
            later = [x["close"] for x in s if x["date"] >= b["date"]]
            idle = len(later) >= 5 and len(set(later)) == 1  # suspended since; already marked on the screen
            if a["close"] > 0 and abs(b["close"] / a["close"] - 1) * 100 > DAILY_LIMIT and not idle:
                warn("price_jump", f"{names.get(t, t)} 수정주가가 {a['date']} {a['close']:,.0f}원에서 "
                     f"{b['date']} {b['close']:,.0f}원으로 가격제한폭을 넘게 변했습니다.", [t])
                break
        else:
            if s and s[-1]["date"] != new["market_asof"].replace("-", ""):
                warn("stale_price", f"{names.get(t, t)} 주가가 {s[-1]['date']}에 멈춰 있습니다.", [t])
    # The scored close (KRX) and the chart close (KIS) describe the same session.
    stamp = new["market_asof"].replace("-", "")
    gaps = []
    for r in new["records"]:
        s = ((chart["records"].get(r["ticker"]) or {}).get("price") or {}).get("series") or []
        if r.get("close") and s and s[-1]["date"] == stamp and s[-1]["close"] > 0:
            gap = abs(r["close"] / s[-1]["close"] - 1) * 100
            if gap > CLOSE_GAP:
                gaps.append((gap, r["ticker"], r["close"], s[-1]["close"]))
    if gaps:
        gaps.sort(reverse=True)
        sample = ", ".join(f"{names[t]} {a:,.0f}원/{b:,.0f}원" for _, t, a, b in gaps[:3])
        warn("close_mismatch", f"{len(gaps)}개 종목의 평가 종가(KRX)와 차트 종가(KIS)가 다릅니다. "
             f"최대 {gaps[0][0]:.2f}% 차이: {sample}", [x[1] for x in gaps])
    lost = [r["ticker"] for r in new["records"] if str(r.get("industry_code") or "").startswith("QSP_UNCLASSIFIED")]
    if lost:
        warn("sector", "섹터를 찾지 못해 미분류로 표시: " + ", ".join(names[t] for t in lost), lost)
    if old and old.get("scoring_version") == new.get("scoring_version"):  # a rule change moves every score
        for f, title in (("base", "기본평가"), ("leading", "상승 선행")):
            a, b = ([r["scores"][f] for r in d["records"] if r["scores"].get(f) is not None] for d in (old, new))
            if a and b and abs(mean(b) - mean(a)) >= SCORE_SHIFT:
                warn("score_shift", f"{title} 전체 평균이 하루 만에 {mean(a):.1f}점에서 {mean(b):.1f}점으로 바뀌었습니다.")
    if old:
        ids = {r["ticker"] for r in old["records"]}
        added = [t for t in names if t not in ids]
        if len(added) > 10:
            warn("universe", f"평가 대상 종목이 하루에 {len(added)}개 바뀌었습니다.", added)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dashboard", type=Path, required=True)
    p.add_argument("--chart", type=Path, required=True)
    p.add_argument("--previous", type=Path)
    p.add_argument("--titles", type=Path)
    p.add_argument("--report", type=Path, required=True)
    a = p.parse_args()
    d = read(a.dashboard)
    old = read(a.previous) if a.previous and a.previous.exists() else None
    titles = read(a.titles) if a.titles and a.titles.exists() else {}
    w = inspect(d, read(a.chart), old, titles)
    d["quality_warnings"] = w
    a.dashboard.write_text(json.dumps(d, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    a.report.write_text(json.dumps({"asof": d["market_asof"], "warnings": w}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("DATA QUALITY", len(w), json.dumps(w, ensure_ascii=False))


if __name__ == "__main__":
    main()

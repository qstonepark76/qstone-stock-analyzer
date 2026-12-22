"""Afternoon check: is the newest trading session published, and are the inputs safe?"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
SITE = "https://qstonepark76.github.io/qstone-investment/manifest.json"
INDEX = "https://m.stock.naver.com/api/index/KOSPI/price?pageSize=10&page=1"


def problems(now, sessions, engine, site, archive_expiry):
    out = []
    due = max((d for d in sessions if d < now.date().isoformat()), default=None)
    if due and engine < due:
        out.append(f"- 평가 엔진: {due} 종가 평가가 아직 게시되지 않았습니다. 현재 기준일은 {engine}입니다.")
    if site and site < engine:
        out.append(f"- 사이트: 엔진은 {engine}까지 나왔지만 사이트는 {site}에 머물러 있습니다.")
    if archive_expiry is None:
        out.append("- 기초자료 묶음을 찾을 수 없습니다. 'renew archives' 작업을 실행하세요.")
    elif (archive_expiry - now).days < 40:
        out.append(f"- 기초자료 보관 기한이 {(archive_expiry - now).days}일 남았습니다. 월간 갱신이 멈췄는지 확인하세요.")
    return out


def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def main():
    now = datetime.now(KST)
    engine = json.loads(Path(sys.argv[1]).read_text())["market_asof"]
    try:
        sessions = [str(x["localTradedAt"])[:10] for x in get(INDEX)]
    except Exception as exc:
        # Without a calendar only an obviously stale publication is reported.
        print("CALENDAR UNAVAILABLE", type(exc).__name__)
        sessions = [(now - timedelta(days=5)).date().isoformat()]
    try:
        site = get(SITE + "?t=" + str(time.time_ns()))["market_asof"]
    except Exception as exc:
        print("SITE UNAVAILABLE", type(exc).__name__)
        site = None
    api = "https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"] + "/actions/artifacts?name=approved-archive-inputs&per_page=20"
    found = [x for x in get(api, {"Authorization": "Bearer " + os.environ["GH_TOKEN"]})["artifacts"] if not x["expired"]]
    expiry = max((datetime.fromisoformat(x["expires_at"].replace("Z", "+00:00")) for x in found), default=None)
    out = problems(now, sessions, engine, site, expiry)
    Path(sys.argv[2]).write_text("\n".join(out), encoding="utf-8")
    print("HEALTH", {"sessions": sessions[:3], "engine": engine, "site": site, "archive_expiry": str(expiry)}, out or "ok")


if __name__ == "__main__":
    main()

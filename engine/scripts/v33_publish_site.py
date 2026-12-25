"""Start the website build right after an export and wait until the live site shows it.

The website repository also checks for new data on its own schedule, so a failure here
only delays the site. It is reported as a repository issue and never fails the evaluation.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DISPATCH = "https://api.github.com/repos/qstonepark76/qstone-investment/actions/workflows/pages.yml/dispatches"
SITE = "https://qstonepark76.github.io/qstone-investment/manifest.json"
FALLBACK = "\n\n사이트는 자체 예약 확인으로 나중에 갱신됩니다. 평가 결과에는 영향이 없습니다."


def dispatch(token):
    req = urllib.request.Request(DISPATCH, method="POST", data=json.dumps({"ref": "main"}).encode(),
                                 headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30):
        pass


def live_files():
    req = urllib.request.Request(SITE + "?t=" + str(time.time_ns()), headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r).get("source_files")


def publish(token, files, start=dispatch, live=live_files, sleep=time.sleep, attempts=45):
    """Return a problem description, or an empty string when the site shows this export."""
    for left in (2, 1, 0):
        try:
            start(token)
            break
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 404):
                return (f"사이트 게시를 시작할 권한이 없습니다(HTTP {exc.code}). SITE_DISPATCH_TOKEN이 만료됐거나 "
                        "qstone-investment 저장소의 Actions 쓰기 권한이 없습니다. 토큰을 새로 만들어 등록하세요.") + FALLBACK
            problem = f"HTTP {exc.code}"
        except OSError as exc:
            problem = type(exc).__name__
        if not left:
            return f"사이트 게시를 시작하지 못했습니다({problem})." + FALLBACK
        sleep(20)
    for _ in range(attempts):
        try:
            if live() == files:
                return ""
        except (ValueError, OSError) as exc:
            print("SITE CHECK", type(exc).__name__)
        sleep(20)
    return "사이트 게시를 시작했지만 15분 안에 새 자료가 나타나지 않았습니다. qstone-investment의 Actions 기록을 확인하세요." + FALLBACK


def main():
    manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    token = os.environ.get("SITE_DISPATCH_TOKEN", "").strip()
    if not token:
        print("::warning::SITE_DISPATCH_TOKEN is not set; the website will update on its own schedule")
        return
    problem = publish(token, manifest["files"])
    Path(sys.argv[2]).write_text(problem, encoding="utf-8")
    print("SITE PUBLICATION", manifest["market_asof"], problem or "live")


if __name__ == "__main__":
    main()

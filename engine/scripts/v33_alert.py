"""Keep one open issue per problem. The repository owner is assigned, so GitHub notifies them."""
import argparse
import json
import os
import urllib.request
from pathlib import Path

API = "https://api.github.com/repos/" + os.environ.get("GITHUB_REPOSITORY", "")


def call(method, path, data=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def sync(title, body, request=call):
    """body: text = problem exists, empty = resolved."""
    found = next((x for x in request("GET", "/issues?state=open&per_page=100") if x["title"] == title and "pull_request" not in x), None)
    if body and not found:
        request("POST", "/issues", {"title": title, "body": body, "assignees": [os.environ.get("GITHUB_REPOSITORY_OWNER", "")]})
        return "opened"
    if body and found["body"] != body:
        request("PATCH", f"/issues/{found['number']}", {"body": body})
        request("POST", f"/issues/{found['number']}/comments", {"body": "상태가 바뀌었습니다.\n\n" + body})
        return "updated"
    if not body and found:
        request("POST", f"/issues/{found['number']}/comments", {"body": "정상으로 돌아와 자동으로 닫습니다."})
        request("PATCH", f"/issues/{found['number']}", {"state": "closed"})
        return "closed"
    return "unchanged"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--title", required=True)
    p.add_argument("--body-file", type=Path, required=True)
    a = p.parse_args()
    print("ALERT", a.title, sync(a.title, a.body_file.read_text(encoding="utf-8").strip() if a.body_file.exists() else ""))

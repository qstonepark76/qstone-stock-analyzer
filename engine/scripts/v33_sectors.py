"""Sector table shared by every job of one evaluation run.

resolve: once per run, find candidates without a sector and look the label up on the
         provider's company page. Saved with the market input so later jobs agree.
apply:   user-reviewed sectors first, then the resolved ones. A company that still has
         no sector is shown as unclassified instead of stopping the whole evaluation.
"""
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
REVIEWED = next((p for p in (Path("data/reviewed_sectors.json"), HERE / "data/reviewed_sectors.json") if p.exists()),
                HERE / "data/reviewed_sectors.json")
PAGE = "https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx"
UNKNOWN = "미분류"


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def write(p, v):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(v, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def plain(label):
    return re.sub(r"\s+", "", re.sub(r"^\[WICS\]", "", str(label or "").strip()))


def label_codes(rows):
    """label -> code, only where the table itself is unambiguous."""
    seen = defaultdict(set)
    for r in rows:
        w = r.get("wics") or {}
        if w.get("code") and (w.get("label") or w.get("name")):
            seen[plain(w.get("name") or w["label"])].add(w["code"])
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def normalize(rows):
    """One spelling per code: the same industry must not split into two groups."""
    names = defaultdict(Counter)
    for r in rows:
        w = r.get("wics") or {}
        if re.fullmatch(r"\d{6}", str(w.get("code") or "")):
            w["code"] = "G" + w["code"]
        if w.get("code") and (w.get("name") or w.get("label")):
            names[w["code"]][w.get("name") or w["label"]] += 1
    for r in rows:
        w = r.get("wics") or {}
        if w.get("code") in names:
            label = max(names[w["code"]].items(), key=lambda x: (x[1], x[0]))[0]
            w["label"] = label
            if "name" in w:
                w["name"] = label
    return rows


def parse_label(html):
    m = re.search(r"WICS\s*:\s*([^<\r\n]+)", html)
    return m[1].replace("&amp;", "&").strip() if m else None


def resolve(top, rows, reviewed, fetch):
    known = {r["ticker"] for r in rows if (r.get("wics") or {}).get("code")} | set(reviewed)
    codes = label_codes(normalize(rows))
    out = {}
    for r in top:
        t = r["ticker"]
        if t in known:
            continue
        try:
            label = parse_label(fetch(t))
        except Exception as exc:
            label = None
            print("SECTOR LOOKUP FAILED", t, type(exc).__name__)
        code = codes.get(plain(label)) if label else None
        # An unknown company gets a code of its own, so it never joins a peer group.
        out[t] = {"name": r["name"], "code": code or "QSP_UNCLASSIFIED_" + t,
                  "label": "[WICS] " + label if code else UNKNOWN,
                  "source": PAGE + "?cmp_cd=" + t if code else "unclassified"}
    return out


def apply(rows, reviewed, resolved):
    by = {r["ticker"]: r for r in rows}
    for source, table in (("resolved", resolved), ("user_reviewed_sector", reviewed)):
        for t, x in table.items():
            row = by.get(t)
            if row is None:
                row = {"ticker": t, "name": x["name"], "ratios": {}, "peer_only": False}
                rows.append(row)
                by[t] = row
            if source == "resolved" and (row.get("wics") or {}).get("code"):
                continue
            if source == "user_reviewed_sector" and row["name"] != x["name"]:
                raise ValueError("reviewed sector belongs to another company: " + t)
            row["peer_only"] = False
            if "financial_model" in x:
                row["financial_model"] = x["financial_model"]
            row["wics"] = {"code": x["code"], "label": x["label"],
                           "source": source if source == "user_reviewed_sector" else x["source"]}
    return normalize(rows)


def main():
    mode, *args = sys.argv[1:]
    reviewed = read(REVIEWED)
    if mode == "resolve":
        top, table, out = args
        import requests
        session = requests.Session()
        session.headers.update({"User-Agent": "Mozilla/5.0"})

        def fetch(t):
            try:
                r = session.get(PAGE, params={"cmp_cd": t}, timeout=(5, 15))
                r.raise_for_status()
                return r.text
            finally:
                time.sleep(.7)
        found = resolve(read(top), read(table), reviewed, fetch)
        write(out, found)
        print("NEW SECTORS", json.dumps(found, ensure_ascii=False))
    elif mode == "apply":
        table, resolved = args
        extra = read(resolved) if Path(resolved).exists() else {}
        write(table, apply(read(table), reviewed, extra))
        print("SECTORS APPLIED", len(reviewed), "reviewed", len(extra), "resolved")
    else:
        raise SystemExit("resolve or apply")


if __name__ == "__main__":
    main()

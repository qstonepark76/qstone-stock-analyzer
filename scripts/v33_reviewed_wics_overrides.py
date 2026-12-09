"""Persistent user-approved sector overrides on restored working copies only."""
import copy
import json
from pathlib import Path

TICKER = "025540"
CODE = "G251010"
LABEL = "자동차부품"
SOURCE = "FnGuide WMI500 2021-06 constituent review; user approval 2026-12-09"
SOURCE_URL = "https://www.wiseindex.com/konannas/2021/20210604/%5BFnGuide%5D%20WMI500%20%EC%A0%95%EA%B8%B0%EB%B3%80%EA%B2%BD.pdf#page=11"

def apply_overrides(records):
    """Change only the approved ticker's sector, preserve all other observations."""
    result = copy.deepcopy(records)
    assert len({r["ticker"] for r in result}) == len(result), "duplicate WICS ticker"
    labels = {r["wics"].get("name") or r["wics"].get("label")
              for r in result if r["ticker"] != TICKER
              and (r.get("wics") or {}).get("code") == CODE
              and (r["wics"].get("name") or r["wics"].get("label"))}
    assert len(labels) <= 1, "inconsistent existing automotive-parts labels"
    label = next(iter(labels), LABEL)
    # The approved WICS code is authoritative; retain the exact existing label
    # so sector TOP5 groups remain internally consistent, even with provider aliases.
    assert isinstance(label, str) and label.strip(), "empty existing sector label"
    row = next((r for r in result if r["ticker"] == TICKER), None)
    if row is None:
        row = {"ticker": TICKER, "name": "한국단자", "peer_only": False}
        result.append(row)
    row["wics"] = {**(row.get("wics") or {}), "code": CODE, "name": label, "label": label,
                   "source": SOURCE, "source_ref": SOURCE_URL, "user_approved": True}
    # Verified public WICS classification for the newly admitted steel holding.
    labels = {r["wics"].get("name") or r["wics"].get("label") for r in result
              if r["ticker"] != "003030" and (r.get("wics") or {}).get("code") == "G151050"
              and (r["wics"].get("name") or r["wics"].get("label"))}
    assert len(labels)<=1, "inconsistent steel labels"
    steel_label=next(iter(labels),"철강")
    steel=next((r for r in result if r["ticker"]=="003030"),None)
    if steel is None:
        steel={"ticker":"003030","name":"세아제강지주","peer_only":False}
        result.append(steel)
    steel["wics"]={**(steel.get("wics") or {}),"code":"G151050","name":steel_label,"label":steel_label,
                   "source":"Naver WiseReport WICS steel; FnGuide WICS code mapping",
                   "source_ref":"https://navercomp.wisereport.co.kr/v2/company/c1070001.aspx?cmp_cd=003030"}
    return result

def main():
    path = Path("wics/raw_records.json")
    original = json.loads(path.read_text(encoding="utf-8"))
    updated = apply_overrides(original)
    assert [r for r in updated if r["ticker"] not in {TICKER,"003030"}] == [r for r in original if r["ticker"] not in {TICKER,"003030"}]
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(updated, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    tmp.replace(path)
    print("APPROVED WICS OVERRIDE", TICKER, CODE, LABEL, "archive label", next(r["wics"]["name"] for r in updated if r["ticker"] == TICKER), flush=True)

    print("REVIEWED WICS OVERRIDE 003030 G151050 철강",flush=True)

if __name__ == "__main__":
    main()

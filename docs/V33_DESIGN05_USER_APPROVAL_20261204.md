# v3.3 dashboard — DESIGN 05 selected

Decision date: 2026-12-04 (KST). User explicitly selected DESIGN 05 after reviewing the standalone preview.

- Approved UI baseline: `v33-dashboard-design05.html` (blob `c541ad2d50ffae14bb4257e4dc266f7a7d4fe47c`).
- Preserve DESIGN 04 unchanged at branch `v3-3-design04-archive-20261204`, commit `2a9fef174ae584cb7776d9994fa53e835e927475`.
- Presentation labels: final combined score = 종합평가, base score = 기본평가, leading score = 상승 선행지수. Default strategy is final combined TOP15. Preserve underlying factor identifiers, weights, formula and eligibility rules.
- Retain navy/white palette, light green final score emphasis, light/dark themes, expanded detail view, broker gauge and planned price/target/flow/performance chart areas.
- Integrate the validated current ledger and independently certified per-company/per-strategy eligibility before release. Existing preview is based on the frozen historical ledger contract, not a current official ranking. Time-series charts and independent risk/attractiveness indicators require verified sources; show missing states until then.
- This decision approves design only; it does not certify data, official ranking or deployment. Do not alter main, production site, score model or release gates as part of this design approval.

## Clarification — apply previously approved eligibility policy
The user reiterates that independent certification incompleteness alone does not cause ineligibility. Apply the existing 2026-12-04 default-eligible / recorded-error-exception policy in PR #12, without additional score or ranking changes. Data gaps remain visibly missing, and policy admission is not independent certification. Reuse the engine's rank, score and grade results without browser-side recomputation. Only dashboard integration and changed display functionality need new verification. Do not deploy before user approval.


## External-source default eligibility and DESIGN 05 supplemental indicators — 2026-12-04

- Public external report records are eligible by default. Independent cross-validation and a three-broker minimum are not required for display or supplemental report-history analysis.
- Hard admission exceptions are limited to invalid ticker format/out-of-universe identity, invalid or future publication date, missing broker, invalid HTTPS source link, stale records outside the one-year chart window, and conflicting duplicate report keys. An invalid target-price field is omitted without disqualifying otherwise usable report metadata.
- Exact duplicates are deduplicated. Conflicting records with the same ticker, broker, publication date and source URL are withheld.
- Every displayed report includes broker, publication date, rating, target price, change from the same broker's prior report when available, and the source link. The historical target-price graph plots only observed report values; it does not interpolate missing observations.
- External report history is supplementary. It does not recalculate the engine's official scores, grades, ranks, or recommendation eligibility.

### Separate supplemental indicators

Investment attractiveness weights (100 points): 실적 경쟁력 25, 성장 전망 20, 밸류에이션 20, 외국인·기관 수급 15, 주가 추세 10, 증권사 전망 10.

Investment risk weights (100 points): 재무 위험 25, 실적 변동성 20, 주가 변동성 20, 밸류에이션 부담 15, 수급 위험 10, 사업·업종 위험 10.

- Both are separate reference indicators reconstructed from the existing engine's normalized factor points. Missing observations are omitted from the numerator and denominator; the displayed score is accompanied by its effective data-coverage percentage.
- Risk score direction is explicit: a higher score means stronger relative risk signals. It is not a loss probability or a forecast return.
- Neither supplemental indicator changes the official recommendation score, grade, rank, factor weights, or eligibility threshold.
- Prospective recommendation performance remains unavailable until an actual official recommendation snapshot and subsequent dated market observations exist. No historical or hypothetical recommendations are fabricated.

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

# Q Stone Park v3.3 — universe scope decision (2026-12-05)

## User decision
Do **not** expand the source candidate universe to 330 in order to force 300 common-stock evaluation targets.

## Binding implementation
- Keep the existing KOSPI market-cap top-300 source candidate set as the fixed input universe.
- Apply the existing KRX security-master and issuer/classification checks to that same set.
- Exclude preferred shares and any issuer that fails the existing identity/classification checks.
- Evaluate only the common stocks that pass those checks. The final evaluated count may therefore be below 300.
- Do not add replacement securities from outside the original top-300, pad the list, or change scores/weights/ranking rules to reach a target count.
- Report the source candidate count, evaluated common-stock count, and exclusions by reason separately.
- Keep the ranking provisional until the existing independent eligibility and certification gates pass.

## Current source snapshot
The 2026-12-03 KOSPI top-300 security-master artifact contains 300 source candidates: 289 common stocks and 11 preferred stocks (8 old-style and 3 new-style). This is a security-type inventory, not a claim that all 289 have passed issuer/classification checks.

## Auditability
The unified-engine summary now emits a fixed-universe policy record and verifies that evaluated and excluded tickers partition the original 300 candidates exactly. It also rejects any non-common security in the evaluated set.

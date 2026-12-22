"""One rule for every annual comparison in the engine.

Korean listed companies file the December annual report within 90 days, so the
previous year is not generally available until the end of March. Until then the
latest complete annual year is two calendar years back. All issuers switch on the
same day: peer percentiles must never mix two annual periods.
"""
from datetime import date

ANNUAL_REPORT_READY = (4, 1)


def annual_year(cut: date) -> int:
    """Latest annual reporting year that every issuer should have filed."""
    return cut.year - (1 if (cut.month, cut.day) >= ANNUAL_REPORT_READY else 2)


def forecast_years(cut: date):
    """Forecast years to try, nearest first. During January-March a provider moves
    an issuer from last year's estimate to this year's once results are announced."""
    return tuple(dict.fromkeys((annual_year(cut) + 1, cut.year)))

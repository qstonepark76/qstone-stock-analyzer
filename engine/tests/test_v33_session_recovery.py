import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

os.environ.setdefault("KRX_AUTH_KEY", "not-used")
sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import v33_session_recovery as m


class SessionRecovery(unittest.TestCase):
    def collect(self, now, published, sessions, calendar=None, stock_error=None, index_error=None):
        """sessions: dates KRX has data for. calendar: {date: opnd_yn}, or None when KIS fails."""
        self.kis_calls = 0

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(*now, tzinfo=tz)

        class Session:
            def get(self, url, params=None, **kwargs):
                if stock_error:
                    raise stock_error
                reply = mock.Mock(status_code=200)
                reply.json.return_value = [params["basDd"]] if params["basDd"] in sessions else []
                return reply

        def index(day):
            if index_error:
                raise index_error
            if day.strftime("%Y%m%d") not in sessions:
                raise RuntimeError("no index row")
            return {"date": day.isoformat(), "close": 1}

        def kis(url, **kwargs):
            self.kis_calls += 1
            if calendar is None:
                raise OSError("down")
            reply = mock.Mock()
            reply.json.return_value = {"output": [{"bass_dt": d, "opnd_yn": v} for d, v in calendar.items()]}
            return reply

        rows = {str(i): {"ticker": str(i), "market_cap": i + 1} for i in range(300)}
        m._calendar.clear()
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "frozen").mkdir()
            Path(folder, "frozen/candidates.json").write_text("[]")
            env = {"QSTONE_MIN_SESSION": published, "KIS_APP_KEY": "x", "KIS_APP_SECRET": "x"}
            back = os.getcwd()
            os.chdir(folder)
            try:
                with mock.patch.dict(os.environ, env), mock.patch.multiple(
                        m, datetime=Clock, get_krx_kospi_day=index, kis_request_with_retry=kis,
                        kis_access_token=lambda *a: "t", parse_rows=lambda x: x,
                        securities=lambda raw, d, market: dict(rows) if raw else {}), \
                        mock.patch.object(m.requests, "Session", Session), mock.patch.object(m.time, "sleep"):
                    m.collect_once()
                    return m.collect_once()["asof"]
            finally:
                os.chdir(back)

    def test_monday_after_a_friday_holiday_keeps_the_published_session(self):
        got = self.collect((2026, 12, 28, 8, 20), "2026-12-24", {"20261224"}, {"20261225": "N"})
        self.assertEqual(got, "2026-12-24")
        self.assertEqual(self.kis_calls, 1)  # one call for repeated attempts

    def test_holiday_yesterday(self):
        got = self.collect((2027, 1, 1, 12, 30), "2026-12-30", {"20261230"}, {"20261231": "N"})
        self.assertEqual(got, "2026-12-30")

    def test_consecutive_holidays_use_one_call(self):
        got = self.collect((2027, 2, 10, 9, 0), "2027-02-05", {"20270205"}, {"20270208": "N", "20270209": "N"})
        self.assertEqual(got, "2027-02-05")
        self.assertEqual(self.kis_calls, 1)

    def test_open_day_without_data_is_never_skipped(self):
        for hour in (8, 13):
            self.assertIsNone(self.collect((2026, 12, 29, hour, 0), "2026-12-24", {"20261224"}, {"20261225": "N", "20261228": "Y"}))
            self.assertIsNone(self.collect((2026, 12, 21, hour, 0), "2026-12-17", {"20261217"}, {"20261218": "Y"}))

    def test_calendar_unavailable(self):
        monday = dict(published="2026-12-24", sessions={"20261224"})
        self.assertEqual(self.collect((2026, 12, 28, 12, 30), **monday), "2026-12-24")
        self.assertIsNone(self.collect((2026, 12, 28, 8, 20), **monday))   # may not be open yet
        self.assertIsNone(self.collect((2027, 1, 1, 13, 0), "2026-12-30", {"20261230"}))  # yesterday
        down = m.requests.ConnectionError()
        self.assertIsNone(self.collect((2026, 12, 28, 13, 0), stock_error=down, **monday))
        self.assertIsNone(self.collect((2026, 12, 28, 13, 0), index_error=down, **monday))

    def test_new_session_is_found_without_the_calendar(self):
        got = self.collect((2026, 12, 29, 8, 20), "2026-12-24", {"20261224", "20261228"})
        self.assertEqual(got, "2026-12-28")
        self.assertEqual(self.kis_calls, 0)


if __name__ == "__main__":
    unittest.main()

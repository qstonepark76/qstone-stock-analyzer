import sys
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import v33_publish_site as m

NEW = {"data/v33-dashboard.json": "new"}
OLD = {"data/v33-dashboard.json": "old"}


def http(code):
    return urllib.error.HTTPError(m.DISPATCH, code, "", {}, None)


class PublishSite(unittest.TestCase):
    def run_with(self, starts, lives, attempts=3):
        """Each list entry is returned, or raised when it is an exception."""
        self.calls = []

        def play(items, name):
            def step(*args):
                self.calls.append(name)
                x = items.pop(0)
                if isinstance(x, Exception):
                    raise x
                return x
            return step
        return m.publish("test", NEW, play(starts, "start"), play(lives, "live"), lambda s: None, attempts)

    def test_waits_until_the_live_site_shows_this_export(self):
        self.assertEqual(self.run_with([None], [OLD, OSError(), NEW]), "")
        self.assertEqual(self.calls, ["start", "live", "live", "live"])

    def test_expired_token_is_reported_without_retry(self):
        for code in (401, 403, 404):
            self.assertIn("SITE_DISPATCH_TOKEN", self.run_with([http(code)], []))
            self.assertEqual(self.calls, ["start"])

    def test_temporary_failure_is_retried(self):
        self.assertEqual(self.run_with([http(502), OSError(), None], [NEW]), "")
        self.assertIn("HTTP 503", self.run_with([http(503)] * 3, []))

    def test_site_that_never_changes_is_reported(self):
        self.assertIn("15분", self.run_with([None], [OLD] * 3))


if __name__ == "__main__":
    unittest.main()

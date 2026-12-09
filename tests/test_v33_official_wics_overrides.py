import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from v33_reviewed_wics_overrides import apply_overrides

class ReviewedWicsTests(unittest.TestCase):
    def test_add_missing_025540_without_mutating_other_records(self):
        old = [{"ticker":"012330","wics":{"code":"G251010","name":"자동차부품"},"raw":{"value":1}},
               {"ticker":"000270","wics":{"code":"G251020","name":"자동차"}}]
        new = apply_overrides(old)
        self.assertEqual(new[:-2], old)
        self.assertEqual(next(r for r in new if r["ticker"]=="025540")["ticker"], "025540")
        self.assertEqual(next(r for r in new if r["ticker"]=="025540")["wics"]["code"], "G251010")
        self.assertEqual(next(r for r in new if r["ticker"]=="025540")["wics"]["name"], "자동차부품")
        self.assertEqual(apply_overrides(new), new)
        self.assertEqual(len(old), 2)
    def test_existing_row_preserves_nonsector_evidence(self):
        old = [{"ticker":"025540","wics":{"code":"old"},"raw":{"value":7}}]
        new = apply_overrides(old)
        self.assertEqual(new[0]["raw"], old[0]["raw"])
        self.assertEqual(new[0]["wics"]["code"], "G251010")
        self.assertEqual(old[0]["wics"]["code"], "old")
    def test_canonical_spacing_is_preserved(self):
        new = apply_overrides([{"ticker":"012330","wics":{"code":"G251010","label":"자동차 부품"}}])
        self.assertEqual(next(r for r in new if r["ticker"]=="025540")["wics"]["name"],"자동차 부품")
    def test_provider_label_alias(self):
        old = [{"ticker":"005850","wics":{"code":"G251010","label":"자동차 부품 및 장비"}}]
        new = apply_overrides(old)
        self.assertEqual(new[0],old[0])
        self.assertEqual(next(r for r in new if r["ticker"]=="025540")["wics"]["name"],"자동차 부품 및 장비")
        self.assertEqual(next(r for r in new if r["ticker"]=="025540")["wics"]["code"],"G251010")
    def test_duplicate_rejected(self):
        with self.assertRaises(AssertionError):
            apply_overrides([{"ticker":"025540"},{"ticker":"025540"}])

if __name__ == "__main__":
    unittest.main()

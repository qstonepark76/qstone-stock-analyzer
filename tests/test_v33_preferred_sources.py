import unittest
from datetime import date
from v33_preferred_sources import page_identity_ok,preferred_date,fill_missing,mobile_forecast,kis_forecast,annual_forecast,chart_revision

class PreferredSourceTests(unittest.TestCase):
    def test_missing_metadata_is_not_an_error(self):
        self.assertTrue(page_identity_ok(None,"005930"))
        self.assertTrue(page_identity_ok("A005930","005930"))
        self.assertFalse(page_identity_ok("000660","005930"))
        self.assertEqual(preferred_date("2026.12.02",date(2026,12,3)),"20261202")
        self.assertEqual(preferred_date(None,date(2026,12,3)),"20261203")

    def test_naver_precedence_including_zero(self):
        dest={"rating":{"value":0,"provider":"Naver"},"upside":{"value":None}}
        fill_missing(dest,{"rating":{"value":3,"provider":"KIS"},"upside":{"value":12,"provider":"KIS"},"invalid":{"value":float("nan")}})
        self.assertEqual(dest["rating"]["value"],0)
        self.assertEqual(dest["upside"]["provider"],"KIS")
        self.assertNotIn("invalid",dest)

    def test_mobile_alternate_labels_and_formats(self):
        raw={"financeInfo":{"trTitleList":[{"key":"2025.12","isConsensus":"N"},{"key":"2026-12","title":"2026 예상"}],"rowList":[{"title":"영업이익 (손실)","columns":{"2025.12":{"value":"1,000"},"2026-12":"1,200"}}]}}
        self.assertAlmostEqual(mobile_forecast(raw,2026)["value"],20)

    def test_kis_labelled_estimate_without_other_provider(self):
        raw={"output4":[{"dt":"2025.12(A)"},{"dt":"2026.12(E)"}],"output2":[{"data1":"영업이익","data2":"100","data3":"120"}]}
        self.assertAlmostEqual(kis_forecast(raw,2026)["value"],20)
        raw["output2"][0]["data1"]="100"
        self.assertEqual(kis_forecast(raw,2026),{})

    def test_equivalent_annual_fields_without_scope_metadata(self):
        raw={"JsonData":[{"YYMM":"2025/12(A)","OP":"100"},{"period":"2026-12 예상","영업이익":"120"}]}
        self.assertAlmostEqual(annual_forecast(raw,2026)["value"],20)

    def test_revision_with_optional_headers_missing(self):
        raw={"chartData":{"data_yymm":[{"CNS_FY1":"202612"}],"TRD_DT":["20261103","20261203"],"CNS_FY1":["100","120"]}}
        self.assertAlmostEqual(chart_revision(raw,date(2026,12,3))["value"],200*20/220)
        self.assertAlmostEqual(chart_revision(raw,date(2026,12,3),net=True)["value"],20)

if __name__=="__main__":unittest.main()

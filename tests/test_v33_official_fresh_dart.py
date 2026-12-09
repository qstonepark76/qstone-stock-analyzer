import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from v33_official_fresh_dart import resolve_direct_classification, resolve_reviewed_common


def fixture(ticker="248070", corp="01159233", name="솔루엠", code="20129"):
    master = {
        "status": "master_received",
        "market_record": {"ticker": ticker, "name": name},
        "master": {"share_type": "보통주", "short_name": name},
    }
    company = {
        "status": "000",
        "corp_code": corp,
        "stock_code": ticker,
        "corp_cls": "Y",
        "corp_name": name,
        "induty_code": code,
    }
    return master, company


class DirectClassificationTests(unittest.TestCase):
    def test_new_verified_common_industrial_issuer_is_general_company(self):
        master, company = fixture()
        result = resolve_direct_classification("248070", "01159233", "솔루엠", master, company)
        self.assertIsNotNone(result)
        self.assertIsNone(result["financial_model"])
        self.assertEqual(result["industry_code"], "20129")
        self.assertEqual(result["corp_code"], "01159233")

    def test_second_new_common_issuer_is_not_hardcoded_out(self):
        master, company = fixture(
            ticker="005090", corp="00125150", name="SGC에너지", code="35119"
        )
        result = resolve_direct_classification("005090", "00125150", "SGC에너지", master, company)
        self.assertIsNotNone(result)
        self.assertIsNone(result["financial_model"])
        self.assertEqual(result["industry_code"], "35119")

    def test_legal_entity_suffix_variants_match_the_same_issuer(self):
        master, company = fixture()
        company["corp_name"] = "주식회사 솔루엠"
        self.assertIsNotNone(resolve_direct_classification("248070", "01159233", "솔루엠", master, company))
        company["corp_name"] = "솔루엠(주)"
        self.assertIsNotNone(resolve_direct_classification("248070", "01159233", "솔루엠", master, company))

    def test_non_common_security_is_rejected(self):
        master, company = fixture()
        master["master"]["share_type"] = "우선주"
        self.assertIsNone(resolve_direct_classification("248070", "01159233", "솔루엠", master, company))

    def test_issuer_or_company_name_mismatch_is_rejected(self):
        master, company = fixture()
        company["corp_code"] = "99999999"
        self.assertIsNone(resolve_direct_classification("248070", "01159233", "솔루엠", master, company))
        master, company = fixture()
        company["corp_name"] = "다른 회사"
        self.assertIsNone(resolve_direct_classification("248070", "01159233", "솔루엠", master, company))

    def test_user_approved_025540_common_with_exact_codes(self):
        master, company = fixture(ticker="025540", corp="12345678", name="시장 약칭", code="30320")
        master["master"].update(ticker="025540", market="KOSPI", short_name="다른 약칭")
        master["market_record"]["market"] = "KOSPI"
        company["corp_name"] = "법인 정식 명칭"
        result = resolve_direct_classification("025540", "12345678", "시장 약칭", master, company)
        self.assertTrue(result["user_common_share_confirmation"])
        self.assertEqual(result["industry_code"], "30320")
        for field, bad in (("stock_code", "999999"), ("corp_code", "99999999"), ("corp_cls", "K"), ("induty_code", "64101")):
            self.assertIsNone(resolve_direct_classification("025540", "12345678", "시장 약칭", master, dict(company, **{field: bad})))
        master["master"]["share_type"] = "우선주"
        self.assertIsNone(resolve_direct_classification("025540", "12345678", "시장 약칭", master, company))

    def test_reviewed_common_fallback_requires_exact_identity(self):
        master, _ = fixture(ticker="025540", corp="00157070", name="한국단자", code="2812")
        master["master"].update(ticker="025540", market="KOSPI", isin="KR7025540006")
        master["market_record"]["market"]="KOSPI"
        result=resolve_reviewed_common("025540","00157070","한국단자",master)
        self.assertIsNone(result["financial_model"])
        self.assertEqual(result["industry_code"],"2812")
        self.assertIsNone(resolve_reviewed_common("025540","99999999","한국단자",master))
        for k,v in (("isin","wrong"),("share_type","우선주"),("market","KOSDAQ")):
            bad={**master,"master":{**master["master"],k:v}}
            self.assertIsNone(resolve_reviewed_common("025540","00157070","한국단자",bad))

    def test_unclassified_financial_issuer_remains_pending(self):
        master, company = fixture(ticker="099999", corp="00999999", name="미분류금융", code="64101")
        self.assertIsNone(resolve_direct_classification("099999", "00999999", "미분류금융", master, company))


if __name__ == "__main__":
    unittest.main()

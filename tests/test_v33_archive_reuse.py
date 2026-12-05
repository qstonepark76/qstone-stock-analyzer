import unittest
from v33_archive_reuse import replay,historical_fraction
from v33_official_score_contract import aggregate,combine

def row(t="005930",name="삼성전자",value=None,provider=None):
    a=aggregate({"op_forecast_growth":{"factor":"outlook","weight":100,"points":value,"evidence":{"value":10,"provider":provider,"source_ref":"provider"} if value is not None else {}}})
    b=aggregate({"forecast_persistence":{"factor":"earnings","weight":100,"points":None}})
    return {"ticker":t,"name":name,"financial_model":None,"base":a,"leading":b,"combined":combine(a,b)}

def old():
    r=row(value=1,provider="Naver")
    r["base"]["detail"]["op_forecast_growth"].update(evidence={"value":20,"provider":"Naver","source_ref":"Naver","period_end":"2026-12-31","date":"2026-11-27"})
    r["leading"]["detail"]["forecast_persistence"].update(points=1,alternative_metric="quarterly realized improvement persistence",evidence={"value":50,"source_ref":"DART actuals","date":"2026-11-24"})
    return r

class ArchiveReuse(unittest.TestCase):
    def test_recomputes_from_value_not_old_points(self):
        r=row()
        self.assertEqual(sum(replay([r],[old()],"2026-12-03").values()),2)
        self.assertNotEqual(r["base"]["detail"]["op_forecast_growth"]["points"],1)
        z=r["leading"]["detail"]["forecast_persistence"]
        self.assertEqual(z["points"],50)
        self.assertEqual(z["evidence"]["archive_source_date"],"2026-11-24")
        self.assertEqual(r["combined"]["coverage"],100)
    def test_current_naver_wins_and_old_naver_precedes_kis(self):
        for src,expected in (("Naver",12),("KIS",None)):
            r=row(value=12,provider=src)
            replay([r],[old()],"2026-12-03")
            p=r["base"]["detail"]["op_forecast_growth"]["points"]
            if expected is not None:self.assertEqual(p,expected)
            else:self.assertNotEqual(p,12)
    def test_wrong_issuer_or_future_source_not_reused(self):
        r=row(name="다른회사")
        self.assertFalse(replay([r],[old()],"2026-12-03"))
        r=row()
        self.assertFalse(replay([r],[old()],"2026-11-01"))
    def test_unapproved_or_inconsistent_method_not_used(self):
        self.assertIsNone(historical_fraction("revision_price_gap",{"value":1,"revision_pct":5,"price_return_pct":1},""))
        self.assertIsNone(historical_fraction("op_forecast_growth",{"value":20},"unknown method"))
        self.assertIsNone(historical_fraction("op_forecast_growth",{"value":20},"own forecast chronological holdout"))

if __name__=="__main__":unittest.main()

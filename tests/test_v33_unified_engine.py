import unittest
from collections import Counter
from datetime import date
from v33_unified_engine import static_archive,source_observation,put,apply_margin,comparable_pool,admit_curve,universe_policy_audit
from v33_official_score_contract import aggregate,combine,rank_and_grade
CUT=date(2026,12,1)
def e(v,k="roe",obs="2025-12-31",pub="2026-03-20"):
    return source_observation(v,"exact|"+k,"source receipt",obs,pub,metric_id=k,lower_better=False)
class UnifiedTests(unittest.TestCase):

    def test_fixed_300_source_universe_does_not_pad_common_stock_count(self):
        top=[{"ticker":f"{i:06d}"} for i in range(1,301)]
        rows=[{"ticker":f"{i:06d}","share_type":"보통주"} for i in range(1,290)]
        exclusions=[{"ticker":f"{i:06d}","reason":"non_common"} for i in range(290,301)]
        result=universe_policy_audit(top,rows,exclusions)
        self.assertEqual(result["policy"],"fixed_kospi_top300_no_expansion")
        self.assertEqual(result["source_candidate_count"],300)
        self.assertEqual(result["evaluated_common_stock_count"],289)
        self.assertEqual(result["non_common_excluded_count"],11)
        self.assertFalse(result["force_fill_to_300_common_stocks"])

    def test_universe_policy_rejects_expansion_or_non_common_rows(self):
        top=[{"ticker":f"{i:06d}"} for i in range(1,331)]
        with self.assertRaises(ValueError):
            universe_policy_audit(top,[],[{"ticker":x["ticker"],"reason":"excluded"} for x in top])
        top=[{"ticker":f"{i:06d}"} for i in range(1,301)]
        rows=[{"ticker":"000001","share_type":"구형우선주"}]
        exclusions=[{"ticker":f"{i:06d}","reason":"non_common"} for i in range(2,301)]
        with self.assertRaises(ValueError):
            universe_policy_audit(top,rows,exclusions)

    def test_reuse_only_verified_dated(self):
        z=e(10)
        self.assertTrue(static_archive(z,CUT))
        self.assertFalse(static_archive({**z,"available_on":None},CUT))
        self.assertFalse(static_archive({**z,"available_on":"2026-12-02"},CUT))
        self.assertFalse(static_archive({**z,"provisional":True},CUT))
    def test_market_date(self):
        r={"metrics":{}};c=Counter()
        self.assertFalse(put(r,"momentum_5d",e(2,"momentum_5d","2026-11-30","2026-11-30"),CUT,c))
        self.assertTrue(put(r,"momentum_5d",e(3,"momentum_5d","2026-12-01","2026-12-01"),CUT,c))
    def test_direct_precedence(self):
        r={"metrics":{}};c=Counter()
        self.assertTrue(put(r,"roe",e(10),CUT,c))
        self.assertFalse(put(r,"roe",e(99),CUT,c))
        self.assertEqual(r["metrics"]["roe"]["value"],10)
    def test_margin_fallback_separate_pool(self):
        rs=[{"ticker":str(i),"financial_model":None,"industry_code":"123","wics_code":"A","metrics":{},"alternatives":{"margin_two_year":{**e(v,"margin_two_year"),"lower_better":True}}} for i,v in enumerate((1,2,3))]
        rs.append({**rs[0],"ticker":"x","financial_model":"bank_group"})
        slot={"weight":2,"points":None};apply_margin(rs[0],rs,slot,Counter())
        self.assertEqual(slot["alternative_metric"],"margin_two_year")
        self.assertEqual(slot["evidence"]["peer_tickers"],["0","1","2"])
        self.assertAlmostEqual(slot["points"],2*(.5+.85*(5/6-.5)),places=5)
        old={"weight":2,"points":1};apply_margin(rs[0],rs,old,Counter());self.assertEqual(old["points"],1)
    def test_policy_zero_replaced_only_by_source(self):
        s={"weight":2,"points":0,"policy_zero":True}
        admit_curve(s,e(0), "rating",0,Counter())
        self.assertFalse(s["policy_zero"]);self.assertEqual(s["points"],0)
if __name__=="__main__":unittest.main()

import sys,types,unittest
from pathlib import Path
for name,attrs in (("final_leading_model",{"finite":lambda x:isinstance(x,(int,float))}),
                   ("collect",{k:None for k in ("kis_access_token","kis_request_with_retry","num")})):
    sys.modules.setdefault(name,types.SimpleNamespace(**attrs))
sys.path.insert(0,str(Path(__file__).parents[1]/"scripts"))
import leading_market_inputs as m

class PriceWindow(unittest.TestCase):
    def test_consolidation_replaces_the_cached_scale(self):
        prices,changed=m.merge_adjusted_prices({"1":(3530.,),"2":(3530.,)},{"1":(18360.,),"2":(18360.,),"3":(18360.,)})
        self.assertTrue(changed);self.assertEqual({v for v, in prices.values()},{18360.})
    def test_rebased_series_never_keeps_old_scale_gaps(self):
        prices,_=m.merge_adjusted_prices({"1":(100.,),"2":(100.,)},{"2":(50.,),"3":(51.,)})
        self.assertNotIn("1",prices)
    def test_unchanged_history_and_failed_request(self):
        self.assertEqual(m.merge_adjusted_prices({"1":(10.,)},{"1":(10.,),"2":(11.,)}),({"1":(10.,),"2":(11.,)},False))
        self.assertEqual(m.merge_adjusted_prices({"1":(10.,)},{}),({"1":(10.,)},False))
    def test_no_return_is_measured_across_an_unadjusted_step(self):
        days=[f"{i:02d}" for i in range(61)]
        rows={d:(3530. if i<30 else 18360.+i,) for i,d in enumerate(days)}
        out=m.price_metrics(rows,days,None,{},direct=True)
        self.assertNotIn("momentum_60d",out);self.assertIn("momentum_20d",out)
        limit={d:(100.*1.3**(i>30),) for i,d in enumerate(days)}
        self.assertAlmostEqual(m.price_metrics(limit,days,None,{},direct=True)["momentum_60d"],30)
    def test_after_market_price_is_replaced_by_the_regular_close(self):
        # Samsung Electronics, 2026-12-24: KRX regular 183,700; KIS after-market 183,900.
        days=["20261223","20261224"];kis={"20261223":(180800.,),"20261224":(183900.,)}
        out,changed=m.regular_last_close(kis,days,183700.,180800.)
        self.assertTrue(changed);self.assertEqual(out,{"20261223":(180800.,),"20261224":(183700.,)})
        self.assertEqual(kis["20261224"],(183900.,))
        self.assertEqual(m.regular_last_close(out,days,183700.,180800.),(out,False))
    def test_regular_close_never_enters_a_rebased_or_incomplete_series(self):
        days=["20261223","20261224"]
        split={"20261223":(36160.,),"20261224":(36780.,)}
        self.assertEqual(m.regular_last_close(split,days,183700.,180800.),(split,False))
        for prices,official,previous in (({"20261224":(5.,)},4.,3.),({"20261223":(3.,)},4.,3.),({"20261223":(3.,),"20261224":(5.,)},None,3.),({"20261223":(3.,),"20261224":(5.,)},4.,None),({},4.,3.)):
            self.assertEqual(m.regular_last_close(prices,days,official,previous),(prices,False))
    def test_suspension_requires_observed_zero_volume(self):
        days=list("123456");flow={d:(0,0,0) for d in days}
        self.assertTrue(m.no_recent_trading(flow,days))
        self.assertFalse(m.no_recent_trading({**flow,"6":(0,0,9)},days))
        self.assertFalse(m.no_recent_trading({k:v for k,v in flow.items() if k!="6"},days))
if __name__=="__main__":unittest.main()

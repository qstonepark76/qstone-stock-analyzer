import sys,unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from leading_naver_consensus_detail import parse
class Detail(unittest.TestCase):
    def test_overview(self):
        html='<p>[기준:2026.11.27]</p><table><tr><th>투자의견</th><th>목표주가(원)</th><th>EPS(원)</th><th>PER(배)</th><th>추정기관수</th></tr><tr><td>4.00</td><td>120,000</td><td>3,000</td><td>30</td><td>5</td></tr></table><table><tr><th>제공처</th><th>최종일자</th><th>목표가</th><th>직전목표가</th></tr><tr><td>A</td><td>26/11/27</td><td>120</td><td>100</td></tr></table>'
        z,_=parse(html,"005930",date(2026,11,29),"source")
        self.assertEqual(z["rating"]["value"],2.25)
        self.assertEqual(z["target_price"]["value"],120000)
        self.assertEqual(z["target_price"]["table_date"],"2026-11-27")
        self.assertAlmostEqual(z["target_revision"]["value"],20)
if __name__=="__main__":unittest.main()

import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from leading_naver_detail import parse,derive
class Detail(unittest.TestCase):
    def test_annual(self):
        html='<table summary="IFRS 연결"><tr><th>구분</th><th>2023/12</th><th>2024/12</th><th>2025/12</th><th>2026/12(E)</th></tr><tr><td>ROA(%)</td><td>2</td><td>3</td><td>4</td><td>9</td></tr><tr><td>영업이익률</td><td>2</td><td>3</td><td>4</td><td>9</td></tr><tr><td>PER</td><td>10</td><td>11</td><td>12</td><td>13</td></tr></table>'
        a,_=parse(html,2025,"005930","indicators")
        self.assertEqual(a["roa"]["values"]["2025"],4)
        self.assertNotIn("2026",a["roa"]["values"])
        self.assertEqual(a["roa"]["scope"],"CFS")
        b=derive(a,2025,None)
        self.assertEqual(b["roa"]["value"],4)
        self.assertIn("margin_stability",b)
        self.assertNotIn("earnings_value",b)
if __name__=="__main__":unittest.main()

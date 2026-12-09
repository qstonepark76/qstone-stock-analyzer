import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "v33-dashboard-design05-integrated.html"
BUILDER = ROOT / "scripts" / "build_v33_design05_engine_preview.py"


class Design05PerformanceContractTests(unittest.TestCase):
    def test_dashboard_has_dynamic_performance_panel_contract(self):
        html = HTML.read_text(encoding="utf-8")
        self.assertIn('id="performanceBody"', html)
        self.assertIn('id="perfState"', html)
        self.assertIn('id="perfNote"', html)
        self.assertIn("function renderPerformance(payload)", html)
        self.assertIn("renderPerformance(d.performance)", html)
        self.assertIn('"base_top15"', html)
        self.assertIn('"leading_top15"', html)
        self.assertIn('"combined_top15"', html)

    def test_builder_reads_only_the_supplied_performance_artifact(self):
        source = BUILDER.read_text(encoding="utf-8")
        self.assertIn('c/"forward-performance.json"', source)
        self.assertIn('"status":"no_official_snapshots"', source)
        self.assertIn('"performance":performance', source)
        self.assertIn('"performance_status":performance.get("status"', source)


if __name__ == "__main__":
    unittest.main()

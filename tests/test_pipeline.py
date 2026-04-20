from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ddr_generator.models import PipelineConfig
from ddr_generator.pipeline import DDRPipeline


class PipelineSmokeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.output_dir = ROOT / "test_output"
        if self.output_dir.exists():
            shutil.rmtree(self.output_dir)

    def tearDown(self) -> None:
        if self.output_dir.exists():
            shutil.rmtree(self.output_dir)

    def test_pipeline_generates_required_artifacts(self) -> None:
        config = PipelineConfig(
            inspection_pdf=ROOT / "Sample Report.pdf",
            thermal_pdf=ROOT / "Thermal Images.pdf",
            output_dir=self.output_dir,
            debug=True,
        )
        _, report = DDRPipeline(config).run()

        self.assertTrue((self.output_dir / "evidence.json").exists())
        self.assertTrue((self.output_dir / "report.json").exists())
        self.assertTrue((self.output_dir / "report.html").exists())
        self.assertTrue((self.output_dir / "report.pdf").exists())
        self.assertGreater(len(report.area_wise_observations), 0)
        self.assertEqual(report.validation_warnings, [])


if __name__ == "__main__":
    unittest.main()

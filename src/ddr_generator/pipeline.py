from __future__ import annotations

from pathlib import Path

from .extractors import PDFEvidenceExtractor
from .models import DDRReport, EvidenceBundle, PipelineConfig
from .normalize import EvidenceNormalizer
from .renderer import ReportRenderer
from .synthesizer import ReportSynthesizer
from .utils import ensure_dir, write_json
from .validator import ReportValidator


class DDRPipeline:
    def __init__(self, config: PipelineConfig) -> None:
        self.config = config
        self.output_dir = ensure_dir(config.output_dir)
        self.extractor = PDFEvidenceExtractor(self.output_dir, config.image_extraction_mode)
        self.normalizer = EvidenceNormalizer()
        self.synthesizer = ReportSynthesizer(config.model_name)
        self.validator = ReportValidator()
        self.renderer = ReportRenderer(self.output_dir)

    def run(self) -> tuple[EvidenceBundle, DDRReport]:
        bundle = self.extractor.build_bundle(self.config.inspection_pdf, self.config.thermal_pdf)
        bundle = self.normalizer.normalize(bundle)
        report = self.synthesizer.synthesize(bundle)
        report = self.validator.validate(report)

        write_json(self.output_dir / "evidence.json", bundle.model_dump(mode="json"))
        write_json(self.output_dir / "report.json", report.model_dump(mode="json"))
        self.renderer.render(bundle, report)

        if self.config.debug:
            debug_payload = {
                "config": self.config.model_dump(mode="json"),
                "observation_count": len(bundle.inspection_observations) + len(bundle.thermal_observations),
                "image_count": len(bundle.images),
                "warnings": report.validation_warnings,
            }
            write_json(self.output_dir / "debug_trace.json", debug_payload)
        return bundle, report


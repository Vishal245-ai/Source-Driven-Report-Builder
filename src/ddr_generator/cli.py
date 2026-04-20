from __future__ import annotations

import argparse
from pathlib import Path

from .models import PipelineConfig
from .pipeline import DDRPipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate a DDR report from inspection and thermal PDFs.")
    parser.add_argument("--inspection", required=True, type=Path, help="Path to the inspection PDF.")
    parser.add_argument("--thermal", required=True, type=Path, help="Path to the thermal PDF.")
    parser.add_argument("--out", required=True, type=Path, help="Output directory.")
    parser.add_argument("--model-name", default="gemini-1.5-flash", help="Gemini model name when API key is set.")
    parser.add_argument("--debug", action="store_true", help="Write debug trace output.")
    parser.add_argument(
        "--image-extraction-mode",
        default="auto",
        choices=["auto", "embedded", "rendered"],
        help="Preferred image extraction mode.",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    config = PipelineConfig(
        inspection_pdf=args.inspection,
        thermal_pdf=args.thermal,
        output_dir=args.out,
        model_name=args.model_name,
        debug=args.debug,
        image_extraction_mode=args.image_extraction_mode,
    )
    pipeline = DDRPipeline(config)
    _, report = pipeline.run()
    print(f"DDR report generated in: {args.out}")
    print(f"Synthesis mode: {report.synthesis_mode}")
    if report.validation_warnings:
        print("Validation warnings:")
        for warning in report.validation_warnings:
            print(f"- {warning}")


if __name__ == "__main__":
    main()


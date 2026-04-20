from __future__ import annotations

from .models import DDRReport


class ReportValidator:
    REQUIRED_SECTION_ATTRS = [
        "property_issue_summary",
        "probable_root_cause",
        "severity_assessment",
        "recommended_actions",
        "additional_notes",
        "missing_or_unclear_information",
    ]

    def validate(self, report: DDRReport) -> DDRReport:
        warnings: list[str] = []

        for attr in self.REQUIRED_SECTION_ATTRS:
            section = getattr(report, attr)
            if not section.text.strip():
                warnings.append(f"Section {attr} is empty.")
            if not section.evidence_refs:
                warnings.append(f"Section {attr} has no evidence references.")

        seen_areas: set[str] = set()
        for section in report.area_wise_observations:
            key = section.area_name.lower()
            if key in seen_areas:
                warnings.append(f"Duplicate area entry detected: {section.area_name}")
            seen_areas.add(key)
            if not section.evidence_refs:
                warnings.append(f"Area {section.area_name} has no evidence references.")
            if not section.merged_finding.strip():
                warnings.append(f"Area {section.area_name} has an empty finding.")
            if not section.image_ids:
                section.additional_notes = (section.additional_notes + " Image Not Available.").strip()

        report.validation_warnings = warnings
        return report


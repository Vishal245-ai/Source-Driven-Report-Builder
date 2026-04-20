from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict

from .models import (
    AreaObservationReport,
    DDRReport,
    EvidenceBundle,
    SeverityAssessment,
    SourceRef,
    SectionWithEvidence,
)
from .utils import normalize_space


class ReportSynthesizer:
    def __init__(self, model_name: str = "gemini-1.5-flash") -> None:
        self.model_name = model_name
        self.api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

    def synthesize(self, bundle: EvidenceBundle) -> DDRReport:
        if self.api_key:
            report = self._synthesize_with_gemini(bundle)
            if report:
                return report
        return self._heuristic_report(bundle)

    def _synthesize_with_gemini(self, bundle: EvidenceBundle) -> DDRReport | None:
        prompt = self._build_prompt(bundle)
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:generateContent?key={urllib.parse.quote(self.api_key)}"
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        }
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                body = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            return None

        try:
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(text)
            report = DDRReport.model_validate(parsed)
            report.synthesis_mode = f"gemini:{self.model_name}"
            return report
        except Exception:
            return None

    def _build_prompt(self, bundle: EvidenceBundle) -> str:
        evidence_payload = bundle.model_dump(mode="json")
        schema = DDRReport.model_json_schema()
        return (
            "Generate a client-friendly DDR report in strict JSON.\n"
            "Rules:\n"
            "- Use only the provided evidence.\n"
            "- If information is missing, write 'Not Available'.\n"
            "- Mention conflicts explicitly.\n"
            "- Keep recommendations practical and clearly separate from observed facts.\n"
            "- Every section and area observation must cite evidence_refs.\n\n"
            f"Target schema:\n{json.dumps(schema, indent=2)}\n\n"
            f"Evidence:\n{json.dumps(evidence_payload, indent=2)}"
        )

    def _heuristic_report(self, bundle: EvidenceBundle) -> DDRReport:
        grouped: dict[str, list] = defaultdict(list)
        all_observations = bundle.inspection_observations + bundle.thermal_observations
        for observation in all_observations:
            grouped[observation.area].append(observation)

        area_sections: list[AreaObservationReport] = []
        summary_bits: list[str] = []
        action_bits: list[str] = []

        for area, items in grouped.items():
            descriptions = [item.description for item in items]
            refs = [ref for item in items for ref in item.supporting_refs]
            image_ids = list(dict.fromkeys(image_id for item in items for image_id in item.evidence_image_ids))
            causes = [item.probable_cause_hint for item in items if item.probable_cause_hint]
            severity = self._estimate_severity(items)
            finding = normalize_space(" ".join(dict.fromkeys(descriptions))) or "Not Available"
            cause = normalize_space("; ".join(dict.fromkeys(causes))) or "Not Available"
            evidence_summary = self._build_evidence_summary(items)
            recommendation = self._recommend_action(items)
            notes = self._build_area_notes(items)

            area_sections.append(
                AreaObservationReport(
                    area_name=area,
                    merged_finding=finding,
                    evidence_summary=evidence_summary,
                    probable_cause=cause,
                    severity=severity,
                    recommended_action=recommendation,
                    additional_notes=notes,
                    evidence_refs=refs[:20],
                    image_ids=image_ids,
                )
            )
            summary_bits.append(f"{area}: {severity.level} concern due to {items[0].issue_type}.")
            action_bits.append(f"{area}: {recommendation}")

        missing_lines = [
            f"{item.field}: {item.reason}" for item in bundle.missing_information
        ] or ["Not Available"]
        if bundle.conflicts:
            missing_lines.extend(
                [f"Conflict - {conflict.topic}: {', '.join(conflict.values)}" for conflict in bundle.conflicts]
            )

        common_refs = [ref for ref in bundle.source_spans[:6]]
        report = DDRReport(
            property_issue_summary=SectionWithEvidence(
                text=normalize_space(" ".join(summary_bits)) or "Not Available",
                evidence_refs=common_refs,
            ),
            area_wise_observations=area_sections,
            probable_root_cause=SectionWithEvidence(
                text=self._build_root_cause(grouped) or "Not Available",
                evidence_refs=common_refs,
            ),
            severity_assessment=SectionWithEvidence(
                text=self._build_overall_severity(area_sections),
                evidence_refs=common_refs,
            ),
            recommended_actions=SectionWithEvidence(
                text=normalize_space(" ".join(action_bits)) or "Not Available",
                evidence_refs=common_refs,
            ),
            additional_notes=SectionWithEvidence(
                text=self._build_additional_notes(bundle),
                evidence_refs=common_refs,
            ),
            missing_or_unclear_information=SectionWithEvidence(
                text=" ".join(missing_lines),
                evidence_refs=common_refs,
            ),
            synthesis_mode="heuristic",
        )
        return report

    def _estimate_severity(self, items: list) -> SeverityAssessment:
        text = " ".join(item.description.lower() for item in items)
        if "crack" in text or "leakage" in text or "parking" in text:
            return SeverityAssessment(level="High", reasoning="Observed leakage, cracking, or spread suggests active damage risk.")
        if "dampness" in text or "seepage" in text or "efflorescence" in text:
            return SeverityAssessment(level="Medium", reasoning="Moisture-related deterioration is visible and may worsen if left untreated.")
        return SeverityAssessment(level="Low", reasoning="The available evidence suggests a localized issue with limited visible damage.")

    def _build_evidence_summary(self, items: list) -> str:
        parts = []
        for item in items:
            source = f"{item.source_file} pages {', '.join(str(page) for page in item.source_pages)}"
            if item.thermal_readings and item.thermal_readings.hotspot_c is not None:
                source += f"; hotspot {item.thermal_readings.hotspot_c} C"
            parts.append(source)
        return normalize_space(" | ".join(dict.fromkeys(parts))) or "Not Available"

    def _recommend_action(self, items: list) -> str:
        text = " ".join(item.description.lower() for item in items)
        if "tile" in text or "joint" in text:
            return "Inspect and repair tile joints and waterproofing, then retest the area."
        if "plumbing" in text or "leakage" in text:
            return "Inspect plumbing lines and repair active leakage before cosmetic repairs."
        if "crack" in text or "external wall" in text:
            return "Seal cracks, repair damaged plaster, and apply an exterior waterproofing treatment."
        return "Perform a targeted repair and confirm the source with follow-up inspection."

    def _build_area_notes(self, items: list) -> str:
        thermal_items = [item for item in items if item.side == "thermal"]
        if thermal_items:
            return "Thermal evidence is supportive only and should be read together with the inspection observations."
        return "No direct thermal image was confidently mapped to this section." if not any(item.evidence_image_ids for item in items) else "Visual evidence available."

    def _build_root_cause(self, grouped: dict[str, list]) -> str:
        causes = []
        for area, items in grouped.items():
            hints = [item.probable_cause_hint for item in items if item.probable_cause_hint and item.probable_cause_hint != "Not Available"]
            if hints:
                causes.append(f"{area}: {'; '.join(dict.fromkeys(hints))}")
        return normalize_space(" ".join(causes))

    def _build_overall_severity(self, sections: list[AreaObservationReport]) -> str:
        if any(section.severity.level == "High" for section in sections):
            return "Overall severity is High because at least one area shows active leakage, cracking, or broader deterioration risk."
        if any(section.severity.level == "Medium" for section in sections):
            return "Overall severity is Medium because moisture-related issues are visible and need planned corrective action."
        return "Overall severity is Low based on the currently extracted evidence."

    def _build_additional_notes(self, bundle: EvidenceBundle) -> str:
        notes = [
            "Report content is grounded in extracted PDF evidence.",
            "Low-confidence thermal-to-area matches were not forced into sections.",
        ]
        if bundle.property_metadata.inspection_date_time:
            notes.append(f"Inspection date/time: {bundle.property_metadata.inspection_date_time}.")
        return " ".join(notes)

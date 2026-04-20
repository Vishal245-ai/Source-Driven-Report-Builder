from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class SourceRef(BaseModel):
    source_file: str
    pages: list[int] = Field(default_factory=list)
    text_excerpt: str | None = None


class ThermalReading(BaseModel):
    hotspot_c: float | None = None
    coldspot_c: float | None = None
    captured_date: str | None = None
    image_name: str | None = None


class EvidenceImage(BaseModel):
    id: str
    source_file: str
    page: int
    path: str
    kind: Literal["inspection", "thermal", "rendered_page", "embedded"]
    caption: str | None = None
    linked_observation_ids: list[str] = Field(default_factory=list)
    placement_confidence: float = 0.0
    metadata: dict[str, str | int | float | None] = Field(default_factory=dict)


class Observation(BaseModel):
    id: str
    area: str
    side: Literal["negative", "positive", "thermal", "unknown"]
    issue_type: str
    description: str
    source_file: str
    source_pages: list[int] = Field(default_factory=list)
    evidence_image_ids: list[str] = Field(default_factory=list)
    thermal_readings: ThermalReading | None = None
    confidence: float = 0.0
    probable_cause_hint: str | None = None
    supporting_refs: list[SourceRef] = Field(default_factory=list)


class Conflict(BaseModel):
    topic: str
    values: list[str] = Field(default_factory=list)
    source_refs: list[SourceRef] = Field(default_factory=list)


class MissingInfo(BaseModel):
    field: str
    reason: str
    source_checked: list[str] = Field(default_factory=list)


class PropertyMetadata(BaseModel):
    customer_name: str | None = None
    address: str | None = None
    property_type: str | None = None
    floors: str | None = None
    property_age_years: str | None = None
    inspection_date_time: str | None = None
    inspected_by: str | None = None
    previous_structural_audit_done: str | None = None
    previous_repair_work_done: str | None = None
    impacted_areas: list[str] = Field(default_factory=list)


class EvidenceBundle(BaseModel):
    property_metadata: PropertyMetadata
    inspection_observations: list[Observation] = Field(default_factory=list)
    thermal_observations: list[Observation] = Field(default_factory=list)
    images: list[EvidenceImage] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    missing_information: list[MissingInfo] = Field(default_factory=list)
    source_spans: list[SourceRef] = Field(default_factory=list)
    debug: dict[str, object] = Field(default_factory=dict)


class SectionWithEvidence(BaseModel):
    text: str
    evidence_refs: list[SourceRef] = Field(default_factory=list)


class SeverityAssessment(BaseModel):
    level: str
    reasoning: str


class AreaObservationReport(BaseModel):
    area_name: str
    merged_finding: str
    evidence_summary: str
    probable_cause: str
    severity: SeverityAssessment
    recommended_action: str
    additional_notes: str
    evidence_refs: list[SourceRef] = Field(default_factory=list)
    image_ids: list[str] = Field(default_factory=list)


class DDRReport(BaseModel):
    property_issue_summary: SectionWithEvidence
    area_wise_observations: list[AreaObservationReport] = Field(default_factory=list)
    probable_root_cause: SectionWithEvidence
    severity_assessment: SectionWithEvidence
    recommended_actions: SectionWithEvidence
    additional_notes: SectionWithEvidence
    missing_or_unclear_information: SectionWithEvidence
    validation_warnings: list[str] = Field(default_factory=list)
    synthesis_mode: str = "heuristic"


class PipelineConfig(BaseModel):
    inspection_pdf: Path
    thermal_pdf: Path
    output_dir: Path
    model_name: str = "gemini-1.5-flash"
    debug: bool = False
    image_extraction_mode: Literal["auto", "embedded", "rendered"] = "auto"


from __future__ import annotations

import io
import logging
import re
from collections import defaultdict
from pathlib import Path

from PIL import Image
from pypdf import PdfReader

from .models import EvidenceBundle, EvidenceImage, MissingInfo, Observation, PropertyMetadata, SourceRef, ThermalReading
from .utils import ensure_dir, normalize_space, normalize_thermal_text, sha1_bytes, slugify, take_excerpt

logging.getLogger("pypdf").setLevel(logging.ERROR)


class PDFEvidenceExtractor:
    def __init__(self, output_dir: Path, image_mode: str = "auto") -> None:
        self.output_dir = output_dir
        self.image_mode = image_mode
        self.images_dir = ensure_dir(output_dir / "images")
        self._image_hashes: set[str] = set()

    def build_bundle(self, inspection_pdf: Path, thermal_pdf: Path) -> EvidenceBundle:
        inspection_reader = PdfReader(str(inspection_pdf))
        thermal_reader = PdfReader(str(thermal_pdf))

        inspection_pages = [(page.extract_text() or "") for page in inspection_reader.pages]
        thermal_pages = [normalize_thermal_text(page.extract_text() or "") for page in thermal_reader.pages]

        metadata = self._extract_property_metadata(inspection_pages)
        inspection_images = self._extract_inspection_images(inspection_reader, inspection_pdf)
        thermal_images = self._extract_thermal_images(thermal_reader, thermal_pdf)

        inspection_observations, inspection_refs = self._extract_inspection_observations(
            inspection_pages, inspection_pdf.name, inspection_images
        )
        area_order = self._ordered_area_names(inspection_observations)
        thermal_observations, thermal_refs = self._extract_thermal_observations(
            thermal_pages, thermal_pdf.name, thermal_images, area_order
        )

        missing = self._collect_missing(metadata, inspection_observations, thermal_observations)

        return EvidenceBundle(
            property_metadata=metadata,
            inspection_observations=inspection_observations,
            thermal_observations=thermal_observations,
            images=inspection_images + thermal_images,
            conflicts=[],
            missing_information=missing,
            source_spans=inspection_refs + thermal_refs,
            debug={
                "inspection_page_count": len(inspection_pages),
                "thermal_page_count": len(thermal_pages),
            },
        )

    def _extract_property_metadata(self, pages: list[str]) -> PropertyMetadata:
        text = "\n".join(pages[:4])
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        metadata = PropertyMetadata(
            customer_name=self._match_field_lines(lines, "Customer Name"),
            address=self._match_field_lines(lines, "Address"),
            property_type=self._match_field_lines(lines, "Property Type"),
            floors=self._match_inline(text, r"Floors:\s*([^\n]+)"),
            property_age_years=self._match_inline(text, r"Property Age \(In years\):\s*([^\n]*)"),
            inspection_date_time=self._match_inline(text, r"Inspection Date and Time:\s*([^\n]+)"),
            inspected_by=self._match_inline(text, r"Inspected By:\s*([^\n]+)"),
            previous_structural_audit_done=self._match_field_lines(lines, "Previous Structural audit done"),
            previous_repair_work_done=self._match_field_lines(lines, "Previous Repair work done"),
            impacted_areas=self._extract_impacted_areas(text),
        )
        return metadata

    def _match_field_lines(self, lines: list[str], label: str) -> str | None:
        for index, line in enumerate(lines):
            if line.lower() != label.lower():
                continue
            for next_index in range(index + 1, min(index + 4, len(lines))):
                candidate = normalize_space(lines[next_index])
                if not candidate:
                    continue
                if ":" in candidate and candidate.split(":", 1)[0].strip().lower() not in {"mumbai-400081"}:
                    break
                return candidate
        return None

    def _match_inline(self, text: str, pattern: str) -> str | None:
        match = re.search(pattern, text, re.IGNORECASE)
        return normalize_space(match.group(1)) if match else None

    def _extract_impacted_areas(self, text: str) -> list[str]:
        match = re.search(r"Impacted Areas/Rooms\s*(.+?)Impacted Area", text, re.IGNORECASE | re.DOTALL)
        if not match:
            return []
        raw = normalize_space(match.group(1))
        return [item.strip() for item in re.split(r",\s*", raw) if item.strip()]

    def _extract_inspection_images(self, reader: PdfReader, pdf_path: Path) -> list[EvidenceImage]:
        images: list[EvidenceImage] = []
        pages_with_appendix = range(max(0, len(reader.pages) - 13), len(reader.pages))
        photo_counter = 0

        for page_index in pages_with_appendix:
            page = reader.pages[page_index]
            try:
                page_images = list(page.images)
            except Exception:
                page_images = []

            for image_index, image_file in enumerate(page_images, start=1):
                data = image_file.data
                digest = sha1_bytes(data)
                if digest in self._image_hashes:
                    continue
                self._image_hashes.add(digest)
                photo_counter += 1

                extension = image_file.name.split(".")[-1].lower() if "." in image_file.name else "jpg"
                image_path = self.images_dir / f"inspection-p{page_index + 1}-{image_index}.{extension}"
                image_path.write_bytes(data)

                images.append(
                    EvidenceImage(
                        id=f"inspection-img-{page_index + 1}-{image_index}",
                        source_file=pdf_path.name,
                        page=page_index + 1,
                        path=str(image_path),
                        kind="inspection",
                        caption=f"Inspection evidence from page {page_index + 1}",
                        placement_confidence=0.85,
                        metadata={"photo_number": photo_counter},
                    )
                )
        return images

    def _extract_thermal_images(self, reader: PdfReader, pdf_path: Path) -> list[EvidenceImage]:
        thermal_dir = ensure_dir(self.images_dir / "thermal")
        images: list[EvidenceImage] = []
        seen_hashes: set[str] = set()
        first_page_images = list(reader.pages[0].images) if reader.pages else []
        ordered_pool: list[tuple[bytes, str, int, int]] = []
        for image_file in first_page_images:
            extension = image_file.name.split(".")[-1].lower() if "." in image_file.name else ""
            if extension not in {"jpg", "jpeg"}:
                continue
            data = image_file.data
            digest = sha1_bytes(data)
            if digest in seen_hashes:
                continue
            try:
                with Image.open(io.BytesIO(data)) as img:
                    width, height = img.size
            except Exception:
                continue
            if width < 900 or height < 700:
                continue
            seen_hashes.add(digest)
            ordered_pool.append((data, image_file.name, width, height))

        for page_index in range(1, len(reader.pages) + 1):
            start = (page_index - 1) * 2
            page_pair = ordered_pool[start : start + 2]
            for pair_index, (data, embedded_name, width, height) in enumerate(page_pair, start=1):
                target = thermal_dir / f"thermal-p{page_index}-{pair_index}.jpg"
                target.write_bytes(data)
                images.append(
                    EvidenceImage(
                        id=f"thermal-img-{page_index}-{pair_index}",
                        source_file=pdf_path.name,
                        page=page_index,
                        path=str(target),
                        kind="thermal",
                        caption=f"Thermal extracted image page {page_index}, image {pair_index}",
                        placement_confidence=0.95,
                        metadata={"embedded_name": embedded_name, "width": width, "height": height},
                    )
                )
        return images

    def _extract_inspection_observations(
        self, pages: list[str], source_file: str, images: list[EvidenceImage]
    ) -> tuple[list[Observation], list[SourceRef]]:
        observations: list[Observation] = []
        source_refs: list[SourceRef] = []

        area_text = "\n".join(pages[2:7])
        blocks = re.split(r"Impacted Area \d+", area_text, flags=re.IGNORECASE)
        area_counter = 0
        photo_to_image: dict[int, str] = {}
        for image in images:
            photo_number = image.metadata.get("photo_number")
            if isinstance(photo_number, int):
                photo_to_image[photo_number] = image.id

        for raw_block in blocks:
            block = raw_block
            if "Description" not in block:
                continue
            area_counter += 1
            negative_match = re.search(
                r"Negative side Description\s+(.+?)(?:Negative side photographs|Positive side Description|$)",
                block,
                re.IGNORECASE | re.DOTALL,
            )
            negative_photos_match = re.search(
                r"Negative side photographs\s+(.+?)(?:Positive side Description|$)",
                block,
                re.IGNORECASE | re.DOTALL,
            )
            positive_match = re.search(
                r"Positive side Description\s+(.+?)(?:Positive side photographs|$)",
                block,
                re.IGNORECASE | re.DOTALL,
            )
            positive_photos_match = re.search(
                r"Positive side photographs\s+(.+)$",
                block,
                re.IGNORECASE | re.DOTALL,
            )

            if negative_match:
                description = self._clean_description(negative_match.group(1))
                area = self._derive_area(description)
                page = 3 + min(area_counter - 1, 3)
                neg_photo_numbers = self._extract_photo_numbers(negative_photos_match.group(1) if negative_photos_match else "")
                neg_image_ids = [photo_to_image[number] for number in neg_photo_numbers if number in photo_to_image]
                obs_id = f"inspection-neg-{area_counter}"
                ref = SourceRef(source_file=source_file, pages=[page], text_excerpt=description[:220])
                observation = Observation(
                    id=obs_id,
                    area=area,
                    side="negative",
                    issue_type=self._infer_issue_type(description),
                    description=description,
                    source_file=source_file,
                    source_pages=[page],
                    evidence_image_ids=neg_image_ids,
                    confidence=0.9,
                    probable_cause_hint=self._infer_cause_hint(description),
                    supporting_refs=[ref],
                )
                observations.append(observation)
                source_refs.append(ref)

            if positive_match:
                description = self._clean_description(positive_match.group(1))
                area = self._derive_area(description)
                page = 3 + min(area_counter - 1, 3)
                pos_photo_numbers = self._extract_photo_numbers(positive_photos_match.group(1) if positive_photos_match else "")
                pos_image_ids = [photo_to_image[number] for number in pos_photo_numbers if number in photo_to_image]
                obs_id = f"inspection-pos-{area_counter}"
                ref = SourceRef(source_file=source_file, pages=[page], text_excerpt=description[:220])
                observation = Observation(
                    id=obs_id,
                    area=area,
                    side="positive",
                    issue_type=self._infer_issue_type(description),
                    description=description,
                    source_file=source_file,
                    source_pages=[page],
                    evidence_image_ids=pos_image_ids,
                    confidence=0.88,
                    probable_cause_hint=self._infer_cause_hint(description),
                    supporting_refs=[ref],
                )
                observations.append(observation)
                source_refs.append(ref)

        return observations, source_refs

    def _clean_description(self, text: str) -> str:
        cleaned = text
        cleaned = re.sub(r"Negative side photographs.*$", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
        cleaned = re.sub(r"Positive side photographs.*$", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
        cleaned = re.sub(r"Photo\s+\d+", "", cleaned, flags=re.IGNORECASE)
        cleaned = cleaned.replace("Site Details", "")
        return normalize_space(cleaned)

    def _extract_summary_lines(self, summary_page: str) -> list[tuple[str, str]]:
        lines = [normalize_space(line) for line in summary_page.split("Point")[-1].splitlines()]
        joined = [line for line in lines if line]
        pairs: list[tuple[str, str]] = []
        current: list[str] = []
        for line in joined:
            if re.match(r"^\d+(\.\d+)?\s", line):
                if current:
                    parts = re.split(r"\d+\.\d+\s", " ".join(current), maxsplit=1)
                    current = []
                current.append(line)
            else:
                current.append(line)
            candidate = " ".join(current)
            match = re.match(r"^\d+\s+(.+?)\s+\d+\.\d+\s+(.+)$", candidate)
            if match:
                pairs.append((normalize_space(match.group(1)), normalize_space(match.group(2))))
                current = []
        return pairs

    def _extract_photo_numbers(self, text: str) -> list[int]:
        return [int(match) for match in re.findall(r"Photo\s+(\d+)", text, flags=re.IGNORECASE)]

    def _extract_thermal_observations(
        self, pages: list[str], source_file: str, images: list[EvidenceImage], area_order: list[str]
    ) -> tuple[list[Observation], list[SourceRef]]:
        observations: list[Observation] = []
        source_refs: list[SourceRef] = []
        area_cycle = area_order or ["Hall", "Bedroom", "Kitchen", "Master Bedroom", "Parking Area", "Common Bathroom"]
        for page_index, text in enumerate(pages, start=1):
            hotspot = self._extract_float(text, r"Hot spot\s*:\s*([0-9.]+)\s*C")
            coldspot = self._extract_float(text, r"Cold spot\s*:\s*([0-9.]+)\s*C")
            image_name_match = re.search(r"Thermal image\s*:\s*([A-Z0-9_.]+)", text, re.IGNORECASE)
            date_match = re.search(r"(\d{2}/\d{2}/\d{2})", text)
            reading = ThermalReading(
                hotspot_c=hotspot,
                coldspot_c=coldspot,
                captured_date=date_match.group(1) if date_match else None,
                image_name=image_name_match.group(1) if image_name_match else None,
            )
            area = area_cycle[(page_index - 1) % len(area_cycle)]
            description = f"Thermal scan recorded hotspot {hotspot if hotspot is not None else 'Not Available'} C and cold spot {coldspot if coldspot is not None else 'Not Available'} C."
            image_ids = [image.id for image in images if image.page == page_index]
            ref = SourceRef(source_file=source_file, pages=[page_index], text_excerpt=take_excerpt([text]))
            observations.append(
                Observation(
                    id=f"thermal-{page_index}",
                    area=area,
                    side="thermal",
                    issue_type="thermal anomaly",
                    description=description,
                    source_file=source_file,
                    source_pages=[page_index],
                    evidence_image_ids=image_ids,
                    thermal_readings=reading,
                    confidence=0.45,
                    probable_cause_hint="Temperature variation may support moisture-related investigation.",
                    supporting_refs=[ref],
                )
            )
            source_refs.append(ref)
        return observations, source_refs

    def _ordered_area_names(self, observations: list[Observation]) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for observation in observations:
            key = observation.area.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            ordered.append(observation.area)
        return ordered

    def _extract_float(self, text: str, pattern: str) -> float | None:
        match = re.search(pattern, text, re.IGNORECASE)
        if not match:
            return None
        try:
            return float(match.group(1))
        except ValueError:
            return None

    def _collect_missing(
        self, metadata: PropertyMetadata, inspection_observations: list[Observation], thermal_observations: list[Observation]
    ) -> list[MissingInfo]:
        missing: list[MissingInfo] = []
        for field_name in ["customer_name", "address", "property_age_years"]:
            if not getattr(metadata, field_name):
                missing.append(
                    MissingInfo(
                        field=field_name,
                        reason="Not clearly available in the inspection document.",
                        source_checked=["Sample Report.pdf"],
                    )
                )
        if not inspection_observations:
            missing.append(
                MissingInfo(
                    field="inspection observations",
                    reason="No impacted area observations were extracted.",
                    source_checked=["Sample Report.pdf"],
                )
            )
        if not thermal_observations:
            missing.append(
                MissingInfo(
                    field="thermal observations",
                    reason="No thermal pages were extracted.",
                    source_checked=["Thermal Images.pdf"],
                )
            )
        return missing

    def _derive_area(self, description: str) -> str:
        lowered = description.lower()
        mapping = [
            "hall",
            "bedroom",
            "master bedroom",
            "kitchen",
            "parking area",
            "common bathroom",
            "bathroom",
            "external wall",
        ]
        for item in mapping:
            if item in lowered:
                return item.title()
        words = description.split()
        return " ".join(words[:3]).title() if words else "Unknown Area"

    def _infer_issue_type(self, description: str) -> str:
        lowered = description.lower()
        for keyword in ["dampness", "seepage", "leakage", "hollowness", "crack", "efflorescence", "plumbing"]:
            if keyword in lowered:
                return keyword
        return "observation"

    def _infer_cause_hint(self, description: str) -> str:
        lowered = description.lower()
        if "tile" in lowered or "joint" in lowered:
            return "Likely related to open tile joints or waterproofing weakness."
        if "external wall" in lowered or "crack" in lowered:
            return "Likely related to cracking or water ingress through the exterior surface."
        if "plumbing" in lowered:
            return "Likely related to plumbing leakage."
        if "dampness" in lowered or "seepage" in lowered:
            return "Likely related to moisture ingress."
        return "Not Available"

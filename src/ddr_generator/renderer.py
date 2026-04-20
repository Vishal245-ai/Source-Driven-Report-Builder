from __future__ import annotations

import html
from pathlib import Path

from pdf2image import convert_from_path
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Image as RLImage,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .models import DDRReport, EvidenceBundle


PAGE_WIDTH, PAGE_HEIGHT = A4


class TemplateCanvas(canvas.Canvas):
    def __init__(self, *args, header_image: str | None = None, logo_image: str | None = None, header_title: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []
        self.header_image = header_image
        self.logo_image = logo_image
        self.header_title = header_title

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        page_count = len(self._saved_page_states)
        for page_number, state in enumerate(self._saved_page_states, start=1):
            self.__dict__.update(state)
            if page_number >= 2:
                self._draw_standard_header_footer(page_number)
            self._draw_page_number(page_number)
            super().showPage()
        super().save()

    def _draw_standard_header_footer(self, page_number: int):
        if self.header_image and Path(self.header_image).exists():
            self.drawImage(self.header_image, 20, PAGE_HEIGHT - 90, width=555, height=76, preserveAspectRatio=True, mask="auto")
        if self.logo_image and Path(self.logo_image).exists():
            self.drawImage(self.logo_image, PAGE_WIDTH - 56, PAGE_HEIGHT - 72, width=22, height=18, preserveAspectRatio=True, mask="auto")
        self.setFillColor(colors.white)
        self.rect(86, PAGE_HEIGHT - 66, 360, 18, fill=1, stroke=0)
        self.setFillColor(colors.HexColor("#24313a"))
        self.setFont("Helvetica", 9)
        self.drawString(92, PAGE_HEIGHT - 60, self.header_title[:90])

        self.setFillColor(colors.white)
        self.rect(20, 18, 555, 18, fill=1, stroke=0)
        if self.logo_image and Path(self.logo_image).exists():
            self.drawImage(self.logo_image, 22, 18, width=24, height=20, preserveAspectRatio=True, mask="auto")
        self.setFillColor(colors.HexColor("#24313a"))
        self.setFont("Helvetica", 8.5)
        self.drawString(50, 24, "www.urbaroof.in . UrbanRoof Private Limited")

    def _draw_page_number(self, page_number: int):
        self.setFont("Helvetica", 8.5)
        self.setFillColor(colors.HexColor("#24313a"))
        self.drawRightString(PAGE_WIDTH - 30, 24, f"Page{page_number}")


class ReportRenderer:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir
        self.root_dir = output_dir.parent
        self.template_dir = self.root_dir / "template_assets"
        self.cover_bg = self.root_dir / "template-page-1.png"
        self.header_image = self.template_dir / "p3-1.jpg"
        self.logo_image = self.template_dir / "p3-2.jpg"
        self._ensure_template_assets()

    def render(self, bundle: EvidenceBundle, report: DDRReport) -> tuple[Path, Path]:
        html_path = self.output_dir / "report.html"
        pdf_path = self.output_dir / "report.pdf"
        html_path.write_text(self._build_html(bundle, report), encoding="utf-8")
        self._build_pdf(bundle, report, pdf_path)
        return html_path, pdf_path

    def _build_html(self, bundle: EvidenceBundle, report: DDRReport) -> str:
        image_map = {image.id: image for image in bundle.images}
        area_sections = []
        for section in report.area_wise_observations:
            image_html = []
            for image_id in section.image_ids:
                image = image_map.get(image_id)
                if not image:
                    continue
                rel_path = Path(image.path).relative_to(self.output_dir)
                image_html.append(
                    f'<figure><img src="{html.escape(rel_path.as_posix())}" alt="{html.escape(section.area_name)}">'
                    f"<figcaption>{html.escape(image.caption or image.id)}</figcaption></figure>"
                )
            if not image_html:
                image_html.append("<p class='missing'>Image Not Available.</p>")
            area_sections.append(
                f"""
                <section class="area-card">
                  <h3>{html.escape(section.area_name)}</h3>
                  <p><strong>Observation:</strong> {html.escape(section.merged_finding)}</p>
                  <p><strong>Evidence:</strong> {html.escape(section.evidence_summary)}</p>
                  <p><strong>Probable Root Cause:</strong> {html.escape(section.probable_cause)}</p>
                  <p><strong>Severity:</strong> {html.escape(section.severity.level)} - {html.escape(section.severity.reasoning)}</p>
                  <p><strong>Recommended Action:</strong> {html.escape(section.recommended_action)}</p>
                  <div class="image-grid">{''.join(image_html)}</div>
                </section>
                """
            )

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>DDR Report</title>
  <style>
    body {{ font-family: Georgia, serif; background: #f4efe7; color: #1e2932; padding: 28px; }}
    .shell {{ max-width: 1100px; margin: 0 auto; }}
    .card, .area-card {{ background: #fffdf9; border: 1px solid #dbcfc1; border-radius: 16px; padding: 20px; margin: 18px 0; }}
    .image-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }}
    img {{ width: 100%; border-radius: 10px; }}
    figure {{ margin: 0; }}
    .missing {{ font-style: italic; color: #8a4d38; }}
  </style>
</head>
<body>
  <div class="shell">
    <div class="card">
      <h1>Detailed Diagnostic Report</h1>
      <p><strong>Prepared For:</strong> {html.escape(self._prepared_for(bundle))}</p>
      <p><strong>Inspection Date:</strong> {html.escape(bundle.property_metadata.inspection_date_time or 'Not Available')}</p>
    </div>
    <div class="card"><h2>Property Issue Summary</h2><p>{html.escape(report.property_issue_summary.text)}</p></div>
    <div class="card"><h2>Area-wise Observations</h2>{''.join(area_sections)}</div>
  </div>
</body>
</html>"""

    def _build_pdf(self, bundle: EvidenceBundle, report: DDRReport, pdf_path: Path) -> None:
        styles = getSampleStyleSheet()
        section = ParagraphStyle("Section", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=colors.HexColor("#2e2e2e"), spaceBefore=4, spaceAfter=6)
        subsection = ParagraphStyle("Subsection", parent=styles["Heading3"], fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=colors.HexColor("#2e2e2e"), spaceBefore=6, spaceAfter=4)
        body = ParagraphStyle("Body", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.3, leading=13.3, textColor=colors.HexColor("#2e2e2e"), spaceAfter=4)
        small = ParagraphStyle("Small", parent=body, fontSize=8, leading=10.5, textColor=colors.HexColor("#555555"))
        table_text = ParagraphStyle("TableText", parent=body, fontSize=9, leading=12.5, spaceAfter=2)

        header_title = self._header_title(bundle)
        doc = SimpleDocTemplate(
            str(pdf_path),
            pagesize=A4,
            rightMargin=40,
            leftMargin=40,
            topMargin=102,
            bottomMargin=42,
        )

        story = []
        story.extend(self._cover_story(bundle, body))
        story.append(PageBreak())
        story.extend(self._disclaimer_story(body))
        story.append(PageBreak())
        story.extend(self._toc_story(body))
        story.append(PageBreak())
        story.extend(self._image_index_story(report, body))
        story.append(PageBreak())
        story.extend(self._general_information_story(bundle, section, subsection, body))
        story.append(PageBreak())
        observation_story, observation_displayed = self._observations_story(bundle, report, section, subsection, body, small, table_text)
        story.extend(observation_story)
        story.append(PageBreak())
        story.extend(self._analysis_story(report, section, subsection, body, table_text))
        story.append(PageBreak())
        reference_story, displayed_image_ids = self._reference_story(bundle, report, section, subsection, body, small, table_text)
        story.extend(reference_story)
        story.append(PageBreak())
        all_displayed = displayed_image_ids.union(observation_displayed)
        story.extend(self._unmatched_appendix_story(bundle, all_displayed, section, subsection, body, small, table_text))
        story.append(PageBreak())
        story.extend(self._limitations_story(section, body))

        doc.build(
            story,
            onFirstPage=lambda c, d: self._draw_cover_page(c, bundle),
            onLaterPages=lambda c, d: None,
            canvasmaker=lambda *args, **kwargs: TemplateCanvas(
                *args,
                header_image=str(self.header_image),
                logo_image=str(self.logo_image),
                header_title=header_title,
                **kwargs,
            ),
        )

    def _draw_cover_page(self, canvas_obj: canvas.Canvas, bundle: EvidenceBundle):
        if self.cover_bg.exists():
            canvas_obj.drawImage(str(self.cover_bg), 0, 0, width=PAGE_WIDTH, height=PAGE_HEIGHT, preserveAspectRatio=False, mask="auto")
        canvas_obj.setFillColor(colors.white)
        canvas_obj.rect(150, 560, 305, 165, fill=1, stroke=0)
        canvas_obj.setFillColor(colors.HexColor("#2f3133"))
        canvas_obj.setFont("Helvetica", 11)
        canvas_obj.drawString(160, 700, "Report ID-")
        canvas_obj.drawString(160, 680, bundle.property_metadata.inspection_date_time or "Not Available")
        canvas_obj.drawString(160, 650, "Inspected & Prepared By:")
        canvas_obj.drawString(160, 632, bundle.property_metadata.inspected_by or "Not Available")
        canvas_obj.drawString(160, 604, "Prepared For:")
        text_obj = canvas_obj.beginText(160, 586)
        text_obj.setFont("Helvetica", 11)
        for line in self._prepared_for(bundle).split("\n"):
            text_obj.textLine(line)
        canvas_obj.drawText(text_obj)

    def _cover_story(self, bundle: EvidenceBundle, body):
        return [Spacer(1, 9.2 * inch)]

    def _disclaimer_story(self, body):
        text = (
            "Data and Information Disclaimer<br/><br/>"
            "This property inspection is not an exhaustive inspection of the structure, systems, or components; "
            "the inspection may not reveal all deficiencies. The report below is derived from the provided inspection "
            "and thermal documents and is intended to organize the findings into a client-ready diagnostic format. "
            "Where the documents did not provide enough clarity, the report marks the item as Not Available instead of "
            "inventing facts. Thermal references are supportive in nature and should be read together with the visual "
            "inspection evidence."
        )
        return [Paragraph(text, body)]

    def _toc_story(self, body):
        lines = [
            "Table of Content",
            "SECTION 1 INTRODUCTION ........................................................................................................ 6",
            "1.1 BACKGROUND: ................................................................................................................................. 6",
            "1.2 OBJECTIVE OF THE HEALTH ASSESSMENT ............................................................................. 6",
            "1.3 SCOPE OF WORK: ............................................................................................................................. 6",
            "1.4 TOOLS USED DURING VISUAL INSPECTION ............................................................................ 7",
            "SECTION 2 GENERAL INFORMATION ....................................................................................... 8",
            "2.1 CLIENT & INSPECTION DETAILS ................................................................................................. 8",
            "2.2 DESCRIPTION OF SITE ................................................................................................................... 9",
            "SECTION 3 VISUAL OBSERVATION AND READINGS .......................................................... 10",
            "3.1 SOURCES OF LEAKAGE EXACT POSITION OR UNIT NO: .................................................... 10",
            "3.1.1 SUMMARY ..................................................................................................................................... 10",
            "SECTION 4 ANALYSIS & SUGGESTIONS ................................................................................. 25",
            "SECTION 5 THERMAL REFERENCES AND IMAGE INDEX ..................................................... 27",
            "SECTION 6 LIMITATION AND PRECAUTION NOTE ............................................................ 37",
        ]
        return [Paragraph("<br/>".join(lines), body)]

    def _image_index_story(self, report: DDRReport, body):
        lines = ["Images"]
        image_no = 1
        for area in report.area_wise_observations:
            if not area.image_ids:
                lines.append(f"IMAGE {image_no}: Image Not Available for {area.area_name} ................................................................ {26 + image_no}")
                image_no += 1
                continue
            for image_id in area.image_ids[:6]:
                label = f"{area.area_name} ({image_id})"
                lines.append(f"IMAGE {image_no}: {label} ................................................................................................ {26 + image_no}")
                image_no += 1
        return [Paragraph("<br/>".join(lines), body)]

    def _general_information_story(self, bundle: EvidenceBundle, section, subsection, body):
        label_style = ParagraphStyle("Label", parent=body, fontName="Helvetica-Bold", fontSize=9.2, leading=12)
        rows = [
            [Paragraph("Site Address:", label_style), Paragraph(bundle.property_metadata.address or "Not Available", body)],
            [Paragraph("Type of structure:", label_style), Paragraph(bundle.property_metadata.property_type or "Flat", body)],
            [Paragraph("Floors:", label_style), Paragraph(bundle.property_metadata.floors or "Not Available", body)],
            [Paragraph("Age Building (years):", label_style), Paragraph(bundle.property_metadata.property_age_years or "Not Available", body)],
            [Paragraph("Previous Structure Audit Done:", label_style), Paragraph(bundle.property_metadata.previous_structural_audit_done or "Not Available", body)],
            [Paragraph("Previous Repairs:", label_style), Paragraph(bundle.property_metadata.previous_repair_work_done or "Not Available", body)],
        ]
        table = Table(rows, colWidths=[2.2 * inch, 4.0 * inch])
        table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                    ("PADDING", (0, 0), (-1, -1), 6),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ]
            )
        )
        return [
            Paragraph("SECTION 2 GENERAL INFORMATION", section),
            Paragraph("2.1 CLIENT & INSPECTION DETAILS", subsection),
            Paragraph(f"Inspection Date and Time: {bundle.property_metadata.inspection_date_time or 'Not Available'}", body),
            Paragraph(f"Inspected By: {bundle.property_metadata.inspected_by or 'Not Available'}", body),
            Paragraph("2.2 DESCRIPTION OF SITE", subsection),
            table,
            Spacer(1, 0.1 * inch),
            Paragraph(f"Impacted Areas/Rooms: {', '.join(bundle.property_metadata.impacted_areas) or 'Not Available'}", body),
        ]

    def _observations_story(self, bundle: EvidenceBundle, report: DDRReport, section, subsection, body, small, table_text):
        image_map = {image.id: image for image in bundle.images}
        displayed_ids: set[str] = set()
        story = [
            Paragraph("SECTION 3 VISUAL OBSERVATION AND READINGS", section),
            Paragraph("3.1 SOURCES OF LEAKAGE EXACT POSITION OR UNIT NO:", subsection),
            Paragraph("3.1.1 SUMMARY", subsection),
            Paragraph(report.property_issue_summary.text, body),
        ]
        for idx, area in enumerate(report.area_wise_observations, start=2):
            story.append(Paragraph(f"3.{idx} {area.area_name.upper()}", subsection))
            base_context = (
                f"<b>Observation:</b> {self._compact_text(area.merged_finding, 520)}<br/>"
                f"<b>Evidence:</b> {self._compact_text(area.evidence_summary, 360)}<br/>"
                f"<b>Probable Root Cause:</b> {self._compact_text(area.probable_cause, 300)}<br/>"
                f"<b>Severity:</b> {area.severity.level} - {self._compact_text(area.severity.reasoning, 220)}<br/>"
                f"<b>Recommended Action:</b> {self._compact_text(area.recommended_action, 260)}"
            )
            valid_images = [image_id for image_id in area.image_ids[:6] if image_id in image_map and Path(image_map[image_id].path).exists()]
            if not valid_images:
                valid_images = []

            rows = []
            if valid_images:
                first_id = valid_images[0]
                first_image = image_map[first_id]
                rows.append(
                    [
                        Paragraph(base_context, table_text),
                        [RLImage(first_image.path, width=2.3 * inch, height=1.7 * inch), Paragraph(first_image.caption or first_id, small)],
                    ]
                )
                displayed_ids.add(first_id)
                for cont_idx, image_id in enumerate(valid_images[1:], start=2):
                    image = image_map[image_id]
                    rows.append(
                        [
                            Paragraph(f"<b>{area.area_name} - Image {cont_idx} Context:</b> Same observation block.", table_text),
                            [RLImage(image.path, width=2.3 * inch, height=1.7 * inch), Paragraph(image.caption or image_id, small)],
                        ]
                    )
                    displayed_ids.add(image_id)
            else:
                rows.append([Paragraph(base_context, table_text), Paragraph("Image Not Available.", small)])

            area_table = Table(rows, colWidths=[3.85 * inch, 2.35 * inch], repeatRows=0)
            area_table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#7e7e7e")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("PADDING", (0, 0), (-1, -1), 6),
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fcfcfc")),
                    ]
                )
            )
            story.append(area_table)
            story.append(Spacer(1, 0.1 * inch))
        return story, displayed_ids

    def _analysis_story(self, report: DDRReport, section, subsection, body, table_text):
        rows = [["Point No", "Impacted area / finding", "Severity", "Recommended action"]]
        for idx, area in enumerate(report.area_wise_observations, start=1):
            rows.append(
                [
                    Paragraph(str(idx), table_text),
                    Paragraph(area.area_name, table_text),
                    Paragraph(area.severity.level, table_text),
                    Paragraph(area.recommended_action, table_text),
                ]
            )
        table = Table(rows, colWidths=[0.7 * inch, 2.3 * inch, 0.9 * inch, 2.5 * inch], repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f0f0f0")),
                    ("PADDING", (0, 0), (-1, -1), 5),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (0, 0), (0, -1), "CENTER"),
                ]
            )
        )
        return [
            Paragraph("SECTION 4 ANALYSIS & SUGGESTIONS", section),
            Paragraph("4.1 ACTIONS REQUIRED & SUGGESTED THERAPIES", subsection),
            Paragraph(report.recommended_actions.text, body),
            Paragraph("4.2 FURTHER POSSIBILITIES DUE TO DELAYED ACTION", subsection),
            Paragraph(report.severity_assessment.text, body),
            Paragraph("4.3 SUMMARY TABLE", subsection),
            table,
            Paragraph("4.4 PROBABLE ROOT CAUSE", subsection),
            Paragraph(report.probable_root_cause.text, body),
            Paragraph("4.5 ADDITIONAL NOTES / MISSING INFORMATION", subsection),
            Paragraph(report.additional_notes.text + " " + report.missing_or_unclear_information.text, body),
        ]

    def _reference_story(self, bundle: EvidenceBundle, report: DDRReport, section, subsection, body, small, table_text):
        story = [Paragraph("SECTION 5 THERMAL REFERENCES AND IMAGE INDEX", section)]
        image_map = {image.id: image for image in bundle.images}
        displayed_image_ids: set[str] = set()
        for index, area in enumerate(report.area_wise_observations, start=1):
            story.append(Paragraph(f"IMAGE {index}: {area.area_name.upper()}", subsection))
            source_text = "; ".join(f"{ref.source_file} (pages {', '.join(str(p) for p in ref.pages)})" for ref in area.evidence_refs[:4]) or "Not Available"
            valid_images = []
            for image_id in area.image_ids[:8]:
                image = image_map.get(image_id)
                if not image or not Path(image.path).exists():
                    continue
                valid_images.append(image_id)
            rows = []
            if valid_images:
                first_id = valid_images[0]
                first_image = image_map[first_id]
                rows.append(
                    [
                        Paragraph(f"{self._compact_text(area.merged_finding, 520)}<br/><b>Source:</b> {self._compact_text(source_text, 360)}", table_text),
                        [RLImage(first_image.path, width=2.3 * inch, height=1.7 * inch), Paragraph(first_image.caption or first_id, small)],
                    ]
                )
                displayed_image_ids.add(first_id)
                for cont_idx, image_id in enumerate(valid_images[1:], start=2):
                    image = image_map[image_id]
                    rows.append(
                        [
                            Paragraph(f"Additional reference image {cont_idx} for {area.area_name}.", table_text),
                            [RLImage(image.path, width=2.3 * inch, height=1.7 * inch), Paragraph(image.caption or image_id, small)],
                        ]
                    )
                    displayed_image_ids.add(image_id)
            else:
                rows.append([Paragraph(f"{self._compact_text(area.merged_finding, 520)}<br/><b>Source:</b> {self._compact_text(source_text, 360)}", table_text), Paragraph("Image Not Available.", small)])

            ref_table = Table(rows, colWidths=[3.85 * inch, 2.35 * inch], repeatRows=0)
            ref_table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#7e7e7e")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("PADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(ref_table)
            story.append(Spacer(1, 0.12 * inch))
        return story, displayed_image_ids

    def _unmatched_appendix_story(self, bundle: EvidenceBundle, displayed_image_ids: set[str], section, subsection, body, small, table_text):
        story = [Paragraph("SECTION 5.9 EVIDENCE APPENDIX (UNMATCHED EXTRACTED IMAGES)", section)]
        unmatched = [image for image in bundle.images if image.id not in displayed_image_ids]
        if not unmatched:
            story.append(Paragraph("No unmatched extracted images.", body))
            return story

        for image in unmatched:
            story.append(Paragraph(f"{image.id} - {image.source_file} page {image.page}", subsection))
            linked = ", ".join(image.linked_observation_ids) if image.linked_observation_ids else "Not mapped to any area section."
            left = [
                Paragraph(self._compact_text(image.caption or "Extracted image", 220), table_text),
                Paragraph(f"Linked observations: {self._compact_text(linked, 220)}", table_text),
            ]
            right = [Paragraph("Image Not Available.", small)]
            if Path(image.path).exists():
                right = [RLImage(image.path, width=2.3 * inch, height=1.7 * inch)]
            appendix_table = Table([[left, right]], colWidths=[3.85 * inch, 2.35 * inch])
            appendix_table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#7e7e7e")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("PADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(appendix_table)
            story.append(Spacer(1, 0.1 * inch))
        return story

    def _compact_text(self, text: str, limit: int) -> str:
        clean = " ".join((text or "").split())
        if len(clean) <= limit:
            return clean
        return clean[: limit - 3] + "..."

    def _limitations_story(self, section, body):
        return [
            Paragraph("SECTION 6 LIMITATION AND PRECAUTION NOTE", section),
            Paragraph(
                "This output is based only on the provided inspection and thermal documents. It is intended as a structured "
                "diagnostic report and should be reviewed together with the underlying evidence. Missing or conflicting "
                "details are explicitly called out where the source documents did not provide enough clarity.",
                body,
            ),
        ]

    def _prepared_for(self, bundle: EvidenceBundle) -> str:
        address = bundle.property_metadata.address or "Address Not Available"
        return address.replace(", ", ",\n")

    def _header_title(self, bundle: EvidenceBundle) -> str:
        prepared_for = self._prepared_for(bundle).replace("\n", ", ")
        return f"I R -, Detailed Diagnosis Report of {prepared_for}"

    def _ensure_template_assets(self) -> None:
        main_ddr = self.root_dir / "Main DDR.pdf"
        if not main_ddr.exists():
            return
        self.template_dir.mkdir(exist_ok=True)
        if not self.cover_bg.exists():
            page = convert_from_path(str(main_ddr), first_page=1, last_page=1, dpi=120)[0]
            page.save(self.cover_bg)
        if not self.header_image.exists() or not self.logo_image.exists():
            reader = PdfReader(str(main_ddr))
            page = reader.pages[2]
            images = list(page.images)
            if images and not self.header_image.exists():
                (self.template_dir / "p3-1.jpg").write_bytes(images[0].data)
            if len(images) > 1 and not self.logo_image.exists():
                (self.template_dir / "p3-2.jpg").write_bytes(images[1].data)

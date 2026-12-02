"""PDF report generation for the Evidence Generator project.

This module consumes the dictionaries produced by the existing analysis code.
It does not decide whether an image is authentic or manipulated.

Dependencies: Pillow, NumPy, ReportLab.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from xml.sax.saxutils import escape

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


NAVY = colors.HexColor("#17324D")
BLUE = colors.HexColor("#28658A")
PALE = colors.HexColor("#EAF1F6")
GREY = colors.HexColor("#5B6570")
LIGHT_GREY = colors.HexColor("#F3F5F7")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_value(value: Any) -> str:
    """Convert metadata values to safe, readable text for the PDF."""
    if isinstance(value, bytes):
        return value.hex() if len(value) <= 64 else f"{value[:64].hex()}... ({len(value)} bytes)"
    if isinstance(value, (dict, list, tuple)):
        try:
            return json.dumps(value, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            return str(value)
    return str(value)


def _p(value: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(_safe_value(value)).replace("\n", "<br/>"), style)


def _section(title: str, styles: dict) -> Paragraph:
    return Paragraph(escape(title), styles["section"])


def _make_ela_image(source: Path, destination: Path, quality: int = 90) -> bool:
    try:
        with Image.open(source) as original:
            rgb = original.convert("RGB")
            from io import BytesIO
            buffer = BytesIO()
            rgb.save(buffer, format="JPEG", quality=quality)
            buffer.seek(0)
            recompressed = Image.open(buffer).convert("RGB")
            diff = ImageChops.difference(rgb, recompressed)
            extrema = diff.getextrema()
            max_diff = max(high for _, high in extrema) or 1
            # Normalize for visibility; this is a visualization, not a threshold test.
            diff = diff.point(lambda value: min(255, int(value * 255 / max_diff)))
            diff.save(destination, format="PNG")
        return True
    except Exception:
        return False


def _make_noise_map(spatial_results: list[dict], destination: Path, block_size: int = 32) -> bool:
    if not spatial_results:
        return False
    try:
        max_x = max(int(item.get("x", 0)) + int(item.get("width", block_size)) for item in spatial_results)
        max_y = max(int(item.get("y", 0)) + int(item.get("height", block_size)) for item in spatial_results)
        if max_x <= 0 or max_y <= 0:
            return False
        canvas = Image.new("RGB", (max_x, max_y), "white")
        draw = ImageDraw.Draw(canvas)
        values = [float(item.get("noise_standard_deviation", 0.0)) for item in spatial_results]
        low, high = min(values), max(values)
        spread = high - low
        for item, value in zip(spatial_results, values):
            intensity = 0 if spread == 0 else int(255 * (value - low) / spread)
            # A neutral grayscale heat map avoids implying a forensic verdict.
            shade = 255 - intensity
            x, y = int(item.get("x", 0)), int(item.get("y", 0))
            w, h = int(item.get("width", block_size)), int(item.get("height", block_size))
            draw.rectangle((x, y, x + w - 1, y + h - 1), fill=(shade, shade, shade))
        canvas.save(destination, format="PNG")
        return True
    except Exception:
        return False


def _fit_image(path: Path, max_width: float, max_height: float) -> RLImage:
    img = RLImage(str(path))
    scale = min(max_width / img.imageWidth, max_height / img.imageHeight, 1.0)
    img.drawWidth = img.imageWidth * scale
    img.drawHeight = img.imageHeight * scale
    return img


def _table(rows: list[list[Any]], widths: list[float] | None = None, header: bool = False) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D6DDE3")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if header:
        commands += [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
    else:
        commands += [("BACKGROUND", (0, 0), (0, -1), PALE)]
    table.setStyle(TableStyle(commands))
    return table


def generate_pdf_report(
    evidence: dict,
    forensic: dict,
    findings: list[dict],
    output_path: str | os.PathLike,
    case_details: dict | None = None,
    custody_events: Iterable[dict] | None = None,
) -> dict:
    """Generate a standalone PDF report and a SHA-256 sidecar for that PDF.

    Args:
        evidence: output from analyze_image().
        forensic: output from forensic_analysis().
        findings: output from generate_findings().
        output_path: destination PDF path.
        case_details: optional fields such as case_number, investigator, organization.
        custody_events: optional list of handling events supplied by the calling app.

    Returns a dictionary containing the PDF path, PDF hash, and source-integrity check.
    """
    case_details = case_details or {}
    output = Path(output_path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    source = Path(evidence.get("filename", "")).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"Original evidence file is not available: {source}")

    report_created = _utc_now()
    original_hash_now = _sha256(source)
    expected_hash = str(evidence.get("sha256", ""))
    source_integrity_ok = bool(expected_hash) and original_hash_now.lower() == expected_hash.lower()

    styles_base = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle("ReportTitle", parent=styles_base["Title"], fontName="Helvetica-Bold", fontSize=19, leading=23, textColor=NAVY, alignment=TA_CENTER, spaceAfter=5),
        "subtitle": ParagraphStyle("ReportSubtitle", parent=styles_base["Normal"], fontSize=9, leading=12, textColor=GREY, alignment=TA_CENTER, spaceAfter=14),
        "section": ParagraphStyle("SectionHeading", parent=styles_base["Heading2"], fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=NAVY, spaceBefore=12, spaceAfter=6, keepWithNext=True),
        "body": ParagraphStyle("BodyTextCustom", parent=styles_base["BodyText"], fontSize=8.5, leading=12, spaceAfter=4),
        "small": ParagraphStyle("SmallTextCustom", parent=styles_base["BodyText"], fontSize=7.2, leading=9, textColor=GREY),
        "cell": ParagraphStyle("CellText", parent=styles_base["BodyText"], fontSize=7.5, leading=10, wordWrap="CJK"),
        "cell_bold": ParagraphStyle("CellBold", parent=styles_base["BodyText"], fontName="Helvetica-Bold", fontSize=7.5, leading=10),
    }

    def page_decor(canvas, doc):
        canvas.saveState()
        width, height = A4
        canvas.setStrokeColor(colors.HexColor("#D6DDE3"))
        canvas.line(18 * mm, 15 * mm, width - 18 * mm, 15 * mm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(GREY)
        canvas.drawString(18 * mm, 10 * mm, "DIGITAL FORENSIC EXAMINATION REPORT | Evidence Generator")
        canvas.drawRightString(width - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    assets_dir = Path(tempfile.mkdtemp(prefix="evidence_report_assets_"))

    story: list[Any] = [
        Spacer(1, 8 * mm),
        Paragraph("DIGITAL FORENSIC EVIDENCE REPORT", styles["title"]),
        Paragraph("IMAGE METADATA, INTEGRITY AND TECHNICAL ANALYSIS", styles["subtitle"]),
    ]

    evidence_id = evidence.get("analysis_id", "Not recorded")
    header_rows = [
        [_p("Evidence / Analysis ID", styles["cell_bold"]), _p(evidence_id, styles["cell"])],
        [_p("Case / Reference Number", styles["cell_bold"]), _p(case_details.get("case_number", "Not provided"), styles["cell"])],
        [_p("Submitting Person / Analyst", styles["cell_bold"]), _p(case_details.get("investigator", "Not provided"), styles["cell"])],
        [_p("Organization", styles["cell_bold"]), _p(case_details.get("organization", "Not provided"), styles["cell"])],
        [_p("Report Generated (UTC)", styles["cell_bold"]), _p(report_created, styles["cell"])],
        [_p("Analysis Timestamp (as recorded)", styles["cell_bold"]), _p(evidence.get("analysis_time", "Not recorded"), styles["cell"])],
    ]
    story += [_section("1. Report and case identification", styles), _table(header_rows, [53 * mm, 119 * mm]), Spacer(1, 4)]

    story.append(_section("2. Evidence item description", styles))
    width, height = evidence.get("image_size", ("Unknown", "Unknown"))
    file_rows = [
        [_p("Original filename", styles["cell_bold"]), _p(source.name, styles["cell"])],
        [_p("File format", styles["cell_bold"]), _p(evidence.get("image_format", "Unknown"), styles["cell"])],
        [_p("Image dimensions", styles["cell_bold"]), _p(f"{width} x {height} pixels", styles["cell"])],
        [_p("Image mode", styles["cell_bold"]), _p(evidence.get("image_mode", "Unknown"), styles["cell"])],
        [_p("File size", styles["cell_bold"]), _p(f"{int(evidence.get('file_size_bytes', source.stat().st_size)):,} bytes", styles["cell"])],
    ]
    story.append(_table(file_rows, [53 * mm, 119 * mm]))
    try:
        with Image.open(source) as im:
            preview = im.copy()
            preview.thumbnail((1200, 800))
            preview_path = assets_dir / "evidence_preview.png"
            preview.convert("RGB").save(preview_path, "PNG")
        story += [Spacer(1, 6), _fit_image(preview_path, 150 * mm, 85 * mm), Paragraph("Preview of the supplied image. The original evidence file is not embedded as a substitute for retaining the source file.", styles["small"])]
    except Exception as exc:
        story.append(Paragraph(f"Image preview could not be rendered: {escape(str(exc))}", styles["small"]))

    story.append(_section("3. File integrity verification", styles))
    integrity_text = "MATCH — the current source file SHA-256 matches the hash recorded during analysis." if source_integrity_ok else "DOES NOT MATCH / NOT VERIFIED — the current source file hash does not match the recorded hash, or no recorded hash was available. Investigate before relying on this report."
    integrity_rows = [
        [_p("Recorded source SHA-256", styles["cell_bold"]), _p(expected_hash or "Not available", styles["cell"])],
        [_p("Recalculated source SHA-256", styles["cell_bold"]), _p(original_hash_now, styles["cell"])],
        [_p("Integrity check", styles["cell_bold"]), _p(integrity_text, styles["cell"])],
    ]
    story.append(_table(integrity_rows, [53 * mm, 119 * mm]))
    story.append(Paragraph("A matching hash supports that the file examined at report-generation time is byte-for-byte consistent with the file hashed during the earlier analysis step. It does not, by itself, establish who created the file, when it was originally created, or whether it was altered before acquisition.", styles["body"]))

    story.append(_section("4. Metadata examination", styles))
    exif = evidence.get("exif") or {}
    info = evidence.get("image_info") or {}
    story.append(Paragraph(f"EXIF metadata entries found: {len(exif)}. Embedded image-info entries found: {len(info)}.", styles["body"]))
    metadata_rows = [[_p("Metadata field", styles["cell_bold"]), _p("Recorded value", styles["cell_bold"])]]
    for key, value in list(exif.items())[:100]:
        metadata_rows.append([_p(key, styles["cell"]), _p(_safe_value(value)[:1500], styles["cell"])])
    if len(metadata_rows) == 1:
        metadata_rows.append([_p("EXIF", styles["cell"]), _p("No EXIF metadata was available in the analyzed file.", styles["cell"])])
    story.append(_table(metadata_rows, [45 * mm, 127 * mm], header=True))
    if len(exif) > 100:
        story.append(Paragraph(f"Only the first 100 EXIF fields are displayed in this PDF. Full extracted metadata remains available in the companion JSON output. Total EXIF fields: {len(exif)}.", styles["small"]))

    story.append(_section("5. Technical forensic examination", styles))
    noise = forensic.get("noise_analysis", {})
    ela = forensic.get("ela_analysis", {})
    compression_present = evidence.get("quantization_tables_present", False)
    technical_rows = [
        [_p("Examination", styles["cell_bold"]), _p("Result", styles["cell_bold"])],
        [_p("Noise mean", styles["cell"]), _p(noise.get("noise_mean", "Not available"), styles["cell"])],
        [_p("Noise standard deviation", styles["cell"]), _p(noise.get("noise_standard_deviation", "Not available"), styles["cell"])],
        [_p("ELA JPEG quality parameter", styles["cell"]), _p(ela.get("ela_quality", "Not available"), styles["cell"])],
        [_p("ELA maximum difference", styles["cell"]), _p(ela.get("ela_max_difference", "Not available"), styles["cell"])],
        [_p("ELA mean difference", styles["cell"]), _p(ela.get("ela_mean_difference", "Not available"), styles["cell"])],
        [_p("JPEG quantization tables", styles["cell"]), _p("Present" if compression_present else "Not available", styles["cell"])],
    ]
    story.append(_table(technical_rows, [65 * mm, 107 * mm], header=True))

    spatial = forensic.get("spatial_noise_analysis", []) or []
    noise_img = assets_dir / "noise_map.png"
    ela_img = assets_dir / "ela.png"
    visual_parts = []
    if _make_noise_map(spatial, noise_img):
        visual_parts += [Paragraph("Spatial noise variation map (grayscale visualization)", styles["body"]), _fit_image(noise_img, 145 * mm, 75 * mm), Paragraph("Brighter/darker blocks represent relative values within this image and this analysis run. This visualization is not a manipulation detector.", styles["small"]), Spacer(1, 5)]
    if _make_ela_image(source, ela_img, int(ela.get("ela_quality", 90))):
        visual_parts += [Paragraph("Error Level Analysis visualization", styles["body"]), _fit_image(ela_img, 145 * mm, 75 * mm), Paragraph("ELA shows pixel differences after recompression at the stated JPEG quality. Differences can arise from many causes, including normal image content, prior compression and editing. Interpret alongside other evidence.", styles["small"])]
    if visual_parts:
        story.extend(visual_parts)

    story.append(_section("6. Findings and observations", styles))
    if findings:
        for index, finding in enumerate(findings, start=1):
            category = finding.get("category", "Finding")
            title = finding.get("title", "Untitled observation")
            status = finding.get("status", "Not classified")
            explanation = finding.get("explanation", "No explanation supplied.")
            story.append(KeepTogether([
                Paragraph(f"<b>{index}. {escape(str(category))}: {escape(str(title))}</b>  <font color='#5B6570'>[{escape(str(status))}]</font>", styles["body"]),
                Paragraph(escape(str(explanation)), styles["body"]),
            ]))
    else:
        story.append(Paragraph("No automated findings were supplied to the report generator.", styles["body"]))

    story.append(_section("7. Methodology and limitations", styles))
    limitations = [
        "This report documents the outputs of the configured software analysis. It is not a certification of authenticity, authorship, origin, or legal admissibility.",
        "Metadata may be absent, altered, removed, or rewritten by cameras, editing applications, messaging services, and file-conversion workflows.",
        "Noise analysis and Error Level Analysis are heuristic examination techniques. Their outputs are affected by image content, compression history, resizing, format conversion, and other processing.",
        "An anomaly or regional difference is an observation requiring contextual review; it is not proof of tampering. A lack of detected anomalies is not proof that an image is authentic.",
        "The system clock and user-supplied case details are not independently authenticated by this software.",
        "For stronger evidentiary handling, preserve the original file and acquisition device/media, document the acquisition process, restrict access, retain an append-only custody log, and follow the receiving portal's prescribed formats and procedures.",
    ]
    for item in limitations:
        story.append(Paragraph("• " + escape(item), styles["body"]))

    story.append(_section("8. Evidence handling / chain-of-custody record", styles))
    story.append(Paragraph("The events below are application-recorded or supplied by the operator. This report does not independently verify the identity of a person, the physical transfer of evidence, or the completeness of the custody history.", styles["small"]))
    events = list(custody_events or [])
    events += [
        {"timestamp_utc": evidence.get("analysis_time", "Not recorded"), "event": "Analysis timestamp recorded in analysis output", "actor": case_details.get("investigator", "Not provided"), "notes": "Timestamp source and clock accuracy are not independently verified."},
        {"timestamp_utc": report_created, "event": "PDF report generated", "actor": case_details.get("investigator", "Not provided"), "notes": "Generated by Evidence Generator."},
    ]
    custody_rows = [[_p("Timestamp", styles["cell_bold"]), _p("Event", styles["cell_bold"]), _p("Actor", styles["cell_bold"]), _p("Notes", styles["cell_bold"])]]
    for event in events:
        custody_rows.append([
            _p(event.get("timestamp_utc", "Not recorded"), styles["cell"]),
            _p(event.get("event", "Not specified"), styles["cell"]),
            _p(event.get("actor", "Not specified"), styles["cell"]),
            _p(event.get("notes", ""), styles["cell"]),
        ])
    story.append(_table(custody_rows, [34 * mm, 43 * mm, 32 * mm, 63 * mm], header=True))

    story.append(_section("9. Analyst review and declaration", styles))
    story.append(Paragraph("I confirm that the information entered below is accurate to the best of my knowledge and that this report is submitted for review. This declaration is a template and must be completed and signed by the responsible person before submission where required.", styles["body"]))
    declaration_rows = [
        [_p("Analyst / submitting person", styles["cell_bold"]), _p("", styles["cell"])],
        [_p("Designation / organization", styles["cell_bold"]), _p("", styles["cell"])],
        [_p("Signature", styles["cell_bold"]), _p("", styles["cell"])],
        [_p("Date and place", styles["cell_bold"]), _p("", styles["cell"])],
    ]
    story.append(_table(declaration_rows, [53 * mm, 119 * mm]))
    story += [Spacer(1, 8), Paragraph("END OF REPORT", ParagraphStyle("EndReport", parent=styles["body"], alignment=TA_CENTER, textColor=NAVY, fontName="Helvetica-Bold"))]

    doc = SimpleDocTemplate(
        str(output), pagesize=A4,
        rightMargin=19 * mm, leftMargin=19 * mm,
        topMargin=18 * mm, bottomMargin=22 * mm,
        title="Digital Forensic Evidence Report",
        author="Evidence Generator",
        subject=f"Evidence ID {evidence_id}",
    )
    try:
        doc.build(story, onFirstPage=page_decor, onLaterPages=page_decor)
    finally:
        shutil.rmtree(assets_dir, ignore_errors=True)

    pdf_hash = _sha256(output)
    hash_path = output.with_suffix(output.suffix + ".sha256")
    hash_path.write_text(f"{pdf_hash}  {output.name}\n", encoding="utf-8")

    # Recheck source after report generation to detect changes during this run.
    source_hash_after = _sha256(source)
    source_unchanged_during_report = source_hash_after == original_hash_now

    return {
        "pdf_path": str(output),
        "pdf_sha256": pdf_hash,
        "hash_sidecar_path": str(hash_path),
        "source_integrity_matches_analysis": source_integrity_ok,
        "source_unchanged_during_report_generation": source_unchanged_during_report,
        "report_generated_utc": report_created,
    }

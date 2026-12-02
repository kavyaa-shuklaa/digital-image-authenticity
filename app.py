
import os
import json
import hashlib
import numpy as np

from datetime import datetime, timezone
from io import BytesIO

from PIL import Image
from PIL.ExifTags import TAGS
from PIL import ImageFilter, ImageChops

from report_generator import generate_pdf_report


# ============================================================
# CONFIGURATION
# ============================================================

IMAGE_FOLDER = "images"
REPORT_FOLDER = "reports"
OUTPUT_FOLDER = "."

SUPPORTED_FORMATS = (".jpg", ".jpeg", ".png")

CASE_DETAILS = {
    "case_number": "Not provided",
    "investigator": "Not provided",
    "organization": "Not provided"
}


# ============================================================
# UTILITY FUNCTIONS
# ============================================================

def get_current_time():

    return datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    )


def calculate_sha256(filename):

    sha256 = hashlib.sha256()

    with open(filename, "rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):

            sha256.update(chunk)

    return sha256.hexdigest()


def make_json_safe(value):

    if isinstance(value, bytes):

        return value.hex()

    if isinstance(value, dict):

        return {
            str(key): make_json_safe(val)
            for key, val in value.items()
        }

    if isinstance(value, (list, tuple)):

        return [
            make_json_safe(item)
            for item in value
        ]

    if isinstance(value, np.generic):

        return value.item()

    if value is None or isinstance(
        value,
        (str, int, float, bool)
    ):

        return value

    return str(value)


def save_json(filename, data):

    with open(filename, "w", encoding="utf-8") as file:

        json.dump(
            data,
            file,
            indent=4,
            ensure_ascii=False,
            default=str
        )


# ============================================================
# 1. IMAGE METADATA ANALYSIS
# ============================================================

def analyze_image(filename):

    image = Image.open(filename)

    with open(filename, "rb") as file:

        file_data = file.read()

    file_hash = hashlib.sha256(
        file_data
    ).hexdigest()

    curr = datetime.now(timezone.utc)

    analysis_id = (
        "IMG-"
        + curr.strftime("%Y%m%d-%H%M%S")
        + "-"
        + file_hash[:8]
    )

    evidence = {}

    evidence["analysis_id"] = analysis_id

    evidence["analysis_time"] = curr.isoformat(
        timespec="seconds"
    )

    evidence["sha256"] = file_hash

    evidence["filename"] = os.path.abspath(filename)

    evidence["image_format"] = image.format

    evidence["image_size"] = image.size

    evidence["image_mode"] = image.mode

    evidence["file_size_bytes"] = len(file_data)

    width, height = image.size

    evidence["pixel_count"] = width * height

    # EXIF METADATA

    exif = image.getexif()

    exif_data = {}

    for tag_id, value in exif.items():

        tag_name = TAGS.get(
            tag_id,
            str(tag_id)
        )

        exif_data[tag_name] = make_json_safe(value)

    evidence["exif"] = exif_data

    # IMAGE INFORMATION

    image_info = {}

    for key, value in image.info.items():

        image_info[key] = make_json_safe(value)

    evidence["image_info"] = image_info

    # JPEG QUANTIZATION TABLES

    quantization = getattr(
        image,
        "quantization",
        None
    )

    if quantization:

        evidence["quantization_tables_present"] = True

        evidence["quantization_tables"] = {
            str(table_id): list(table)
            for table_id, table in quantization.items()
        }

    else:

        evidence["quantization_tables_present"] = False

        evidence["quantization_tables"] = None

    image.close()

    return evidence


# ============================================================
# 2. NOISE ANALYSIS
# ============================================================

def analyze_noise(filename):

    image = Image.open(filename).convert("L")

    blurred = image.filter(
        ImageFilter.GaussianBlur(radius=1)
    )

    image_array = np.array(
        image,
        dtype=np.float32
    )

    blurred_array = np.array(
        blurred,
        dtype=np.float32
    )

    noise = image_array - blurred_array

    image.close()
    blurred.close()

    return {

        "noise_mean": float(
            np.mean(noise)
        ),

        "noise_standard_deviation": float(
            np.std(noise)
        )

    }


# ============================================================
# 3. SPATIAL NOISE ANALYSIS
# ============================================================

def noise_map(filename, block_size=32):

    image = Image.open(filename).convert("L")

    blurred = image.filter(
        ImageFilter.GaussianBlur(radius=1)
    )

    image_array = np.array(
        image,
        dtype=np.float32
    )

    blurred_array = np.array(
        blurred,
        dtype=np.float32
    )

    noise = image_array - blurred_array

    height, width = noise.shape

    results = []

    for y in range(0, height, block_size):

        for x in range(0, width, block_size):

            block = noise[
                y:min(y + block_size, height),
                x:min(x + block_size, width)
            ]

            results.append({

                "x": x,

                "y": y,

                "width": block.shape[1],

                "height": block.shape[0],

                "noise_standard_deviation": float(
                    np.std(block)
                )

            })

    image.close()
    blurred.close()

    return results


# ============================================================
# 4. ERROR LEVEL ANALYSIS (ELA)
# ============================================================

def ela_analysis(filename, quality=90):

    image = Image.open(filename).convert("RGB")

    buffer = BytesIO()

    image.save(
        buffer,
        format="JPEG",
        quality=quality
    )

    buffer.seek(0)

    compressed = Image.open(buffer)

    difference = ImageChops.difference(
        image,
        compressed
    )

    extrema = difference.getextrema()

    max_difference = max(
        channel_max
        for channel_min, channel_max in extrema
    )

    difference_array = np.array(
        difference,
        dtype=np.float32
    )

    image.close()
    compressed.close()
    difference.close()

    return {

        "ela_quality": quality,

        "ela_max_difference": max_difference,

        "ela_mean_difference": float(
            np.mean(difference_array)
        )

    }


# ============================================================
# 5. COMBINED FORENSIC ANALYSIS
# ============================================================

def forensic_analysis(filename):

    return {

        "noise_analysis": analyze_noise(filename),

        "spatial_noise_analysis": noise_map(filename),

        "ela_analysis": ela_analysis(filename)

    }


# ============================================================
# 6. AUTOMATED FINDINGS GENERATION
# ============================================================

def generate_findings(evidence, forensic):

    findings = []

    # METADATA FINDINGS

    if evidence["exif"]:

        findings.append({

            "category": "Metadata",

            "status": "available",

            "title": "EXIF metadata available",

            "explanation": (
                "The image contains EXIF metadata "
                "that may provide information about "
                "the image's origin or processing history."
            )

        })

    else:

        findings.append({

            "category": "Metadata",

            "status": "limited",

            "title": "No EXIF metadata found",

            "explanation": (
                "No EXIF metadata was available. "
                "This can occur naturally when an image "
                "has been exported, resized, shared or processed."
            )

        })

    # NOISE FINDINGS

    noise_std = forensic[
        "noise_analysis"
    ]["noise_standard_deviation"]

    spatial_noise = forensic[
        "spatial_noise_analysis"
    ]

    noise_values = [

        item["noise_standard_deviation"]

        for item in spatial_noise

    ]

    if noise_values:

        noise_min = min(noise_values)

        noise_max = max(noise_values)

        noise_range = noise_max - noise_min

        if noise_min > 0:

            noise_variation_ratio = (
                noise_max / noise_min
            )

        elif noise_max > 0:

            noise_variation_ratio = float("inf")

        else:

            noise_variation_ratio = 1

        if noise_variation_ratio >= 3:

            noise_status = "review"

            noise_title = (
                "Regional noise variation detected"
            )

            noise_explanation = (
                "Different regions of the image show "
                "substantially different noise characteristics. "
                "This may occur because of localized editing, "
                "recompression, resizing or other processing. "
                "Further examination is recommended."
            )

        else:

            noise_status = "consistent"

            noise_title = (
                "No strong regional noise variation detected"
            )

            noise_explanation = (
                "The measured noise characteristics do not show "
                "a strong regional difference using the current "
                "analysis method."
            )

        findings.append({

            "category": "Noise",

            "status": noise_status,

            "title": noise_title,

            "explanation": noise_explanation,

            "technical_details": {

                "overall_standard_deviation": noise_std,

                "minimum_block_standard_deviation": noise_min,

                "maximum_block_standard_deviation": noise_max,

                "range": noise_range,

                "variation_ratio": (
                    noise_variation_ratio
                    if np.isfinite(noise_variation_ratio)
                    else "Infinity"
                )

            }

        })

    # ELA FINDINGS

    ela = forensic["ela_analysis"]

    findings.append({

        "category": "ELA",

        "status": "review",

        "title": "ELA analysis completed",

        "explanation": (
            "Error Level Analysis was performed to examine "
            "differences produced by JPEG recompression. "
            "ELA results should be interpreted alongside "
            "other forensic findings and are not proof "
            "of manipulation by themselves."
        ),

        "technical_details": {

            "quality": ela["ela_quality"],

            "maximum_difference": ela["ela_max_difference"],

            "mean_difference": ela["ela_mean_difference"]

        }

    })

    # COMPRESSION FINDINGS

    if evidence["quantization_tables_present"]:

        findings.append({

            "category": "Compression",

            "status": "available",

            "title": "JPEG quantization data available",

            "explanation": (
                "JPEG quantization tables were detected "
                "and preserved as part of the technical evidence."
            )

        })

    else:

        findings.append({

            "category": "Compression",

            "status": "not_available",

            "title": "JPEG quantization data unavailable",

            "explanation": (
                "JPEG quantization tables were not available "
                "for this image."
            )

        })

    return findings


# ============================================================
# 7. PRINT ANALYSIS SUMMARY
# ============================================================

def print_analysis_summary(
    evidence,
    forensic,
    findings
):

    width, height = evidence["image_size"]

    file_size_mb = (
        evidence["file_size_bytes"] / (1024 * 1024)
    )

    print("\n" + "=" * 45)

    print("IMAGE ANALYSIS SUMMARY")

    print("=" * 45)

    print("Filename:", os.path.basename(
        evidence["filename"]
    ))

    print("Analysis ID:", evidence["analysis_id"])

    print("SHA-256:", evidence["sha256"])

    print("Format:", evidence["image_format"])

    print("Resolution:", width, "x", height)

    print(
        "File size:",
        round(file_size_mb, 2),
        "MB"
    )

    if evidence["exif"]:

        print("EXIF metadata: Available")

    else:

        print("EXIF metadata: Not available")

    print(
        "Noise standard deviation:",
        round(
            forensic["noise_analysis"][
                "noise_standard_deviation"
            ],
            4
        )
    )

    ela = forensic["ela_analysis"]

    print(
        "ELA mean difference:",
        round(ela["ela_mean_difference"], 4)
    )

    print(
        "JPEG quantization:",
        "Available"
        if evidence["quantization_tables_present"]
        else "Not available"
    )

    print("\nFINDINGS:")

    for finding in findings:

        print(
            finding["category"],
            "-",
            finding["title"],
            "[",
            finding["status"],
            "]"
        )

    print("=" * 45)


# ============================================================
# 8. IMAGE COMPARISON
# ============================================================

def compare_images(evidence1, evidence2):

    comparison = {}

    comparison["sha256_same"] = (
        evidence1["sha256"]
        == evidence2["sha256"]
    )

    comparison["format_same"] = (
        evidence1["image_format"]
        == evidence2["image_format"]
    )

    comparison["size_same"] = (
        evidence1["image_size"]
        == evidence2["image_size"]
    )

    comparison["mode_same"] = (
        evidence1["image_mode"]
        == evidence2["image_mode"]
    )

    comparison["file_size_same"] = (
        evidence1["file_size_bytes"]
        == evidence2["file_size_bytes"]
    )

    comparison["pixel_count_same"] = (
        evidence1["pixel_count"]
        == evidence2["pixel_count"]
    )

    comparison["exif_same"] = (
        evidence1["exif"]
        == evidence2["exif"]
    )

    comparison["quantization_present_same"] = (
        evidence1["quantization_tables_present"]
        == evidence2["quantization_tables_present"]
    )

    comparison["quantization_tables_same"] = (
        evidence1["quantization_tables"]
        == evidence2["quantization_tables"]
    )

    return comparison


# ============================================================
# 9. MAIN PROGRAM
# ============================================================

def main():

    os.makedirs(REPORT_FOLDER, exist_ok=True)

    all_evidence = {}

    all_forensic_results = {}

    all_findings = {}

    all_report_results = {}

    failed_files = []

    print("\n========================================")

    print("DIGITAL EVIDENCE GENERATOR")

    print("========================================")

    # CHECK IMAGE FOLDER

    if not os.path.exists(IMAGE_FOLDER):

        print(
            "ERROR: The images folder was not found."
        )

        return

    image_files = [

        filename

        for filename in sorted(
            os.listdir(IMAGE_FOLDER)
        )

        if filename.lower().endswith(
            SUPPORTED_FORMATS
        )

        and os.path.isfile(
            os.path.join(IMAGE_FOLDER, filename)
        )

    ]

    if not image_files:

        print("No supported images found.")

        return

    print(
        "\nTotal images found:",
        len(image_files)
    )

    # PROCESS EACH IMAGE

    for filename in image_files:

        file_path = os.path.join(
            IMAGE_FOLDER,
            filename
        )

        print("\n\nAnalyzing:", filename)

        try:

            # IMAGE METADATA ANALYSIS

            evidence = analyze_image(file_path)

            analysis_id = evidence["analysis_id"]

            # FORENSIC ANALYSIS

            forensic = forensic_analysis(file_path)

            # FINDINGS GENERATION

            findings = generate_findings(
                evidence,
                forensic
            )

            # STORE RESULTS

            all_evidence[analysis_id] = evidence

            all_forensic_results[analysis_id] = forensic

            all_findings[analysis_id] = findings

            # PRINT SUMMARY

            print_analysis_summary(
                evidence,
                forensic,
                findings
            )

            # ========================================
            # PDF REPORT GENERATION
            # ========================================

            print("\nGenerating PDF report...")

            report_path = os.path.join(
                REPORT_FOLDER,
                analysis_id + ".pdf"
            )

            report_result = generate_pdf_report(

                evidence=evidence,

                forensic=forensic,

                findings=findings,

                output_path=report_path,

                case_details=CASE_DETAILS

            )

            all_report_results[analysis_id] = (
                report_result
            )

            print("\nPDF REPORT GENERATED SUCCESSFULLY")

            print(
                "PDF location:",
                report_result["pdf_path"]
            )

            print(
                "PDF SHA-256:",
                report_result["pdf_sha256"]
            )

            print(
                "Source hash matches analysis:",
                report_result[
                    "source_integrity_matches_analysis"
                ]
            )

            print(
                "Source unchanged during report generation:",
                report_result[
                    "source_unchanged_during_report_generation"
                ]
            )

            if not report_result[
                "source_integrity_matches_analysis"
            ]:

                print(
                    "WARNING: Source integrity verification failed."
                )

            if not report_result[
                "source_unchanged_during_report_generation"
            ]:

                print(
                    "WARNING: Source changed during report generation."
                )

        except Exception as error:

            print(
                "\nERROR processing",
                filename,
                ":",
                str(error)
            )

            failed_files.append({

                "filename": filename,

                "error": str(error)

            })

            continue

    # ============================================
    # SAVE JSON OUTPUTS
    # ============================================

    print("\n\nSaving JSON files...")

    save_json(
        "evidence.json",
        all_evidence
    )

    save_json(
        "forensic_results.json",
        all_forensic_results
    )

    save_json(
        "findings.json",
        all_findings
    )

    save_json(
        "report_results.json",
        all_report_results
    )

    # ============================================
    # IMAGE COMPARISON
    # ============================================

    print("\nPerforming image comparisons...")

    comparison_results = {}

    evidence_items = list(
        all_evidence.items()
    )

    for i in range(len(evidence_items)):

        for j in range(i + 1, len(evidence_items)):

            id1, evidence1 = evidence_items[i]

            id2, evidence2 = evidence_items[j]

            comparison_key = (
                id1 + "_vs_" + id2
            )

            comparison_results[comparison_key] = {

                "image_1": evidence1["filename"],

                "image_2": evidence2["filename"],

                "comparison": compare_images(
                    evidence1,
                    evidence2
                )

            }

    save_json(
        "comparison.json",
        comparison_results
    )

    # ============================================
    # FAILED FILES LOG
    # ============================================

    save_json(
        "failed_files.json",
        failed_files
    )

    # ============================================
    # FINAL SUMMARY
    # ============================================

    print("\n")

    print("=" * 45)

    print("EVIDENCE GENERATION COMPLETE")

    print("=" * 45)

    print(
        "Total images found:",
        len(image_files)
    )

    print(
        "Successfully analyzed:",
        len(all_evidence)
    )

    print(
        "PDF reports generated:",
        len(all_report_results)
    )

    print(
        "Failed files:",
        len(failed_files)
    )

    print(
        "Total image comparisons:",
        len(comparison_results)
    )

    print("\nFILES CREATED:")

    print("1. evidence.json")

    print("2. forensic_results.json")

    print("3. findings.json")

    print("4. comparison.json")

    print("5. report_results.json")

    print("6. failed_files.json")

    print("\nPDF REPORTS:")

    print(
        "Check the 'reports' folder."
    )

    print("\n========================================")


# ============================================================
# PROGRAM ENTRY POINT
# ============================================================

if __name__ == "__main__":

    main()

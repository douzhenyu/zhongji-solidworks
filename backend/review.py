from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import pymupdf as fitz

from .checks import CHECKLIST_VERSION, CHECKS, DRAWING_ROLES
from .codex_cli import CodexCliClient
from .prompts import PAGE_AGENT_PROMPTS, SUMMARY_AGENT_PROMPT
from .review_rules import REQUIRED_ATTRIBUTES, ROLE_LABELS, VISUAL_ATTRIBUTES, evaluate_checks


MAX_PDF_BYTES = 5 * 1024 * 1024
TITLE_PATTERNS = (
    ("general", re.compile(r"GENERAL\s+ARRANGEMENT|总\s*图", re.I)),
    ("door_end", re.compile(r"REAR\s+END\s+ASSEMBLY|DOOR\s+END|门\s*端", re.I)),
    ("side", re.compile(r"SIDE\s+WALL\s+ASSEMBLY|侧\s*板", re.I)),
    ("front_end", re.compile(r"FRONT\s+END\s+ASSEMBLY|前\s*端", re.I)),
    ("underframe", re.compile(r"BASE\s+ASSEMBLY|UNDERFRAME|底\s*架", re.I)),
    ("roof", re.compile(r"ROOF\s+ASSEMBLY|顶\s*板", re.I)),
    ("marking", re.compile(r"MARKING\s+ARRANGEMENT|商\s*标", re.I)),
)


def parse_user_requirements(text: str) -> dict[str, list[dict] | list[str]]:
    patterns = (
        ("exterior_paint_color", re.compile(r"(?:外(?:表面|面)?漆|exterior(?:\s+paint)?)(?:\s*(?:颜色|colou?r))?\s*(?:为|是|=|:|：|要求)?\s*(RAL\s*\d{4})", re.I)),
        ("interior_paint_color", re.compile(r"(?:内(?:表面|面)?漆|interior(?:\s+paint)?)(?:\s*(?:颜色|colou?r))?\s*(?:为|是|=|:|：|要求)?\s*(RAL\s*\d{4})", re.I)),
    )
    parsed: list[dict] = []
    unparsed: list[str] = []
    for statement in (part.strip() for part in re.split(r"[\r\n;；]+", text) if part.strip()):
        matched = False
        for field, pattern in patterns:
            for match in pattern.finditer(statement):
                parsed.append({
                    "check_id": "C06",
                    "field": field,
                    "operator": "equals",
                    "value": re.sub(r"\s+", " ", match.group(1).upper()),
                    "source_text": statement,
                })
                matched = True
        if not matched:
            unparsed.append(statement)
    return {"parsed": parsed, "unparsed": unparsed}


def validate_pdf(data: bytes) -> None:
    if len(data) > MAX_PDF_BYTES:
        raise ValueError("PDF must be 5 MB or smaller")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Only PDF files are supported")
    try:
        with fitz.open(stream=data, filetype="pdf") as document:
            inspect_document(document)
    except (fitz.FileDataError, fitz.EmptyFileError) as exc:
        raise ValueError("Invalid PDF") from exc


def _role_from_text(text: str) -> str | None:
    # A general-arrangement page lists every component drawing, so its own title wins.
    # Requiring a title block avoids treating component names in specification prose as drawings.
    if "TITLE:" not in text.upper() and "图名" not in text:
        return None
    for role, pattern in TITLE_PATTERNS:
        if pattern.search(text):
            return role
    return None


def inspect_document(document: fitz.Document) -> dict[str, Any]:
    if document.page_count > 30:
        raise ValueError("PDF must have 30 pages or fewer")
    texts = [page.get_text("text").strip() for page in document]
    first_drawing = next((index for index, text in enumerate(texts) if _role_from_text(text)), None)
    if first_drawing is None or first_drawing == 0:
        raise ValueError("Unsupported template: specification and drawing pages were not found")
    if any(len(text) < 20 for text in texts[:first_drawing]):
        raise ValueError("Unsupported PDF: specification pages must contain a text layer")
    return {
        "specification_pages": list(range(1, first_drawing + 1)),
        "drawing_indexes": list(range(first_drawing, len(document))),
        "texts": texts,
    }


def _bbox(rect: fitz.Rect, page: fitz.Page) -> dict[str, float]:
    width, height = page.rect.width, page.rect.height
    return {
        "x": round(max(0.0, min(1.0, rect.x0 / width)), 6),
        "y": round(max(0.0, min(1.0, rect.y0 / height)), 6),
        "width": round(max(0.0, min(1.0, rect.width / width)), 6),
        "height": round(max(0.0, min(1.0, rect.height / height)), 6),
    }


def _safe_bbox(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        value = {}
    x = max(0.0, min(1.0, float(value.get("x", 0) or 0)))
    y = max(0.0, min(1.0, float(value.get("y", 0) or 0)))
    width = max(0.0, min(1.0 - x, float(value.get("width", 0) or 0)))
    height = max(0.0, min(1.0 - y, float(value.get("height", 0) or 0)))
    return {"x": round(x, 6), "y": round(y, 6), "width": round(width, 6), "height": round(height, 6)}


def _text_fact(page: fitz.Page, check_id: str, attribute: str, match: re.Match[str], value: Any, unit: str = "") -> dict:
    source = match.group(0).strip()
    rectangles = page.search_for(source)
    return {
        "check_id": check_id,
        "attribute": attribute,
        "value": value,
        "unit": unit,
        "present": True,
        "confidence": 1.0,
        "page": page.number + 1,
        "role": "specification",
        "source_text": source,
        "bbox": _bbox(rectangles[0], page) if rectangles else {"x": 0, "y": 0, "width": 1, "height": 1},
    }


def extract_specification_facts(document: fitz.Document, pages: list[int]) -> list[dict]:
    facts: list[dict] = []
    patterns = (
        ("general.drawing_no", re.compile(r"Drawing\s+No\.\s*:\s*([A-Z0-9-]+)", re.I), "C01", ""),
        ("volume", re.compile(r"Inside\s+Cubic\s+Capacity\s+([\d.]+)\s*cu\.m", re.I), "C09", "m3"),
        ("max_gross", re.compile(r"Maximum\s+Gross\s+Weight[^\d]{0,30}([\d,]+)\s*kg", re.I), "C35", "kg"),
        ("tare", re.compile(r"Tare\s+Weight(?:\s*\([^)]*\))?\s*\.*\s*([\d,]+)\s*kg", re.I), "C10", "kg"),
        ("tare", re.compile(r"Tare\s+Weight(?:\s*\([^)]*\))?[\s\S]{0,80}?([\d,]+)\s*lbs", re.I), "C10", "lb"),
        ("stacking_test_load", re.compile(r"Stacking[\s\S]{0,260}?([\d,]+)\s*kg\s*/\s*post", re.I), "C10", "kg/post"),
        ("floor_strength", re.compile(r"Floor\s+Strength[\s\S]{0,160}?Truck\s+Load\s*:\s*([\d,]+)\s*kg", re.I), "C10", "kg"),
        ("payload", re.compile(r"Maximum\s+Payload[^\d]{0,30}([\d,]+)\s*kg", re.I), "C35", "kg"),
    )
    for page_number in pages:
        page = document[page_number - 1]
        text = page.get_text("text")
        for attribute, pattern, check_id, unit in patterns:
            match = pattern.search(text)
            if not match:
                continue
            raw = match.group(1).replace(",", "")
            value: Any = float(raw) if re.fullmatch(r"\d+\.\d+", raw) else int(raw) if raw.isdigit() else raw
            fact = _text_fact(page, check_id, attribute, match, value, unit)
            facts.append(fact)
            if check_id == "C10" and attribute == "tare":
                facts.append({**fact, "check_id": "C35"})
            if (check_id, attribute) in {("C35", "max_gross"), ("C10", "stacking_test_load")}:
                facts.append({**fact, "check_id": "C37"})
        for name, pattern in (
            ("length", re.compile(r"Length\s+([\d,]+)\s*\(0,\s*-6\)\s*mm\s+([\d,]+)\s*\(0,\s*-6\)\s*mm", re.I)),
            ("width", re.compile(r"Width\s+([\d,]+)\s*\(0,\s*-5\)\s*mm\s+([\d,]+)\s*\(0,\s*-5\)\s*mm", re.I)),
            ("height", re.compile(r"Height\s+([\d,]+)\s*\(0,\s*-5\)\s*mm\s+([\d,]+)\s*\(0,\s*-5\)\s*mm", re.I)),
        ):
            match = pattern.search(text)
            if match:
                facts.extend(_text_fact(page, "C09", f"{scope}_{name}", match, int(match.group(index).replace(",", "")), "mm") for scope, index in (("external", 1), ("internal", 2)))
        references = (
            ("C10", "tare.tolerance_percent", re.compile(r"Tare\s+Weight\s*\(\s*[±+/-]*\s*2\s*%\s*\)", re.I), 2, "%"),
            ("C10", "stacking_test_load.basis", re.compile(r"[\d,]+\s*kg\s*/\s*post", re.I), "per_post", ""),
            ("C11", "locking_rods.left_door_count", re.compile(r"two\s+door\s+leaves\s*,\s*each\s+leaf\s+with\s+two\s+locking\s+devices", re.I), 2, "pcs"),
            ("C11", "locking_rods.right_door_count", re.compile(r"two\s+door\s+leaves\s*,\s*each\s+leaf\s+with\s+two\s+locking\s+devices", re.I), 2, "pcs"),
            ("C11", "locking_rods.total_count", re.compile(r"two\s+door\s+leaves\s*,\s*each\s+leaf\s+with\s+two\s+locking\s+devices", re.I), 4, "pcs"),
            ("C11", "ventilator.quantity_per_side", re.compile(r"One\s+ventilator[\s\S]{0,320}?Quantity\s*:\s*1\s*/\s*each\s+side\s+panel", re.I), 1, "pcs/side"),
            ("C11", "ventilator.longitudinal_position", re.compile(r"One\s+ventilator[\s\S]{0,180}?right-hand\s+end\s+when\s+facing\s+the\s+outside\s+of\s+container", re.I), "front_end", ""),
            ("C11", "floor_screw.end_row_count", re.compile(r"6\s*Pcs\s*/\s*end\s+row\s*,\s*4\s*Pcs\s*/\s*other", re.I), 6, "pcs/row"),
            ("C11", "floor_screw.other_row_count", re.compile(r"6\s*Pcs\s*/\s*end\s+row\s*,\s*4\s*Pcs\s*/\s*other", re.I), 4, "pcs/row"),
            ("C30", "floor_screw.spec", re.compile(r"Screws\s*:\s*M8\s*x\s*45\s*x\s*[^\d\n]{0,3}16\s*\(\s*head\s*\)", re.I), "M8x45xΦ16(head)", ""),
            ("C30", "floor_screw.end_row_count", re.compile(r"6\s*Pcs\s*/\s*end\s+row\s*,\s*4\s*Pcs\s*/\s*other", re.I), 6, "pcs/row"),
            ("C30", "floor_screw.other_row_count", re.compile(r"6\s*Pcs\s*/\s*end\s+row\s*,\s*4\s*Pcs\s*/\s*other", re.I), 4, "pcs/row"),
            ("C13", "front_corner_reinforcement.count", re.compile(r"Lashing rods Qty\. / Each front corner post:\s*3,\s*Total:\s*6", re.I), 6, ""),
            ("C13", "rear_corner_reinforcement.count", re.compile(r"Lashing rods Qty\. / Each rear corner post:\s*3,\s*Total:\s*6", re.I), 6, ""),
            ("C13", "top_side_rope_ring.count", re.compile(r"Lashing ring Qty\. / Each bottom or top side rail:\s*5,\s*Total:\s*20", re.I), 10, ""),
            ("C13", "bottom_side_rope_ring.count", re.compile(r"Lashing ring Qty\. / Each bottom or top side rail:\s*5,\s*Total:\s*20", re.I), 10, ""),
            ("C22", "top_side_rope_ring.layout", re.compile(r"Lashing rings are welded to each bottom and top side rail\s+at corresponding\s+recessed area", re.I), "count=10;position=corresponding_recessed_areas", ""),
            ("C22", "ventilator_layout", re.compile(r"One ventilator[\s\S]{0,320}?Quantity:\s*1 / each side panel", re.I), "count=1_per_side;position=front_end", ""),
            ("C24", "front_corner_reinforcement.count", re.compile(r"Lashing rods Qty\. / Each front corner post:\s*3,\s*Total:\s*6", re.I), 6, ""),
            ("C24", "front_corner_reinforcement.spec", re.compile(r"Lashing bar, lashing ring\s+SS400,\s*Electro zinc plated", re.I), "SS400,ZINC_PLATED", ""),
            ("C14", "door_hinge.spec", re.compile(r"Door hinge\s+SS400,\s*Electro zinc plated", re.I), "SS400,ZINC_PLATED", ""),
            ("C14", "door_rope.spec", re.compile(r"door holder per door, made of mixed nylon rope", re.I), "NYLON", ""),
            ("C14", "door_seal_rivet.spec", re.compile(r"Rivets material\s*:\s*SUS304", re.I), "SUS304", ""),
            ("C15", "door_gasket.material", re.compile(r"black\s+door\s+seal\s+gaskets\s+are\s+of\s+[\"“]?J-C[\"”]?\s+type\s+EPDM\s+rubber", re.I), "EPDM", ""),
            ("C15", "door_gasket.type", re.compile(r"black\s+door\s+seal\s+gaskets\s+are\s+of\s+[\"“]?J-C[\"”]?\s+type\s+EPDM\s+rubber", re.I), "J-C", ""),
            ("C15", "door_gasket.color", re.compile(r"black\s+door\s+seal\s+gaskets\s+are\s+of\s+[\"“]?J-C[\"”]?\s+type\s+EPDM\s+rubber", re.I), "BLACK", ""),
            ("C15", "gasket_retainer.allowed_materials", re.compile(r"ABS\s*\(\s*or\s+SUS304\s*\)\s+retainer\s+strips", re.I), ["ABS", "SUS304"], ""),
            ("C19", "locking_device.treatment", re.compile(r"Locking\s+bars\s+treatment\s*:\s*Hot-Dipped\s+galvanized", re.I), "HDG", ""),
            ("C19", "rear_lashing_rod.left_count", re.compile(r"Lashing\s+rods\s+Qty\.\s*/\s*Each\s+rear\s+corner\s+post\s*:\s*3\s*,\s*Total\s*:\s*6", re.I), 3, "pcs"),
            ("C19", "rear_lashing_rod.right_count", re.compile(r"Lashing\s+rods\s+Qty\.\s*/\s*Each\s+rear\s+corner\s+post\s*:\s*3\s*,\s*Total\s*:\s*6", re.I), 3, "pcs"),
            ("C19", "rear_lashing_rod.total_count", re.compile(r"Lashing\s+rods\s+Qty\.\s*/\s*Each\s+rear\s+corner\s+post\s*:\s*3\s*,\s*Total\s*:\s*6", re.I), 6, "pcs"),
            ("C19", "rear_lashing_rod.material", re.compile(r"Lashing\s+bar\s*,\s*lashing\s+ring\s+SS400\s*,\s*Electro\s+zinc\s+plated", re.I), "SS400", ""),
            ("C19", "rear_lashing_rod.treatment", re.compile(r"Lashing\s+bar\s*,\s*lashing\s+ring\s+SS400\s*,\s*Electro\s+zinc\s+plated", re.I), "ZINC_PLATED", ""),
            ("C28", "container.type", re.compile(r"20\s*['’]\s*x\s*8\s*['’]\s*x\s*8\s*['’]\s*6\s*[\"”]\s*ISO\s+Type", re.I), "20GP", ""),
            ("C29", "crossmember.thickness", re.compile(r"Small\s+one\s*:\s*122\s*x\s*45\s*x\s*45\s*x\s*4\.0\s*mm", re.I), 4.0, "mm"),
            ("C29", "wide_crossmember.thickness", re.compile(r"Large\s+one\s*:\s*122\s*x\s*75\s*x\s*45\s*x\s*4\.0\s*mm", re.I), 4.0, "mm"),
            ("C29", "wide_crossmember_web.thickness", re.compile(r"large\s+one\s+with\s+three\s+4\.0\s*mm\s+thick\s+webs", re.I), 4.0, "mm"),
            ("C27", "floor_nail.countersink_depth", re.compile(r"countersunk below[\s\S]{0,100}?by\s*1\.5\s*mm\s*to\s*2\.5\s*mm", re.I), {"min": 1.5, "max": 2.5}, "mm"),
            ("C37", "transverse_racking_test_force", re.compile(r"Rigidity\s*\(\s*Transverse\s*\)\s*Test\s+Force\s*:\s*15\s*,?\s*240\s*kg\s*\(\s*150\s*kn\s*\)", re.I), 150, "kN"),
        )
        for check_id, attribute, pattern, value, unit in references:
            match = pattern.search(text)
            if match:
                facts.append(_text_fact(page, check_id, attribute, match, value, unit))
        exterior = re.search(r"Waterborne acrylic topcoat\s+([\d.]+)", text, re.I)
        if exterior:
            facts.append(_text_fact(page, "C06", "exterior_paint_color", exterior, "NOT_SPECIFIED"))
            facts.append(_text_fact(page, "C06", "exterior_topcoat_dft", exterior, float(exterior.group(1)), "um"))
            total = re.search(r"Total\s*:\s*([\d.]+)", text[exterior.end():], re.I)
            if total:
                facts.append(_text_fact(page, "C06", "exterior_total_dft", total, float(total.group(1)), "um"))
        interior = re.search(r"Waterborne epoxy topcoat,?\s*RAL\s*(\d{4})\s+([\d.]+)", text, re.I)
        if interior:
            facts.append(_text_fact(page, "C06", "interior_paint_color", interior, f"RAL {interior.group(1)}"))
            facts.append(_text_fact(page, "C06", "interior_topcoat_dft", interior, float(interior.group(2)), "um"))
            total = re.search(r"Total\s*:\s*([\d.]+)", text[interior.end():], re.I)
            if total:
                facts.append(_text_fact(page, "C06", "interior_total_dft", total, float(total.group(1)), "um"))
        marking_material = re.search(r"Material\s+of\s+marking\s*:\s*3M\s*,\s*Avery\s*,\s*YCM\s+vinyl\s+film", text, re.I)
        if marking_material:
            facts.append(_text_fact(page, "C07", "marking.material.allowed_brands", marking_material, ["3M", "AVERY", "YCM"]))
            facts.append(_text_fact(page, "C07", "marking.material.required_type", marking_material, "VINYL_FILM"))
        paint_warranty = re.search(r"paint\s+system[\s\S]{0,240}?for\s+a\s+period\s+of\s+five\s*\(5\)\s+years", text, re.I)
        if paint_warranty:
            facts.append(_text_fact(page, "C08", "warranty.paint_years", paint_warranty, 5, "years"))
        material_warranty = re.search(r"construction\s*,\s*poor\s+workmanship\s*,\s*or\s+defective\s+materials[\s\S]{0,180}?for\s+a\s+period\s+of\s+two\s*\(2\)\s+years", text, re.I)
        if material_warranty:
            facts.append(_text_fact(page, "C08", "warranty.construction_and_defective_materials_years", material_warranty, 2, "years"))
        decal_warranty = re.search(r"self-ad[hH]esive\s+film\s+decal\s+shall\s+be\s+guaranteed\s+seven\s*\(7\)\s+years", text, re.I)
        if decal_warranty:
            facts.append(_text_fact(page, "C08", "warranty.self_adhesive_film_decal_years", decal_warranty, 7, "years"))
    return facts


def _render_jpeg(page: fitz.Page) -> bytes:
    # A3 assembly sheets contain 5–7 pt BOM and dimension text; 3x keeps those
    # annotations readable while preserving the one-page/one-agent contract.
    pixmap = page.get_pixmap(matrix=fitz.Matrix(3, 3), alpha=False)
    return pixmap.tobytes("jpeg", jpg_quality=90)


def _prompt(page_number: int, text_role: str | None) -> str:
    if text_role not in PAGE_AGENT_PROMPTS:
        raise ValueError(f"Unsupported drawing role on page {page_number}")
    return PAGE_AGENT_PROMPTS[text_role].replace("__PAGE_NUMBER__", str(page_number)).strip()


def _assign_roles(roles: list[str | None]) -> list[str]:
    missing = [role for role in DRAWING_ROLES if role not in roles]
    unknown = [index for index, role in enumerate(roles) if role is None]
    if len(unknown) == len(missing) == 1:
        roles[unknown[0]] = missing[0]
    if any(role is None for role in roles):
        raise ValueError("Unsupported template: every drawing page must have a unique recognized role")
    return [str(role) for role in roles]


def _extract_page(client: CodexCliClient, page_number: int, jpeg: bytes, text_role: str | None) -> dict:
    raw = client.complete_json(_prompt(page_number, text_role), jpeg, f"page-{page_number}")
    raw_role = raw.get("role") if raw.get("role") in DRAWING_ROLES else None
    role = text_role or raw_role
    allowed = {item["check_id"] for item in CHECKS if item["kind"] not in {"external", "no_reference"} and role in item["roles"]}
    observations = []
    for item in raw.get("observations", []):
        if not isinstance(item, dict) or item.get("check_id") not in allowed:
            continue
        if item["check_id"] == "C01" and item.get("attribute") not in REQUIRED_ATTRIBUTES["C01"]:
            continue
        if item["check_id"] in VISUAL_ATTRIBUTES and item.get("attribute") not in VISUAL_ATTRIBUTES[item["check_id"]]:
            continue
        try:
            confidence = max(0.0, min(1.0, float(item.get("confidence", 0))))
        except (TypeError, ValueError):
            confidence = 0.0
        bbox = _safe_bbox(item.get("bbox"))
        source_text = str(item.get("source_text", "")).strip()
        present = item.get("present") is True or str(item.get("present", "")).strip().lower() == "true"
        if item["check_id"] == "C17" and not present and (item.get("attribute") != "door_hinge.sealant_target_valid" or not source_text.startswith("HINGE WRONG TARGET:")):
            continue
        if item["check_id"] == "C30" and item.get("attribute") in {"front_end.screw_overlaps_left_support", "front_end.screw_overlaps_right_support"}:
            expected_prefix = "SCREW OVERLAP:" if item.get("value") is True else "NO-SCREW ZONE CLEAR:" if item.get("value") is False else ""
            if not expected_prefix or not source_text.startswith(expected_prefix):
                continue
        if item["check_id"] == "C38" and not present and (item.get("attribute") != "sheet_metal.thickness_missing" or not source_text.startswith("SPEC BLANK:")):
            continue
        if item["check_id"] == "C29" and str(item.get("attribute", "")).endswith(".dimension_thickness") and not source_text.startswith("DIMENSION MARK:"):
            continue
        if item["check_id"] in {"C38", "C39"} and str(item.get("attribute", "")).endswith((".coverage_complete", ".object_count", ".target_count", ".checked_count")) and not source_text.startswith("COVERAGE:"):
            continue
        if not source_text or bbox["width"] <= 0 or bbox["height"] <= 0:
            confidence = 0.0
        observation = {
            "check_id": item["check_id"],
            "attribute": str(item.get("attribute", "")).strip(),
            "value": item.get("value"),
            "unit": str(item.get("unit", "")).strip(),
            "present": present,
            "confidence": confidence,
            "page": page_number,
            "role": role or "unknown",
            "source_text": source_text,
            "bbox": bbox,
        }
        observations.append(observation)
        if role == "general" and observation["check_id"] == "C10" and observation["attribute"] == "tare":
            observations.append({**observation, "check_id": "C35"})
        if role == "general" and (observation["check_id"], observation["attribute"]) in {
            ("C35", "max_gross"), ("C10", "stacking_test_load")
        }:
            observations.append({**observation, "check_id": "C37"})
    return {"role": role or "unknown", "title": str(raw.get("title", "")).strip(), "observations": observations}


def summarize_checks(client: CodexCliClient, checks: list[dict]) -> dict:
    counts = {status: sum(item["status"] == status for item in checks) for status in ("finding", "pass", "review_required", "not_applicable", "extraction_failed", "unreviewable")}
    finding_ids = {item["check_id"] for item in checks if item["status"] == "finding"}
    blocked_ids = {item["check_id"] for item in checks if item["status"] in {"review_required", "extraction_failed", "unreviewable"}}
    failure_counts: dict[str, dict] = {}
    for item in checks:
        failure = item.get("extraction_failure")
        if not failure:
            continue
        entry = failure_counts.setdefault(failure["code"], {"code": failure["code"], "label": failure["label"], "count": 0})
        entry["count"] += 1
    summary = {
        "headline": f"发现 {counts['finding']} 项问题，{counts['review_required']} 项待人工复核，{counts['extraction_failed']} 项待补充提取，{counts['unreviewable']} 项缺少外部依据，{counts['not_applicable']} 项不适用",
        "overall": "needs_review" if finding_ids else "incomplete" if blocked_ids else "no_findings",
        "counts": counts,
        "issues": [{"check_id": item["check_id"], "priority": item.get("severity", "medium"), "summary": item["reason"], "evidence_pages": sorted({e["page"] for e in item["evidence"]})} for item in checks if item["check_id"] in finding_ids],
        "blocked": [{"check_id": item["check_id"], "summary": item["reason"]} for item in checks if item["check_id"] in blocked_ids],
        "extraction_failures": list(failure_counts.values()),
        "caveats": ["工程师保留最终结论"],
    }
    payload = [{
        "check_id": item["check_id"], "section": item.get("section", ""), "title": item["title"],
        "status": item["status"], "reason": item["reason"],
    } for item in checks if item["check_id"] in finding_ids | blocked_ids]
    try:
        raw = client.complete_text_json(SUMMARY_AGENT_PROMPT.replace("__RESULTS_JSON__", json.dumps(payload, ensure_ascii=False)).strip())
        if not isinstance(raw, dict):
            return summary

        def ordered(items: list[dict], key: str, allowed: set[str]) -> list[dict]:
            requested = raw.get(key, [])
            order = [item for item in requested if isinstance(item, str) and item in allowed]
            order = list(dict.fromkeys(order))
            by_id = {item["check_id"]: item for item in items}
            return [by_id[check_id] for check_id in order] + [item for item in items if item["check_id"] not in order]

        summary["issues"] = ordered(summary["issues"], "issue_order", finding_ids)
        summary["blocked"] = ordered(summary["blocked"], "blocked_order", blocked_ids)
    except Exception as exc:
        summary["summary_agent_error"] = str(exc)[:500]
    return summary


class ReviewPipeline:
    def __init__(self, client: CodexCliClient | None = None) -> None:
        self.client = client or CodexCliClient()

    def run(self, pdf_path: Path, filename: str, user_requirements: str = "") -> dict[str, Any]:
        with fitz.open(pdf_path) as document:
            profile = inspect_document(document)
            spec_facts = extract_specification_facts(document, profile["specification_pages"])
            roles = _assign_roles([_role_from_text(profile["texts"][index]) for index in profile["drawing_indexes"]])
            prepared = [
                (index + 1, _render_jpeg(document[index]), role)
                for index, role in zip(profile["drawing_indexes"], roles)
            ]
        page_results: list[dict] = []
        errors: list[dict] = []
        max_workers = min(len(prepared), max(1, int(os.getenv("CODEX_MAX_WORKERS", "7"))))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(_extract_page, self.client, *item): (item[0], item[2]) for item in prepared}
            for future in as_completed(futures):
                page, role = futures[future]
                try:
                    page_results.append({"page": page, **future.result()})
                except Exception as exc:
                    errors.append({"page": page, "role": role, "error": str(exc)})
        page_results.sort(key=lambda item: item["page"])
        facts = spec_facts + [fact for result in page_results for fact in result["observations"]]
        drawing_roles = {result["role"] for result in page_results if result["role"] in DRAWING_ROLES}
        requirements = parse_user_requirements(user_requirements)
        checks = evaluate_checks(facts, drawing_roles, errors, requirements["parsed"])
        summary = summarize_checks(self.client, checks)
        if requirements["unparsed"]:
            summary["caveats"].append(f"{len(requirements['unparsed'])} 条用户确定性要求尚未解析，因此未参与自动判定")
        return {
            "schema_version": "1",
            "checklist_version": CHECKLIST_VERSION,
            "rule_version": CHECKLIST_VERSION,
            "run_mode": "live",
            "metadata": {
                "filename": filename,
                "user_requirements": user_requirements,
                "requirements": requirements,
                "provider": "codex_cli",
                "rule_version": CHECKLIST_VERSION,
                "profile": {
                    "specification_pages": profile["specification_pages"],
                    "drawings": [{"role": item["role"], "page": item["page"], "title": item["title"] or ROLE_LABELS.get(item["role"], "未识别图纸")} for item in page_results],
                },
                "extraction_errors": errors,
            },
            "checks": checks,
            "findings": [item for item in checks if item["status"] in {"finding", "review_required", "extraction_failed"}],
            "summary": summary,
        }

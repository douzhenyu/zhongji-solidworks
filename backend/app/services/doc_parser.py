"""Manual (docx) and drawing (pdf) text extraction.

- DOCX: XML-level cell iteration (handles merged cells, SPEC section 11 pit 10)
- PDF: PyMuPDF text layer, per-page, used by pdf-text selectors (e.g. CHAS-01)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pymupdf as fitz
from docx import Document

_RATING_RE = re.compile(
    r"(TARE|MAX\s*GROSS|PAYLOAD|净重|最大总重|总重|自重)\s*[:：]?\s*([\d][\d,\.]*)\s*(kg|KG)?",
    re.IGNORECASE,
)
_VERSION_RE = re.compile(r"\b(\d{2}[A-Z]-?\d{2})\b")
_STANDARD_RE = re.compile(r"\b(ISO|GB/T|GB|DIN|EN|JIS|ASTM|IEC)\s*[\d\-\.]+")
_DIM_KEYS = {
    "external_L": r"6,?058",
    "external_W": r"2,?438",
    "external_H": r"2,?591",
    "internal_L": r"5,?898",
    "internal_W": r"2,?352",
    "internal_H": r"2,?393",
    "cubic_capacity": r"33\.2",
}


@dataclass
class ManualDoc:
    path: str = ""
    paragraphs: list[str] = field(default_factory=list)
    table_cells: list[str] = field(default_factory=list)
    footer_text: str = ""
    full_text: str = ""

    def extract_ratings(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for match in _RATING_RE.finditer(self.full_text):
            label = match.group(1).lower().replace(" ", "_")
            try:
                value = float(match.group(2).replace(",", ""))
            except ValueError:
                continue
            out.setdefault(label, value)
        return out

    def extract_dimensions(self) -> dict[str, str]:
        # Line-based extraction: a fixed +/-8 char window around the match can
        # bleed the previous dimension's tolerance "(0, -6)" into the value
        # context, which corrupts the first-number parse downstream (TOT-01).
        out: dict[str, str] = {}
        lines = re.split(r"[\r\n]+", self.full_text)
        for key, pattern in _DIM_KEYS.items():
            for line in lines:
                if re.search(pattern, line):
                    out[key] = line.strip()
                    break
        return out

    def extract_versions(self) -> list[str]:
        return list(dict.fromkeys(_VERSION_RE.findall(self.full_text)))

    def extract_standards(self) -> list[str]:
        return list(dict.fromkeys(_STANDARD_RE.findall(self.full_text)))

    def extract_colors(self) -> list[str]:
        lines: list[str] = []
        for line in re.split(r"[\r\n]+", self.full_text):
            if re.search(r"颜色|油漆|涂|RAL\s?\d+", line, re.IGNORECASE):
                lines.append(line.strip())
        return lines[:12]

    def extract_guarantee(self) -> str:
        match = re.search(
            r".{0,40}(质保|保修|GUARANTEE).{0,40}?(\d+)\s*(年|月|years|months)",
            self.full_text,
            re.IGNORECASE | re.DOTALL,
        )
        return match.group(0).strip() if match else ""

    def extract_revision_rows(self) -> list[str]:
        rows: list[str] = []
        for cell in self.table_cells:
            if re.search(r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}", cell) and re.search(
                r"(改|REV|版本|说明|内容)", cell, re.IGNORECASE
            ):
                rows.append(cell.strip())
        return rows[:20]

    def find_around(self, keyword: str, width: int = 60) -> str:
        idx = self.full_text.find(keyword)
        if idx == -1:
            return ""
        start = max(0, idx - width)
        return self.full_text[start : idx + width].strip()


def extract_manual(path: str) -> ManualDoc:
    doc = Document(path)
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    table_cells: list[str] = []
    for table in doc.tables:
        for tc in table._tbl.iter():  # XML-level: robust against merged cells
            if tc.tag.endswith("}tc"):
                text = "".join(t.text or "" for t in tc.iter() if t.tag.endswith("}t"))
                if text.strip():
                    table_cells.append(text.strip())
    footer_text = ""
    try:
        for section in doc.sections:
            for para in section.footer.paragraphs:
                footer_text += para.text + "\n"
    except Exception:  # noqa: BLE001 - footers are best-effort
        footer_text = ""
    full_text = "\n".join(paragraphs + table_cells + [footer_text])
    return ManualDoc(
        path=path,
        paragraphs=paragraphs,
        table_cells=table_cells,
        footer_text=footer_text.strip(),
        full_text=full_text,
    )


def extract_pdf_texts(path: str, max_pages: int = 40) -> list[str]:
    """Per-page text layer; returns list of page texts (1-based index)."""
    texts: list[str] = []
    with fitz.open(path) as pdf:
        page_count = pdf.page_count
        for page in pdf.pages(0, min(page_count, max_pages)):
            texts.append(page.get_text("text") or "")
    return texts


def pdf_keyword_context(texts: list[str], keywords: list[str], width: int = 80) -> list[dict]:
    """Find keyword context across pages -> [{page, text}]."""
    results: list[dict] = []
    for idx, text in enumerate(texts, start=1):
        for kw in keywords:
            pos = text.find(kw)
            if pos != -1:
                start = max(0, pos - width // 2)
                results.append({"page": idx, "text": text[start : pos + width].strip()})
    return results

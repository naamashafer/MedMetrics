"""Extract lab rows from a text-layer PDF. This module never writes events."""

import io
import re
from typing import Dict, List, Optional

from pypdf import PdfReader

MAX_PDF_BYTES = 5 * 1024 * 1024

_NAME_TOKEN = r"[A-Za-z\u0590-\u05FF][\w\u0590-\u05FF.'/%+-]*"
_UNITS = (
    r"mg/dL|mmol/L|μmol/L|µmol/L|umol/L|g/dL|IU/L|U/L|mmHg|"
    r"mIU/L|ng/mL|pg/mL|mEq/L|mmol/mol|%"
)
_MEASUREMENT_RE = re.compile(
    rf"(?P<name>(?:{_NAME_TOKEN}\s+){{1,6}})"
    rf"(?P<value>\d+(?:[.,]\d+)?)\s*"
    rf"(?P<unit>{_UNITS})",
    re.IGNORECASE,
)
_RANGE_RE = re.compile(r"\d+(?:[.,]\d+)?\s*[-–—]\s*\d+(?:[.,]\d+)?")
_DATE_RE = re.compile(r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4}")
_TOKEN_RE = re.compile(r"[a-z0-9%]+|[\u0590-\u05FF]+")

_ALIASES = [
    ("hemoglobin a1c", "HbA1c"),
    ("המוגלובין מסוכרר", "HbA1c"),
    ("hba1c", "HbA1c"),
    ("a1c", "HbA1c"),
    ("total cholesterol", "Total Cholesterol"),
    ("כולסטרול כללי", "Total Cholesterol"),
    ("cholesterol", "Total Cholesterol"),
    ("כולסטרול", "Total Cholesterol"),
    ("blood pressure systolic", "Blood Pressure Systolic"),
    ("לחץ דם סיסטולי", "Blood Pressure Systolic"),
    ("לחץ דם", "Blood Pressure Systolic"),
    ("systolic", "Blood Pressure Systolic"),
    ("fasting glucose", "Glucose"),
    ("plasma glucose", "Glucose"),
    ("גלוקוז", "Glucose"),
    ("glucose", "Glucose"),
    ("סוכר", "Glucose"),
    ("serum creatinine", "Serum Creatinine"),
    ("קריאטינין", "Serum Creatinine"),
    ("creatinine", "Serum Creatinine"),
    ("sgpt", "ALT"),
    ("gpt", "ALT"),
    ("alt", "ALT"),
]

_CANONICAL_UNITS = {
    "Glucose": "mg/dL",
    "HbA1c": "%",
    "Total Cholesterol": "mg/dL",
    "Blood Pressure Systolic": "mmHg",
    "Serum Creatinine": "mg/dL",
    "ALT": "IU/L",
}

_SORTED_ALIASES = sorted(_ALIASES, key=lambda item: len(_TOKEN_RE.findall(item[0].lower())), reverse=True)


def _tokens(text: str) -> List[str]:
    return _TOKEN_RE.findall(text.lower())


def _normalize_unit(unit: str) -> str:
    key = unit.strip().lower().replace("µ", "μ")
    mapping = {
        "mg/dl": "mg/dL",
        "mmol/l": "mmol/L",
        "μmol/l": "µmol/L",
        "umol/l": "µmol/L",
        "g/dl": "g/dL",
        "iu/l": "IU/L",
        "u/l": "IU/L",
        "mmhg": "mmHg",
        "miu/l": "mIU/L",
        "mmol/mol": "mmol/mol",
        "%": "%",
    }
    return mapping.get(key, unit.strip())


def _alias_in_name(alias: str, name: str) -> bool:
    alias_tokens = _tokens(alias)
    name_tokens = _tokens(name)
    if not alias_tokens or len(alias_tokens) > len(name_tokens):
        return False
    width = len(alias_tokens)
    for index in range(len(name_tokens) - width + 1):
        if name_tokens[index:index + width] == alias_tokens:
            return True
    return False


def match_known_biomarker(name: str) -> Optional[str]:
    """Map a lab alias to one of the six catalog biomarkers."""
    name_tokens = _tokens(name)
    lipid_fraction = any(token in name_tokens for token in ("ldl", "hdl", "vldl"))
    for alias, canonical in _SORTED_ALIASES:
        if canonical == "Total Cholesterol" and lipid_fraction and "total" not in name_tokens:
            continue
        if _alias_in_name(alias, name):
            return canonical
    return None


def _convert_known(canonical: str, value: float, unit: str):
    normalized = _normalize_unit(unit)
    target = _CANONICAL_UNITS[canonical]
    if normalized == target:
        return round(value, 2), target
    if canonical == "Glucose" and normalized == "mmol/L":
        return round(value * 18.0182, 2), target
    if canonical == "Total Cholesterol" and normalized == "mmol/L":
        return round(value * 38.67, 2), target
    if canonical == "Serum Creatinine" and normalized == "µmol/L":
        return round(value / 88.4, 2), target
    if canonical == "HbA1c" and normalized == "mmol/mol":
        return round((value * 0.0915) + 2.15, 2), target
    return None


def _resolve_name(window: str):
    parts = [part for part in window.split() if part]
    window_tokens = _tokens(window)
    lipid_fraction = any(token in window_tokens for token in ("ldl", "hdl", "vldl"))
    for length in range(min(6, len(parts)), 0, -1):
        suffix = " ".join(parts[-length:])
        canonical = match_known_biomarker(suffix)
        if not canonical:
            continue
        if canonical == "Total Cholesterol" and lipid_fraction and "total" not in window_tokens:
            continue
        return canonical, True
    return " ".join(parts[-4:]), False


def _rows_in_text(text: str, source_line: str) -> List[dict]:
    cleaned = _DATE_RE.sub(" ", text)
    cleaned = _RANGE_RE.sub(" ", cleaned)
    rows = []
    for match in _MEASUREMENT_RE.finditer(cleaned):
        raw_name = " ".join(match.group("name").split())
        if len(raw_name) < 2:
            continue
        try:
            value = float(match.group("value").replace(",", "."))
        except ValueError:
            continue
        unit = _normalize_unit(match.group("unit"))
        canonical, catalog_match = _resolve_name(raw_name)
        biomarker_name = canonical if catalog_match else raw_name
        if catalog_match:
            converted = _convert_known(canonical, value, unit)
            if converted is None:
                biomarker_name = raw_name
                catalog_match = False
            else:
                value, unit = converted
        rows.append({
            "biomarker_name": biomarker_name,
            "value": value,
            "unit": unit,
            "source_line": source_line.strip()[:240],
            "catalog_match": catalog_match,
        })
    return rows


def parse_report_text(text: str) -> Dict[str, list]:
    """Return recognized rows and lines that have no name-plus-number pair."""
    rows: List[dict] = []
    unrecognized: List[dict] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        found = _rows_in_text(line, line)
        if found:
            rows.extend(found)
        else:
            unrecognized.append({
                "source_line": line[:240],
                "reason": "חסרים שם בדיקה ומספר",
            })
    if not rows and text.strip():
        rows.extend(_rows_in_text(text, text.strip()[:240]))
    return {"rows": rows, "unrecognized": unrecognized}


def extract_pdf_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def inspect_pdf(data: bytes) -> Dict[str, object]:
    """Validate a PDF and extract rows. Does not persist anything."""
    if not data:
        return {"error": "missing"}
    if len(data) > MAX_PDF_BYTES:
        return {"error": "too_large"}
    if not data.startswith(b"%PDF"):
        return {"error": "not_pdf"}
    try:
        text = extract_pdf_text(data)
    except Exception:
        return {"error": "unreadable"}
    if not text.strip():
        return {"error": "no_text"}
    parsed = parse_report_text(text)
    if not parsed["rows"]:
        return {"error": "no_rows", **parsed}
    return parsed

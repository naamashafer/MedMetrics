"""Validate a Gemini JSON evaluation before it can become an event."""

import json
import re
from typing import Any, Dict, Optional

ALLOWED_RISK_LEVELS = {"NORMAL", "BORDERLINE", "ELEVATED", "CRITICAL"}


def parse_gemini_evaluation(raw: Optional[str]) -> Optional[Dict[str, Any]]:
    """Return a normalized evaluation dict, or None when the payload is unusable."""
    if raw is None or not str(raw).strip():
        return None

    text = str(raw).strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            return None
        text = text[start:end + 1]

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    risk = str(data.get("risk_level", "")).strip().upper()
    if risk not in ALLOWED_RISK_LEVELS:
        return None

    reference = data.get("reference_range")
    if not isinstance(reference, dict):
        return None
    try:
        minimum = float(reference.get("min"))
        maximum = float(reference.get("max"))
    except (TypeError, ValueError):
        return None
    unit = str(reference.get("unit") or "").strip()
    if not unit or minimum > maximum:
        return None

    summary = str(data.get("clinical_summary") or "").strip()
    if not summary:
        return None

    sources = data.get("rag_sources", data.get("rag_citations", []))
    if sources is None:
        sources = []
    if not isinstance(sources, list):
        return None

    citations = []
    for item in sources:
        if isinstance(item, dict) and (item.get("source") or item.get("excerpt")):
            citations.append({
                "source": str(item.get("source") or "Gemini"),
                "excerpt": str(item.get("excerpt") or ""),
            })
        elif isinstance(item, str) and item.strip():
            citations.append({"source": "Gemini", "excerpt": item.strip()})

    return {
        "risk_level": risk,
        "reference_range": {"min": minimum, "max": maximum, "unit": unit},
        "clinical_summary": summary,
        "rag_citations": citations,
    }

"""
MedMetrics Custom MCP Tools.
Implements the domain logic for the two custom MCP tools required by the specification:
1. clinical_reference_lookup - Validates biometric values against clinical norms.
2. clinical_literature_search - Retrieves guidelines, risks, and external web evidence (Tavily).
"""

from typing import Dict, Any, Optional
import urllib.request
import urllib.parse
import json
import os
from dotenv import load_dotenv
from rag.clinical_knowledge import CLINICAL_DOCUMENTS

load_dotenv()


# Reference catalog based on authoritative medical guidelines
REFERENCE_CATALOG = {
    "glucose": {
        "unit": "mg/dL",
        "normal_min": 70.0,
        "normal_max": 99.0,
        "borderline_max": 125.0,
        "critical_min": 54.0,
        "critical_max": 300.0,
        "authority": "American Diabetes Association (ADA)",
    },
    "hba1c": {
        "unit": "%",
        "normal_min": 4.0,
        "normal_max": 5.6,
        "borderline_max": 6.4,
        "critical_min": 3.0,
        "critical_max": 10.0,
        "authority": "American Diabetes Association (ADA)",
    },
    "cholesterol": {
        "unit": "mg/dL",
        "normal_min": 120.0,
        "normal_max": 199.0,
        "borderline_max": 239.0,
        "critical_min": 80.0,
        "critical_max": 320.0,
        "authority": "NCEP Adult Treatment Panel III",
    },
    "blood_pressure": {
        "unit": "mmHg",
        "normal_min": 90.0,
        "normal_max": 119.0,
        "borderline_max": 129.0,
        "critical_min": 70.0,
        "critical_max": 180.0,
        "authority": "American Heart Association (AHA)",
    },
    "creatinine": {
        "unit": "mg/dL",
        "normal_min": 0.6,
        "normal_max": 1.3,
        "borderline_max": 1.7,
        "critical_min": 0.3,
        "critical_max": 4.0,
        "authority": "KDIGO Clinical Practice Guideline",
    },
    "alt": {
        "unit": "IU/L",
        "normal_min": 7.0,
        "normal_max": 35.0,
        "borderline_max": 70.0,
        "critical_min": 2.0,
        "critical_max": 500.0,
        "authority": "AASLD Practice Guidelines",
    },
}


def clinical_reference_lookup(
    biomarker_name: str,
    value: float,
    unit: Optional[str] = None,
) -> Dict[str, Any]:
    """
    MCP Tool 1:
    Lookup clinical reference range and assess clinical risk classification.
    Returns: NORMAL, BORDERLINE, ELEVATED, or CRITICAL along with reference range and guidelines.
    """
    clean_name = biomarker_name.lower().replace("-", " ").replace("_", " ").strip()
    # Match against catalog keys
    matched_key = None
    for k in REFERENCE_CATALOG:
        k_normalized = k.replace("_", " ")
        if k_normalized in clean_name or clean_name in k_normalized:
            lipid_fraction = any(token in clean_name for token in ("ldl", "hdl", "vldl"))
            if k == "cholesterol" and lipid_fraction and "total" not in clean_name:
                continue
            matched_key = k
            break
        # Also support common synonyms
        if "systolic" in clean_name and k == "blood_pressure":
            matched_key = k
            break
        if ("sugar" in clean_name or "fasting" in clean_name) and k == "glucose":
            matched_key = k
            break

    if not matched_key:
        return {
            "biomarker": biomarker_name,
            "status": "UNKNOWN_BIOMARKER",
            "risk_level": "UNKNOWN",
            "message": f"Biomarker '{biomarker_name}' is not currently in the standard clinical reference database.",
            "reference_range": {"min": None, "max": None, "unit": unit or "N/A"},
        }

    info = REFERENCE_CATALOG[matched_key]
    val = float(value)

    if val < info["critical_min"] or val >= info["critical_max"]:
        risk_level = "CRITICAL"
        status_desc = f"Critical value detected ({val} {info['unit']}). Immediate clinical attention advised."
    elif val > info["borderline_max"]:
        risk_level = "ELEVATED"
        status_desc = f"Elevated above clinical threshold ({val} > {info['normal_max']} {info['unit']})."
    elif val > info["normal_max"]:
        risk_level = "BORDERLINE"
        status_desc = f"Borderline value ({val} {info['unit']}). Monitoring and lifestyle review recommended."
    elif val < info["normal_min"]:
        risk_level = "BORDERLINE"
        status_desc = f"Below standard reference range ({val} < {info['normal_min']} {info['unit']})."
    else:
        risk_level = "NORMAL"
        status_desc = f"Value is within healthy clinical reference range ({info['normal_min']} - {info['normal_max']} {info['unit']})."

    return {
        "biomarker": biomarker_name,
        "standardized_name": matched_key,
        "value": val,
        "unit": info["unit"],
        "risk_level": risk_level,
        "status_description": status_desc,
        "reference_range": {
            "min": info["normal_min"],
            "max": info["normal_max"],
            "borderline_threshold": info["borderline_max"],
            "unit": info["unit"],
        },
        "authority": info["authority"],
    }


def clinical_literature_search(
    query: str,
    biomarker_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    MCP Tool 2:
    Performs medical literature and web search.
    If TAVILY_API_KEY is configured, queries Tavily Search API.
    Otherwise, extracts authoritative medical excerpts from local clinical guidelines corpus.
    """
    tavily_api_key = os.environ.get("TAVILY_API_KEY")

    # If Tavily is enabled and key is provided, perform live web search
    if tavily_api_key and tavily_api_key.strip() and not tavily_api_key.startswith("your_"):
        try:
            req_data = json.dumps({
                "api_key": tavily_api_key,
                "query": query,
                "search_depth": "basic",
                "include_answer": True,
                "max_results": 3,
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.tavily.com/search",
                data=req_data,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                return {
                    "source": "tavily_web_search",
                    "answer": result.get("answer", ""),
                    "results": [
                        {"title": r.get("title"), "url": r.get("url"), "content": r.get("content")}
                        for r in result.get("results", [])
                    ],
                }
        except Exception as e:
            # Fallback to local knowledge base gracefully if network or key fails
            pass

    # Authoritative offline literature fallback (ADA, AHA, WHO)
    matched_docs = []
    clean_b = (biomarker_name or "").lower().strip()
    for doc in CLINICAL_DOCUMENTS:
        if clean_b and doc["metadata"]["biomarker"] == clean_b:
            matched_docs.append(doc)
        elif query.lower() in doc["content"].lower():
            matched_docs.append(doc)

    if not matched_docs:
        matched_docs = CLINICAL_DOCUMENTS[:2]

    return {
        "source": "clinical_practice_guidelines",
        "query": query,
        "results": [
            {
                "title": d["title"],
                "authority": d["metadata"]["authority"],
                "excerpt": d["content"],
            }
            for d in matched_docs[:2]
        ],
    }

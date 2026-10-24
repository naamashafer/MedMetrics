"""
MedMetrics Custom MCP Tools.
Implements the domain logic for the two custom MCP tools required by the specification:
1. patient_history_comparison - Compares a value with the patient's earlier results.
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


def patient_history_comparison(
    patient_id: str,
    biomarker_name: str,
    value: float,
    unit: str = "",
    measured_at: str = "",
    biomarker_id: str = "",
    prior_measurements: Optional[list] = None,
    history_loader=None,
) -> Dict[str, Any]:
    """Compare one result with the same patient's earlier results of that biomarker."""
    if prior_measurements is None and history_loader is not None:
        prior_measurements = history_loader(patient_id, biomarker_name, biomarker_id)
    prior = []
    for item in prior_measurements or []:
        if biomarker_id and str(item.get("biomarker_id") or "") == biomarker_id:
            continue
        try:
            prior.append({
                "biomarker_id": str(item.get("biomarker_id") or ""),
                "value": float(item.get("value")),
                "unit": str(item.get("unit") or ""),
                "measured_at": str(item.get("measured_at") or ""),
            })
        except (TypeError, ValueError):
            continue
    if measured_at:
        prior = [
            row for row in prior
            if not row["measured_at"] or row["measured_at"] <= measured_at
        ]
    prior.sort(key=lambda row: row["measured_at"])
    current = float(value)
    recent = prior[-5:]
    if not prior:
        direction = "אין היסטוריה"
        delta = None
        last_value = None
    else:
        last_value = prior[-1]["value"]
        delta = round(current - last_value, 4)
        if abs(delta) < 0.0001:
            direction = "יציבות"
        elif delta > 0:
            direction = "עלייה"
        else:
            direction = "ירידה"
    return {
        "patient_id": patient_id,
        "biomarker_name": biomarker_name,
        "current_value": current,
        "unit": unit,
        "measured_at": measured_at,
        "previous_count": len(prior),
        "previous": recent,
        "last_value": last_value,
        "delta": delta,
        "direction": direction,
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

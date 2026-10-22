"""
LangGraph Agent State representation for MedMetrics Clinical Evaluator.
Tracks state evolution across RAG retrieval, MCP tool execution, and clinical synthesis.
"""

from typing import TypedDict, List, Dict, Any, Optional


class BiomarkerEvaluationState(TypedDict):
    # Input biomarker record
    biomarker_id: str
    patient_id: str
    biomarker_name: str
    value: float
    unit: str
    measured_at: str
    notes: str

    # Evaluation results collected across graph nodes
    reference_data: Dict[str, Any]
    rag_citations: List[Dict[str, Any]]
    web_findings: str
    risk_level: str
    status: str
    clinical_summary: str
    confidence_score: float
    requires_doctor_review: bool
    skip_evaluation: bool

import json
import uuid
from datetime import datetime, timezone
from dataclasses import dataclass, asdict, field
from typing import Any, Dict, Optional


@dataclass
class DomainEvent:
    event_type: str
    stream_id: str
    stream_type: str
    payload: Dict[str, Any]
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    version: int = 1
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DomainEvent":
        raw_created_at = data.get("created_at")
        if hasattr(raw_created_at, "isoformat"):
            created_at_str = raw_created_at.isoformat()
        elif raw_created_at:
            created_at_str = str(raw_created_at)
        else:
            created_at_str = datetime.now(timezone.utc).isoformat()

        return cls(
            event_id=data["event_id"],
            stream_id=data["stream_id"],
            stream_type=data["stream_type"],
            version=data.get("version", 1),
            event_type=data["event_type"],
            payload=json.loads(data["payload"]) if isinstance(data["payload"], str) else data["payload"],
            metadata=json.loads(data["metadata"]) if isinstance(data.get("metadata"), str) else data.get("metadata", {}),
            created_at=created_at_str,
        )


def create_biomarker_recorded_event(
    biomarker_id: str,
    patient_id: str,
    biomarker_name: str,
    value: float,
    unit: str,
    measured_at: Optional[str] = None,
    notes: str = "",
) -> DomainEvent:
    return DomainEvent(
        event_type="BiomarkerRecorded",
        stream_id=biomarker_id,
        stream_type="BIOMARKER",
        payload={
            "biomarker_id": biomarker_id,
            "patient_id": patient_id,
            "biomarker_name": biomarker_name,
            "value": float(value),
            "unit": unit,
            "measured_at": measured_at or datetime.now(timezone.utc).isoformat(),
            "notes": notes,
        },
        metadata={"recorded_by": patient_id, "actor_role": "PATIENT"},
    )


def create_evaluation_requested_event(biomarker_id: str) -> DomainEvent:
    return DomainEvent(
        event_type="EvaluationRequested",
        stream_id=biomarker_id,
        stream_type="BIOMARKER",
        payload={
            "biomarker_id": biomarker_id,
            "queued_at": datetime.now(timezone.utc).isoformat(),
        },
        metadata={"recorded_by": "system", "actor_role": "SYSTEM"},
    )


def create_biomarker_evaluated_event(
    biomarker_id: str,
    risk_level: str,
    status: str,
    reference_range: Dict[str, Any],
    clinical_summary: str,
    rag_citations: list = None,
    web_findings: str = "",
    confidence_score: float = 1.0,
) -> DomainEvent:
    return DomainEvent(
        event_type="BiomarkerEvaluated",
        stream_id=biomarker_id,
        stream_type="BIOMARKER",
        payload={
            "biomarker_id": biomarker_id,
            "risk_level": risk_level,
            "status": status,
            "reference_range": reference_range,
            "clinical_summary": clinical_summary,
            "rag_citations": rag_citations or [],
            "web_findings": web_findings,
            "confidence_score": confidence_score,
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
        },
        metadata={"recorded_by": "LangGraph-AI-Agent", "actor_role": "AI_SYSTEM"},
    )


def create_lab_report_imported_event(
    report_id: str,
    patient_id: str,
    filename: str,
    sha256: str,
    biomarker_ids: list,
) -> DomainEvent:
    return DomainEvent(
        event_type="LabReportImported",
        stream_id=report_id,
        stream_type="LAB_REPORT",
        payload={
            "report_id": report_id,
            "patient_id": patient_id,
            "filename": filename,
            "sha256": sha256,
            "biomarker_ids": list(biomarker_ids),
            "imported_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        metadata={"recorded_by": patient_id, "actor_role": "USER"},
    )


def create_clinician_reviewed_event(
    biomarker_id: str,
    clinician_id: str,
    decision: str,
    clinician_notes: str = "",
) -> DomainEvent:
    return DomainEvent(
        event_type="ClinicianReviewed",
        stream_id=biomarker_id,
        stream_type="BIOMARKER",
        payload={
            "biomarker_id": biomarker_id,
            "clinician_id": clinician_id,
            "decision": decision,
            "clinician_notes": clinician_notes,
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
        },
        metadata={"recorded_by": clinician_id, "actor_role": "CLINICIAN"},
    )

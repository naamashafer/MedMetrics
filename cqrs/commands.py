import uuid
from typing import Optional, Dict, Any
from cqrs.events import (
    create_biomarker_recorded_event,
    create_biomarker_evaluated_event,
    create_clinician_reviewed_event,
    create_evaluation_requested_event,
    create_lab_report_imported_event,
)
from cqrs.event_store import EventStore
from cqrs.projections import BiomarkerReadModel


class RecordBiomarkerCommand:
    def __init__(
        self,
        biomarker_name: str,
        value: float,
        unit: str,
        patient_id: str = "default_patient",
        measured_at: Optional[str] = None,
        notes: str = "",
        biomarker_id: Optional[str] = None,
    ):
        self.biomarker_id = biomarker_id or f"bio-{uuid.uuid4().hex[:8]}"
        self.patient_id = patient_id
        self.biomarker_name = biomarker_name
        self.value = float(value)
        self.unit = unit
        self.measured_at = measured_at
        self.notes = notes


class EvaluateBiomarkerCommand:
    def __init__(
        self,
        biomarker_id: str,
        risk_level: str,
        status: str,
        reference_range: Dict[str, Any],
        clinical_summary: str,
        rag_citations: list = None,
        web_findings: str = "",
        confidence_score: float = 1.0,
    ):
        self.biomarker_id = biomarker_id
        self.risk_level = risk_level
        self.status = status
        self.reference_range = reference_range
        self.clinical_summary = clinical_summary
        self.rag_citations = rag_citations or []
        self.web_findings = web_findings
        self.confidence_score = confidence_score


class ImportLabReportCommand:
    def __init__(
        self,
        patient_id: str,
        filename: str,
        sha256: str,
        rows: list,
        measured_at: Optional[str] = None,
    ):
        self.patient_id = patient_id
        self.filename = filename
        self.sha256 = sha256
        self.rows = rows or []
        self.measured_at = measured_at


class ReviewBiomarkerCommand:
    def __init__(
        self,
        biomarker_id: str,
        clinician_id: str,
        decision: str,
        clinician_notes: str = "",
    ):
        self.biomarker_id = biomarker_id
        self.clinician_id = clinician_id
        self.decision = decision
        self.clinician_notes = clinician_notes


class CommandHandler:
    def __init__(self, event_store: EventStore, read_model: BiomarkerReadModel):
        self.event_store = event_store
        self.read_model = read_model

    def handle(self, command):
        if isinstance(command, RecordBiomarkerCommand):
            event = create_biomarker_recorded_event(
                biomarker_id=command.biomarker_id,
                patient_id=command.patient_id,
                biomarker_name=command.biomarker_name,
                value=command.value,
                unit=command.unit,
                measured_at=command.measured_at,
                notes=command.notes,
            )
            saved_event = self.event_store.append(event)
            self.read_model.apply_event(saved_event)
            self._queue_evaluation(command.biomarker_id)
            return self.read_model.get_by_id(command.biomarker_id)

        elif isinstance(command, EvaluateBiomarkerCommand):
            stream = self.event_store.get_stream(command.biomarker_id)
            if not stream:
                raise ValueError(f"Biomarker '{command.biomarker_id}' does not exist")
            if any(event.event_type == "BiomarkerEvaluated" for event in stream):
                raise ValueError(f"Biomarker '{command.biomarker_id}' is already evaluated")

            event = create_biomarker_evaluated_event(
                biomarker_id=command.biomarker_id,
                risk_level=command.risk_level,
                status=command.status,
                reference_range=command.reference_range,
                clinical_summary=command.clinical_summary,
                rag_citations=command.rag_citations,
                web_findings=command.web_findings,
                confidence_score=command.confidence_score,
            )
            saved_event = self.event_store.append(event)
            self.read_model.apply_event(saved_event)
            return self.read_model.get_by_id(command.biomarker_id)

        elif isinstance(command, ImportLabReportCommand):
            if not command.rows:
                raise ValueError("At least one lab row is required")

            normalized = []
            for row in command.rows:
                name = str(row.get("biomarker_name") or "").strip()
                unit = str(row.get("unit") or "").strip()
                if not name or not unit or row.get("value") is None:
                    raise ValueError("biomarker_name, value, and unit are required")
                try:
                    value = float(row["value"])
                except (TypeError, ValueError) as exc:
                    raise ValueError("value must be a number") from exc
                normalized.append((name, value, unit))

            report_id = f"report-{uuid.uuid4().hex[:8]}"
            biomarker_ids = [f"bio-{uuid.uuid4().hex[:8]}" for _ in normalized]
            report_event = create_lab_report_imported_event(
                report_id=report_id,
                patient_id=command.patient_id,
                filename=command.filename,
                sha256=command.sha256,
                biomarker_ids=biomarker_ids,
            )
            saved_report = self.event_store.append(report_event)
            self.read_model.apply_event(saved_report)

            for biomarker_id, (name, value, unit) in zip(biomarker_ids, normalized):
                event = create_biomarker_recorded_event(
                    biomarker_id=biomarker_id,
                    patient_id=command.patient_id,
                    biomarker_name=name,
                    value=value,
                    unit=unit,
                    measured_at=command.measured_at,
                    notes=f"יובא מדוח PDF: {command.filename} ({report_id})",
                )
                saved = self.event_store.append(event)
                self.read_model.apply_event(saved)
                self._queue_evaluation(biomarker_id)

            return {"report_id": report_id, "biomarker_ids": biomarker_ids}

        elif isinstance(command, ReviewBiomarkerCommand):
            stream = self.event_store.get_stream(command.biomarker_id)
            if not stream:
                raise ValueError(f"Biomarker '{command.biomarker_id}' does not exist")

            event = create_clinician_reviewed_event(
                biomarker_id=command.biomarker_id,
                clinician_id=command.clinician_id,
                decision=command.decision,
                clinician_notes=command.clinician_notes,
            )
            saved_event = self.event_store.append(event)
            self.read_model.apply_event(saved_event)
            return self.read_model.get_by_id(command.biomarker_id)

        raise TypeError(f"Unsupported command: {type(command).__name__}")

    def _queue_evaluation(self, biomarker_id: str) -> None:
        requested = create_evaluation_requested_event(biomarker_id)
        saved = self.event_store.append(requested)
        self.read_model.apply_event(saved)

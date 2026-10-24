from typing import Dict, List, Optional
from datetime import datetime, timezone
from cqrs.events import DomainEvent


class BiomarkerReadModel:
    def __init__(self):
        # Key: biomarker_id, Value: dict containing projection view
        self._views: Dict[str, dict] = {}
        self.sync_token: Optional[str] = None

    def apply_event(self, event: DomainEvent):
        p = event.payload
        b_id = p.get("biomarker_id")
        if not b_id:
            return

        if event.event_type == "BiomarkerRecorded":
            self._views[b_id] = {
                "biomarker_id": b_id,
                "patient_id": p.get("patient_id", "anonymous"),
                "biomarker_name": p.get("biomarker_name"),
                "value": p.get("value"),
                "unit": p.get("unit"),
                "measured_at": p.get("measured_at"),
                "notes": p.get("notes", ""),
                "current_status": "PENDING_EVALUATION",
                "risk_level": "UNKNOWN",
                "ai_summary": None,
                "reference_range": None,
                "clinician_decision": None,
                "clinician_notes": None,
                "last_updated_at": event.created_at,
                "event_count": 1,
            }

        elif event.event_type == "BiomarkerEvaluated":
            view = self._views.get(b_id)
            if not view:
                # In case events arrived out of order or reconstructed
                view = {"biomarker_id": b_id, "event_count": 0}
                self._views[b_id] = view

            view["current_status"] = p.get("status", "EVALUATED")
            view["risk_level"] = p.get("risk_level", "NORMAL")
            view["ai_summary"] = p.get("clinical_summary")
            view["reference_range"] = p.get("reference_range")
            view["confidence_score"] = p.get("confidence_score", 1.0)
            view["rag_citations"] = p.get("rag_citations", [])
            view["web_findings"] = p.get("web_findings", "")
            view["last_updated_at"] = event.created_at
            view["event_count"] = view.get("event_count", 0) + 1

        elif event.event_type == "ClinicianReviewed":
            view = self._views.get(b_id)
            if view:
                view["current_status"] = "REVIEWED"
                view["clinician_id"] = p.get("clinician_id")
                view["clinician_decision"] = p.get("decision")
                view["clinician_notes"] = p.get("clinician_notes")
                view["last_updated_at"] = event.created_at
                view["event_count"] = view.get("event_count", 0) + 1

    def get_by_id(self, biomarker_id: str) -> Optional[dict]:
        return self._views.get(biomarker_id)

    def list_all(
        self,
        patient_id: Optional[str] = None,
        biomarker_name: Optional[str] = None,
        risk_level: Optional[str] = None,
        measured_from: Optional[str] = None,
        measured_to: Optional[str] = None,
        biomarker_ids: Optional[List[str]] = None,
    ) -> List[dict]:
        results = list(self._views.values())

        if patient_id:
            results = [r for r in results if r.get("patient_id") == patient_id]
        if biomarker_name:
            results = [
                r for r in results
                if biomarker_name.lower() in str(r.get("biomarker_name", "")).lower()
            ]
        if risk_level:
            results = [r for r in results if r.get("risk_level") == risk_level]
        if biomarker_ids is not None:
            allowed = set(biomarker_ids)
            results = [r for r in results if r.get("biomarker_id") in allowed]
        if measured_from or measured_to:
            start = (measured_from or "")[:10]
            end = (measured_to or "")[:10]
            dated = []
            for row in results:
                stamp = str(row.get("measured_at") or "")[:10]
                if len(stamp) < 10:
                    continue
                if start and stamp < start:
                    continue
                if end and stamp > end:
                    continue
                dated.append(row)
            results = dated

        # Sort by measured_at descending
        results.sort(key=lambda x: x.get("measured_at", ""), reverse=True)
        return results

    def get_dashboard_stats(self, patient_id: Optional[str] = None) -> dict:
        views = list(self._views.values())
        if patient_id:
            views = [v for v in views if v.get("patient_id") == patient_id]
        total = len(views)
        pending_eval = sum(1 for v in views if v.get("current_status") == "PENDING_EVALUATION")
        evaluated = sum(1 for v in views if v.get("current_status") == "EVALUATED")
        reviewed = sum(1 for v in views if v.get("current_status") == "REVIEWED")
        critical = sum(1 for v in views if v.get("risk_level") == "CRITICAL")
        elevated = sum(1 for v in views if v.get("risk_level") == "ELEVATED")
        normal = sum(1 for v in views if v.get("risk_level") == "NORMAL")

        return {
            "total_biomarkers": total,
            "pending_ai_evaluations": pending_eval,
            "pending_clinician_reviews": evaluated,
            "reviewed_by_clinicians": reviewed,
            "risk_distribution": {
                "critical": critical,
                "elevated": elevated,
                "normal": normal,
                "unknown": total - (critical + elevated + normal),
            },
        }

    def rebuild_from_events(self, events: List[DomainEvent]):
        """Event Replay: Reconstructs entire read model from scratch."""
        self._views.clear()
        for event in events:
            self.apply_event(event)

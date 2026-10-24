from datetime import datetime, timedelta, timezone
from typing import Optional, List, Tuple
from cqrs.projections import BiomarkerReadModel
from cqrs.event_store import EventStore


class GetBiomarkerByIdQuery:
    def __init__(self, biomarker_id: str):
        self.biomarker_id = biomarker_id


class ListBiomarkersQuery:
    def __init__(
        self,
        patient_id: Optional[str] = None,
        biomarker_name: Optional[str] = None,
        risk_level: Optional[str] = None,
        measured_from: Optional[str] = None,
        measured_to: Optional[str] = None,
        biomarker_ids: Optional[List[str]] = None,
    ):
        self.patient_id = patient_id
        self.biomarker_name = biomarker_name
        self.risk_level = risk_level
        self.measured_from = measured_from
        self.measured_to = measured_to
        self.biomarker_ids = biomarker_ids


def interpret_free_text_window(text: str, today=None) -> Tuple[Optional[str], Optional[str]]:
    """Turn a short Hebrew or English phrase into an inclusive date window."""
    if not text:
        return None, None
    today = today or datetime.now(timezone.utc).date()
    lowered = text.lower()
    days = None
    if (
        any(phrase in text for phrase in ("שלושת החודשים", "שלושה חודשים", "3 החודשים"))
        or "last 3 months" in lowered
        or "3 months" in lowered
    ):
        days = 90
    elif "חודש אחרון" in text or "בחודש האחרון" in text or "last month" in lowered:
        days = 30
    elif "שבוע אחרון" in text or "בשבוע האחרון" in text or "last week" in lowered:
        days = 7
    if days is None:
        return None, None
    return (today - timedelta(days=days)).isoformat(), today.isoformat()


class GetDashboardStatsQuery:
    def __init__(self, patient_id: Optional[str] = None):
        self.patient_id = patient_id


class GetBiomarkerHistoryQuery:
    """Audit trail query: Retrieves the full immutable sequence of events for a biomarker."""
    def __init__(self, biomarker_id: str):
        self.biomarker_id = biomarker_id


class QueryHandler:
    def __init__(self, read_model: BiomarkerReadModel, event_store: EventStore):
        self.read_model = read_model
        self.event_store = event_store

    def handle(self, query):
        if isinstance(query, GetBiomarkerByIdQuery):
            return self.read_model.get_by_id(query.biomarker_id)

        elif isinstance(query, ListBiomarkersQuery):
            return self.read_model.list_all(
                patient_id=query.patient_id,
                biomarker_name=query.biomarker_name,
                risk_level=query.risk_level,
                measured_from=query.measured_from,
                measured_to=query.measured_to,
                biomarker_ids=query.biomarker_ids,
            )

        elif isinstance(query, GetDashboardStatsQuery):
            return self.read_model.get_dashboard_stats(patient_id=query.patient_id)

        elif isinstance(query, GetBiomarkerHistoryQuery):
            events = self.event_store.get_stream(query.biomarker_id)
            return [e.to_dict() for e in events]

        raise TypeError(f"Unsupported query: {type(query).__name__}")

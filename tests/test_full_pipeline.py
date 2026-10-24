"""
Comprehensive Test Suite for MedMetrics System using standard unittest.
Validates CQRS, Event Sourcing, Event Replay, Vector RAG (ChromaDB),
MCP Service, LangGraph Clinical Agent, and Flask API endpoints.
"""

import io
import os
import unittest
from datetime import datetime, timedelta, timezone
from app import create_app
from cqrs.events import (
    create_biomarker_recorded_event,
    create_biomarker_evaluated_event,
    create_clinician_reviewed_event,
)
from cqrs.event_store import EventStore
from cqrs.projections import BiomarkerReadModel
from cqrs.commands import (
    CommandHandler,
    RecordBiomarkerCommand,
    EvaluateBiomarkerCommand,
    ReviewBiomarkerCommand,
    ImportLabReportCommand,
)
from lab_import.parser import inspect_pdf, parse_report_text
from lab_import.sample_pdf import SAMPLE_LINES, build_text_pdf
from agent.gemini_eval import parse_gemini_evaluation
from cqrs.queries import QueryHandler, GetBiomarkerByIdQuery, ListBiomarkersQuery, GetDashboardStatsQuery, GetBiomarkerHistoryQuery
from rag.vector_store import ClinicalVectorStore
from mcp_service.server import MCPServer
from agent.graph import ClinicalEvaluationAgent


class TestCQRSAndEventSourcing(unittest.TestCase):
    def test_record_biomarker_command_and_replay(self):
        store = EventStore("sqlite:///:memory:")
        read_model = BiomarkerReadModel()
        commands = CommandHandler(store, read_model)

        # 1. Record Biomarker
        cmd1 = RecordBiomarkerCommand(
            biomarker_name="Glucose",
            value=185.0,
            unit="mg/dL",
            patient_id="PAT-TEST-01",
            notes="Morning fasting check",
        )
        entry1 = commands.handle(cmd1)
        b_id = entry1["biomarker_id"]
        self.assertEqual(entry1["current_status"], "PENDING_EVALUATION")
        self.assertEqual(entry1["event_count"], 1)

        # 2. Evaluate Biomarker
        cmd2 = EvaluateBiomarkerCommand(
            biomarker_id=b_id,
            risk_level="ELEVATED",
            status="REQUIRES_REVIEW",
            reference_range={"min": 70, "max": 99, "unit": "mg/dL"},
            clinical_summary="Glucose is elevated above 99 mg/dL threshold.",
            rag_citations=["ADA Standards of Care 2024"],
        )
        entry2 = commands.handle(cmd2)
        self.assertEqual(entry2["risk_level"], "ELEVATED")
        self.assertEqual(entry2["current_status"], "REQUIRES_REVIEW")
        self.assertEqual(entry2["event_count"], 2)
        stream_types = [event.event_type for event in store.get_stream(b_id)]
        self.assertEqual(stream_types[:2], ["BiomarkerRecorded", "EvaluationRequested"])
        with self.assertRaises(ValueError):
            commands.handle(cmd2)

        # 3. Clinician Review
        cmd3 = ReviewBiomarkerCommand(
            biomarker_id=b_id,
            clinician_id="DOC-99",
            decision="APPROVED",
            clinician_notes="Schedule HbA1c and dietary plan.",
        )
        entry3 = commands.handle(cmd3)
        self.assertEqual(entry3["current_status"], "REVIEWED")
        self.assertEqual(entry3["clinician_decision"], "APPROVED")
        self.assertEqual(entry3["event_count"], 3)

        # 4. Verify Event Replay: Fresh read model rebuilt from scratch
        fresh_read_model = BiomarkerReadModel()
        all_events = store.get_all_events()
        fresh_read_model.rebuild_from_events(all_events)

        rebuilt_entry = fresh_read_model.get_by_id(b_id)
        self.assertIsNotNone(rebuilt_entry)
        self.assertEqual(rebuilt_entry["current_status"], "REVIEWED")
        self.assertEqual(rebuilt_entry["clinician_notes"], "Schedule HbA1c and dietary plan.")
        self.assertEqual(rebuilt_entry["event_count"], 3)


class TestVectorRAGAndMCP(unittest.TestCase):
    def test_vector_store_retrieval(self):
        vstore = ClinicalVectorStore(persist_directory="vector_store")
        self.assertGreaterEqual(vstore.count(), 6)

        results = vstore.search_guidelines("fasting glucose diabetes criteria", n_results=2)
        self.assertGreater(len(results), 0)
        doc_texts = " ".join([r["content"] for r in results])
        self.assertTrue("Glucose" in doc_texts or "ADA" in doc_texts)

    def test_mcp_server_tools(self):
        mcp = MCPServer()
        tools_list = mcp.list_tools()
        self.assertGreaterEqual(len(tools_list["tools"]), 2)
        tool_names = [t["name"] for t in tools_list["tools"]]
        self.assertIn("patient_history_comparison", tool_names)
        self.assertIn("clinical_literature_search", tool_names)
        self.assertNotIn("clinical_reference_lookup", tool_names)

        rising = mcp.call_tool("patient_history_comparison", {
            "patient_id": "patient-001",
            "biomarker_name": "Glucose",
            "value": 180,
            "unit": "mg/dL",
            "measured_at": "2026-03-01T08:00:00",
            "prior_measurements": [
                {"value": 90, "unit": "mg/dL", "measured_at": "2026-01-01T08:00:00"},
                {"value": 140, "unit": "mg/dL", "measured_at": "2026-02-01T08:00:00"},
            ],
        })
        text = rising["content"][0]["text"]
        self.assertIn("עלייה", text)
        self.assertIn("40.0", text)

        falling = mcp.call_tool("patient_history_comparison", {
            "patient_id": "patient-001",
            "biomarker_name": "Hemoglobin",
            "value": 10,
            "unit": "g/dL",
            "measured_at": "2026-03-01T08:00:00",
            "prior_measurements": [
                {"value": 13.2, "unit": "g/dL", "measured_at": "2026-01-01T08:00:00"},
            ],
        })
        self.assertIn("ירידה", falling["content"][0]["text"])

        stable = mcp.call_tool("patient_history_comparison", {
            "patient_id": "patient-001",
            "biomarker_name": "TSH",
            "value": 2.5,
            "measured_at": "2026-03-01T08:00:00",
            "prior_measurements": [
                {"value": 2.5, "measured_at": "2026-01-01T08:00:00"},
            ],
        })
        self.assertIn("יציבות", stable["content"][0]["text"])


class TestLangGraphAgent(unittest.TestCase):
    def test_agent_evaluates_abnormal_value(self):
        agent = ClinicalEvaluationAgent()
        seen = []
        original = agent.mcp.handle_request

        def spy(payload):
            self.assertEqual(payload["method"], "tools/call")
            seen.append(payload["params"]["name"])
            return original(payload)

        agent.mcp.handle_request = spy
        agent._call_gemini_json = lambda prompt: (
            '{"risk_level":"ELEVATED","reference_range":{"min":70,"max":99,"unit":"mg/dL"},'
            '"clinical_summary":"גלוקוז 240 דורש מעקב","rag_sources":[]}'
        )
        result = agent.evaluate({
            "biomarker_id": "bio-test-agent",
            "biomarker_name": "Glucose",
            "value": 240.0,
            "unit": "mg/dL",
        })
        self.assertIn(result["risk_level"], ("ELEVATED", "CRITICAL"))
        self.assertEqual(result["status"], "REQUIRES_REVIEW")
        self.assertGreater(len(result["rag_citations"]), 0)
        self.assertTrue(
            "Glucose" in result["clinical_summary"]
            or "גלוקוז" in result["clinical_summary"]
            or len(result["clinical_summary"]) > 20
        )
        self.assertEqual(seen, ["patient_history_comparison", "clinical_literature_search"])


class TestEndToEndAPI(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.client = self.app.test_client()

    def test_full_user_lifecycle_via_http(self):
        # 1. Check health
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["status"], "ok")

        # 2. Record Biomarker
        res = self.client.post("/biomarkers", json={
            "patient_id": "PAT-E2E-99",
            "name": "Blood Pressure Systolic",
            "value": 155,
            "unit": "mmHg",
            "notes": "Routine clinic measurement",
        })
        self.assertEqual(res.status_code, 201)
        data = res.get_json()
        b_id = data["biomarker_id"]
        self.assertEqual(data["current_status"], "PENDING_EVALUATION")

        # 3. Verify Agent Worker detects pending
        res = self.client.get("/agent/status")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b_id, res.get_json()["pending_biomarkers"])

        # 4. HTTP accepts the queue and returns before Gemini runs.
        res = self.client.post("/agent/process-pending")
        self.assertEqual(res.status_code, 202)
        self.assertEqual(res.get_json()["evaluations_processed"], 0)
        worker = self.app.extensions["ai_worker"]
        worker.agent._call_gemini_json = lambda prompt: (
            '{"risk_level":"ELEVATED","reference_range":{"min":90,"max":120,"unit":"mmHg"},'
            '"clinical_summary":"לחץ דם גבוה","rag_sources":[]}'
        )
        self.assertGreaterEqual(worker.process_pending_once(), 1)

        # 5. Verify evaluated state
        res = self.client.get(f"/biomarkers/{b_id}")
        self.assertEqual(res.status_code, 200)
        evaluated = res.get_json()
        self.assertEqual(evaluated["current_status"], "REQUIRES_REVIEW")

        # 6. Clinician review
        res = self.client.post(f"/biomarkers/{b_id}/review", json={
            "clinician_id": "DR-LEVI",
            "decision": "APPROVED",
            "clinician_notes": "Prescribe medication and follow-up in 2 weeks.",
        })
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["current_status"], "REVIEWED")

        # 7. Check Audit Trail History (Event Sourcing)
        res = self.client.get(f"/biomarkers/{b_id}/history")
        self.assertEqual(res.status_code, 200)
        history = res.get_json()
        self.assertEqual(history["events_count"], 4)
        events = history["event_stream"]
        self.assertEqual(events[0]["event_type"], "BiomarkerRecorded")
        self.assertEqual(events[1]["event_type"], "EvaluationRequested")
        self.assertEqual(events[2]["event_type"], "BiomarkerEvaluated")
        self.assertEqual(events[3]["event_type"], "ClinicianReviewed")

        # 8. Dashboard stats query
        res = self.client.get("/dashboard/stats")
        self.assertEqual(res.status_code, 200)
        stats = res.get_json()
        self.assertGreaterEqual(stats["total_biomarkers"], 1)

    def test_date_filter_and_hebrew_semantic_search(self):
        self.client.get("/login/quick/patient-001")
        now = datetime.now(timezone.utc)
        recent = (now - timedelta(days=10)).isoformat()
        old = (now - timedelta(days=200)).isoformat()
        self.client.post("/biomarkers", json={
            "patient_id": "patient-001",
            "name": "Glucose",
            "value": 187.5,
            "unit": "mg/dL",
            "measured_at": recent,
        })
        self.client.post("/biomarkers", json={
            "patient_id": "patient-001",
            "name": "Glucose",
            "value": 64.25,
            "unit": "mg/dL",
            "measured_at": old,
        })

        by_date = self.client.get("/biomarkers-view", query_string={
            "measured_from": (now - timedelta(days=90)).date().isoformat(),
        })
        dated_html = by_date.get_data(as_text=True)
        self.assertIn("187.5", dated_html)
        self.assertNotIn("64.25", dated_html)

        by_phrase = self.client.get("/biomarkers-view", query_string={
            "q": "סוכר בשלושת החודשים האחרונים",
        })
        phrase_html = by_phrase.get_data(as_text=True)
        self.assertEqual(by_phrase.status_code, 200)
        self.assertIn("187.5", phrase_html)
        self.assertNotIn("64.25", phrase_html)


class TestLabReportImport(unittest.TestCase):
    def test_parser_maps_hebrew_aliases_and_keeps_other_rows(self):
        parsed = parse_report_text(
            "גלוקוז 5.8 mmol/L\n"
            "SGPT 52 IU/L\n"
            "LDL Cholesterol 160 mg/dL\n"
            "המוגלובין 13.2 g/dL\n"
            "מכון מור\n"
            "70-99\n"
        )
        by_name = {row["biomarker_name"]: row for row in parsed["rows"]}
        self.assertAlmostEqual(by_name["Glucose"]["value"], 104.51, places=2)
        self.assertEqual(by_name["Glucose"]["unit"], "mg/dL")
        self.assertTrue(by_name["Glucose"]["catalog_match"])
        self.assertEqual(by_name["ALT"]["value"], 52.0)
        self.assertEqual(by_name["LDL Cholesterol"]["value"], 160.0)
        self.assertFalse(by_name["LDL Cholesterol"]["catalog_match"])
        self.assertIn("המוגלובין", by_name)
        unrecognized = " ".join(item["source_line"] for item in parsed["unrecognized"])
        self.assertIn("מכון מור", unrecognized)
        self.assertIn("70-99", unrecognized)

    def test_sample_pdf_extracts_catalog_and_other_rows(self):
        outcome = inspect_pdf(build_text_pdf(SAMPLE_LINES))
        self.assertNotIn("error", outcome)
        names = [row["biomarker_name"] for row in outcome["rows"]]
        self.assertIn("Glucose", names)
        self.assertIn("HbA1c", names)
        self.assertIn("Hemoglobin", names)
        self.assertIn("LDL Cholesterol", names)

    def test_invalid_pdf_and_gemini_payload(self):
        self.assertEqual(inspect_pdf(b"not a pdf")["error"], "not_pdf")
        self.assertIsNone(parse_gemini_evaluation("not json"))
        parsed = parse_gemini_evaluation(
            '{"risk_level":"ELEVATED","reference_range":{"min":12,"max":16,"unit":"g/dL"},'
            '"clinical_summary":"המוגלובין תקין-גבוה","rag_sources":[{"source":"WHO","excerpt":"adult range"}]}'
        )
        self.assertEqual(parsed["risk_level"], "ELEVATED")
        self.assertEqual(parsed["reference_range"]["unit"], "g/dL")

    def test_import_command_replays_without_updating_past_rows(self):
        store = EventStore("sqlite:///:memory:")
        read_model = BiomarkerReadModel()
        commands = CommandHandler(store, read_model)
        result = commands.handle(ImportLabReportCommand(
            patient_id="patient-001",
            filename="labs.pdf",
            sha256="abc",
            rows=[
                {"biomarker_name": "Glucose", "value": 145, "unit": "mg/dL"},
                {"biomarker_name": "Hemoglobin", "value": 13.2, "unit": "g/dL"},
            ],
        ))
        self.assertEqual(len(result["biomarker_ids"]), 2)
        self.assertTrue(result["report_id"].startswith("report-"))
        report_events = [event for event in store.get_all_events() if event.event_type == "LabReportImported"]
        self.assertEqual(len(report_events), 1)
        self.assertEqual(report_events[0].payload["sha256"], "abc")
        requested = [event for event in store.get_all_events() if event.event_type == "EvaluationRequested"]
        self.assertEqual(len(requested), 2)

        fresh = BiomarkerReadModel()
        fresh.rebuild_from_events(store.get_all_events())
        restored = fresh.get_by_id(result["biomarker_ids"][0])
        self.assertEqual(restored["biomarker_name"], "Glucose")
        self.assertEqual(restored["current_status"], "PENDING_EVALUATION")
        self.assertIn("labs.pdf", restored["notes"])

    def test_import_api_auth_and_pending_unknown_biomarker(self):
        app = create_app("testing")
        client = app.test_client()
        pdf = build_text_pdf(["Glucose 145 mg/dL", "Hemoglobin 13.2 g/dL"])

        anonymous = client.post(
            "/api/lab-reports/parse",
            data={"file": (io.BytesIO(pdf), "labs.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(anonymous.status_code, 302)

        client.get("/login/quick/patient-001")
        before = client.get("/health").get_json()["total_events_in_store"]
        parsed = client.post(
            "/api/lab-reports/parse",
            data={"file": (io.BytesIO(pdf), "labs.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(parsed.status_code, 200)
        body = parsed.get_json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(client.get("/health").get_json()["total_events_in_store"], before)

        rejected = client.post("/api/lab-reports/parse", data={"file": (io.BytesIO(b"hello"), "notes.txt")})
        self.assertEqual(rejected.status_code, 400)

        forbidden = client.post("/api/lab-reports/import", json={
            "patient_id": "other-patient",
            "filename": "labs.pdf",
            "sha256": body["sha256"],
            "rows": body["rows"],
        })
        self.assertEqual(forbidden.status_code, 400)

        created = client.post("/api/lab-reports/import", json={
            "patient_id": "patient-001",
            "filename": "labs.pdf",
            "sha256": body["sha256"],
            "rows": body["rows"],
        })
        self.assertEqual(created.status_code, 201)
        created_body = created.get_json()
        self.assertEqual(created_body["status"], "ok")
        self.assertEqual(len(created_body["biomarker_ids"]), 2)

        previous_key = os.environ.get("GEMINI_API_KEY")
        os.environ["GEMINI_API_KEY"] = ""
        try:
            accepted = client.post("/agent/process-pending")
            self.assertEqual(accepted.status_code, 202)
            processed_count = app.extensions["ai_worker"].process_pending_once()
            remaining = len(app.extensions["ai_worker"].find_pending_biomarkers())
        finally:
            if previous_key is None:
                os.environ.pop("GEMINI_API_KEY", None)
            else:
                os.environ["GEMINI_API_KEY"] = previous_key
        self.assertEqual(processed_count, 0)
        self.assertEqual(remaining, 2)

        statuses = {}
        for biomarker_id in created_body["biomarker_ids"]:
            item = client.get(f"/biomarkers/{biomarker_id}").get_json()
            statuses[item["biomarker_name"]] = item["current_status"]
        self.assertEqual(statuses["Glucose"], "PENDING_EVALUATION")
        self.assertEqual(statuses["Hemoglobin"], "PENDING_EVALUATION")

    def test_agent_accepts_valid_gemini_json_for_unknown_biomarker(self):
        agent = ClinicalEvaluationAgent()
        agent._call_gemini_json = lambda prompt: (
            '{"risk_level":"ELEVATED","reference_range":{"min":12,"max":16,"unit":"g/dL"},'
            '"clinical_summary":"המוגלובין דורש מעקב","rag_sources":[{"source":"WHO","excerpt":"adult hemoglobin"}]}'
        )
        result = agent.evaluate({
            "biomarker_id": "bio-hb",
            "biomarker_name": "Lipase",
            "value": 10.2,
            "unit": "g/dL",
        })
        self.assertFalse(result["skip_evaluation"])
        self.assertEqual(result["risk_level"], "ELEVATED")
        self.assertEqual(result["status"], "REQUIRES_REVIEW")
        self.assertEqual(result["reference_data"]["reference_range"]["max"], 16.0)


if __name__ == "__main__":
    unittest.main()

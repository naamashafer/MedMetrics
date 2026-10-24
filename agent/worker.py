"""
Background Worker Process for MedMetrics Autonomous AI Agent.
Runs independently of the Flask HTTP server.
Monitors the Event Store for unevaluated biomarkers, passes them through
the LangGraph Clinical Evaluation Agent (Vector RAG + MCP Tools), and
appends the resulting BiomarkerEvaluated domain event to the Event Store.
"""

import time
import logging
from typing import List, Set
from cqrs.event_store import EventStore
from cqrs.events import DomainEvent
from cqrs.commands import CommandHandler, EvaluateBiomarkerCommand
from cqrs.projections import BiomarkerReadModel
from agent.graph import ClinicalEvaluationAgent
from rag.vector_store import ClinicalVectorStore
from config import get_config

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] [AI-WORKER] %(message)s")
logger = logging.getLogger("ai_worker")


class AIBackgroundWorker:
    def __init__(
        self,
        config_name: str = None,
        poll_interval_seconds: float = 2.0,
        event_store: EventStore = None,
        vector_store: ClinicalVectorStore = None,
    ):
        self.config = get_config(config_name)
        db_uri = self.config.SQLALCHEMY_DATABASE_URI
        self.event_store = event_store or EventStore(db_uri)
        self.read_model = BiomarkerReadModel()
        self.commands = CommandHandler(self.event_store, self.read_model)
        self.agent = ClinicalEvaluationAgent(
            vector_store=vector_store,
            history_loader=self._prior_measurements,
        )
        self.poll_interval_seconds = poll_interval_seconds
        self._running = False

    def find_pending_biomarkers(self) -> List[dict]:
        """
        Scans Event Store to find biomarkers recorded but not yet evaluated by AI.
        """
        all_events = self.event_store.get_all_events()

        recorded_streams = {}
        evaluated_stream_ids: Set[str] = set()

        for ev in all_events:
            s_id = ev.stream_id
            if ev.event_type == "BiomarkerRecorded":
                recorded_streams[s_id] = ev.payload
            elif ev.event_type == "BiomarkerEvaluated":
                evaluated_stream_ids.add(s_id)

        # Pending = recorded minus already evaluated
        pending_ids = set(recorded_streams.keys()) - evaluated_stream_ids
        return [recorded_streams[bid] for bid in pending_ids]

    def process_pending_once(self) -> int:
        """
        Runs one cycle of scanning and processing pending evaluations.
        Returns the number of records evaluated.
        """
        pending = self.find_pending_biomarkers()
        if not pending:
            return 0

        self.read_model.rebuild_from_events(self.event_store.get_all_events())
        logger.info(f"Found {len(pending)} pending biomarker records to evaluate.")
        processed = 0

        for record in pending:
            b_id = record["biomarker_id"]
            name = record.get("biomarker_name", "Unknown")
            val = record.get("value")
            unit = record.get("unit", "")
            logger.info(f"Evaluating biomarker: {b_id} ({name}: {val} {unit})...")

            try:
                # 1. Run LangGraph Deep Agent (MCP + Vector RAG)
                eval_result = self.agent.evaluate(record)
                if eval_result.get("skip_evaluation") or eval_result.get("risk_level") == "UNKNOWN":
                    logger.info(
                        "Leaving %s pending. No valid evaluation was returned.",
                        b_id,
                    )
                    continue

                # 2. Issue EvaluateBiomarkerCommand
                cmd = EvaluateBiomarkerCommand(
                    biomarker_id=b_id,
                    risk_level=eval_result["risk_level"],
                    status=eval_result["status"],
                    reference_range=eval_result.get("reference_data", {}).get("reference_range", {}),
                    clinical_summary=eval_result["clinical_summary"],
                    rag_citations=eval_result.get("rag_citations", []),
                    web_findings=eval_result.get("web_findings", ""),
                    confidence_score=eval_result.get("confidence_score", 1.0),
                )
                self.commands.handle(cmd)

                logger.info(
                    f"Successfully evaluated {b_id} -> Risk: {eval_result['risk_level']} "
                    f"| Status: {eval_result['status']} | Citations: {len(eval_result.get('rag_citations', []))}"
                )
                processed += 1
            except Exception as e:
                logger.error(f"Error evaluating biomarker {b_id}: {e}", exc_info=True)

        return processed

    def _prior_measurements(self, patient_id: str, biomarker_name: str, biomarker_id: str = ""):
        """Earlier results of this biomarker for this patient, excluding the row being evaluated."""
        rows = self.read_model.list_all(
            patient_id=patient_id or None,
            biomarker_name=biomarker_name or None,
        )
        return [
            {
                "biomarker_id": row.get("biomarker_id"),
                "value": row.get("value"),
                "unit": row.get("unit"),
                "measured_at": row.get("measured_at"),
            }
            for row in rows
            if row.get("biomarker_id") != biomarker_id
        ]

    def start_loop(self):
        """Runs the continuous polling loop in a dedicated process."""
        self._running = True
        logger.info("Autonomous AI Agent Background Worker started successfully.")
        logger.info(f"Connected to Event Store: {self.config.SQLALCHEMY_DATABASE_URI.split('@')[-1]}")

        while self._running:
            try:
                self.process_pending_once()
            except Exception as e:
                logger.error(f"Exception during worker polling: {e}")
            time.sleep(self.poll_interval_seconds)

    def stop(self):
        self._running = False
        logger.info("Stopping Autonomous AI Agent Worker...")


def run_worker_process(config_name: str = None):
    worker = AIBackgroundWorker(config_name=config_name)
    try:
        worker.start_loop()
    except KeyboardInterrupt:
        worker.stop()


if __name__ == "__main__":
    run_worker_process()

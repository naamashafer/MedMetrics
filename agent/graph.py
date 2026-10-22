"""
MedMetrics Deep Agent built with LangGraph.
Implements the clinical evaluation StateGraph combining:
- MCP Tool 1: clinical_reference_lookup
- Vector RAG: ClinicalVectorStore (ChromaDB)
- MCP Tool 2: clinical_literature_search (Tavily/Literature)
"""

import os
import json
import urllib.request
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv
from langgraph.graph import StateGraph, START, END
from agent.gemini_eval import parse_gemini_evaluation
from agent.state import BiomarkerEvaluationState
from mcp_service.server import MCPServer
from rag.vector_store import ClinicalVectorStore

load_dotenv()


class ClinicalEvaluationAgent:
    def __init__(self, vector_store: ClinicalVectorStore = None):
        self.vector_store = vector_store or ClinicalVectorStore()
        self.mcp = MCPServer()
        self.workflow = self._build_graph()
        self.app = self.workflow.compile()

    def _call_mcp_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Invoke a custom tool through the MCP JSON-RPC server."""
        response = self.mcp.handle_request({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        })
        if response.get("error"):
            raise RuntimeError(response["error"].get("message", "MCP tool call failed"))
        return response["result"]["raw"]

    def _build_graph(self) -> StateGraph:
        builder = StateGraph(BiomarkerEvaluationState)

        # 1. Add Graph Nodes
        builder.add_node("lookup_reference", self._node_lookup_reference)
        builder.add_node("retrieve_rag_guidelines", self._node_retrieve_rag)
        builder.add_node("consult_literature_and_web", self._node_consult_web)
        builder.add_node("evaluate_unknown_with_gemini", self._node_gemini_unknown)
        builder.add_node("synthesize_evaluation", self._node_synthesize)

        # 2. Add Edges & Conditional Routing
        builder.add_edge(START, "lookup_reference")
        builder.add_edge("lookup_reference", "retrieve_rag_guidelines")

        # Conditional branch:
        # If abnormal (BORDERLINE, ELEVATED, CRITICAL) -> consult literature/web
        # If normal -> proceed straight to synthesis
        builder.add_conditional_edges(
            "retrieve_rag_guidelines",
            self._route_after_rag,
            {
                "consult_web": "consult_literature_and_web",
                "synthesize": "synthesize_evaluation",
                "gemini_unknown": "evaluate_unknown_with_gemini",
            },
        )
        builder.add_edge("consult_literature_and_web", "synthesize_evaluation")
        builder.add_edge("evaluate_unknown_with_gemini", END)
        builder.add_edge("synthesize_evaluation", END)

        return builder

    # --- Node Implementations ---

    def _node_lookup_reference(self, state: BiomarkerEvaluationState) -> Dict[str, Any]:
        """Invoke MCP Tool 1 to match value against clinical thresholds."""
        ref = self._call_mcp_tool("clinical_reference_lookup", {
            "biomarker_name": state["biomarker_name"],
            "value": state["value"],
            "unit": state.get("unit"),
        })
        risk = ref.get("risk_level")
        if ref.get("status") == "UNKNOWN_BIOMARKER" or not risk or risk == "UNKNOWN":
            risk = "UNKNOWN"
        return {
            "reference_data": ref,
            "risk_level": risk,
        }

    def _node_retrieve_rag(self, state: BiomarkerEvaluationState) -> Dict[str, Any]:
        """Query ChromaDB Vector Store for clinical authority guidelines."""
        query_text = (
            f"{state['biomarker_name']} measurement {state['value']} {state.get('unit', '')} "
            f"clinical diagnostic threshold and clinical management"
        )
        docs = self.vector_store.search_guidelines(
            query=query_text,
            biomarker=state.get("biomarker_name"),
            n_results=2,
        )

        formatted_citations = [
            {
                "source": d["metadata"].get("title", d["metadata"].get("authority", "Clinical Standard")),
                "authority": d["metadata"].get("authority", "Medical Society"),
                "excerpt": d["content"][:250] + "...",
            }
            for d in docs
        ]
        return {"rag_citations": formatted_citations}

    def _route_after_rag(self, state: BiomarkerEvaluationState) -> str:
        """Route to external/literature search if abnormal or doctor review needed."""
        risk = state.get("risk_level", "NORMAL")
        if risk == "UNKNOWN":
            return "gemini_unknown"
        if risk in ["BORDERLINE", "ELEVATED", "CRITICAL"]:
            return "consult_web"
        return "synthesize"

    def _node_consult_web(self, state: BiomarkerEvaluationState) -> Dict[str, Any]:
        """Invoke MCP Tool 2 (Tavily/Literature) for abnormal values."""
        query = (
            f"Management of {state['risk_level'].lower()} {state['biomarker_name']} "
            f"value {state['value']} {state.get('unit', '')} clinical intervention guidelines"
        )
        lit_result = self._call_mcp_tool("clinical_literature_search", {
            "query": query,
            "biomarker_name": state.get("biomarker_name"),
        })

        findings_text = ""
        if lit_result.get("answer"):
            findings_text = lit_result["answer"]
        elif lit_result.get("results"):
            findings_text = " ".join([r.get("excerpt", r.get("content", "")) for r in lit_result["results"][:2]])

        return {"web_findings": findings_text[:300]}

    def _call_gemini_llm(self, state: BiomarkerEvaluationState) -> Optional[str]:
        """Calls Google Gemini API to produce an advanced clinical synthesis."""
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key or api_key.startswith("your_"):
            return None

        model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"

        rag_text = "; ".join([c.get("excerpt", "") for c in state.get("rag_citations", [])])
        prompt = (
            f"You are a clinical decision support AI for MedMetrics system.\n"
            f"Patient Measurement:\n"
            f"- Biomarker: {state['biomarker_name']}\n"
            f"- Measured Value: {state['value']} {state.get('unit', '')}\n"
            f"- Risk Assessment: {state.get('risk_level', 'NORMAL')}\n"
            f"- Clinical Guidelines (RAG): {rag_text}\n"
            f"- Web/Literature Evidence: {state.get('web_findings', '')}\n\n"
            f"Instructions:\n"
            f"Write a concise clinical summary in Hebrew (2-3 sentences).\n"
            f"Always include the biomarker name '{state['biomarker_name']}' (with its English term), the value, and clinical implications."
        )

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 1000,
            },
        }

        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                candidates = data.get("candidates", [])
                if candidates and candidates[0].get("content", {}).get("parts"):
                    text = candidates[0]["content"]["parts"][0].get("text", "").strip()
                    if text:
                        return text
        except Exception:
            # Fallback gracefully if network/API quota fails
            pass
        return None

    def _call_gemini_json(self, prompt: str) -> Optional[str]:
        """Ask Gemini for a JSON evaluation. Returns None when the API is unavailable."""
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key or api_key.startswith("your_"):
            return None

        model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 1000,
                "responseMimeType": "application/json",
            },
        }
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                candidates = data.get("candidates", [])
                if candidates and candidates[0].get("content", {}).get("parts"):
                    return candidates[0]["content"]["parts"][0].get("text", "").strip() or None
        except Exception:
            return None
        return None

    def _node_gemini_unknown(self, state: BiomarkerEvaluationState) -> Dict[str, Any]:
        """Evaluate a biomarker that is not in the clinical catalog."""
        query = (
            f"Reference range and clinical interpretation of {state['biomarker_name']} "
            f"{state['value']} {state.get('unit', '')}"
        )
        literature = self._call_mcp_tool("clinical_literature_search", {
            "query": query,
            "biomarker_name": state.get("biomarker_name"),
        })
        findings = ""
        if literature.get("answer"):
            findings = literature["answer"]
        elif literature.get("results"):
            findings = " ".join(
                item.get("excerpt", item.get("content", ""))
                for item in literature["results"][:2]
            )

        prompt = (
            "You are a clinical decision support assistant for MedMetrics.\n"
            "Return JSON only with these keys:\n"
            "risk_level (NORMAL, BORDERLINE, ELEVATED, or CRITICAL),\n"
            "reference_range {min, max, unit},\n"
            "clinical_summary (Hebrew, 2-3 sentences, include the biomarker name and value),\n"
            "rag_sources (list of {source, excerpt}).\n"
            f"Biomarker: {state['biomarker_name']}\n"
            f"Value: {state['value']} {state.get('unit', '')}\n"
            f"Literature: {findings[:500]}\n"
        )
        parsed = parse_gemini_evaluation(self._call_gemini_json(prompt))
        if not parsed:
            return {
                "skip_evaluation": True,
                "risk_level": "UNKNOWN",
                "status": "PENDING",
                "clinical_summary": "",
                "confidence_score": 0.0,
                "requires_doctor_review": True,
                "web_findings": findings[:300],
            }

        result = {
            "skip_evaluation": False,
            "risk_level": parsed["risk_level"],
            "status": "REQUIRES_REVIEW",
            "clinical_summary": parsed["clinical_summary"],
            "confidence_score": 0.75,
            "requires_doctor_review": True,
            "web_findings": findings[:300],
            "reference_data": {
                "reference_range": parsed["reference_range"],
                "source": "gemini",
                "risk_level": parsed["risk_level"],
            },
        }
        if parsed["rag_citations"]:
            result["rag_citations"] = parsed["rag_citations"]
        return result

    def _node_synthesize(self, state: BiomarkerEvaluationState) -> Dict[str, Any]:
        """Synthesize final clinical diagnosis, risk classification, and confidence score."""
        risk = state.get("risk_level", "NORMAL")
        if risk == "UNKNOWN":
            return {
                "skip_evaluation": True,
                "status": "PENDING",
                "clinical_summary": "",
                "confidence_score": 0.0,
                "requires_doctor_review": True,
            }
        val = state["value"]
        name = state["biomarker_name"]
        unit = state.get("unit", "")
        ref = state.get("reference_data", {})

        if risk == "CRITICAL":
            summary = (
                f"ערך קריטי של {name} ({val} {unit}). חורג משמעותית מטווח הנורמה. "
                f"דורש התערבות רפואית מיידית והערכת רופא דחופה."
            )
            requires_doctor = True
            confidence = 0.98
            status = "REQUIRES_REVIEW"
        elif risk == "ELEVATED":
            summary = (
                f"ערך {name} גבוה מהנורמה הקלינית ({val} {unit} לעומת טווח תקין {ref.get('reference_range', {}).get('min', '70')}-{ref.get('reference_range', {}).get('max', '99')} {unit}). "
                f"מומלץ על מעקב רפואי, בחינת גורמי סיכון ושינוי אורח חיים."
            )
            requires_doctor = True
            confidence = 0.94
            status = "REQUIRES_REVIEW"
        elif risk == "BORDERLINE":
            summary = (
                f"ערך {name} גבולי ({val} {unit}). מומלץ על ניטור תקופתי ואימוץ אורח חיים מאוזן."
            )
            requires_doctor = False
            confidence = 0.90
            status = "EVALUATED"
        else:
            summary = (
                f"ערך {name} תקין לחלוטין ({val} {unit}). המדד נמצא בתוך טווח הנורמה המומלץ."
            )
            requires_doctor = False
            confidence = 0.99
            status = "EVALUATED"

        # Enhance with live Gemini LLM clinical synthesis if available
        llm_summary = self._call_gemini_llm(state)
        if llm_summary:
            summary = llm_summary

        return {
            "clinical_summary": summary,
            "requires_doctor_review": requires_doctor,
            "confidence_score": confidence,
            "status": status,
        }

    def evaluate(self, biomarker_record: Dict[str, Any]) -> Dict[str, Any]:
        """Runs the LangGraph agent for a single biomarker record."""
        initial_state: BiomarkerEvaluationState = {
            "biomarker_id": biomarker_record["biomarker_id"],
            "patient_id": biomarker_record.get("patient_id", "patient-001"),
            "biomarker_name": biomarker_record["biomarker_name"],
            "value": float(biomarker_record["value"]),
            "unit": biomarker_record.get("unit", ""),
            "measured_at": biomarker_record.get("measured_at", ""),
            "notes": biomarker_record.get("notes", ""),
            "reference_data": {},
            "rag_citations": [],
            "web_findings": "",
            "risk_level": "UNKNOWN",
            "status": "PENDING",
            "clinical_summary": "",
            "confidence_score": 0.0,
            "requires_doctor_review": False,
            "skip_evaluation": False,
        }
        return self.app.invoke(initial_state)

"""
MedMetrics Deep Agent built with LangGraph.
Implements the clinical evaluation StateGraph combining:
- MCP Tool 1: patient_history_comparison
- Vector RAG: ClinicalVectorStore (ChromaDB)
- MCP Tool 2: clinical_literature_search (Tavily/Literature)
Every biomarker follows this same path. The risk comes from one Gemini JSON evaluation.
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
    def __init__(self, vector_store: ClinicalVectorStore = None, history_loader=None):
        self.vector_store = vector_store or ClinicalVectorStore()
        self.mcp = MCPServer(history_loader=history_loader)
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
        builder.add_node("compare_history", self._node_compare_history)
        builder.add_node("retrieve_rag_guidelines", self._node_retrieve_rag)
        builder.add_node("consult_literature_and_web", self._node_consult_web)
        builder.add_node("evaluate_with_gemini", self._node_gemini_unknown)

        builder.add_edge(START, "compare_history")
        builder.add_edge("compare_history", "retrieve_rag_guidelines")
        builder.add_edge("retrieve_rag_guidelines", "consult_literature_and_web")
        builder.add_edge("consult_literature_and_web", "evaluate_with_gemini")
        builder.add_edge("evaluate_with_gemini", END)

        return builder

    # --- Node Implementations ---

    def _node_compare_history(self, state: BiomarkerEvaluationState) -> Dict[str, Any]:
        """Invoke MCP Tool 1 for every biomarker, before any risk decision."""
        trend = self._call_mcp_tool("patient_history_comparison", {
            "patient_id": state.get("patient_id") or "",
            "biomarker_name": state["biomarker_name"],
            "value": state["value"],
            "unit": state.get("unit") or "",
            "measured_at": state.get("measured_at") or "",
            "biomarker_id": state.get("biomarker_id") or "",
        })
        return {"reference_data": {"history": trend}}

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

    def _node_consult_web(self, state: BiomarkerEvaluationState) -> Dict[str, Any]:
        """Invoke MCP Tool 2 (Tavily/Literature) for abnormal values."""
        query = (
            f"Reference range and clinical interpretation of {state['biomarker_name']} "
            f"value {state['value']} {state.get('unit', '')}"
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
        """One JSON evaluation for every biomarker, after both MCP tools have run."""
        findings = state.get("web_findings") or ""
        history = state.get("reference_data", {}).get("history", {})
        prompt = (
            "You are a clinical decision support assistant for MedMetrics.\n"
            "Return JSON only with these keys:\n"
            "risk_level (NORMAL, BORDERLINE, ELEVATED, or CRITICAL),\n"
            "reference_range {min, max, unit},\n"
            "clinical_summary (Hebrew, 2-3 sentences, include the biomarker name, the value, and the change from earlier results when history exists),\n"
            "rag_sources (list of {source, excerpt}).\n"
            f"Biomarker: {state['biomarker_name']}\n"
            f"Value: {state['value']} {state.get('unit', '')}\n"
            f"Patient history comparison: {json.dumps(history, ensure_ascii=False)}\n"
            f"Knowledge base: {json.dumps(state.get('rag_citations', []), ensure_ascii=False)[:800]}\n"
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
                "history": state.get("reference_data", {}).get("history", {}),
            },
        }
        if parsed["rag_citations"]:
            result["rag_citations"] = parsed["rag_citations"]
        return result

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

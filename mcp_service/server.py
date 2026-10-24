"""
Model Context Protocol (MCP) Standard JSON-RPC Server.
Implements the MCP Tools specification exposing:
1. patient_history_comparison
2. clinical_literature_search
Can be connected via stdio or invoked directly.
"""

import sys
import json
from typing import Dict, Any
from mcp_service.tools import clinical_literature_search, patient_history_comparison

TOOLS_REGISTRY = [
    {
        "name": "patient_history_comparison",
        "description": "Compare a biomarker value with the same patient's earlier results and report the direction of change.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "patient_id": {"type": "string"},
                "biomarker_name": {"type": "string"},
                "value": {"type": "number"},
                "unit": {"type": "string"},
                "measured_at": {"type": "string"},
                "biomarker_id": {"type": "string"},
            },
            "required": ["patient_id", "biomarker_name", "value"],
        },
    },
    {
        "name": "clinical_literature_search",
        "description": "Search clinical practice guidelines, diagnostic criteria, and external web evidence (Tavily).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Medical clinical question or search query.",
                },
                "biomarker_name": {
                    "type": "string",
                    "description": "Optional biomarker name filter.",
                },
            },
            "required": ["query"],
        },
    },
]


class MCPServer:
    def __init__(self, history_loader=None):
        self.history_loader = history_loader
        self.tools = {
            "patient_history_comparison": self._compare_history,
            "clinical_literature_search": clinical_literature_search,
        }

    def _compare_history(self, **arguments):
        arguments.setdefault("history_loader", self.history_loader)
        return patient_history_comparison(**arguments)

    def list_tools(self) -> Dict[str, Any]:
        return {"tools": TOOLS_REGISTRY}

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        tool = self.tools.get(name)
        if not tool:
            raise ValueError(f"Tool '{name}' not found in MCP registry")
        result = tool(**arguments)
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(result, ensure_ascii=False, indent=2),
                }
            ],
            "raw": result,
        }

    def handle_request(self, request_data: Dict[str, Any]) -> Dict[str, Any]:
        req_id = request_data.get("id", 1)
        method = request_data.get("method")
        params = request_data.get("params", {})

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": self.list_tools()}
        elif method == "tools/call":
            tool_name = params.get("name")
            args = params.get("arguments", {})
            try:
                res = self.call_tool(tool_name, args)
                return {"jsonrpc": "2.0", "id": req_id, "result": res}
            except Exception as e:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32603, "message": str(e)},
                }
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method '{method}' not found"},
            }


def run_stdio_server():
    server = MCPServer()
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
            res = server.handle_request(req)
            sys.stdout.write(json.dumps(res) + "\n")
            sys.stdout.flush()
        except Exception as e:
            err = {"jsonrpc": "2.0", "error": {"code": -32700, "message": str(e)}}
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    run_stdio_server()

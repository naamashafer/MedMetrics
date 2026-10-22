"""
Model Context Protocol (MCP) Standard JSON-RPC Server.
Implements the MCP Tools specification exposing:
1. clinical_reference_lookup
2. clinical_literature_search
Can be connected via stdio or invoked directly.
"""

import sys
import json
from typing import Dict, Any
from mcp_service.tools import clinical_reference_lookup, clinical_literature_search

TOOLS_REGISTRY = [
    {
        "name": "clinical_reference_lookup",
        "description": "Examine a clinical biomarker value against established medical reference guidelines (ADA, AHA, KDIGO).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "biomarker_name": {
                    "type": "string",
                    "description": "Name of the biometric indicator, e.g. Glucose, HbA1c, Total Cholesterol, Blood Pressure.",
                },
                "value": {
                    "type": "number",
                    "description": "Numerical measurement of the biomarker.",
                },
                "unit": {
                    "type": "string",
                    "description": "Unit of measurement (e.g. mg/dL, %, mmHg).",
                },
            },
            "required": ["biomarker_name", "value"],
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
    def __init__(self):
        self.tools = {
            "clinical_reference_lookup": clinical_reference_lookup,
            "clinical_literature_search": clinical_literature_search,
        }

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

"""MCP (Model Context Protocol) server for the Autonomous Agent Kit.

Exposes AAK operations as MCP tools. Uses stdlib only; runs as a subprocess
communicating over stdin/stdout with JSON-RPC 2.0.
"""

import json
import sys
from pathlib import Path

from .engine import Engine


def handle_request(request, engine):
    """Handle one JSON-RPC request and return a response."""
    method = request.get("method")
    params = request.get("params", {})
    req_id = request.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "aak", "version": "0.1.0"},
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "tools": [
                    {
                        "name": "status",
                        "description": "Get current build status and ticket states",
                        "inputSchema": {"type": "object", "properties": {}},
                    },
                    {
                        "name": "tickets",
                        "description": "List all tickets",
                        "inputSchema": {"type": "object", "properties": {}},
                    },
                    {
                        "name": "retry",
                        "description": "Retry a blocked ticket",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"ticket_id": {"type": "string"}},
                            "required": ["ticket_id"],
                        },
                    },
                    {
                        "name": "triage",
                        "description": "Get pending triage queue",
                        "inputSchema": {"type": "object", "properties": {}},
                    },
                    {
                        "name": "events",
                        "description": "Get recent events",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"limit": {"type": "integer", "default": 100}},
                        },
                    },
                ]
            },
        }

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments", {})

        if tool_name == "status":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                {
                                    "done": engine.state["done"],
                                    "tickets": engine.state["tickets"],
                                },
                                indent=2,
                            ),
                        }
                    ]
                },
            }

        if tool_name == "tickets":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(engine.state["tickets"], indent=2),
                        }
                    ]
                },
            }

        if tool_name == "retry":
            ticket_id = arguments.get("ticket_id")
            if not ticket_id:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "ticket_id required"},
                }
            engine.state["tickets"].pop(ticket_id, None)
            engine.save()
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": f"Retried {ticket_id}"}]},
            }

        if tool_name == "triage":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(engine.get_triage_queue(), indent=2),
                        }
                    ]
                },
            }

        if tool_name == "events":
            limit = arguments.get("limit", 100)
            events = engine.read_events()[-limit:]
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(events, indent=2),
                        }
                    ]
                },
            }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"unknown tool: {tool_name}"},
        }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"unknown method: {method}"},
    }


def main():
    """Run the MCP server, reading JSON-RPC from stdin and writing to stdout."""
    if len(sys.argv) < 2:
        print("Usage: python -m aak.mcp <project-root>", file=sys.stderr)
        sys.exit(1)

    root = Path(sys.argv[1]).resolve()
    engine = Engine(root)

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
            response = handle_request(request, engine)
            print(json.dumps(response), flush=True)
        except json.JSONDecodeError:
            error = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "parse error"},
            }
            print(json.dumps(error), flush=True)
        except (KeyError, ValueError, TypeError) as e:
            error = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32603, "message": str(e)},
            }
            print(json.dumps(error), flush=True)


if __name__ == "__main__":
    main()

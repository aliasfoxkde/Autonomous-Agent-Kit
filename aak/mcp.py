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
                    {
                        "name": "climb_status",
                        "description": "Get hill-climb status and memory",
                        "inputSchema": {"type": "object", "properties": {}},
                    },
                    {
                        "name": "climb_start",
                        "description": "Start a hill-climb session",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "max_iterations": {"type": "integer", "default": 10},
                                "stage": {"type": "string"},
                                "dry_run": {"type": "boolean", "default": False},
                            },
                        },
                    },
                    {
                        "name": "knowledge",
                        "description": "Get shared knowledge base entries",
                        "inputSchema": {"type": "object", "properties": {}},
                    },
                    {
                        "name": "knowledge_suggest",
                        "description": "Get suggested engine improvements",
                        "inputSchema": {"type": "object", "properties": {}},
                    },
                    {
                        "name": "submit_request",
                        "description": "Submit a user request to the deterministic inbox. "
                        "Requests are captured without relying on AI memory and will be "
                        "processed by the build loop at the next step boundary.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "text": {"type": "string", "description": "The request text"},
                                "source": {
                                    "type": "string",
                                    "description": "Who submitted the request (default: user)",
                                },
                                "metadata": {
                                    "type": "object",
                                    "description": "Optional metadata",
                                },
                            },
                            "required": ["text"],
                        },
                    },
                    {
                        "name": "inbox",
                        "description": "Get pending requests from the inbox",
                        "inputSchema": {"type": "object", "properties": {}},
                    },
                    {
                        "name": "submit_feedback",
                        "description": "Submit user feedback (quality, performance, accuracy, "
                        "security, ...) to docs/feedback.jsonl. Feedback is captured "
                        "deterministically; scoped feedback (metadata.files + metadata.tests) "
                        "becomes a ticket in the next build cycle. Submitting the same "
                        "description twice is idempotent.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "description": {
                                    "type": "string",
                                    "description": "What is wrong, in your words",
                                },
                                "category": {
                                    "type": "string",
                                    "description": "quality, performance, accuracy, security, ...",
                                },
                                "severity": {
                                    "type": "string",
                                    "description": "critical, high, medium, low",
                                },
                                "ticket": {
                                    "type": "string",
                                    "description": "The ticket the feedback is about (optional)",
                                },
                                "lesson": {
                                    "type": "string",
                                    "description": "What could have been done better",
                                },
                                "system_improvement": {
                                    "type": "string",
                                    "description": "How the kit itself should change",
                                },
                                "metadata": {
                                    "type": "object",
                                    "description": "Optional scope: files, tests, test_cmd",
                                },
                            },
                            "required": ["description"],
                        },
                    },
                    {
                        "name": "feedback",
                        "description": "Get unresolved feedback items from docs/feedback.jsonl",
                        "inputSchema": {"type": "object", "properties": {}},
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

        if tool_name == "submit_request":
            text = arguments.get("text")
            if not text:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "text required"},
                }
            source = arguments.get("source", "user")
            metadata = arguments.get("metadata")
            record = engine.submit_request(text, source=source, metadata=metadata)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(record, indent=2),
                        }
                    ]
                },
            }

        if tool_name == "submit_feedback":
            description = arguments.get("description")
            if not description:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "description required"},
                }
            try:
                item = engine.add_feedback(
                    description,
                    category=arguments.get("category", "quality"),
                    severity=arguments.get("severity", "medium"),
                    ticket=arguments.get("ticket"),
                    lesson=arguments.get("lesson", ""),
                    system_improvement=arguments.get("system_improvement", ""),
                    metadata=arguments.get("metadata"),
                )
            except ValueError as e:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": str(e)},
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(item, indent=2),
                        }
                    ]
                },
            }

        if tool_name == "feedback":
            items = engine.get_feedback()
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(items, indent=2),
                        }
                    ]
                },
            }

        if tool_name == "inbox":
            pending_requests = engine.get_inbox()
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(pending_requests, indent=2),
                        }
                    ]
                },
            }

        if tool_name == "climb_status":
            from . import climb

            root = engine.work_root
            state = climb.load_state(root)
            if state is None:
                state_data: dict = {
                    "baseline": 0.0,
                    "current": 0.0,
                    "best": 0.0,
                    "iteration": 0,
                    "stage": None,
                    "plateau_count": 0,
                    "moves": [],
                }
            else:
                memory = climb.load_memory(root)
                state_data = {
                    "baseline": state.baseline,
                    "current": state.current,
                    "best": state.best,
                    "iteration": state.iteration,
                    "stage": state.stage,
                    "plateau_count": state.plateau_count,
                    "moves": [m.to_dict() for m in memory[-10:]],
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(state_data, indent=2),
                        }
                    ]
                },
            }

        if tool_name == "climb_start":
            from . import climb

            root = engine.work_root
            max_iterations = arguments.get("max_iterations", 10)
            stage = arguments.get("stage")
            dry_run = arguments.get("dry_run", False)
            result = climb.climb(root, max_iterations=max_iterations, stage=stage, dry_run=dry_run)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(result, indent=2)}]},
            }

        if tool_name == "knowledge":
            from . import knowledge

            entries = knowledge.load_knowledge()
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                [
                                    {
                                        "kind": e.kind,
                                        "category": e.category,
                                        "instruction": e.instruction,
                                        "evidence": e.evidence,
                                        "projects": e.projects,
                                        "occurrences": e.occurrences,
                                    }
                                    for e in entries
                                ],
                                indent=2,
                            ),
                        }
                    ]
                },
            }

        if tool_name == "knowledge_suggest":
            from . import knowledge

            suggestions = knowledge.suggest_engine_improvements()
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(suggestions, indent=2)}]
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

    for raw_line in sys.stdin:
        line = raw_line.strip()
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

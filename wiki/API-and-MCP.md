# API and MCP

## HTTP API

The kit exposes its state and operations via HTTP API.

### Starting the server

```bash
aak serve --port 8765
```

Options:
- `--host`: bind address (default: 127.0.0.1)
- `--port`: bind port (default: 8765)
- `--path`: project directory (default: cwd)

### Endpoints

#### GET /api/status

Returns current build status:
```json
{
  "done": ["research", "spec", "design"],
  "tickets": {
    "T-001": {"status": "done"},
    "T-002": {"status": "in_progress"}
  },
  "home": "/home/user/.aak/myapp"
}
```

#### GET /api/tickets

Returns all tickets:
```json
{
  "tickets": {
    "T-001": {"goal": "...", "status": "done"},
    "T-002": {"goal": "...", "status": "in_progress"}
  }
}
```

#### GET /api/tickets/<id>

Returns one ticket:
```json
{
  "ticket_id": "T-001",
  "goal": "...",
  "status": "done"
}
```

#### GET /api/triage

Returns pending triage queue:
```json
{
  "queue": [
    {
      "ticket_id": "T-003",
      "failure": "...",
      "status": "pending"
    }
  ]
}
```

#### GET /api/events?limit=100

Returns recent events:
```json
{
  "events": [
    {"ts": 1234567890, "kind": "ticket_done", "ticket_id": "T-001"},
    {"ts": 1234567891, "kind": "gate_pass", "gate": "hygiene"}
  ]
}
```

#### GET /api/health

Health check:
```json
{"status": "ok"}
```

#### POST /api/retry

Retry a blocked ticket:
```bash
curl -X POST http://localhost:8765/api/retry \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "T-004"}'
```

#### POST /api/triage/resolve

Resolve a triage item:
```bash
curl -X POST http://localhost:8765/api/triage/resolve \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "T-003", "resolution": "split ticket"}'
```

#### GET /api/climb/status

Returns hill-climb status and memory:
```json
{
  "baseline": 0.75,
  "current": 0.82,
  "best": 0.85,
  "iteration": 3,
  "stage": "fix",
  "plateau_count": 0,
  "moves": [
    {
      "stage": "fix",
      "dimension": "tests",
      "description": "Fix failing tests...",
      "metric_before": 0.75,
      "metric_after": 0.82,
      "accepted": true,
      "reverted": false
    }
  ]
}
```

#### POST /api/climb/start

Start a hill-climb session:
```bash
curl -X POST http://localhost:8765/api/climb/start \
  -H "Content-Type: application/json" \
  -d '{"max_iterations": 10, "stage": "fix", "dry_run": false}'
```

#### GET /api/knowledge

Returns shared knowledge base entries:
```json
{
  "entries": [
    {
      "kind": "lesson",
      "category": "test-fail",
      "instruction": "Write tests that fail before implementation.",
      "evidence": "14 rejections across 3 projects",
      "projects": ["ProjectA", "ProjectB", "ProjectC"],
      "occurrences": 14
    }
  ]
}
```

#### GET /api/knowledge/suggest

Returns suggested engine improvements:
```json
{
  "suggestions": [
    "Category 'test-fail' appears in 5 projects (12 total occurrences). Consider improving the engine to prevent this failure mode."
  ]
}
```

## MCP Server

The kit exposes operations as MCP (Model Context Protocol) tools.

### Starting the server

```bash
aak mcp
```

The server reads JSON-RPC 2.0 from stdin and writes to stdout.

### Tools

#### status

Get current build status:
```json
{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "status"}}
```

#### tickets

List all tickets:
```json
{"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "tickets"}}
```

#### retry

Retry a blocked ticket:
```json
{"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "retry", "arguments": {"ticket_id": "T-004"}}}
```

#### triage

Get pending triage queue:
```json
{"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "triage"}}
```

#### events

Get recent events:
```json
{"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "events", "arguments": {"limit": 50}}}
```

#### climb_status

Get hill-climb status:
```json
{"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "climb_status"}}
```

#### climb_start

Start a hill-climb session:
```json
{"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "climb_start", "arguments": {"max_iterations": 10, "stage": "fix"}}}
```

#### knowledge

Get shared knowledge base entries:
```json
{"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "knowledge"}}
```

#### knowledge_suggest

Get suggested engine improvements:
```json
{"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "knowledge_suggest"}}
```

### Example session

```bash
echo '{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}' | aak mcp
echo '{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}' | aak mcp
echo '{"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "status"}}' | aak mcp
```

---

[← Optional Tools](Optional-Tools) · [Home](Home) · [Docker Deployment →](Docker-Deployment)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*

"""HTTP API backend for the Autonomous Agent Kit.

Exposes the engine's state and operations via a REST API. Uses only stdlib
(http.server) to avoid external dependencies. Runs in a background thread
when started via `aak serve`.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import cast
from urllib.parse import parse_qs, urlparse

from .engine import Engine


class APIHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the AAK API."""

    engine: Engine | None = None  # set by serve()

    def log_message(self, format, *args):
        """Suppress default logging; we log to engine."""

    def _send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, message, status=400):
        self._send_json({"error": message}, status)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        # serve() assigns APIHandler.engine before the server accepts requests.
        engine = cast(Engine, self.engine)

        if path == "/api/status":
            return self._send_json(
                {
                    "done": engine.state["done"],
                    "tickets": engine.state["tickets"],
                    "home": str(engine.home),
                }
            )

        if path == "/api/tickets":
            return self._send_json({"tickets": engine.state["tickets"]})

        if path.startswith("/api/tickets/"):
            ticket_id = path.split("/")[-1]
            ticket = engine.state["tickets"].get(ticket_id)
            if not ticket:
                return self._send_error(f"ticket {ticket_id} not found", 404)
            return self._send_json({"ticket_id": ticket_id, **ticket})

        if path == "/api/triage":
            return self._send_json({"queue": engine.get_triage_queue()})

        if path == "/api/events":
            limit = int(parse_qs(parsed.query).get("limit", ["100"])[0])
            events = engine.read_events()[-limit:]
            return self._send_json({"events": events})

        if path == "/api/health":
            return self._send_json({"status": "ok"})

        self._send_error("not found", 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        # serve() assigns APIHandler.engine before the server accepts requests.
        engine = cast(Engine, self.engine)

        if path == "/api/retry":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}
            ticket_id = body.get("ticket_id")
            if not ticket_id:
                return self._send_error("ticket_id required")
            engine.state["tickets"].pop(ticket_id, None)
            engine.save()
            return self._send_json({"retried": ticket_id})

        if path == "/api/triage/resolve":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}
            ticket_id = body.get("ticket_id")
            resolution = body.get("resolution", "")
            if not ticket_id:
                return self._send_error("ticket_id required")
            engine.mark_triage_complete(ticket_id, resolution)
            return self._send_json({"resolved": ticket_id})

        self._send_error("not found", 404)


def serve(root, host="127.0.0.1", port=8765, background=True):
    """Start the API server. Returns (server, thread) or just server if background=False."""
    engine = Engine(root)
    APIHandler.engine = engine
    server = HTTPServer((host, port), APIHandler)
    if background:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread
    server.serve_forever()

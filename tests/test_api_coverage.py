"""Coverage tests for aak/api.py endpoints not exercised elsewhere.

Covers the climb status/start endpoints, the knowledge and knowledge/suggest
endpoints, the triage/resolve validation error, and the foreground serve path.
Handlers are driven directly (no real socket), matching the pattern used in
test_small_modules.py.
"""

import io
import json

import pytest

from aak import api, climb, knowledge
from aak.engine import Engine


@pytest.fixture
def api_engine(git_project):
    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    return Engine(git_project)


def _api_request(handler_cls, method, path, body=None):
    """Drive APIHandler without a real socket by calling its methods directly."""

    class FakeWfile(io.BytesIO):
        pass

    handler = handler_cls.__new__(handler_cls)
    handler.path = path
    handler.wfile = FakeWfile()
    handler.headers = {}
    handler.rfile = io.BytesIO(json.dumps(body).encode() if body else b"")
    if body:
        handler.headers["Content-Length"] = str(len(json.dumps(body)))
    responses = []
    handler.send_response = lambda code: responses.append(("status", code))
    handler.send_header = lambda *a: None
    handler.end_headers = lambda: None
    getattr(handler, method)()
    return responses, handler.wfile.getvalue()


# ---------- GET /api/climb/status ----------
def test_api_get_climb_status_no_state(api_engine):
    api.APIHandler.engine = api_engine
    responses, body = _api_request(api.APIHandler, "do_GET", "/api/climb/status")
    assert responses[0] == ("status", 200)
    data = json.loads(body)
    assert data == {
        "baseline": 0.0,
        "current": 0.0,
        "best": 0.0,
        "iteration": 0,
        "stage": None,
        "plateau_count": 0,
        "moves": [],
    }


def test_api_get_climb_status_with_state(api_engine):
    api.APIHandler.engine = api_engine
    root = api_engine.work_root
    state = climb.ClimbState(
        baseline=0.5,
        current=0.6,
        best=0.7,
        iteration=3,
        stage="fix",
        plateau_count=1,
    )
    climb.save_state(root, state)
    moves = [
        climb.Move(stage="fix", dimension="tests", description=f"m{i}", metric_before=0.5)
        for i in range(12)
    ]
    climb.save_memory(root, moves)

    responses, body = _api_request(api.APIHandler, "do_GET", "/api/climb/status")
    assert responses[0] == ("status", 200)
    data = json.loads(body)
    assert data["baseline"] == 0.5
    assert data["current"] == 0.6
    assert data["best"] == 0.7
    assert data["iteration"] == 3
    assert data["stage"] == "fix"
    assert data["plateau_count"] == 1
    # Only the last 10 moves are reported.
    assert len(data["moves"]) == 10
    assert data["moves"][-1]["description"] == "m11"


# ---------- GET /api/knowledge ----------
def test_api_get_knowledge_empty(api_engine):
    api.APIHandler.engine = api_engine
    responses, body = _api_request(api.APIHandler, "do_GET", "/api/knowledge")
    assert responses[0] == ("status", 200)
    assert json.loads(body)["entries"] == []


def test_api_get_knowledge_entries(api_engine):
    api.APIHandler.engine = api_engine
    knowledge.add_knowledge("lesson", "scope", "stay in scope", "it drifted", project="proj-a")
    _responses, body = _api_request(api.APIHandler, "do_GET", "/api/knowledge")
    entries = json.loads(body)["entries"]
    assert len(entries) == 1
    entry = entries[0]
    assert entry["kind"] == "lesson"
    assert entry["category"] == "scope"
    assert entry["instruction"] == "stay in scope"
    assert entry["evidence"] == "it drifted"
    assert entry["projects"] == ["proj-a"]
    assert entry["occurrences"] == 1


# ---------- GET /api/knowledge/suggest ----------
def test_api_get_knowledge_suggest_empty(api_engine):
    api.APIHandler.engine = api_engine
    responses, body = _api_request(api.APIHandler, "do_GET", "/api/knowledge/suggest")
    assert responses[0] == ("status", 200)
    assert json.loads(body)["suggestions"] == []


def test_api_get_knowledge_suggest_recurring(api_engine):
    api.APIHandler.engine = api_engine
    for proj in ("p1", "p2", "p3"):
        knowledge.add_knowledge("lesson", "io-thrash", "read once", "re-reads", project=proj)
    _responses, body = _api_request(api.APIHandler, "do_GET", "/api/knowledge/suggest")
    suggestions = json.loads(body)["suggestions"]
    assert len(suggestions) == 1
    assert "io-thrash" in suggestions[0]


# ---------- POST /api/triage/resolve validation ----------
def test_api_post_triage_resolve_missing_id(api_engine):
    api.APIHandler.engine = api_engine
    responses, body = _api_request(
        api.APIHandler, "do_POST", "/api/triage/resolve", {"resolution": "fixed"}
    )
    assert responses[0] == ("status", 400)
    assert json.loads(body)["error"] == "ticket_id required"


# ---------- POST /api/climb/start ----------
def test_api_post_climb_start(api_engine, monkeypatch):
    api.APIHandler.engine = api_engine
    calls = {}

    def fake_climb(root, max_iterations=20, stage=None, dry_run=False, engine=None):
        calls.update(root=root, max_iterations=max_iterations, stage=stage, dry_run=dry_run)
        return {"baseline": 0.1, "current": 0.2}

    monkeypatch.setattr(climb, "climb", fake_climb)
    responses, body = _api_request(
        api.APIHandler,
        "do_POST",
        "/api/climb/start",
        {"max_iterations": 2, "stage": "fix", "dry_run": True},
    )
    assert responses[0] == ("status", 200)
    assert json.loads(body) == {"baseline": 0.1, "current": 0.2}
    assert calls == {
        "root": api_engine.work_root,
        "max_iterations": 2,
        "stage": "fix",
        "dry_run": True,
    }


def test_api_post_climb_start_defaults(api_engine, monkeypatch):
    api.APIHandler.engine = api_engine
    calls = {}

    def fake_climb(root, max_iterations=20, stage=None, dry_run=False, engine=None):
        calls.update(max_iterations=max_iterations, stage=stage, dry_run=dry_run)
        return {}

    monkeypatch.setattr(climb, "climb", fake_climb)
    responses, _body = _api_request(api.APIHandler, "do_POST", "/api/climb/start")
    assert responses[0] == ("status", 200)
    assert calls == {"max_iterations": 10, "stage": None, "dry_run": False}


# ---------- GET /api/events default limit ----------
def test_api_get_events_default_limit(api_engine):
    api.APIHandler.engine = api_engine
    api_engine.event("e1")
    responses, body = _api_request(api.APIHandler, "do_GET", "/api/events")
    assert responses[0] == ("status", 200)
    assert len(json.loads(body)["events"]) == 1


# ---------- serve(background=False) ----------
def test_api_serve_foreground(git_project, monkeypatch):
    (git_project / "aak.toml").write_text('[agent]\ncmd = ["echo"]\n', encoding="utf-8")
    created = []

    class TrackingServer(api.HTTPServer):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

        def serve_forever(self):
            pass

    monkeypatch.setattr(api, "HTTPServer", TrackingServer)
    result = api.serve(git_project, host="127.0.0.1", port=0, background=False)
    assert result is None
    assert len(created) == 1
    assert api.APIHandler.engine is not None
    created[0].server_close()

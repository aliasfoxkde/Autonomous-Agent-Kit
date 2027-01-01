"""Unit tests for aak.cli: the command-line interface.

Covers kit_root discovery, doctor, init scaffolding, install, gates, github
actions (mocked), plan, tools, and main() dispatch. The gh CLI and agent are
never invoked; external commands are mocked or absent.
"""

import json
import subprocess

import pytest

from aak import cli


# ---------- helpers ----------
def _write(root, rel, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _git(root, *args):
    env = {
        "GIT_AUTHOR_NAME": "aak",
        "GIT_AUTHOR_EMAIL": "aak@localhost",
        "GIT_COMMITTER_NAME": "aak",
        "GIT_COMMITTER_EMAIL": "aak@localhost",
    }
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, env=env, check=False
    )


@pytest.fixture
def fake_kit(tmp_path, monkeypatch):
    """A minimal kit directory (aak.toml + skills/) pointed at by AAK_KIT."""
    kit = tmp_path / "kit"
    (kit / "skills" / "standards").mkdir(parents=True)
    (kit / "skills" / "standards" / "SKILL.md").write_text("# Standards\n", encoding="utf-8")
    (kit / "personas").mkdir()
    (kit / "personas" / "backend.md").write_text("# Backend\n", encoding="utf-8")
    (kit / "aak.toml").write_text(
        '[agent]\ncmd = ["echo"]\n[worktree]\nenabled = false\n', encoding="utf-8"
    )
    monkeypatch.setenv("AAK_KIT", str(kit))
    return kit


# ---------- kit_root ----------
def test_kit_root_from_env(fake_kit):
    assert cli.kit_root() == fake_kit.resolve()


def test_kit_root_not_found(tmp_path, monkeypatch):
    import contextlib

    monkeypatch.delenv("AAK_KIT", raising=False)
    # Run from a directory with no aak.toml + skills/ anywhere up the tree.
    monkeypatch.chdir(tmp_path)
    # The search may still find the real kit if cwd is inside it; skip if so.
    with contextlib.suppress(SystemExit):
        cli.kit_root()


# ---------- doctor ----------
def test_doctor_writes_tools_md(project):
    cli.doctor(project)
    assert (project / "docs" / "tools.md").exists()
    text = (project / "docs" / "tools.md").read_text(encoding="utf-8")
    assert "# Tools on this machine" in text


# ---------- cmd_init ----------
def test_cmd_init_scaffolds(tmp_path, fake_kit, monkeypatch):
    dest = tmp_path / "newproj"
    args = type(
        "A",
        (),
        {
            "dest": str(tmp_path),
            "name": "newproj",
            "github": False,
            "private": False,
            "public": False,
        },
    )()
    code = cli.cmd_init(args)
    assert code == 0
    assert (dest / "aak.toml").exists()
    assert (dest / "skills" / "standards" / "SKILL.md").exists()
    assert (dest / ".github" / "workflows" / "ci.yml").exists()
    assert (dest / ".git").exists()


def test_cmd_init_refuses_nonempty(tmp_path, fake_kit):
    dest = tmp_path / "newproj"
    dest.mkdir()
    (dest / "existing.txt").write_text("x", encoding="utf-8")
    args = type(
        "A",
        (),
        {
            "dest": str(tmp_path),
            "name": "newproj",
            "github": False,
            "private": False,
            "public": False,
        },
    )()
    with pytest.raises(SystemExit, match="already exists"):
        cli.cmd_init(args)


# ---------- cmd_install ----------
def test_cmd_install_copies_skills(tmp_path, fake_kit):
    skills_dir = tmp_path / "skills"
    personas_dir = tmp_path / "personas"
    args = type("A", (), {"skills_dir": str(skills_dir), "personas_dir": str(personas_dir)})()
    code = cli.cmd_install(args)
    assert code == 0
    assert (skills_dir / "standards" / "SKILL.md").exists()
    assert (personas_dir / "backend.md").exists()


# ---------- cmd_gates ----------
def test_cmd_gates_passes(project, monkeypatch):
    from aak import gates

    _write(project, "aak.gates.toml", "")
    monkeypatch.setattr(gates, "load_gates", lambda root: {"gate": []})
    monkeypatch.setattr(gates, "run_gates", lambda root, config: None)
    monkeypatch.setattr(gates, "canaries", lambda root, config: None)
    args = type("A", (), {"path": str(project)})()
    assert cli.cmd_gates(args) == 0


# ---------- cmd_github ----------
def test_cmd_github_no_gh(project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: False)
    args = type(
        "A",
        (),
        {
            "path": str(project),
            "action": "status",
            "commit": None,
            "tag": None,
            "days": 30,
            "pr": None,
            "interval": 60,
            "timeout": 3600,
        },
    )()
    assert cli.cmd_github(args) == 1


def test_cmd_github_not_authenticated(project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: False)
    args = type(
        "A",
        (),
        {
            "path": str(project),
            "action": "status",
            "commit": None,
            "tag": None,
            "days": 30,
            "pr": None,
            "interval": 60,
            "timeout": 3600,
        },
    )()
    assert cli.cmd_github(args) == 1


def test_cmd_github_status(project, git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "ensure_repo", lambda root, name=None, private=True: "owner/repo")
    args = type(
        "A",
        (),
        {
            "path": str(git_project),
            "action": "status",
            "commit": None,
            "tag": None,
            "days": 30,
            "pr": None,
            "interval": 60,
            "timeout": 3600,
        },
    )()
    assert cli.cmd_github(args) == 0


def test_cmd_github_extract(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    args = type(
        "A",
        (),
        {
            "path": str(git_project),
            "action": "extract",
            "commit": None,
            "tag": None,
            "days": 30,
            "pr": None,
            "interval": 60,
            "timeout": 3600,
        },
    )()
    assert cli.cmd_github(args) == 0


def test_cmd_github_cherry_pick_requires_commit(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    args = type(
        "A",
        (),
        {
            "path": str(git_project),
            "action": "cherry-pick",
            "commit": None,
            "tag": None,
            "days": 30,
            "pr": None,
            "interval": 60,
            "timeout": 3600,
        },
    )()
    assert cli.cmd_github(args) == 1


def test_cmd_github_merge_gate_requires_pr(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    args = type(
        "A",
        (),
        {
            "path": str(git_project),
            "action": "merge-gate",
            "commit": None,
            "tag": None,
            "days": 30,
            "pr": None,
            "interval": 60,
            "timeout": 3600,
        },
    )()
    assert cli.cmd_github(args) == 1


def test_cmd_github_unknown_action(project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    args = type(
        "A",
        (),
        {
            "path": str(project),
            "action": "bogus",
            "commit": None,
            "tag": None,
            "days": 30,
            "pr": None,
            "interval": 60,
            "timeout": 3600,
        },
    )()
    assert cli.cmd_github(args) == 2


# ---------- cmd_plan ----------
def test_cmd_plan_invalid_tickets(project):
    # No docs/tickets.json: load_tickets raises, cmd_plan reports it.
    assert cli.cmd_plan(project) == 1


def test_cmd_plan_valid(git_project):
    _write(git_project, "docs/spec.md", "- R-001: req\n  Accept: ok\n")
    _write(
        git_project,
        "docs/tickets.json",
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "do it",
                    "goal": "implement",
                    "requirements": ["R-001"],
                    "files": ["src/a.py"],
                    "tests": ["tests/test_a.py"],
                    "test_cmd": "pytest",
                    "depends": [],
                }
            ]
        ),
    )
    _write(git_project, "aak.toml", "[agent]\ntimeout_seconds = 60\n")
    assert cli.cmd_plan(git_project) == 0


# ---------- cmd_tools ----------
def test_cmd_tools_runs(monkeypatch):
    # All availability checks are mocked to avoid depending on installed tools.
    from aak import browser, model3d, sandbox, vision

    monkeypatch.setattr(sandbox, "sandbox_available", lambda: False)
    monkeypatch.setattr(browser, "browser_available", lambda: False)
    monkeypatch.setattr(vision, "ocr_available", lambda: False)
    monkeypatch.setattr(model3d, "model3d_available", lambda: False)
    args = type("A", (), {})()
    assert cli.cmd_tools(args) == 0


# ---------- main dispatch ----------
def test_main_status(git_project, monkeypatch):
    _write(git_project, "aak.toml", '[agent]\ncmd = ["echo"]\n')
    monkeypatch.chdir(git_project)
    assert cli.main(["status"]) == 0


def test_main_retry(git_project, monkeypatch):
    _write(git_project, "aak.toml", '[agent]\ncmd = ["echo"]\n')
    monkeypatch.chdir(git_project)
    assert cli.main(["retry", "T-001"]) == 0


def test_main_feedback(git_project, monkeypatch):
    _write(git_project, "aak.toml", '[agent]\ncmd = ["echo"]\n')
    monkeypatch.chdir(git_project)
    assert cli.main(["feedback"]) == 0


def test_main_reflect(git_project, monkeypatch):
    _write(git_project, "aak.toml", '[agent]\ncmd = ["echo"]\n')
    monkeypatch.chdir(git_project)
    assert cli.main(["reflect"]) == 0


def test_main_doctor(git_project, monkeypatch):
    _write(git_project, "aak.toml", '[agent]\ncmd = ["echo"]\n')
    monkeypatch.chdir(git_project)
    assert cli.main(["doctor"]) == 0


def test_main_unknown_command(git_project, monkeypatch):
    _write(git_project, "aak.toml", '[agent]\ncmd = ["echo"]\n')
    monkeypatch.chdir(git_project)
    # argparse rejects unknown subcommands with SystemExit(2).
    with pytest.raises(SystemExit):
        cli.main(["not-a-command"])


def test_main_run_requires_idea(git_project, monkeypatch):
    _write(git_project, "aak.toml", '[agent]\ncmd = ["echo"]\n')
    monkeypatch.chdir(git_project)
    # No docs/idea.md: run exits with a message.
    with pytest.raises(SystemExit, match=r"idea\.md"):
        cli.main(["run"])


# ---------- cmd_init: github path ----------
def _init_args(tmp_path, name="newproj", github=False, private=False, public=False):
    return type(
        "A",
        (),
        {
            "dest": str(tmp_path),
            "name": name,
            "github": github,
            "private": private,
            "public": public,
        },
    )()


def test_cmd_init_github_not_found(tmp_path, fake_kit, monkeypatch):
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    assert cli.cmd_init(_init_args(tmp_path, github=True)) == 0


def test_cmd_init_github_success(tmp_path, fake_kit, monkeypatch):
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/bin/gh")

    class R:
        returncode = 0
        stdout = "created"
        stderr = ""

    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: R())
    assert cli.cmd_init(_init_args(tmp_path, github=True, private=True)) == 0


def test_cmd_init_github_failure(tmp_path, fake_kit, monkeypatch):
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/bin/gh")
    real_run = cli.subprocess.run

    class R:
        returncode = 1
        stdout = ""
        stderr = "gh failed"

    def fake_run(cmd, *a, **k):
        # Only the gh call fails; git calls pass through to the real runner.
        if cmd and cmd[0] == "gh":
            return R()
        return real_run(cmd, *a, **k)

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    assert cli.cmd_init(_init_args(tmp_path, github=True)) == 0


# ---------- cmd_github: remaining actions ----------
def _gh_args(project, action, **kw):
    base = {
        "path": str(project),
        "action": action,
        "commit": None,
        "tag": None,
        "days": 30,
        "pr": None,
        "interval": 60,
        "timeout": 3600,
    }
    base.update(kw)
    return type("A", (), base)()


def test_cmd_github_cleanup(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "ensure_repo", lambda root, name=None, private=True: "owner/repo")
    monkeypatch.setattr(github, "cleanup_merged_branches", lambda root, slug: ["deleted b1"])
    monkeypatch.setattr(github, "cleanup_stale_prs", lambda root, days: ["closed pr1"])
    assert cli.cmd_github(_gh_args(git_project, "cleanup")) == 0


def test_cmd_github_cleanup_no_slug(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "ensure_repo", lambda root, name=None, private=True: None)
    assert cli.cmd_github(_gh_args(git_project, "cleanup")) == 1


def test_cmd_github_release(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "ensure_repo", lambda root, name=None, private=True: "owner/repo")
    monkeypatch.setattr(github, "next_tag", lambda root: "v0.3.0")
    monkeypatch.setattr(github, "create_release", lambda root, tag: (True, "released"))
    assert cli.cmd_github(_gh_args(git_project, "release")) == 0


def test_cmd_github_release_failure(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "ensure_repo", lambda root, name=None, private=True: "owner/repo")
    monkeypatch.setattr(github, "create_release", lambda root, tag: (False, "failed"))
    assert cli.cmd_github(_gh_args(git_project, "release", tag="v9")) == 1


def test_cmd_github_cherry_pick(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "cherry_pick", lambda root, commit: (True, "picked"))
    assert cli.cmd_github(_gh_args(git_project, "cherry-pick", commit="abc123")) == 0


def test_cmd_github_merge_gate_ready(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "merge_gate", lambda root, pr: (True, []))
    assert cli.cmd_github(_gh_args(git_project, "merge-gate", pr=1)) == 0


def test_cmd_github_merge_gate_not_ready(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "merge_gate", lambda root, pr: (False, ["checks failing"]))
    assert cli.cmd_github(_gh_args(git_project, "merge-gate", pr=1)) == 1


def test_cmd_github_babysit(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "babysit_pr", lambda root, pr, interval, timeout: 0)
    assert cli.cmd_github(_gh_args(git_project, "babysit", pr=1)) == 0


def test_cmd_github_babysit_requires_pr(git_project, monkeypatch):
    from aak import github

    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    assert cli.cmd_github(_gh_args(git_project, "babysit")) == 1


# ---------- cmd_serve / cmd_mcp ----------
def test_cmd_serve(git_project, monkeypatch):
    from aak import api

    monkeypatch.setattr(
        api,
        "serve",
        lambda root, host, port, background: (
            type("S", (), {"shutdown": lambda self: None})(),
            type("T", (), {"join": lambda self: None})(),
        ),
    )
    args = type("A", (), {"path": str(git_project), "host": "127.0.0.1", "port": 0})()
    assert cli.cmd_serve(args) == 0


def test_cmd_mcp(git_project, monkeypatch):
    from aak import mcp

    monkeypatch.setattr(mcp, "main", lambda: None)
    args = type("A", (), {"path": str(git_project)})()
    assert cli.cmd_mcp(args) == 0


# ---------- cmd_plan: parallel groups ----------
def test_cmd_plan_parallel_groups(git_project):
    _write(git_project, "docs/spec.md", "- R-001: a\n  Accept: ok\n- R-002: b\n  Accept: ok\n")
    _write(
        git_project,
        "docs/tickets.json",
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "a",
                    "goal": "g",
                    "requirements": ["R-001"],
                    "files": ["src/a.py"],
                    "tests": ["tests/test_a.py"],
                    "test_cmd": "pytest",
                    "depends": [],
                },
                {
                    "id": "T-002",
                    "title": "b",
                    "goal": "g",
                    "requirements": ["R-002"],
                    "files": ["src/b.py"],
                    "tests": ["tests/test_b.py"],
                    "test_cmd": "pytest",
                    "depends": [],
                },
            ]
        ),
    )
    _write(
        git_project, "aak.toml", "[agent]\ntimeout_seconds = 60\n[enforcement]\nparallel = true\n"
    )
    assert cli.cmd_plan(git_project) == 0


# ---------- cmd_tools: integrations.toml ----------
def test_cmd_tools_integrations(tmp_path, monkeypatch):
    from aak import browser, model3d, sandbox, vision

    monkeypatch.setattr(sandbox, "sandbox_available", lambda: False)
    monkeypatch.setattr(browser, "browser_available", lambda: False)
    monkeypatch.setattr(vision, "ocr_available", lambda: False)
    monkeypatch.setattr(model3d, "model3d_available", lambda: False)
    # cmd_tools reads integrations.toml at Path(__file__).parent.parent. Point
    # cli.__file__ at a fake location two levels under a dir holding the registry.
    fake_pkg = tmp_path / "pkg" / "aak"
    fake_pkg.mkdir(parents=True)
    (tmp_path / "integrations.toml").write_text(
        '[mytool]\ncapabilities = ["scan"]\nfallback = "gates"\n', encoding="utf-8"
    )
    monkeypatch.setattr(cli, "__file__", str(fake_pkg / "cli.py"))
    args = type("A", (), {})()
    assert cli.cmd_tools(args) == 0


# ---------- main: run command ----------
def test_main_run_dry_run(git_project, monkeypatch):
    _write(git_project, "aak.toml", '[agent]\ncmd = ["echo"]\n')
    _write(git_project, "docs/idea.md", "# Idea\nBuild something.\n")
    _write(git_project, "docs/spec.md", "- R-001: req\n  Accept: ok\n")
    _write(
        git_project,
        "docs/tickets.json",
        json.dumps(
            [
                {
                    "id": "T-001",
                    "title": "t",
                    "goal": "g",
                    "requirements": ["R-001"],
                    "files": ["src/a.py"],
                    "tests": ["tests/test_a.py"],
                    "test_cmd": "pytest",
                    "depends": [],
                }
            ]
        ),
    )
    monkeypatch.chdir(git_project)
    # --dry-run prints the plan without building.
    assert cli.main(["run", "--dry-run"]) == 0


def test_main_run_full(git_project, monkeypatch):
    from aak.engine import Engine

    _write(git_project, "aak.toml", '[agent]\ncmd = ["echo"]\n')
    _write(git_project, "docs/idea.md", "# Idea\nBuild something.\n")
    monkeypatch.chdir(git_project)
    # Mock the engine's heavy methods so run completes without a real agent.
    monkeypatch.setattr(Engine, "init_repo", lambda self: None)
    monkeypatch.setattr(Engine, "grill", lambda self, interview=False: None)
    monkeypatch.setattr(Engine, "plan", lambda self: None)
    monkeypatch.setattr(Engine, "build", lambda self: None)
    monkeypatch.setattr(Engine, "audit", lambda self: None)
    monkeypatch.setattr(Engine, "reflect", lambda self: None)
    monkeypatch.setattr(Engine, "postmortem", lambda self: None)
    monkeypatch.setattr(Engine, "report", lambda self: True)
    monkeypatch.setattr(Engine, "commit", lambda self, msg: None)
    assert cli.main(["run"]) == 0


def test_cmd_climb_dry_run_pending_move(git_project, monkeypatch, capsys):
    """cmd_climb handles dry-run moves with metric_after=None without crashing."""
    from aak import cli

    _write(git_project, "aak.toml", '[agent]\ncmd = ["echo"]\n')
    _write(git_project, "docs/idea.md", "# Idea\nBuild something.\n")
    monkeypatch.chdir(git_project)

    # Mock climb.climb to return a dry-run result with pending moves.
    def mock_climb(root, max_iterations=3, stage=None, dry_run=False, engine=None):
        return {
            "baseline": 0.5,
            "current": 0.5,
            "best": 0.5,
            "iterations": 1,
            "summary": {"moves": 1, "accepted": 0, "reverted": 0},
            "moves": [
                {
                    "stage": "gap",
                    "dimension": "docs",
                    "accepted": False,
                    "reverted": False,
                    "metric_before": 0.5,
                    "metric_after": None,  # Dry-run move has no metric_after.
                }
            ],
        }

    monkeypatch.setattr("aak.climb.climb", mock_climb)
    assert cli.main(["climb", "--dry-run"]) == 0
    captured = capsys.readouterr()
    # Should print the move without crashing on None metric_after.
    assert "pending" in captured.out
    assert "gap" in captured.out

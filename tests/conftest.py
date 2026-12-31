"""Shared pytest fixtures for the AAK unit-test suite.

Every test runs against a throwaway directory so the kit's state (which lives
outside the project tree under AAK_STATE_HOME) never touches the real repo or
the developer's home directory.
"""

import os
import subprocess

import pytest


@pytest.fixture
def state_home(tmp_path, monkeypatch):
    """Point AAK_STATE_HOME at a throwaway dir and return it."""
    home = tmp_path / "state"
    home.mkdir()
    monkeypatch.setenv("AAK_STATE_HOME", str(home))
    return home


@pytest.fixture
def project(tmp_path, state_home):
    """A minimal project root with the directories the kit expects."""
    root = tmp_path / "proj"
    (root / "docs").mkdir(parents=True)
    (root / "src").mkdir()
    return root


@pytest.fixture
def git_project(project):
    """A project root that is also a git repo with one initial commit."""
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "aak",
        "GIT_AUTHOR_EMAIL": "aak@localhost",
        "GIT_COMMITTER_NAME": "aak",
        "GIT_COMMITTER_EMAIL": "aak@localhost",
    }
    subprocess.run(
        ["git", "init", "-q", "-b", "main"],
        cwd=project,
        check=True,
        capture_output=True,
        env=env,
    )
    (project / "README.md").write_text("# proj\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "-A"], cwd=project, check=True, capture_output=True, env=env
    )
    subprocess.run(
        ["git", "commit", "-qm", "init"],
        cwd=project,
        check=True,
        capture_output=True,
        env=env,
    )
    return project

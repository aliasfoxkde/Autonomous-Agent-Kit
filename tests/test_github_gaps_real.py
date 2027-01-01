"""Real coverage tests for aak/github.py error and edge branches.

Each test drives the exact control-flow branch that coverage reports as
uncovered. Unlike the earlier coverage files (whose mocks made the function
return on an earlier branch), these set up the precise sequence of git/gh
responses needed to reach the target line.

Targeted lines (from `pytest --cov=aak --cov-report=term-missing`):
- ensure_repo: second `remote get-url` github.com match after repo create (99-101)
- branch_has_unmerged_work: rev-list fails -> False (112)
- safe_delete_branch: `git branch -d` fails -> (False, out) (124)
- create_pr: draft=True appends --draft (168)
- merge_pr: merge succeeds -> (True, ...) (183)
- merge_gate: mergeable not MERGEABLE/UNKNOWN (258)
- babysit_pr: pr_status None mid-loop -> 2 (285); sleep branch (290)
- cleanup_stale_prs: empty PR list -> actions (345)
- extract_commits: git log fails -> [] (374); line with < 3 parts -> continue (379)
- changelog_section: read_text raises OSError -> None (432-433)
- next_tag: tag not matching vMAJOR.MINOR.PATCH -> v0.1.0 (493)
"""

import pathlib
import unittest.mock

from aak import github


# ---------- ensure_repo: post-create remote get-url github.com match (99-101) ----------
def test_ensure_repo_returns_slug_from_post_create_remote(tmp_path):
    """No remote exists initially; after `gh repo create` the second get-url
    yields a github.com URL, so the slug is parsed from it (lines 99-101)."""
    calls = {"git": 0}

    def fake_git(root, *args):
        # First `remote get-url` (line 79): no remote yet.
        # Second `remote get-url` (line 97): gh created it.
        calls["git"] += 1
        if calls["git"] == 1:
            return (1, "")
        return (0, "https://github.com/owner/created.git\n")

    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github._git", side_effect=fake_git),
        unittest.mock.patch("aak.github._gh", return_value=(0, "")),
    ):
        assert github.ensure_repo(tmp_path, "created") == "owner/created"


def test_ensure_repo_falls_back_to_slug_when_post_create_remote_unparseable(tmp_path):
    """Post-create get-url succeeds but is not a github.com URL: return the slug (102)."""
    calls_git = {"n": 0}

    def fake_git(root, *args):
        calls_git["n"] += 1
        if calls_git["n"] == 1:
            return (1, "")
        return (0, "https://gitlab.com/owner/created.git\n")

    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github._git", side_effect=fake_git),
        unittest.mock.patch("aak.github._gh", return_value=(0, "")),
    ):
        assert github.ensure_repo(tmp_path, "created") == "created"


# ---------- branch_has_unmerged_work: rev-list fails -> False (112) ----------
def test_branch_has_unmerged_work_git_fails(tmp_path):
    with unittest.mock.patch("aak.github._git", return_value=(1, "")):
        assert github.branch_has_unmerged_work(tmp_path, "feature") is False


# ---------- safe_delete_branch: git branch -d fails (124) ----------
def test_safe_delete_branch_delete_fails(tmp_path):
    with (
        unittest.mock.patch("aak.github.branch_has_unmerged_work", return_value=False),
        unittest.mock.patch("aak.github._git", return_value=(1, "error: branch 'x' not found")),
    ):
        ok, reason = github.safe_delete_branch(tmp_path, "x")
    assert ok is False
    assert "not found" in reason


# ---------- create_pr: draft=True appends --draft (168) ----------
def test_create_pr_draft_appends_draft_flag(tmp_path):
    captured = {}

    def fake_gh(*args, cwd="."):
        captured["args"] = args
        return (0, "https://github.com/o/r/pull/42\n")

    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github._gh", side_effect=fake_gh),
    ):
        assert github.create_pr(tmp_path, "t", "b", draft=True) == 42
    assert "--draft" in captured["args"]


# ---------- merge_pr: merge succeeds (183) ----------
def test_merge_pr_success(tmp_path):
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github._gh", return_value=(0, "")),
    ):
        ok, reason = github.merge_pr(tmp_path, 7)
    assert ok is True
    assert "merged PR #7" in reason


# ---------- merge_gate: mergeable not MERGEABLE/UNKNOWN (258) ----------
def test_merge_gate_conflicting_branch(tmp_path):
    st = {
        "state": "OPEN",
        "isDraft": False,
        "checks": [],
        "reviewDecision": "",
        "mergeable": "CONFLICTING",
    }
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github.pr_status", return_value=st),
    ):
        ready, reasons = github.merge_gate(tmp_path, 1)
    assert ready is False
    assert any("CONFLICTING" in r for r in reasons)


# ---------- babysit_pr: pr_status None mid-loop -> 2 (285) ----------
def test_babysit_pr_status_becomes_none_mid_loop(tmp_path):
    valid = {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "reviewDecision": "",
        "checks": [{"name": "lint", "bucket": "PENDING"}],
    }
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github.merge_gate", return_value=(False, ["pending"])),
        unittest.mock.patch("aak.github.pr_status", side_effect=[valid, None]),
    ):
        # First pr_status (line 274) returns valid; the in-loop one (283) is None.
        assert github.babysit_pr(tmp_path, 1, interval=0, timeout=5) == 2


# ---------- babysit_pr: sleep branch when still waiting (290) ----------
def test_babysit_pr_sleeps_while_waiting(tmp_path):
    valid = {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "reviewDecision": "",
        "checks": [{"name": "lint", "bucket": "PENDING"}],
    }
    slept = []
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch(
            "aak.github.merge_gate", side_effect=[(False, ["pending"]), (True, [])]
        ),
        unittest.mock.patch("aak.github.pr_status", return_value=valid),
        unittest.mock.patch("aak.github.time.sleep", side_effect=slept.append),
    ):
        # Iteration 1: gate not ready -> sleep; iteration 2: gate ready -> 0.
        assert github.babysit_pr(tmp_path, 1, interval=3, timeout=30) == 0
    assert slept == [3]


# ---------- cleanup_stale_prs: empty PR list -> actions (345) ----------
def test_cleanup_stale_prs_no_open_prs(tmp_path):
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github._gh_json", return_value=None),
    ):
        assert github.cleanup_stale_prs(tmp_path) == []


# ---------- extract_commits: git log fails -> [] (374) ----------
def test_extract_commits_git_log_fails(tmp_path):
    with unittest.mock.patch("aak.github._git", return_value=(1, "")):
        assert github.extract_commits(tmp_path) == []


# ---------- extract_commits: line with < 3 parts -> continue (379) ----------
def test_extract_commits_skips_malformed_line(tmp_path):
    # A log line with only two NUL-separated fields is skipped (line 379).
    with unittest.mock.patch("aak.github._git", return_value=(0, "abc\x00subject\n")):
        assert github.extract_commits(tmp_path) == []


# ---------- changelog_section: read_text raises OSError -> None (432-433) ----------
def test_changelog_section_read_error(tmp_path, monkeypatch):
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("## v1.0.0\n- thing\n", encoding="utf-8")

    def boom(self, *args, **kwargs):
        raise OSError("disk on fire")

    monkeypatch.setattr(pathlib.Path, "read_text", boom)
    assert github.changelog_section(tmp_path, "v1.0.0") is None


# ---------- next_tag: tag not matching vMAJOR.MINOR.PATCH -> v0.1.0 (493) ----------
def test_next_tag_unparseable_tag(tmp_path):
    with unittest.mock.patch("aak.github._git", return_value=(0, "vnot-a-version\n")):
        assert github.next_tag(tmp_path) == "v0.1.0"

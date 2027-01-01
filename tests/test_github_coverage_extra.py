"""Coverage tests for aak/github.py: close the remaining 36-line gap.

Targets specific uncovered lines identified by coverage analysis:
- ensure_repo: remote get-url github.com regex match (99-101)
- branch_has_unmerged_work: rev-list count > 0 (112)
- safe_delete_branch: unmerged work -> False (124)
- create_pr: gh not available -> None (168)
- merge_pr: gh not available / merge fail (183)
- merge_gate: pending checks, changes requested (254, 258)
- babysit_pr: loop branches (283-290)
- cleanup_stale_prs: stale PR close (345)
- extract_commits: file listing (374, 379)
- resolve_conflicts_easy: source vs non-source (405-415)
- changelog_section: section extraction (432-433)
- create_release: notes from changelog + commit (473)
- next_tag: patch bump (493)
- post_build_github: gh not authenticated, slug parse (526-527)
"""

import time
import unittest.mock

from aak import github


# ---------- ensure_repo: remote get-url github.com regex match (99-101) ----------
def test_ensure_repo_github_remote(tmp_path):
    """ensure_repo extracts slug from an existing github.com remote."""
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github._git", return_value=(0, "git@github.com:user/repo.git\n")),
    ):
        assert github.ensure_repo(tmp_path, "test-repo") == "user/repo"


# ---------- branch_has_unmerged_work: rev-list count > 0 (112) ----------
def test_branch_has_unmerged_work(tmp_path):
    with unittest.mock.patch("aak.github._git", return_value=(0, "3\n")):
        assert github.branch_has_unmerged_work(tmp_path, "test-branch") is True


# ---------- safe_delete_branch: unmerged work -> False (124) ----------
def test_safe_delete_branch_unmerged(tmp_path):
    with unittest.mock.patch("aak.github.branch_has_unmerged_work", return_value=True):
        ok, reason = github.safe_delete_branch(tmp_path, "test-branch")
    assert ok is False
    assert "unmerged" in reason


# ---------- create_pr: gh not available -> None (168) ----------
def test_create_pr_gh_not_available(tmp_path):
    with unittest.mock.patch("aak.github.gh_available", return_value=False):
        assert github.create_pr(tmp_path, "title", "body") is None


# ---------- merge_pr: merge fail (183) ----------
def test_merge_pr_merge_fail(tmp_path):
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github._gh", return_value=(1, "merge conflict")),
    ):
        ok, msg = github.merge_pr(tmp_path, 42)
    assert ok is False
    assert "merge conflict" in msg


# ---------- merge_gate: pending checks, changes requested (254, 258) ----------
def test_merge_gate_pending_and_changes(tmp_path):
    st = {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "reviewDecision": "CHANGES_REQUESTED",
        "checks": [
            {"name": "lint", "bucket": "PENDING"},
            {"name": "test", "bucket": "SUCCESS"},
        ],
    }
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github.pr_status", return_value=st),
    ):
        ready, reasons = github.merge_gate(tmp_path, 1)
    assert ready is False
    assert any("pending checks" in r for r in reasons)
    assert any("reviewer requested changes" in r for r in reasons)


# ---------- babysit_pr: loop branches (283-290) ----------
def test_babysit_pr_failing_check(tmp_path):
    """A failing check means babysit returns 1 (needs action)."""
    st = {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "reviewDecision": "",
        "checks": [{"name": "lint", "bucket": "FAILURE"}],
    }
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github.pr_status", return_value=st),
        unittest.mock.patch("aak.github.merge_gate", return_value=(False, ["failing"])),
    ):
        assert github.babysit_pr(tmp_path, 1, interval=0, timeout=5) == 1


def test_babysit_pr_timeout(tmp_path):
    """A PR that never becomes ready times out with 1."""
    st = {
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "reviewDecision": "",
        "checks": [{"name": "lint", "bucket": "PENDING"}],
    }
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github.pr_status", return_value=st),
        unittest.mock.patch("aak.github.merge_gate", return_value=(False, ["pending"])),
        unittest.mock.patch("time.sleep"),
    ):
        assert github.babysit_pr(tmp_path, 1, interval=0, timeout=0) == 1


# ---------- cleanup_stale_prs: stale PR close (345) ----------
def test_cleanup_stale_prs(tmp_path):
    """A PR with old activity gets closed."""
    old = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 60 * 86400))
    prs = [{"number": 7, "createdAt": old, "updatedAt": old}]
    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github._gh_json", return_value=prs),
        unittest.mock.patch("aak.github.close_pr", return_value=(True, "closed PR #7")),
    ):
        actions = github.cleanup_stale_prs(tmp_path, days=30)
    assert actions == ["closed PR #7"]


# ---------- extract_commits: file listing (374, 379) ----------
def test_extract_commits(tmp_path):
    log_out = "abc123\x00feat: add calc\x002026-01-01T00:00:00+00:00\n"
    with unittest.mock.patch("aak.github._git") as mock_git:
        mock_git.side_effect = [
            (0, log_out),  # git log
            (0, "src/calc.py\ntests/test_calc.py\n"),  # git diff-tree
        ]
        commits = github.extract_commits(tmp_path)
    assert len(commits) == 1
    assert commits[0]["hash"] == "abc123"
    assert commits[0]["files"] == ["src/calc.py", "tests/test_calc.py"]


# ---------- resolve_conflicts_easy: source vs non-source (405-415) ----------
def test_resolve_conflicts_easy(tmp_path):
    with unittest.mock.patch("aak.github._git") as mock_git:
        mock_git.side_effect = [
            (0, "src/calc.py\nREADME.md\n"),  # diff --name-only --diff-filter=U
            (0, ""),  # checkout --ours src/calc.py
            (0, ""),  # checkout --theirs README.md
            (0, ""),  # add
        ]
        ok, msg = github.resolve_conflicts_easy(tmp_path)
    assert ok is True
    assert "kept ours (source)" in msg
    assert "took theirs (non-source)" in msg


# ---------- changelog_section: section extraction (432-433) ----------
def test_changelog_section(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [0.6.1] - 2026-12-31\n\n- Fixed things\n\n## [0.6.0]\n\n- Older\n",
        encoding="utf-8",
    )
    section = github.changelog_section(tmp_path, "v0.6.1")
    assert section is not None
    assert "Fixed things" in section
    assert "Older" not in section


# ---------- create_release: notes from changelog + commit (473) ----------
def test_create_release_notes(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [0.6.1]\n\n- Fixed things\n", encoding="utf-8"
    )
    gh_calls = []

    def mock_gh(*args, cwd="."):
        gh_calls.append(args)
        if args[:2] == ("release", "view"):
            return (1, "not found")  # release does not exist yet
        return (0, "https://github.com/u/r/releases/tag/v0.6.1")

    with (
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github._gh", side_effect=mock_gh),
        unittest.mock.patch("aak.github._git", return_value=(0, "deadbeef\n")),
    ):
        ok, _msg = github.create_release(tmp_path, "v0.6.1")
    assert ok is True
    # The create call must carry the changelog section and the commit sha
    create_call = next(c for c in gh_calls if c[:2] == ("release", "create"))
    notes = create_call[create_call.index("--notes") + 1]
    assert "Fixed things" in notes
    assert "deadbeef" in notes


# ---------- next_tag: patch bump (493) ----------
def test_next_tag(tmp_path):
    with unittest.mock.patch("aak.github._git", return_value=(0, "v0.6.0\nv0.6.1\n")):
        assert github.next_tag(tmp_path) == "v0.6.2"


# ---------- post_build_github: gh not authenticated, slug parse (526-527) ----------
class _FakeEngine:
    def __init__(self):
        self.lines = []

    def log(self, msg):
        self.lines.append(msg)


def test_post_build_github_not_authenticated(tmp_path):
    engine = _FakeEngine()
    with (
        unittest.mock.patch("aak.github._git", return_value=(0, "git@github.com:user/repo.git\n")),
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github.gh_auth_ok", return_value=False),
    ):
        actions = github.post_build_github(tmp_path, engine)
    assert actions == []
    assert any("not authenticated" in line for line in engine.lines)


def test_post_build_github_slug_unparseable(tmp_path):
    engine = _FakeEngine()
    # A github.com remote that the slug regex cannot parse (no owner/name after it)
    with (
        unittest.mock.patch("aak.github._git", return_value=(0, "https://github.com/\n")),
        unittest.mock.patch("aak.github.gh_available", return_value=True),
        unittest.mock.patch("aak.github.gh_auth_ok", return_value=True),
    ):
        actions = github.post_build_github(tmp_path, engine)
    assert actions == []
    assert any("could not parse repo slug" in line for line in engine.lines)

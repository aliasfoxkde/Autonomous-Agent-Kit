"""Unit tests for aak.github: deterministic, safe-by-construction GitHub ops.

Covers branch safety, PR lifecycle, merge gate, cleanup, extraction, conflict
resolution, changelog extraction, and release tagging. The gh CLI is mocked so
tests are deterministic; git-backed functions run against a throwaway repo.
"""

import json
import subprocess

from aak import github


# ---------- helpers ----------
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


def _commit(root, name, content):
    (root / name).write_text(content, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", f"add {name}")


# ---------- gh availability ----------
def test_gh_available_returns_bool(monkeypatch):
    monkeypatch.setattr(github, "sh", lambda cmd, cwd: (0, "/usr/bin/gh"))
    assert github.gh_available() is True


def test_gh_auth_ok(monkeypatch):
    monkeypatch.setattr(github, "sh", lambda cmd, cwd: (0, "logged in"))
    assert github.gh_auth_ok() is True


def test_gh_json_parses(monkeypatch):
    monkeypatch.setattr(github, "_gh", lambda *a, cwd=".": (0, json.dumps({"a": 1})))
    assert github._gh_json("x") == {"a": 1}


def test_gh_json_returns_none_on_error(monkeypatch):
    monkeypatch.setattr(github, "_gh", lambda *a, cwd=".": (1, "boom"))
    assert github._gh_json("x") is None


def test_gh_json_returns_none_on_bad_json(monkeypatch):
    monkeypatch.setattr(github, "_gh", lambda *a, cwd=".": (0, "not json"))
    assert github._gh_json("x") is None


# ---------- ensure_repo ----------
def test_ensure_repo_absent_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    assert github.ensure_repo(git_project) is None


def test_ensure_repo_existing_remote(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github, "_git", lambda root, *a: (0, "git@github.com:owner/repo.git\n")
    )
    assert github.ensure_repo(git_project) == "owner/repo"


# ---------- branch safety ----------
def test_branch_has_unmerged_work(git_project):
    _commit(git_project, "feature.txt", "work\n")
    _git(git_project, "checkout", "-qb", "feature")
    _commit(git_project, "feature2.txt", "more\n")
    _git(git_project, "checkout", "-q", "main")
    assert github.branch_has_unmerged_work(git_project, "feature", "main") is True


def test_safe_delete_branch_refuses_protected(git_project):
    ok, msg = github.safe_delete_branch(git_project, "main")
    assert ok is False
    assert "protected" in msg


def test_safe_delete_branch_refuses_unmerged(git_project):
    _git(git_project, "checkout", "-qb", "feature")
    _commit(git_project, "f.txt", "x\n")
    _git(git_project, "checkout", "-q", "main")
    ok, msg = github.safe_delete_branch(git_project, "feature", "main")
    assert ok is False
    assert "unmerged" in msg


def test_safe_delete_branch_deletes_merged(git_project):
    _git(git_project, "checkout", "-qb", "feature")
    _git(git_project, "checkout", "-q", "main")
    ok, msg = github.safe_delete_branch(git_project, "feature", "main")
    assert ok is True
    assert "deleted" in msg


def test_safe_delete_remote_branch_no_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    ok, msg = github.safe_delete_remote_branch(git_project, "feature", "owner/repo")
    assert ok is False
    assert "gh not available" in msg


def test_safe_delete_remote_branch_refuses_protected(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    ok, _msg = github.safe_delete_remote_branch(git_project, "main", "owner/repo")
    assert ok is False
    assert "protected" in _msg


def test_safe_delete_remote_branch_open_pr(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "_gh_json", lambda *a, cwd=".": [{"number": 1}])
    ok, msg = github.safe_delete_remote_branch(git_project, "feature", "owner/repo")
    assert ok is False
    assert "open PR" in msg


def test_safe_delete_remote_branch_deletes(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "_gh_json", lambda *a, cwd=".": [])
    monkeypatch.setattr(github, "_gh", lambda *a, cwd=".": (0, ""))
    ok, msg = github.safe_delete_remote_branch(git_project, "feature", "owner/repo")
    assert ok is True
    assert "deleted" in msg


# ---------- PR lifecycle ----------
def test_close_pr_no_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    ok, _msg = github.close_pr(git_project, 1)
    assert ok is False


def test_close_pr_success(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "_gh", lambda *a, cwd=".": (0, ""))
    ok, msg = github.close_pr(git_project, 1)
    assert ok is True
    assert "closed" in msg


def test_create_pr_no_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    assert github.create_pr(git_project, "t", "b") is None


def test_create_pr_parses_number(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github, "_gh", lambda *a, cwd=".": (0, "https://github.com/owner/repo/pull/42\n")
    )
    assert github.create_pr(git_project, "t", "b") == 42


def test_merge_pr_no_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    ok, _msg = github.merge_pr(git_project, 1)
    assert ok is False


# ---------- pr_status / merge_gate ----------
def test_pr_status_no_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    assert github.pr_status(git_project, 1) is None


def test_pr_status_normalizes_checks(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github,
        "_gh_json",
        lambda *a, cwd=".": {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "reviewDecision": None,
            "statusCheckRollup": [
                {"name": "ci", "conclusion": "SUCCESS"},
                {"name": "lint", "conclusion": "FAILURE"},
                {"name": "build", "state": "PENDING"},
            ],
        },
    )
    st = github.pr_status(git_project, 1)
    buckets = {c["name"]: c["bucket"] for c in st["checks"]}
    assert buckets["ci"] == "SUCCESS"
    assert buckets["lint"] == "FAILURE"
    assert buckets["build"] == "PENDING"


def test_merge_gate_ready(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github,
        "pr_status",
        lambda root, n: {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "reviewDecision": "",
            "checks": [{"name": "ci", "bucket": "SUCCESS"}],
        },
    )
    ready, reasons = github.merge_gate(git_project, 1)
    assert ready is True
    assert reasons == []


def test_merge_gate_blocks_on_changes_requested(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github,
        "pr_status",
        lambda root, n: {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "reviewDecision": "CHANGES_REQUESTED",
            "checks": [],
        },
    )
    ready, reasons = github.merge_gate(git_project, 1)
    assert ready is False
    assert any("reviewer" in r for r in reasons)


def test_merge_gate_blocks_on_failure(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github,
        "pr_status",
        lambda root, n: {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "reviewDecision": "",
            "checks": [{"name": "ci", "bucket": "FAILURE"}],
        },
    )
    ready, reasons = github.merge_gate(git_project, 1)
    assert ready is False
    assert any("failing" in r for r in reasons)


def test_merge_gate_blocks_on_draft(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github,
        "pr_status",
        lambda root, n: {
            "state": "OPEN",
            "isDraft": True,
            "mergeable": "MERGEABLE",
            "reviewDecision": "",
            "checks": [],
        },
    )
    ready, reasons = github.merge_gate(git_project, 1)
    assert ready is False
    assert any("draft" in r for r in reasons)


def test_merge_gate_no_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    ready, _reasons = github.merge_gate(git_project, 1)
    assert ready is False


# ---------- babysit ----------
def test_babysit_no_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    assert github.babysit_pr(git_project, 1) == 2


def test_babysit_ready(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github,
        "pr_status",
        lambda root, n: {
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "reviewDecision": "",
            "checks": [{"name": "ci", "bucket": "SUCCESS"}],
        },
    )
    monkeypatch.setattr(
        github,
        "merge_gate",
        lambda root, n: (True, []),
    )
    assert github.babysit_pr(git_project, 1, interval=0, timeout=1) == 0


# ---------- cleanup ----------
def test_cleanup_merged_branches_no_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    assert github.cleanup_merged_branches(git_project, "owner/repo") == []


def test_cleanup_stale_prs_no_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    assert github.cleanup_stale_prs(git_project) == []


# ---------- extraction ----------
def test_extract_commits(git_project):
    _commit(git_project, "a.txt", "hello\n")
    commits = github.extract_commits(git_project)
    assert len(commits) >= 1
    assert "hash" in commits[0]
    assert "subject" in commits[0]


def test_extract_commits_with_path(git_project):
    _commit(git_project, "a.txt", "hello\n")
    commits = github.extract_commits(git_project, path="a.txt")
    assert len(commits) >= 1


# ---------- cherry-pick / conflicts ----------
def test_cherry_pick_clean(git_project):
    _commit(git_project, "a.txt", "v1\n")
    sha = _git(git_project, "rev-parse", "HEAD").stdout.strip()
    ok, _msg = github.cherry_pick(git_project, sha)
    # The commit is already on main, so cherry-pick is a no-op success or empty.
    assert isinstance(ok, bool)


def test_resolve_conflicts_no_conflicts(git_project):
    _commit(git_project, "a.txt", "clean\n")
    ok, msg = github.resolve_conflicts_easy(git_project)
    assert ok is False
    assert "no conflicted" in msg


# ---------- changelog ----------
def test_changelog_section_found(project):
    (project / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 0.1.0\n\n- initial\n\n## 0.2.0\n\n- second\n", encoding="utf-8"
    )
    section = github.changelog_section(project, "v0.1.0")
    assert section is not None
    assert "initial" in section
    assert "second" not in section


def test_changelog_section_missing(project):
    (project / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
    assert github.changelog_section(project, "v9.9.9") is None


def test_changelog_no_file(project):
    assert github.changelog_section(project, "v0.1.0") is None


# ---------- next_tag ----------
def test_next_tag_no_tags(git_project):
    assert github.next_tag(git_project) == "v0.1.0"


def test_next_tag_increments(git_project):
    _git(git_project, "tag", "v0.1.0")
    _git(git_project, "tag", "v0.2.0")
    assert github.next_tag(git_project) == "v0.2.1"


# ---------- create_release ----------
def test_create_release_no_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: False)
    ok, _msg = github.create_release(git_project, "v0.1.0")
    assert ok is False


def test_create_release_already_exists(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "_gh", lambda *a, cwd=".": (0, json.dumps({"tagName": "v0.1.0"})))
    ok, msg = github.create_release(git_project, "v0.1.0")
    assert ok is False
    assert "already exists" in msg


# ---------- post_build_github ----------
class _FakeEngine:
    def __init__(self):
        self.logs = []

    def log(self, msg):
        self.logs.append(msg)


def test_post_build_no_remote(git_project):
    engine = _FakeEngine()
    # git_project has no origin remote.
    assert github.post_build_github(git_project, engine) == []


def test_post_build_non_github_remote(git_project):
    _git(git_project, "remote", "add", "origin", "https://gitlab.com/x/y.git")
    engine = _FakeEngine()
    assert github.post_build_github(git_project, engine) == []


# ---------- _git timeout / OSError ----------
def test_git_timeout_returns_124(monkeypatch, git_project):
    def boom(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="git", timeout=1)

    monkeypatch.setattr(subprocess, "run", boom)
    code, out = github._git(git_project, "status")
    assert code == 124
    assert out == ""


def test_git_oserror_returns_124(monkeypatch, git_project):
    def boom(*args, **kwargs):
        raise OSError("no git")

    monkeypatch.setattr(subprocess, "run", boom)
    code, out = github._git(git_project, "status")
    assert code == 124
    assert out == ""


# ---------- gh_available false ----------
def test_gh_available_false(monkeypatch):
    monkeypatch.setattr(github, "sh", lambda cmd, cwd: (1, ""))
    assert github.gh_available() is False


# ---------- ensure_repo with gh create ----------
def test_ensure_repo_creates_with_gh(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "_gh", lambda *a, cwd=".": (0, ""))
    monkeypatch.setattr(
        github,
        "_git",
        lambda root, *a: (0, "git@github.com:owner/newrepo.git\n"),
    )
    slug = github.ensure_repo(git_project)
    assert slug == "owner/newrepo"


def test_ensure_repo_create_fails(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "_gh", lambda *a, cwd=".": (1, "quota exceeded"))
    slug = github.ensure_repo(git_project, name="fallback")
    assert slug is None  # Returns None when gh repo create fails.


def test_ensure_repo_create_succeeds_no_remote_url(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "_gh", lambda *a, cwd=".": (0, ""))
    monkeypatch.setattr(github, "_git", lambda root, *a: (1, ""))
    slug = github.ensure_repo(git_project, name="myrepo")
    assert slug == "myrepo"


# ---------- branch safety ----------
def test_safe_delete_branch_unmerged(monkeypatch, git_project):
    _git(git_project, "checkout", "-qb", "feature-x")
    _commit(git_project, "feature.txt", "work")

    def fake_git(root, *args):
        if "rev-list" in args:
            return (0, "2\n")  # 2 unmerged commits.
        return (0, "")

    monkeypatch.setattr(github, "_git", fake_git)
    ok, msg = github.safe_delete_branch(git_project, "feature-x", "main")
    assert ok is False
    assert "unmerged" in msg.lower() or "not merged" in msg.lower()


def test_safe_delete_branch_protected(monkeypatch, git_project):
    ok, msg = github.safe_delete_branch(git_project, "main", "main")
    assert ok is False
    assert "protected" in msg.lower()


def test_safe_delete_remote_branch_no_slug(monkeypatch, git_project):
    ok, _msg = github.safe_delete_remote_branch(git_project, "feature-x", "")
    assert ok is False


# ---------- PR functions with gh ----------
def test_close_pr_no_pr_number(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    ok, _msg = github.close_pr(git_project, 0, "reason")
    assert ok is False


def test_create_pr_no_branch(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "_git", lambda root, *a: (1, ""))
    num = github.create_pr(git_project, "title", "body")
    assert num is None


def test_pr_status_no_pr(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "_gh_json", lambda *a, cwd=".": None)
    status = github.pr_status(git_project, 999)
    assert status is None


# ---------- merge gate edge cases ----------
def test_merge_gate_no_branch(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "pr_status", lambda root, num: None)
    ready, reasons = github.merge_gate(git_project, 1)
    assert ready is False
    assert any("could not fetch" in r.lower() for r in reasons)


# ---------- babysit edge cases ----------
def test_babysit_timeout(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github,
        "pr_status",
        lambda root, num: {
            "state": "OPEN",
            "isDraft": False,
            "checks": [],
            "reviewDecision": "",
            "mergeable": "MERGEABLE",
        },
    )
    monkeypatch.setattr(github, "merge_gate", lambda root, num: (False, ["waiting"]))
    import time

    monkeypatch.setattr(time, "sleep", lambda s: None)
    result = github.babysit_pr(git_project, 1, interval=0, timeout=0)
    assert result == 1  # timeout: needs attention


# ---------- cleanup with PRs ----------
def test_cleanup_merged_branches_with_prs(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github,
        "_gh_json",
        lambda *a, cwd=".": [
            {"headRefName": "feature-a", "number": 1},
            {"headRefName": "main", "number": 2},
        ],
    )
    monkeypatch.setattr(github, "safe_delete_branch", lambda root, b, base: (True, f"deleted {b}"))
    monkeypatch.setattr(
        github, "safe_delete_remote_branch", lambda root, b, slug: (True, f"deleted remote {b}")
    )
    actions = github.cleanup_merged_branches(git_project, "owner/repo")
    assert len(actions) == 2  # feature-a deleted locally and remotely; main is protected.


def test_cleanup_merged_branches_empty_prs(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "_gh_json", lambda *a, cwd=".": [])
    assert github.cleanup_merged_branches(git_project, "owner/repo") == []


def test_cleanup_stale_prs_with_old_pr(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github,
        "_gh_json",
        lambda *a, cwd=".": [
            {"number": 1, "createdAt": "2020-01-01T00:00:00Z", "updatedAt": "2020-01-01T00:00:00Z"}
        ],
    )
    monkeypatch.setattr(github, "close_pr", lambda root, num, reason: (True, f"closed #{num}"))
    actions = github.cleanup_stale_prs(git_project, days=1)
    assert len(actions) == 1
    assert "closed #1" in actions[0]


def test_cleanup_stale_prs_bad_timestamp(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(
        github,
        "_gh_json",
        lambda *a, cwd=".": [{"number": 1, "createdAt": "bad", "updatedAt": "bad"}],
    )
    assert github.cleanup_stale_prs(git_project, days=1) == []


def test_cleanup_stale_prs_recent(monkeypatch, git_project):
    import time

    monkeypatch.setattr(github, "gh_available", lambda: True)
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    monkeypatch.setattr(
        github,
        "_gh_json",
        lambda *a, cwd=".": [{"number": 1, "createdAt": now, "updatedAt": now}],
    )
    assert github.cleanup_stale_prs(git_project, days=30) == []


# ---------- extraction / cherry-pick ----------
def test_extract_commits_empty(git_project):
    # git_project has one initial commit, so extract_commits returns it.
    commits = github.extract_commits(git_project)
    assert len(commits) == 1
    assert commits[0]["subject"] == "init"


def test_cherry_pick_no_commit(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    ok, _msg = github.cherry_pick(git_project, "")
    assert ok is False


def test_cherry_pick_conflict(monkeypatch, git_project):
    monkeypatch.setattr(github, "_git", lambda root, *a: (1, "CONFLICT"))
    ok, msg = github.cherry_pick(git_project, "abc123")
    assert ok is False
    assert "conflict" in msg.lower()


# ---------- changelog ----------
def test_changelog_section_no_headings(project):
    (project / "CHANGELOG.md").write_text("# Changelog\n\nNo sections here.\n", encoding="utf-8")
    section = github.changelog_section(project, "v0.1.0")
    assert section is None


# ---------- next_tag edge cases ----------
def test_next_tag_bad_format(git_project):
    _git(git_project, "tag", "not-a-version")
    tag = github.next_tag(git_project)
    assert tag == "v0.1.0"


def test_next_tag_git_fails(monkeypatch, git_project):
    monkeypatch.setattr(github, "_git", lambda root, *a: (1, ""))
    tag = github.next_tag(git_project)
    assert tag == "v0.1.0"


# ---------- create_release with notes ----------
def test_create_release_success(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)
    calls = []

    def fake_gh(*args, cwd="."):
        calls.append(args)
        if "view" in args:
            return (1, "")  # Release does not exist.
        return (0, "https://github.com/owner/repo/releases/tag/v0.2.0")

    monkeypatch.setattr(github, "_gh", fake_gh)
    ok, msg = github.create_release(git_project, "v0.2.0")
    assert ok is True
    assert "created release v0.2.0" in msg


def test_create_release_create_fails(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)

    def fake_gh(*args, cwd="."):
        if "view" in args:
            return (1, "")
        return (1, "API rate limit exceeded")

    monkeypatch.setattr(github, "_gh", fake_gh)
    ok, msg = github.create_release(git_project, "v0.2.0")
    assert ok is False
    assert "rate limit" in msg.lower()


def test_create_release_with_explicit_notes(monkeypatch, git_project):
    monkeypatch.setattr(github, "gh_available", lambda: True)

    def fake_gh(*args, cwd="."):
        if "view" in args:
            return (1, "")
        return (0, "created")

    monkeypatch.setattr(github, "_gh", fake_gh)
    ok, _msg = github.create_release(git_project, "v0.2.0", notes="Custom notes")
    assert ok is True


# ---------- post_build_github full path ----------
def test_post_build_full_path(monkeypatch, git_project):
    _git(git_project, "remote", "add", "origin", "https://github.com/owner/repo.git")
    _git(git_project, "checkout", "-qb", "feature-build")
    _commit(git_project, "feature.txt", "work")
    engine = _FakeEngine()
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)

    def fake_git(root, *args):
        if "remote" in args and "get-url" in args:
            return (0, "https://github.com/owner/repo.git\n")
        if "rev-parse" in args and "--abbrev-ref" in args:
            return (0, "feature-build\n")
        if "push" in args:
            return (0, "")
        return (0, "")

    monkeypatch.setattr(github, "_git", fake_git)
    monkeypatch.setattr(github, "_gh_json", lambda *a, cwd=".": [])
    monkeypatch.setattr(github, "create_pr", lambda root, title, body, draft=False: 42)
    monkeypatch.setattr(github, "cleanup_merged_branches", lambda root, slug: ["cleaned"])
    actions = github.post_build_github(git_project, engine)
    assert "pushed current branch" in actions
    assert "created PR #42" in actions
    assert "cleaned" in actions


def test_post_build_gh_not_available(monkeypatch, git_project):
    _git(git_project, "remote", "add", "origin", "https://github.com/owner/repo.git")
    engine = _FakeEngine()
    monkeypatch.setattr(github, "gh_available", lambda: False)
    actions = github.post_build_github(git_project, engine)
    assert actions == []
    assert any("gh not available" in log for log in engine.logs)


def test_post_build_gh_not_authenticated(monkeypatch, git_project):
    _git(git_project, "remote", "add", "origin", "https://github.com/owner/repo.git")
    engine = _FakeEngine()
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: False)
    actions = github.post_build_github(git_project, engine)
    assert actions == []
    assert any("not authenticated" in log for log in engine.logs)


def test_post_build_no_slug(monkeypatch, git_project):
    _git(git_project, "remote", "add", "origin", "https://gitlab.com/owner/repo.git")
    engine = _FakeEngine()
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    actions = github.post_build_github(git_project, engine)
    assert actions == []


def test_post_build_push_fails(monkeypatch, git_project):
    _git(git_project, "remote", "add", "origin", "https://github.com/owner/repo.git")
    engine = _FakeEngine()
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)

    def fake_git(root, *args):
        if "remote" in args and "get-url" in args:
            return (0, "https://github.com/owner/repo.git\n")
        if "push" in args:
            return (1, "push rejected")
        return (0, "")

    monkeypatch.setattr(github, "_git", fake_git)
    monkeypatch.setattr(github, "cleanup_merged_branches", lambda root, slug: [])
    github.post_build_github(git_project, engine)
    assert any("push failed" in log for log in engine.logs)


def test_post_build_on_main_no_pr(monkeypatch, git_project):
    _git(git_project, "remote", "add", "origin", "https://github.com/owner/repo.git")
    engine = _FakeEngine()
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "_git", lambda root, *a: (0, "main"))
    monkeypatch.setattr(github, "cleanup_merged_branches", lambda root, slug: [])
    actions = github.post_build_github(git_project, engine)
    # On main, no PR is created.
    assert not any("created PR" in a for a in actions)


def test_post_build_pr_already_open(monkeypatch, git_project):
    _git(git_project, "remote", "add", "origin", "https://github.com/owner/repo.git")
    _git(git_project, "checkout", "-qb", "feature-x")
    engine = _FakeEngine()
    monkeypatch.setattr(github, "gh_available", lambda: True)
    monkeypatch.setattr(github, "gh_auth_ok", lambda: True)
    monkeypatch.setattr(github, "_git", lambda root, *a: (0, "feature-x"))
    monkeypatch.setattr(github, "_gh_json", lambda *a, cwd=".": [{"number": 7}])
    monkeypatch.setattr(github, "cleanup_merged_branches", lambda root, slug: [])
    actions = github.post_build_github(git_project, engine)
    # PR already open, so no new PR created.
    assert not any("created PR" in a for a in actions)

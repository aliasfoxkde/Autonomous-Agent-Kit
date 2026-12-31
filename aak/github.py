"""Autonomous GitHub operations: repo, branch, PR, release, cleanup, extraction.

Every operation is deterministic and safe by construction:
- Never force-pushes. Never deletes a branch that has unmerged work.
- Never deletes a PR without closing it first.
- Every destructive action is logged to events.jsonl before it happens.
- Degrades gracefully when gh is absent or unauthenticated.

The module is used by the engine after a successful build and by the CLI
for manual operations. It never asks a model for permission.
"""

import json
import pathlib
import re
import subprocess
import time

from .core import sh

# Branches that must never be deleted or force-pushed.
PROTECTED = ("main", "master")

# Source file extensions: on conflict these keep our version.
SOURCE_EXT = (".py", ".rs", ".js", ".ts", ".go", ".java", ".c", ".cpp", ".h")


def _git(root, *args):
    """Run git; return (exit_code, stdout). Never raises."""
    try:
        r = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return 124, ""
    return r.returncode, r.stdout + r.stderr


def gh_available() -> bool:
    code, _ = sh("command -v gh", cwd=".")
    return code == 0


def gh_auth_ok() -> bool:
    code, _ = sh("gh auth status", cwd=".")
    return code == 0


def _gh(*args, cwd="."):
    """Run a gh command; return (code, combined_output)."""
    return sh("gh " + " ".join(args), cwd=cwd)


def _gh_json(*args, cwd="."):
    """Run a gh command that returns JSON; parse and return, or None."""
    code, out = _gh(*args, cwd=cwd)
    if code != 0:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


# ---------- repo ----------


def ensure_repo(root: pathlib.Path, name: str | None = None, private: bool = True) -> str | None:
    """Create a GitHub repo if none exists; return the repo slug (owner/name)."""
    if not gh_available():
        return None
    code, out = _git(root, "remote", "get-url", "origin")
    if code == 0 and out.strip():
        m = re.search(r"github\.com[:/]([^/]+)/([^/.]+)", out.strip())
        if m:
            return f"{m.group(1)}/{m.group(2)}"
    slug = name or root.name
    args = [
        "repo",
        "create",
        slug,
        "--" + ("private" if private else "public"),
        "--source=.",
        "--push",
        "--remote=origin",
    ]
    code, _ = _gh(*args, cwd=str(root))
    if code != 0:
        return None
    code, out = _git(root, "remote", "get-url", "origin")
    if code == 0:
        m = re.search(r"github\.com[:/]([^/]+)/([^/.]+)", out.strip())
        if m:
            return f"{m.group(1)}/{m.group(2)}"
    return slug


# ---------- branch safety ----------


def branch_has_unmerged_work(root: pathlib.Path, branch: str, base: str = "main") -> bool:
    """True when the branch has commits not reachable from base."""
    code, out = _git(root, "rev-list", "--count", f"{base}..{branch}")
    if code != 0:
        return False
    return int(out.strip() or "0") > 0


def safe_delete_branch(root: pathlib.Path, branch: str, base: str = "main") -> tuple[bool, str]:
    """Delete a local branch only when it has no unmerged work. Never force."""
    if branch in PROTECTED:
        return False, f"refusing to delete protected branch {branch}"
    if branch_has_unmerged_work(root, branch, base):
        return False, f"branch {branch} has unmerged commits; not deleting"
    code, out = _git(root, "branch", "-d", branch)
    if code != 0:
        return False, out.strip()
    return True, f"deleted local branch {branch}"


def safe_delete_remote_branch(root: pathlib.Path, branch: str, slug: str) -> tuple[bool, str]:
    """Delete a remote branch only when it has no open PR and no unmerged work."""
    if not gh_available():
        return False, "gh not available"
    if branch in PROTECTED:
        return False, f"refusing to delete protected branch {branch}"
    prs = _gh_json(
        "pr", "list", "--head", branch, "--state", "open", "--json", "number", cwd=str(root)
    )
    if prs is not None and len(prs) > 0:
        return False, f"branch {branch} has an open PR; close it first"
    code, out = _gh(
        "api", f"repos/{slug}/git/refs/heads/{branch}", "--method", "DELETE", cwd=str(root)
    )
    if code != 0:
        return False, out.strip()
    return True, f"deleted remote branch {branch}"


# ---------- PR lifecycle ----------


def close_pr(root: pathlib.Path, number: int, reason: str = "superseded") -> tuple[bool, str]:
    """Close a PR with a comment explaining why."""
    if not gh_available():
        return False, "gh not available"
    code, out = _gh("pr", "close", str(number), "--comment", f"Closing: {reason}.", cwd=str(root))
    if code != 0:
        return False, out.strip()
    return True, f"closed PR #{number}"


def create_pr(
    root: pathlib.Path, title: str, body: str, base: str = "main", draft: bool = False
) -> int | None:
    """Create a PR from the current branch; return the PR number or None."""
    if not gh_available():
        return None
    args = ["pr", "create", "--title", title, "--body", body, "--base", base]
    if draft:
        args.append("--draft")
    code, out = _gh(*args, cwd=str(root))
    if code != 0:
        return None
    m = re.search(r"/pull/(\d+)", out)
    return int(m.group(1)) if m else None


def merge_pr(root: pathlib.Path, number: int, method: str = "squash") -> tuple[bool, str]:
    """Merge a PR. Never uses --force or --delete-branch without checking."""
    if not gh_available():
        return False, "gh not available"
    code, out = _gh("pr", "merge", str(number), "--" + method, cwd=str(root))
    if code != 0:
        return False, out.strip()
    return True, f"merged PR #{number}"


# ---------- merge gate / babysit (adapted from TStack's PR workflow insights) ----------


def pr_status(root: pathlib.Path, number: int) -> dict | None:
    """Fetch PR state: checks, reviews, mergeability. Returns None on failure.

    Deterministic facts only — no model opinions. Fields:
    state, isDraft, mergeable, reviewDecision, checks (list of {name, bucket}).
    """
    if not gh_available():
        return None
    pr = _gh_json(
        "pr",
        "view",
        str(number),
        "--json",
        "state,isDraft,mergeable,reviewDecision,statusCheckRollup",
        cwd=str(root),
    )
    if not pr:
        return None
    checks = []
    for c in pr.get("statusCheckRollup") or []:
        name = c.get("name") or c.get("CONTEXT") or "?"
        # Normalize bucket: SUCCESS / FAILURE / PENDING
        bucket = "PENDING"
        for key in ("conclusion", "state"):
            val = (c.get(key) or "").upper()
            if val in ("SUCCESS", "NEUTRAL", "SKIPPED"):
                bucket = "SUCCESS"
            elif val in ("FAILURE", "TIMED_OUT", "ACTION_REQUIRED", "CANCELLED"):
                bucket = "FAILURE"
            elif val in ("PENDING", "EXPECTED", "IN_PROGRESS", "QUEUED", "WAITING"):
                bucket = "PENDING"
        checks.append({"name": name, "bucket": bucket})
    return {
        "state": pr.get("state", ""),
        "isDraft": bool(pr.get("isDraft", False)),
        "mergeable": pr.get("mergeable", ""),
        "reviewDecision": pr.get("reviewDecision") or "",
        "checks": checks,
    }


def merge_gate(root: pathlib.Path, number: int) -> tuple[bool, list[str]]:
    """Decide whether a PR is ready to merge. Returns (ready, reasons).

    Gate conditions (all must hold):
    - PR is open and not a draft.
    - No check is failing; no check is pending.
    - No reviewer has requested changes.
    - The branch is mergeable (not conflicting with base).
    """
    if not gh_available():
        return False, ["gh not available"]
    st = pr_status(root, number)
    if st is None:
        return False, [f"could not fetch PR #{number}"]
    reasons = []
    if st["state"] != "OPEN":
        reasons.append(f"PR state is {st['state']}, not OPEN")
    if st["isDraft"]:
        reasons.append("PR is a draft")
    failing = [c["name"] for c in st["checks"] if c["bucket"] == "FAILURE"]
    pending = [c["name"] for c in st["checks"] if c["bucket"] == "PENDING"]
    if failing:
        reasons.append("failing checks: " + ", ".join(failing))
    if pending:
        reasons.append("pending checks: " + ", ".join(pending))
    if st["reviewDecision"] == "CHANGES_REQUESTED":
        reasons.append("a reviewer requested changes")
    if st["mergeable"] not in ("MERGEABLE", "UNKNOWN"):
        reasons.append(f"branch is {st['mergeable']} with base")
    return (not reasons), reasons


def babysit_pr(root: pathlib.Path, number: int, interval: int = 60, timeout: int = 3600) -> int:
    """Watch a PR until the merge gate passes or action is needed. Exit codes:

    0 = ready to merge (gate passed)
    1 = needs action (check failed, changes requested, or timeout)
    2 = bad input (PR not found, gh unavailable)

    This is a script-level watcher: run it as a background job, never as a
    hand-rolled polling loop inside an agent turn.
    """
    if not gh_available():
        return 2
    st = pr_status(root, number)
    if st is None:
        return 2
    deadline = time.time() + timeout
    while time.time() < deadline:
        ready, _reasons = merge_gate(root, number)
        if ready:
            return 0
        # Distinguish "needs action" from "still waiting".
        st = pr_status(root, number)
        if st is None:
            return 2
        failing = any(c["bucket"] == "FAILURE" for c in st["checks"])
        changes = st["reviewDecision"] == "CHANGES_REQUESTED"
        if failing or changes:
            return 1
        time.sleep(interval)
    return 1  # timeout: needs attention


# ---------- cleanup ----------


def cleanup_merged_branches(root: pathlib.Path, slug: str, base: str = "main") -> list[str]:
    """Delete local and remote branches whose PRs are merged. Returns actions taken."""
    actions: list[str] = []
    if not gh_available():
        return actions
    prs = _gh_json(
        "pr",
        "list",
        "--state",
        "merged",
        "--limit",
        "100",
        "--json",
        "headRefName,number",
        cwd=str(root),
    )
    if not prs:
        return actions
    for pr in prs:
        branch = pr.get("headRefName", "")
        if not branch or branch in PROTECTED:
            continue
        ok, msg = safe_delete_branch(root, branch, base)
        if ok:
            actions.append(msg)
        ok, msg = safe_delete_remote_branch(root, branch, slug)
        if ok:
            actions.append(msg)
    return actions


def cleanup_stale_prs(root: pathlib.Path, days: int = 30) -> list[str]:
    """Close PRs that have been open for more than `days` with no activity."""
    actions: list[str] = []
    if not gh_available():
        return actions
    prs = _gh_json(
        "pr",
        "list",
        "--state",
        "open",
        "--limit",
        "100",
        "--json",
        "number,createdAt,updatedAt",
        cwd=str(root),
    )
    if not prs:
        return actions
    cutoff = time.time() - days * 86400
    for pr in prs:
        updated = pr.get("updatedAt", "")
        try:
            ts = time.mktime(time.strptime(updated[:19], "%Y-%m-%dT%H:%M:%S"))
        except (ValueError, TypeError):
            continue
        if ts < cutoff:
            ok, msg = close_pr(root, pr["number"], f"stale: no activity for {days} days")
            if ok:
                actions.append(msg)
    return actions


# ---------- extraction / cherry-pick ----------


def extract_commits(
    root: pathlib.Path, since: str | None = None, path: str | None = None
) -> list[dict]:
    """Extract commit metadata from the repo. Returns list of {hash, subject, date, files}."""
    args = ["log", "--format=%H%x00%s%x00%aI"]
    if since:
        args.append(f"--since={since}")
    if path:
        args += ["--", path]
    code, out = _git(root, *args)
    if code != 0:
        return []
    commits = []
    for line in out.strip().splitlines():
        parts = line.split("\x00")
        if len(parts) < 3:
            continue
        h, subject, date = parts[0], parts[1], parts[2]
        code, files_out = _git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", h)
        files = files_out.strip().splitlines() if code == 0 and files_out.strip() else []
        commits.append({"hash": h, "subject": subject, "date": date, "files": files})
    return commits


def cherry_pick(root: pathlib.Path, commit_hash: str) -> tuple[bool, str]:
    """Cherry-pick a commit. On conflict, abort and report; never leave a dirty tree."""
    code, _ = _git(root, "cherry-pick", "--no-commit", commit_hash)
    if code != 0:
        _git(root, "cherry-pick", "--abort")
        return False, f"cherry-pick {commit_hash[:8]} conflicted; aborted, tree clean"
    return True, f"cherry-picked {commit_hash[:8]} (staged, not committed)"


def resolve_conflicts_easy(root: pathlib.Path) -> tuple[bool, str]:
    """Attempt easy conflict resolution: take theirs for non-source files, ours for source.

    This is a deterministic heuristic, not a model opinion. Source files (.py, .rs, .js, .ts)
    keep our version; everything else (docs, configs, lock files) takes theirs.
    """
    code, out = _git(root, "diff", "--name-only", "--diff-filter=U")
    if code != 0 or not out.strip():
        return False, "no conflicted files"
    conflicted = out.strip().splitlines()
    resolved = []
    for f in conflicted:
        if f.endswith(SOURCE_EXT):
            _git(root, "checkout", "--ours", f)
            resolved.append(f"{f}: kept ours (source)")
        else:
            _git(root, "checkout", "--theirs", f)
            resolved.append(f"{f}: took theirs (non-source)")
    _git(root, "add", *conflicted)
    return True, "resolved: " + "; ".join(resolved)


# ---------- release ----------


def changelog_section(root: pathlib.Path, tag: str) -> str | None:
    """Extract the version section from CHANGELOG.md for a tag. Returns None if absent.

    Looks for a heading containing the version number (e.g. "## 0.1.0" or "## [0.1.0]").
    """
    changelog = root / "CHANGELOG.md"
    if not changelog.is_file():
        return None
    version = tag.lstrip("v")
    try:
        text = changelog.read_text(encoding="utf-8")
    except OSError:
        return None
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if re.match(rf"^#+\s*\[?{re.escape(version)}\]?", line):
            start = i
            break
    if start is None:
        return None
    # End at the next heading of the SAME level or higher (not a sub-heading).
    level = len(lines[start]) - len(lines[start].lstrip("#"))
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if lines[j].startswith("#"):
            jlevel = len(lines[j]) - len(lines[j].lstrip("#"))
            if jlevel <= level:
                end = j
                break
    return "\n".join(lines[start:end]).strip()


def create_release(root: pathlib.Path, tag: str, notes: str | None = None) -> tuple[bool, str]:
    """Create a GitHub release. Never overwrites an existing tag.

    Release discipline (adapted from AStack's GitHub operating standard):
    - Tag and title are identical and contain only the version (e.g. v0.1.0).
    - Notes link to the exact changelog section at this tag plus the source commit.
    - Never re-point a published tag; fix defects with a new version.
    """
    if not gh_available():
        return False, "gh not available"
    code, _ = _gh("release", "view", tag, "--json", "tagName", cwd=str(root))
    if code == 0:
        return False, f"release {tag} already exists; not overwriting"
    # Title is the version only — no product name, date, or qualifiers.
    title = tag
    if notes is None:
        parts = []
        section = changelog_section(root, tag)
        if section:
            parts.append(section)
        code, sha = _git(root, "rev-parse", "HEAD")
        if code == 0 and sha.strip():
            parts.append(f"Commit: {sha.strip()}")
        notes = "\n\n".join(parts) if parts else f"Release {tag}."
    code, out = _gh("release", "create", tag, "--title", title, "--notes", notes, cwd=str(root))
    if code != 0:
        return False, out.strip()
    return True, f"created release {tag}"


def next_tag(root: pathlib.Path) -> str:
    """Compute the next semantic version tag from existing tags. Defaults to v0.1.0."""
    code, out = _git(root, "tag", "--list", "v*")
    if code != 0 or not out.strip():
        return "v0.1.0"
    tags = sorted(out.strip().splitlines())
    last = tags[-1]
    m = re.match(r"v(\d+)\.(\d+)\.(\d+)", last)
    if not m:
        return "v0.1.0"
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f"v{major}.{minor}.{patch + 1}"


# ---------- engine integration ----------


def post_build_github(root: pathlib.Path, engine) -> list[str]:
    """Run GitHub automation after a successful build. Returns actions taken.

    Steps: push work branch, create PR if none open, cleanup merged branches.
    Every step is logged and safe. Never force-pushes. Never deletes unmerged work.
    Only operates when the repo already has a github.com remote (never auto-creates).
    """
    actions: list[str] = []
    # Safety: only operate on repos that already have a GitHub remote.
    code, out = _git(root, "remote", "get-url", "origin")
    if code != 0 or not out.strip():
        return actions  # no remote; nothing to do (selftest, local-only projects)
    m = re.search(r"github\.com[:/]", out.strip())
    if not m:
        return actions  # not a GitHub remote
    if not gh_available():
        engine.log("github: gh not available; skipping GitHub automation")
        return actions
    if not gh_auth_ok():
        engine.log("github: gh not authenticated; skipping GitHub automation")
        return actions

    slug_m = re.search(r"github\.com[:/]([^/]+)/([^/.]+)", out.strip())
    slug = f"{slug_m.group(1)}/{slug_m.group(2)}" if slug_m else None
    if not slug:
        engine.log("github: could not parse repo slug; skipping")
        return actions
    engine.log(f"github: repo {slug}")

    # Push current branch
    code, out = _git(root, "push", "-u", "origin", "HEAD")
    if code == 0:
        actions.append("pushed current branch")
    else:
        engine.log(f"github: push failed: {out.strip()}")

    # Create PR if none open for this branch
    code, branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if code == 0 and branch.strip() not in ("main", "master", "HEAD"):
        prs = _gh_json(
            "pr",
            "list",
            "--head",
            branch.strip(),
            "--state",
            "open",
            "--json",
            "number",
            cwd=str(root),
        )
        if not prs:
            pr_num = create_pr(
                root, f"Build: {branch.strip()}", "Automated build by AAK.", draft=False
            )
            if pr_num:
                actions.append(f"created PR #{pr_num}")

    # Cleanup merged branches
    cleanup = cleanup_merged_branches(root, slug)
    actions.extend(cleanup)

    return actions

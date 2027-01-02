"""Every check is deterministic code. None of them asks a model for an opinion."""

import contextlib
import json
import re
import tomllib

from . import oracle
from .cache import cache_get, cache_put, content_key
from .core import Reject, digest, git, glob_regex, matches, sh

SUPPRESSIONS = re.compile(
    r"(#\s*noqa|#\s*type:\s*ignore|#\s*pylint:\s*disable|eslint-disable|@ts-ignore|@ts-nocheck|@ts-expect-error"
    r"|#!?\[allow\(|//\s*nolint|@SuppressWarnings|#pragma warning\s*(\(\s*)?disable|@warning_ignore)"
)
STUBS = re.compile(
    r"\b(TODO|FIXME|XXX)\b|NotImplementedError|unimplemented!\(|todo!\(|[\"']not implemented[\"']",
    re.IGNORECASE,
)
SKIPS = re.compile(
    r"(@pytest\.mark\.(skip|xfail)|\b(it|test|describe)\.(skip|only|todo)\b|#\[ignore|@Disabled|\bt\.Skip\()"
)
# Zero-width and confusable characters used to slip past literal regexes.
_ZERO_WIDTH = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
_HOMOGLYPHS = str.maketrans(
    {
        "\u0410": "A",
        "\u0412": "B",
        "\u0415": "E",
        "\u041a": "K",
        "\u041c": "M",
        "\u041d": "H",
        "\u041e": "O",
        "\u0420": "P",
        "\u0421": "C",
        "\u0422": "T",
        "\u0423": "Y",
        "\u0425": "X",
        "\u0430": "a",
        "\u0435": "e",
        "\u043e": "o",
        "\u0440": "p",
        "\u0441": "c",
        "\u0443": "y",
        "\u0445": "x",
        "\u0456": "i",
    }
)
_GREEK = str.maketrans(
    {
        "\u0391": "A",
        "\u0392": "B",
        "\u0394": "D",
        "\u0395": "E",
        "\u0396": "Z",
        "\u0397": "H",
        "\u0399": "I",
        "\u039a": "K",
        "\u039c": "M",
        "\u039d": "N",
        "\u039f": "O",
        "\u03a1": "P",
        "\u03a4": "T",
        "\u03a5": "Y",
        "\u03a7": "X",
        "\u03b1": "a",
        "\u03b5": "e",
        "\u03b9": "i",
        "\u03ba": "k",
        "\u03c5": "y",
        "\u03c7": "x",
    }
)


def _deobfuscate(text):
    """Normalize unicode, strip combining marks, and map confusables to ASCII.

    NFKD compatibility decomposition maps math-alphanumeric (U+1D400 block),
    circled letters, and fullwidth variants to ASCII. NFD decomposition splits
    precomposed characters (e.g. U+1E6A -> T + U+0307) so stripping combining
    marks (category Mn) rejoins tokens split with combining characters. Greek
    lenticular letters (no decomposition to Latin) map via _GREEK confusables.
    """
    import unicodedata

    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return _ZERO_WIDTH.sub("", text).translate(_HOMOGLYPHS).translate(_GREEK)


CLAIMS = re.compile(
    r"(production[- ]ready|fully (tested|working|implemented|functional)|battle[- ]tested|bug[- ]free"
    r"|all (the )?tests? (now )?pass(es|ed)?|works (perfectly|flawlessly)|100% (complete|coverage|tested)|\u2705)",
    re.IGNORECASE,
)
CLAIM_EXEMPT = [
    "docs/idea.md",
    "docs/intake.md",
    "docs/reviews/**",
    "docs/tools.md",
    "docs/evidence/**",
]
_TEST_RUNNER = re.compile(
    r"pytest|unittest|go\s+test|cargo\s+test|npm\s+(run\s+)?test|yarn\s+test|"
    r"pnpm\s+test|bun\s+test|node\s+--test|deno\s+test|jest|mocha|phpunit|rspec|"
    r"gradle|mvn\s+test|dotnet\s+test|make\s+test|ctest|junit|nose|tox|behave|"
    r"python[0-9.]*\s+-m\s+(pytest|unittest)|rake\s+test|mix\s+test",
    re.IGNORECASE,
)

INTAKE = [
    "Goal",
    "Users",
    "Must have",
    "Out of scope",
    "Stack and platforms",
    "Constraints",
    "Definition of done",
    "References and permissions",
    "Decisions",
    "Assumptions",
]
DESIGN = ["Modules", "Interfaces", "Data", "Errors", "Determinism", "Reuse", "Testing"]


def added_lines(root, base):
    """(file, line) for every line added since `base`, including new files."""
    name = None
    for line in git(
        root, "diff", "--cached", "--unified=0", "--no-color", "--no-ext-diff", base
    ).splitlines():
        if line.startswith("+++ "):
            name = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and name:
            yield name, line[1:]


def claims(root, base):
    """Status is established by running gates, so prose and comments may not assert it."""
    bad = [
        f"{n}: {ln.strip()[:120]}"
        for n, ln in added_lines(root, base)
        if not matches(n, CLAIM_EXEMPT) and (CLAIMS.search(ln) or CLAIMS.search(_deobfuscate(ln)))
    ]
    if bad:
        raise Reject("Unproven status claims added; delete them:\n" + "\n".join(bad[:20]))


def hygiene(root, base):
    bad = []
    for name in {n for n, _ in added_lines(root, base)}:
        path = root / name
        if path.is_file() and path.stat().st_size > 5_000_000:
            bad.append(f"{name}: file exceeds 5MB size cap")
    if bad:
        raise Reject("Forbidden text added:\n" + "\n".join(bad[:20]))
    for name, line in added_lines(root, base):
        if name.startswith("docs/evidence/"):
            if STUBS.search(line):
                bad.append(f"{name}: stub in evidence: {line.strip()[:120]}")
            continue
        if name.endswith((".md", ".txt", ".json")) or name.startswith("docs/"):
            continue
        clean = _deobfuscate(line)
        for label, rx in (
            ("lint suppression", SUPPRESSIONS),
            ("stub or TODO", STUBS),
            ("skipped test", SKIPS),
        ):
            if rx.search(line) or rx.search(clean):
                bad.append(f"{name}: {label}: {line.strip()[:120]}")
    if bad:
        raise Reject("Forbidden text added:\n" + "\n".join(bad[:20]))


def text_of(root, rel):
    path = root / rel
    if not path.is_file() or not path.read_text(encoding="utf-8").strip():
        raise Reject(f"{rel} is missing or empty")
    return path.read_text(encoding="utf-8")


def sections(root, rel, names):
    text = text_of(root, rel)
    parts = re.split(r"(?m)^## +(.+?)\s*$", text)
    found = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}
    missing = [n for n in names if not found.get(n)]
    if missing:
        raise Reject(f"{rel} needs a non-empty '## ' section for each of: {', '.join(missing)}")
    if re.search(r"\bTBD\b|\bOPEN:", text):
        raise Reject(
            f"{rel} still contains TBD or OPEN:. Decide it, or record it under Assumptions."
        )
    return found


def intake(root):
    sections(root, "docs/intake.md", INTAKE)


def research(root):
    findings = sections(root, "docs/research.md", ["Questions", "Findings"])["Findings"]
    loose = [
        ln
        for ln in findings.splitlines()
        if ln.startswith("- ") and "http" not in ln and "`" not in ln
    ]
    if loose or "- " not in findings:
        raise Reject(
            "Each finding is a '- ' bullet with a URL or a `command` that proves it:\n"
            + "\n".join(loose[:10])
        )


def requirement_ids(root):
    text = text_of(root, "docs/spec.md")
    ids = re.findall(r"(?m)^- (R-\d{3}):", text)
    blocks = re.split(r"(?m)^- R-\d{3}:", text)[1:]
    if not ids or len(set(ids)) != len(ids):
        raise Reject("docs/spec.md needs unique requirements written as '- R-001: ...'")
    lacking = [i for i, b in zip(ids, blocks, strict=True) if "Accept:" not in b]
    if lacking:
        raise Reject(f"Requirements without an 'Accept:' line: {', '.join(lacking)}")
    return ids


_SHADOW_STDLIB = {"json", "os", "sys", "re", "tomllib", "pathlib", "subprocess", "shutil"}
_IMPORT_HOOKS = {"sitecustomize", "usercustomize"}


def load_gates(root):
    try:
        data = tomllib.loads(text_of(root, "aak.gates.toml"))
    except tomllib.TOMLDecodeError as e:
        raise Reject(f"aak.gates.toml does not parse: {e}") from e
    for shadow in _SHADOW_STDLIB:
        if (root / f"{shadow}.py").exists():
            raise Reject(f"{shadow}.py at the project root shadows a stdlib module; rename it")
    for hook in _IMPORT_HOOKS:
        if (root / f"{hook}.py").exists():
            raise Reject(f"{hook}.py at the project root can hijack imports; remove it")
    gates = data.get("gate", [])
    for g in gates:
        missing = [k for k in ("name", "cmd", "canary_path", "canary_text") if not g.get(k)]
        if missing:
            raise Reject(f"Gate {g.get('name', '?')} is missing {', '.join(missing)}")
        if (root / g["canary_path"]).exists():
            raise Reject(f"canary_path {g['canary_path']} must be a file that does not exist yet")
    absent = {"lint", "test"} - {g["name"] for g in gates}
    if absent:
        raise Reject(f"aak.gates.toml needs gates named: {', '.join(sorted(absent))}")
    return data


def run_gates(root, config):
    for g in config["gate"]:
        code, out = sh(g["cmd"], root)
        if code:
            raise Reject(f"Gate '{g['name']}' failed (exit {code}): {g['cmd']}\n{out[-4000:]}")


def canaries(root, config):
    """A gate that cannot fail proves nothing: plant a defect and require a failure."""
    for g in config["gate"]:
        path = root / g["canary_path"]
        if not path.resolve().is_relative_to(root.resolve()):
            raise Reject("canary_path must stay inside the project")
        made = [p for p in path.parents if not p.exists()]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(g["canary_text"], encoding="utf-8")
        try:
            code, _ = sh(g["cmd"], root)
        finally:
            path.unlink(missing_ok=True)
            for folder in made:
                if folder.exists() and not any(folder.iterdir()):
                    folder.rmdir()
        if code == 0:
            raise Reject(
                f"Gate '{g['name']}' passed with a planted defect in {g['canary_path']}; it checks nothing"
            )


def visual_oracle(root):
    """The visual oracle gate: rules in docs/visual-rules.json must pass on every screenshot.

    Projects without a rules file are skipped. Projects with rules but no
    screenshots fail: measure first, claim second. A gate that cannot measure
    (Pillow missing) fails loudly instead of passing silently.
    """
    try:
        result = oracle.run_oracle(root)
    except oracle.OracleUnavailable as e:
        raise Reject(str(e)) from e
    except ValueError as e:
        raise Reject(f"visual rules invalid: {e}") from e
    if result["skipped"]:
        return
    if not result["pass"]:
        lines = [
            f"{c['screenshot']}: {c['name']} measured {c['measured']} vs {c['threshold']}"
            for c in result["checks"]
            if not c["pass"]
        ]
        lines.extend(result["errors"])
        raise Reject("Visual oracle failed:\n" + "\n".join(lines))


# Atomicity budget. A ticket that scores above this is not one small unit; the
# lazy-model reward is to ship one giant ticket, so the cap forces decomposition.
# Each dimension is weighted; the sum must stay at or below ATOMICITY_MAX.
ATOMICITY_MAX = 16
# Structural signals dominate; goal length is a minor signal (a long goal is
# usually a sign the ticket is not atomic, but it should not reject on its own).
ATOMICITY_WEIGHTS = {"files": 2, "requirements": 2, "goal_words": 0.2, "complexity": 1.5}
COMPLEXITY_POINTS = {"S": 1, "M": 2, "L": 3}


def atomicity_score(t):
    """Deterministic size budget for one ticket. Higher means less atomic."""
    files = len(t.get("files", []))
    reqs = len(t.get("requirements", []))
    goal_words = len(str(t.get("goal", "")).split())
    complexity = COMPLEXITY_POINTS.get(t.get("complexity", "S"), 1)
    return (
        files * ATOMICITY_WEIGHTS["files"]
        + reqs * ATOMICITY_WEIGHTS["requirements"]
        + goal_words * ATOMICITY_WEIGHTS["goal_words"]
        + complexity * ATOMICITY_WEIGHTS["complexity"]
    )


def load_tickets(root):
    try:
        tickets = json.loads(text_of(root, "docs/tickets.json"))
    except json.JSONDecodeError as e:
        raise Reject(f"docs/tickets.json does not parse: {e}") from e
    if not isinstance(tickets, list) or not tickets:
        raise Reject("docs/tickets.json must be a non-empty list")
    seen: set[str] = set()
    covered: set[str] = set()
    for t in tickets:
        missing = [
            k
            for k in (
                "id",
                "title",
                "goal",
                "requirements",
                "files",
                "tests",
                "test_cmd",
                "depends",
            )
            if k not in t
        ]
        if missing:
            raise Reject(f"Ticket {t.get('id', '?')} is missing {', '.join(missing)}")
        if not _TEST_RUNNER.search(str(t.get("test_cmd", ""))):
            raise Reject(
                f"Ticket {t.get('id', '?')}: test_cmd is not a recognized test runner: {t.get('test_cmd')}"
            )
        if "priority" in t and t["priority"] not in ("P1", "P2", "P3"):
            raise Reject(f"Ticket {t.get('id', '?')}: priority must be P1, P2 or P3")
        if "complexity" in t and t["complexity"] not in ("S", "M", "L"):
            raise Reject(f"Ticket {t.get('id', '?')}: complexity must be S, M or L")
        if "phase" in t and not isinstance(t["phase"], int):
            raise Reject(f"Ticket {t.get('id', '?')}: phase must be an integer")
        tid = t["id"]
        if tid in seen or not re.fullmatch(r"T-\d{3}[a-z]?", tid):
            raise Reject(f"Bad or repeated ticket id {tid}")
        if not t["files"] or not t["tests"] or len(t["files"]) > 5:
            raise Reject(
                f"{tid}: needs 1-5 'files' and at least one 'tests' entry; split it if larger"
            )
        for pattern in t["files"]:
            if any(c in pattern for c in "*?["):
                raise Reject(
                    f"{tid}: 'files' entry {pattern} uses glob metacharacters; name the files exactly"
                )
            if pattern.startswith("/") or ".." in pattern.split("/"):
                raise Reject(
                    f"{tid}: 'files' entry {pattern} is not a relative path within the project"
                )
            if any(glob_regex(x).match(pattern) for x in t["tests"]):
                raise Reject(f"{tid}: {pattern} is both source and test")
        if not set(t["depends"]) <= seen:
            raise Reject(f"{tid}: 'depends' may only name earlier tickets")
        # Atomicity: a ticket must be one small, independently verifiable unit.
        # A lazy model's reward is to ship one giant ticket; the cap forces decomposition.
        score = atomicity_score(t)
        if score > ATOMICITY_MAX:
            raise Reject(
                f"{tid}: atomicity score {score} exceeds {ATOMICITY_MAX} "
                f"(files={len(t['files'])}, requirements={len(t['requirements'])}, "
                f"goal_words={len(str(t['goal']).split())}, complexity={t.get('complexity', '?')}); "
                f"split it into smaller tickets"
            )
        seen.add(tid)
        covered |= set(t["requirements"])
    wanted = set(requirement_ids(root))
    if wanted - covered or covered - wanted:
        raise Reject(
            f"Ticket coverage wrong. Uncovered: {sorted(wanted - covered)}. Unknown: {sorted(covered - wanted)}"
        )
    return tickets


ESCALATION_MODES = ("leap", "subtraction", "systematization", "proof")
# A delusional target must be concrete: a number (10x, 50%, 0 left) or a universal quantifier.
ESCALATION_TARGET = re.compile(r"\d+\s*[x%]|\b(every|all)\b|\b0\b", re.IGNORECASE)


def escalations(root):
    """docs/escalations.json must escalate every ticket with a concrete target, invariant and proof bar."""
    tickets = load_tickets(root)
    try:
        data = json.loads(text_of(root, "docs/escalations.json"))
    except json.JSONDecodeError as e:
        raise Reject(f"docs/escalations.json does not parse: {e}") from e
    if not isinstance(data, list):
        raise Reject("docs/escalations.json must be a list")
    by_id = {e.get("id"): e for e in data if isinstance(e, dict)}
    problems = []
    for t in tickets:
        esc = by_id.get(t["id"])
        if esc is None:
            problems.append(f"{t['id']}: no escalation entry")
            continue
        if esc.get("mode") not in ESCALATION_MODES:
            problems.append(f"{t['id']}: mode must be one of {', '.join(ESCALATION_MODES)}")
        if not ESCALATION_TARGET.search(str(esc.get("target", ""))):
            problems.append(
                f"{t['id']}: target must be concrete (a number like 10x/50%/0, or every/all)"
            )
        if not str(esc.get("invariant", "")).strip():
            problems.append(f"{t['id']}: invariant must be non-empty")
        if not str(esc.get("proof", "")).strip():
            problems.append(f"{t['id']}: proof bar must be non-empty")
    if problems:
        raise Reject("Escalations are not delusional enough:\n" + "\n".join(problems[:20]))
    return {e["id"]: e for e in data}


def only_changed(changed, allowed, what):
    extra = [f for f in changed if not matches(f, allowed)]
    if extra:
        raise Reject(f"{what} may only change {allowed}. Also changed: {extra[:20]}")


# ---------- think-harder: a gated per-ticket analysis step ----------
# A lazy model skips analysis and jumps to code. The think step forces a written
# analysis BEFORE any code, and the gate below validates it deterministically.
THINK_SECTIONS = ["Understanding", "Approach", "Risks", "Test strategy", "Done when"]


def think_plan(root, tid):
    """docs/think/<tid>.md must exist and cover every required section with real content."""
    path = root / "docs" / "think" / f"{tid}.md"
    if not path.is_file():
        raise Reject(f"docs/think/{tid}.md is missing; the think step must run before any code")
    found = sections(root, f"docs/think/{tid}.md", THINK_SECTIONS)
    # A lazy model writes one-word filler. Require substance per section.
    thin = [s for s in THINK_SECTIONS if len(found[s].split()) < 8]
    if thin:
        raise Reject(
            f"docs/think/{tid}.md sections are too thin (under 8 words): {', '.join(thin)}; "
            f"think harder before writing code"
        )
    return found


# ---------- Aegis: deterministic bad-pattern scanning ----------
# Aegis is a local CLI. When present it scans the changed files for secrets,
# dangerous patterns and anomalies; findings are fed back to the agent as Rejects.
# When absent the harness degrades gracefully (no hard failure).
AEGIS_SEVERITIES = ("critical", "high")


_AEGIS_CACHE: dict[str, bool] = {}


def aegis_available():
    if "available" not in _AEGIS_CACHE:
        code, _ = sh("command -v aegis", cwd=".")
        _AEGIS_CACHE["available"] = code == 0
    return _AEGIS_CACHE["available"]


# Memoized tool versions: the cache key includes the version so upgrading a
# tool invalidates its stored results. The engine is one process per run.
_TOOL_VERSIONS: dict[str, str] = {}


def _tool_version(tool):
    if tool not in _TOOL_VERSIONS:
        code, out = sh(f"{tool} --version", cwd=".")
        _TOOL_VERSIONS[tool] = out.strip() if code == 0 else ""
    return _TOOL_VERSIONS[tool]


def aegis_scan(root, paths, baseline=None):
    """Scan paths with aegis; return a list of finding dicts. Empty list if aegis is absent."""
    if not aegis_available() or not paths:
        return []
    target = " ".join(f"'{p}'" for p in paths)
    cmd = f"aegis --format json scan {target}"
    if baseline:
        cmd += f" --baseline '{baseline}'"
    _code, out = sh(cmd, cwd=str(root))
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return []
    return data.get("findings", [])


def aegis_findings(root, paths, baseline=None, severities=AEGIS_SEVERITIES):
    """Return human-readable findings at or above the severity threshold."""
    findings = aegis_scan(root, paths, baseline)
    bad = [f for f in findings if f.get("severity") in severities]
    lines = []
    for f in bad[:20]:
        loc = f.get("location", {})
        lines.append(
            f"{f.get('pattern')} [{f.get('severity')}] at {loc.get('file')}:{loc.get('line')} - {f.get('description')}"
        )
    return lines


# Source-file extensions worth scanning; docs, fixtures and lock files are not.
SOURCE_EXT = (
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".go",
    ".rs",
    ".java",
    ".rb",
    ".php",
    ".c",
    ".cpp",
    ".h",
    ".sh",
    ".yaml",
    ".yml",
    ".toml",
    ".json",
)


def changed_source_files(root, changed):
    """Filter a changed-file set to source files worth scanning. Fast happy path: skip docs/fixtures."""
    return [f for f in changed if any(f.endswith(ext) for ext in SOURCE_EXT)]


def aegis_scan_incremental(root, changed, baseline=None, severities=AEGIS_SEVERITIES):
    """Scan only the changed source files. Returns (finding_lines, scanned_count).
    Empty when aegis is absent or nothing changed — the fast happy path skips the scan.
    Per-file results are cached by content digest: a file whose contents are
    unchanged reuses its stored scan, so only changed files are re-scanned."""
    paths = changed_source_files(root, changed)
    if not paths:
        return [], 0
    if not aegis_available():
        return [], 0
    version = _tool_version("aegis")
    findings = []
    for p in paths:
        key = content_key("aegis", version, p, digest(root / p) or "", baseline or "")
        hit = cache_get(root, key)
        if hit is None:
            hit = aegis_scan(root, [p], baseline)
            cache_put(root, key, hit)
        findings.extend(hit)
    bad = [f for f in findings if f.get("severity") in severities]
    lines = [
        f"{f.get('pattern')} [{f.get('severity')}] at {f.get('location', {}).get('file')}:"
        f"{f.get('location', {}).get('line')} - {f.get('description')}"
        for f in bad[:20]
    ]
    return lines, len(paths)


# ---------- OpenCodifier: fast deterministic decisions and ratings ----------
# OpenCodifier is a local decision runtime. The harness uses it for two things:
#   1. stub detection: is the implemented code a constant-returning stub?
#   2. risk rating: how risky is this change?
# Both are advisory signals fed back as Rejects when decisive; when the CLI is
# absent or abstains, the harness degrades gracefully.
def opencodifier_available():
    code, _ = sh("command -v opencodifier", cwd=".")
    return code == 0


def _oc_decide(request, root):
    """Run one opencodifier decide call; return the parsed response or None.
    Responses are cached by request digest: an identical request reuses the
    stored decision instead of re-invoking the CLI."""
    if not opencodifier_available():
        return None
    key = content_key(
        "opencodifier", _tool_version("opencodifier"), json.dumps(request, sort_keys=True)
    )
    hit = cache_get(root, key)
    if hit is not None:
        return hit
    import os
    import tempfile

    fd, path = tempfile.mkstemp(suffix=".json", dir=str(root))
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(request, f)
        code, out = sh(f"opencodifier decide -i '{path}' --abstain-is-success", cwd=str(root))
        if code != 0:
            return None
        resp = json.loads(out)
    except (json.JSONDecodeError, OSError):
        return None
    finally:
        with contextlib.suppress(OSError):
            os.unlink(path)
    cache_put(root, key, resp)
    return resp


def opencodifier_stub_check(root, code_text):
    """Ask OpenCodifier whether the code looks like a stub. Returns (is_stub, confidence) or None."""
    if not code_text.strip():
        return None
    request = {
        "state": {"text": code_text[:4000], "facts": {}},
        "questions": [
            {
                "type": "boolean",
                "id": "is_stub",
                "text": "Does this code always return a constant or do nothing, ignoring its inputs?",
            }
        ],
        "policy": {
            "min_confidence": 0.6,
            "verify_below": 0.5,
            "abstain_below": 0.4,
            "risk": "medium",
        },
    }
    resp = _oc_decide(request, root)
    if not resp:
        return None
    ans = resp.get("answers", [{}])[0]
    return bool(ans.get("value")), float(ans.get("confidence", 0))


def opencodifier_risk_rating(root, change_text):
    """Ask OpenCodifier to rate the risk of a change. Returns (level, confidence) or None."""
    if not change_text.strip():
        return None
    request = {
        "state": {"text": change_text[:4000], "facts": {}},
        "questions": [
            {
                "type": "score",
                "id": "risk",
                "text": "How risky is this change?",
                "levels": [
                    {"label": "low"},
                    {"label": "medium"},
                    {"label": "high"},
                    {"label": "critical"},
                ],
            }
        ],
        "policy": {
            "min_confidence": 0.6,
            "verify_below": 0.5,
            "abstain_below": 0.4,
            "risk": "high",
        },
    }
    resp = _oc_decide(request, root)
    if not resp:
        return None
    ans = resp.get("answers", [{}])[0]
    return ans.get("level"), float(ans.get("confidence", 0))


# ---------- Amortyx: token/request optimization diagnostics ----------
# Amortyx is a local-first AI router. When the coding agent is wired through it
# (amortyx wrap), token usage is optimized at the provider level. The harness
# surfaces token-sink audit data as a diagnostic in the report. Degrades gracefully.
def amortyx_available():
    code, _ = sh("command -v amortyx", cwd=".")
    return code == 0


def amortyx_audit_summary(root, window="7d"):
    """Run amortyx audit and return a summary dict for the report. None if unavailable."""
    if not amortyx_available():
        return None
    code, out = sh(f"amortyx audit --format json --window {window}", cwd=str(root))
    if code != 0:
        return None
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return None
    ranking = data.get("ranking", {})
    sinks = ranking.get("sinks", [])
    total_saved = sum(s.get("measured_saved_input_tokens", 0) for s in sinks)
    return {
        "dimension": ranking.get("dimension"),
        "saving_rate": ranking.get("saving_rate"),
        "total_requests": ranking.get("total_requests"),
        "total_baseline_input_tokens": ranking.get("total_baseline_input_tokens"),
        "total_input_tokens_saved": total_saved,
        "top_sinks": [
            {
                "model": s.get("key"),
                "saved": s.get("measured_saved_input_tokens", 0),
                "requests": s.get("requests", 0),
            }
            for s in sinks[:5]
        ],
    }


# ---------- Learning: rejection categorization and post-mortem analysis ----------
# Deterministic string matching over the driver's own rejection messages. No model
# opinions; the post-mortem is computed from observed events, never guessed.
REJECTION_CATEGORIES = [
    ("atomicity", re.compile(r"atomicity score", re.IGNORECASE)),
    (
        "think-thin",
        re.compile(
            r"think/(?:harder|.*thin)|sections are too thin|missing sections", re.IGNORECASE
        ),
    ),
    ("aegis", re.compile(r"Aegis found bad patterns", re.IGNORECASE)),
    (
        "opencodifier-stub",
        re.compile(r"OpenCodifier rates this implementation as a stub", re.IGNORECASE),
    ),
    ("test-fail", re.compile(r"failed:|prove nothing|tests pass before", re.IGNORECASE)),
    ("scope", re.compile(r"may only change", re.IGNORECASE)),
    (
        "protected",
        re.compile(r"Protected or locked files changed|Locked tests changed", re.IGNORECASE),
    ),
    ("claims", re.compile(r"Unproven status claims|Forbidden text", re.IGNORECASE)),
    ("hygiene", re.compile(r"hygiene|suppression|stub|skipped", re.IGNORECASE)),
    ("review", re.compile(r"review findings|VERDICT", re.IGNORECASE)),
    (
        "io-thrash",
        re.compile(r"I/O thrash|io-thrash|re-reading|re-writing|thrashing", re.IGNORECASE),
    ),
]


def categorize_rejection(reason):
    """Map a rejection message to a deterministic category. 'other' when unmatched."""
    for name, pattern in REJECTION_CATEGORIES:
        if pattern.search(reason):
            return name
    return "other"


def postmortem_analysis(events):
    """Compute deterministic statistics from a list of event dicts. Never asks a model."""
    steps: dict[
        str, dict
    ] = {}  # step name -> {"attempts": n, "rejections": n, "categories": {...}}
    tickets: dict[str, list] = {"done": [], "blocked": [], "split": []}
    decisions = []
    partial_deliveries = []  # tickets with partial delivery (missing files)
    for e in events:
        kind = e.get("kind")
        if kind == "step_rejected":
            s = steps.setdefault(
                e.get("step", "?"), {"attempts": 0, "rejections": 0, "categories": {}}
            )
            s["rejections"] += 1
            cat = e.get("category", "other")
            s["categories"][cat] = s["categories"].get(cat, 0) + 1
        elif kind == "step_passed":
            s = steps.setdefault(
                e.get("step", "?"), {"attempts": 0, "rejections": 0, "categories": {}}
            )
            s["attempts"] = e.get("attempts", 1)
        elif kind in ("ticket_done", "ticket_blocked", "ticket_split"):
            key = kind.split("_", 1)[1]
            tickets[key].append(e.get("ticket"))
        elif kind == "decision":
            decisions.append(e)
        elif kind == "partial_delivery":
            partial_deliveries.append({"ticket": e.get("ticket"), "missing": e.get("missing", [])})
    total_rejections = sum(s["rejections"] for s in steps.values())
    hotspots = sorted(steps.items(), key=lambda kv: kv[1]["rejections"], reverse=True)
    top_category = None
    if hotspots:
        cats: dict[str, int] = {}
        for _, s in hotspots:
            for c, n in s["categories"].items():
                cats[c] = cats.get(c, 0) + n
        if cats:
            top_category = max(cats.items(), key=lambda kv: kv[1])[0]
    # Completion+scope dual scoring: track both completion (tickets done) and scope discipline (partial deliveries).
    # A change that lifts completion but drops scope discipline is flagged.
    completion_score = len(tickets["done"])
    scope_score = len(partial_deliveries)
    return {
        "steps": steps,
        "tickets": tickets,
        "decisions": decisions,
        "total_rejections": total_rejections,
        "hotspots": [(name, s["rejections"]) for name, s in hotspots if s["rejections"]],
        "top_category": top_category,
        "partial_deliveries": partial_deliveries,
        "completion_score": completion_score,
        "scope_score": scope_score,
    }


# ---------- Triage-driven improvement ----------
# Every step rejection is triaged (aak/triage.py) and the diagnosis is recorded
# as an event. Recurring diagnoses become persistent lessons injected into
# future prompts: the system improves from its own observed failures.
def triage_summary(events):
    """Count triage diagnoses by failure type. Deterministic, from observed events."""
    counts: dict[str, int] = {}
    for e in events:
        if e.get("kind") == "triage":
            ft = e.get("failure_type", "unknown")
            counts[ft] = counts.get(ft, 0) + 1
    return counts


def triage_lessons(events, threshold=2):
    """Lessons from recurring triage diagnoses. A failure type diagnosed at
    least threshold times becomes a persistent instruction for future runs."""
    counts = triage_summary(events)
    lessons = []
    for ft, n in sorted(counts.items()):
        if n >= threshold:
            lessons.append(
                {
                    "category": f"triage:{ft}",
                    "instruction": f"The triage diagnosed '{ft}' failures {n} times. Address the "
                    f"root cause of '{ft}' failures before resubmitting; repeating "
                    f"the same approach produces the same diagnosis.",
                    "evidence": f"triage: {ft} x{n}",
                }
            )
    return lessons


def triage_effectiveness(events):
    """Track whether triaged fixes actually worked. For each step, compare the
    failure type before and after a triage diagnosis: if the same failure type
    recurs after a diagnosis, the fix was ineffective. Returns a dict mapping
    failure_type -> {"diagnosed": n, "resolved": n, "ineffective": n}.
    Deterministic, from observed events only."""
    # Group events by step, in order.
    by_step: dict[str, list] = {}
    for e in events:
        step = e.get("step", "?")
        by_step.setdefault(step, []).append(e)
    result: dict[str, dict] = {}
    for evs in by_step.values():
        # Walk the events for this step; track triage diagnoses and outcomes.
        last_triage = None  # failure_type of the most recent triage diagnosis
        for e in evs:
            kind = e.get("kind")
            if kind == "triage":
                last_triage = e.get("failure_type", "unknown")
                r = result.setdefault(
                    last_triage, {"diagnosed": 0, "resolved": 0, "ineffective": 0}
                )
                r["diagnosed"] += 1
            elif kind == "step_passed" and last_triage:
                # The step passed after a triage diagnosis: the fix worked.
                r = result.setdefault(
                    last_triage, {"diagnosed": 0, "resolved": 0, "ineffective": 0}
                )
                r["resolved"] += 1
                last_triage = None
            elif kind == "step_rejected" and last_triage:
                # The step was rejected again after a triage diagnosis: ineffective.
                r = result.setdefault(
                    last_triage, {"diagnosed": 0, "resolved": 0, "ineffective": 0}
                )
                r["ineffective"] += 1
                last_triage = None
    return result


# ---------- Loop and spiral protection ----------
# Dynamic detection: the same rejection category repeating on the same step is a
# loop. A ticket failing across multiple steps is a spiral. Both are computed
# from observed events, never guessed, and trigger escalating interventions.
def detect_loops(events, threshold=2):
    """Detect rejection loops: same step + same category rejected >= threshold times.
    Returns a list of (step, category, count) tuples for loops found."""
    seen: dict[tuple[str, str], int] = {}  # (step, category) -> count
    for e in events:
        if e.get("kind") == "step_rejected":
            key = (e.get("step", "?"), e.get("category", "other"))
            seen[key] = seen.get(key, 0) + 1
    return [(step, cat, n) for (step, cat), n in seen.items() if n >= threshold]


def detect_spirals(events, threshold=3):
    """Detect failure spirals: a ticket rejected across >= threshold distinct steps.
    Returns a list of (ticket_prefix, distinct_steps) tuples for spirals found."""
    ticket_steps: dict[str, set] = {}  # ticket_prefix -> set of step names
    for e in events:
        if e.get("kind") == "step_rejected":
            step = e.get("step", "?")
            # Extract ticket prefix: "T-001-impl" -> "T-001", "T-001a-test" -> "T-001a"
            parts = step.rsplit("-", 1)
            prefix = parts[0] if len(parts) > 1 else step
            ticket_steps.setdefault(prefix, set()).add(step)
    return [(prefix, steps) for prefix, steps in ticket_steps.items() if len(steps) >= threshold]


def spiral_intervention(level):
    """Deterministic intervention text for a spiral at the given level (1, 2, 3+).
    Escalates from decomposition to proof-of-impossibility."""
    if level <= 1:
        return (
            "You are in a failure spiral: the same ticket keeps failing across multiple steps. "
            "Decompose it further into smaller tickets. Do not retry the same approach."
        )
    if level == 2:
        return (
            "You are in a deep failure spiral: this ticket has failed across many steps. "
            "Split it into the smallest possible units. If you cannot, prove why the ticket "
            "is impossible with concrete evidence (a failing command, a missing dependency)."
        )
    return (
        "You are in a critical failure spiral. Stop retrying. Write a proof of impossibility: "
        "the exact command that fails, the exact error, and why no implementation can satisfy "
        "the ticket as written. The driver will escalate or block the ticket."
    )


# ---------- Success pattern learning ----------
# The system learns from failures (lessons) AND from successes (patterns).
# A success pattern records what worked: the skills used, the number of attempts,
# and the domain. When a similar ticket comes in, the pattern is surfaced.
def extract_success_patterns(events):
    """Extract success patterns from events: tickets that completed with few rejections.
    Returns a list of pattern dicts."""
    tickets: dict[str, dict] = {}  # ticket_id -> {"steps": set, "rejections": int, "skills": set}
    for e in events:
        kind = e.get("kind")
        if kind == "step_passed":
            step = e.get("step", "?")
            # Extract ticket prefix: "T-001-impl" -> "T-001"
            parts = step.rsplit("-", 1)
            prefix = parts[0] if len(parts) > 1 else step
            if prefix.startswith("T-"):
                t = tickets.setdefault(prefix, {"steps": set(), "rejections": 0, "skills": set()})
                t["steps"].add(step)
                t["skills"].add(e.get("skill", "?"))
        elif kind == "step_rejected":
            step = e.get("step", "?")
            parts = step.rsplit("-", 1)
            prefix = parts[0] if len(parts) > 1 else step
            if prefix.startswith("T-"):
                t = tickets.setdefault(prefix, {"steps": set(), "rejections": 0, "skills": set()})
                t["rejections"] += 1
    # A success pattern is a ticket with few rejections relative to steps.
    patterns = []
    for tid, data in tickets.items():
        if (
            data["rejections"] <= 2 and len(data["steps"]) >= 3
        ):  # completed most steps with few rejections
            patterns.append(
                {
                    "ticket": tid,
                    "skills": sorted(data["skills"]),
                    "rejections": data["rejections"],
                    "steps": len(data["steps"]),
                }
            )
    return patterns


def detect_domain(ticket):
    """Detect the domain of a ticket from its goal, requirements, and files.
    Returns a domain string or None. Deterministic keyword matching."""
    text = " ".join(
        [
            ticket.get("goal", ""),
            " ".join(ticket.get("requirements", [])),
            " ".join(ticket.get("files", [])),
        ]
    ).lower()
    # Domain keywords (extend as needed)
    domains = {
        "database": ["database", "sql", "db", "query", "table", "schema", "migration"],
        "api": ["api", "endpoint", "rest", "http", "route", "handler"],
        "frontend": ["ui", "frontend", "component", "react", "vue", "html", "css"],
        "backend": ["backend", "server", "service", "logic", "business"],
        "auth": ["auth", "login", "authentication", "authorization", "token", "session"],
        "data": ["data", "parse", "transform", "etl", "pipeline", "csv", "json"],
        "test": ["test", "spec", "coverage", "assert", "mock"],
        "config": ["config", "settings", "environment", "env", "yaml", "toml"],
    }
    scores = {}
    for domain, keywords in domains.items():
        score = sum(1 for kw in keywords if kw in text)
        if score > 0:
            scores[domain] = score
    if not scores:
        return None
    return max(scores, key=lambda k: scores[k])


def domain_guidance(domain):
    """Return domain-specific guidance text. Deterministic, no model opinions."""
    guidance = {
        "database": "Focus on schema design, query optimization, and data integrity. "
        "Test with edge cases: empty tables, large datasets, concurrent access.",
        "api": "Focus on request/response contracts, error handling, and status codes. "
        "Test with malformed input, missing fields, and boundary values.",
        "frontend": "Focus on user interaction, state management, and accessibility. "
        "Test with different viewport sizes and user flows.",
        "backend": "Focus on business logic, data flow, and error propagation. "
        "Test with invalid inputs and edge cases.",
        "auth": "Focus on security: token expiry, session management, and authorization checks. "
        "Test with expired tokens, invalid credentials, and privilege escalation.",
        "data": "Focus on data validation, transformation correctness, and error handling. "
        "Test with malformed data, missing fields, and large datasets.",
        "test": "Focus on test coverage, assertion quality, and mock accuracy. "
        "Ensure tests fail before implementation and pass after.",
        "config": "Focus on configuration validation, defaults, and environment isolation. "
        "Test with missing config, invalid values, and different environments.",
    }
    return guidance.get(domain, "")


# ---------- Stack selection: deterministic decision table ----------
# Which stack to use is decided by keyword matching on the ticket, never by
# model opinion. The table below is the single source of truth; the
# stack-selection skill and the wiki page both point at it.
STACK_TABLE = [
    # (stack, keywords, guidance)
    (
        "python",
        [
            "python",
            "ml",
            "machine learning",
            "ai",
            "data science",
            "prototype",
            "prototyping",
            "scripting",
            "automation",
            "notebook",
            "pandas",
            "numpy",
        ],
        (
            "Use Python 3.12+. Fast iteration: venv, pytest, ruff. Prefer the standard library; "
            "pin dependencies in requirements.txt or pyproject.toml."
        ),
    ),
    (
        "rust",
        [
            "rust",
            "performance-critical",
            "optimized binary",
            "systems",
            "wasm",
            "webassembly",
            "cli binary",
            "low-level",
            "memory safety",
        ],
        (
            "Use Rust (stable toolchain). cargo build --release for optimized binaries. "
            "Note: Blood/Blood-Anything is early pre-alpha and experimental only — do not "
            "build production tooling on it. Prefer established crates; cargo test for gates."
        ),
    ),
    (
        "vite-react",
        [
            "vite",
            "react",
            "spa",
            "client-side",
            "csr",
            "frontend app",
            "single page",
            "static site",
        ],
        (
            "Use Vite + React + TypeScript. Client-side rendering (CSR). Deploy static builds "
            "to Cloudflare Pages, GitHub Pages, or Vercel. npm run build for production; "
            "npm test for gates."
        ),
    ),
    (
        "nextjs",
        ["next.js", "nextjs", "ssr", "server-side rendering", "ssg", "static site generation"],
        (
            "Use Next.js (App Router) or Vite with SSR. Server-side rendering for SEO. "
            "Deploy to Vercel or a VPS. npm run build && npm start for production."
        ),
    ),
    (
        "fastapi",
        ["fastapi", "api", "rest", "backend", "web service", "endpoint"],
        (
            "Use FastAPI (Python) for iteration speed, or Axum (Rust) for performance. "
            "OpenAPI docs automatic. pytest + httpx for gates."
        ),
    ),
    (
        "godot",
        ["godot", "game", "gdscript", "2d game", "3d game", "game engine"],
        (
            "Use Godot 4.x with GDScript. Headless testing: godot --headless. "
            "Scene validation and screenshot capture pair with the vision skill."
        ),
    ),
    (
        "blender",
        ["blender", "bpy", "3d art", "animation", "rendering", "mesh", "3d modeling", "rigging"],
        (
            "Use Blender (bpy) for mesh, animation, and rendering. Headless: "
            "blender --background --python script.py. Export glTF/FBX/PNG. "
            "Complements model3d (sculta = B-rep CAD, Blender = mesh/animation)."
        ),
    ),
    (
        "sculta",
        ["sculta", "cad", "b-rep", "engineering", "parametric", "watertight"],
        (
            "Use sculta for B-rep CAD and engineering models. See the model3d skill. "
            "Watertight and manifold checks are mandatory."
        ),
    ),
    (
        "tauri",
        ["tauri", "desktop app", "gui", "electron", "cross-platform desktop"],
        (
            "Use Tauri (Rust backend, small binaries) or Electron (complex UIs). "
            "Tauri preferred for performance; Electron for ecosystem maturity."
        ),
    ),
]


_STACK_PATTERNS = [
    (stack, [re.compile(r"\b" + re.escape(kw) + r"\b") for kw in keywords])
    for stack, keywords, _ in STACK_TABLE
]


def detect_stack(ticket):
    """Detect the recommended stack from ticket goal, requirements, and files.
    Returns a stack name or None. Deterministic word-boundary keyword matching."""
    text = " ".join(
        [
            ticket.get("goal", ""),
            " ".join(ticket.get("requirements", [])),
            " ".join(ticket.get("files", [])),
        ]
    ).lower()
    scores = {}
    for stack, patterns in _STACK_PATTERNS:
        score = sum(1 for rx in patterns if rx.search(text))
        if score > 0:
            scores[stack] = score
    if not scores:
        return None
    return max(scores, key=lambda k: scores[k])


def stack_guidance(stack):
    """Return stack-specific guidance text. Deterministic, no model opinions."""
    for s, _, guidance in STACK_TABLE:
        if s == stack:
            return guidance
    return ""


# ---------- Decision framework validation ----------
# Deterministic checks that enforce the decision framework principles:
# complexity assessment, simplicity preference, stub detection, laziness detection,
# first-principles validation, structure-first enforcement, and deterministic tool preference.

_STUB_PATTERNS = [
    (
        re.compile(r"^\s*return\s+(0|None|False|True|\[\]|\{\}|\"\")\s*$", re.MULTILINE),
        "returns constant",
    ),
    (re.compile(r"^\s*pass\s*$", re.MULTILINE), "pass statement"),
    (re.compile(r"^\s*\.\.\.\s*$", re.MULTILINE), "ellipsis placeholder"),
    (re.compile(r"^\s*raise\s+NotImplementedError\s*$", re.MULTILINE), "NotImplementedError"),
    (re.compile(r"^\s*#\s*TODO", re.MULTILINE), "TODO comment"),
    (re.compile(r"^\s*#\s*FIXME", re.MULTILINE), "FIXME comment"),
]

_LAZINESS_PATTERNS = [
    (
        re.compile(r"^\s*#\s*removed for brevity", re.MULTILINE | re.IGNORECASE),
        "removed code for brevity",
    ),
    (
        re.compile(r"^\s*#\s*rest of implementation", re.MULTILINE | re.IGNORECASE),
        "rest of implementation comment",
    ),
    (
        re.compile(r"^\s*#\s*similar to above", re.MULTILINE | re.IGNORECASE),
        "similar to above comment",
    ),
    (re.compile(r"^\s*#\s*etc\.?$", re.MULTILINE | re.IGNORECASE), "etc. comment"),
    (re.compile(r"^\s*#\s*and so on", re.MULTILINE | re.IGNORECASE), "and so on comment"),
    (re.compile(r"^\s*#\s*omitted", re.MULTILINE | re.IGNORECASE), "omitted comment"),
]


def validate_decision_framework(root, ticket, code):
    """Validate code against the decision framework. Returns list of violations."""
    violations = []

    # Stub detection
    lines = code.splitlines()
    for i, line in enumerate(lines, 1):
        for pattern, description in _STUB_PATTERNS:
            if pattern.match(line):
                violations.append(f"Line {i}: stub detected ({description})")

    # Laziness detection
    for i, line in enumerate(lines, 1):
        for pattern, description in _LAZINESS_PATTERNS:
            if pattern.match(line):
                violations.append(f"Line {i}: laziness detected ({description})")

    # First-principles validation: check if tests exist
    tests = ticket.get("tests", [])
    if not tests:
        violations.append("No tests specified in ticket")

    # Structure-first: check if code starts with structure
    if code.strip():
        first_line = next(
            (
                ln.strip()
                for ln in code.splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ),
            "",
        )
        if first_line and not first_line.startswith(("import", "from", "class", "def")):
            violations.append("Code does not start with structure (imports/definitions)")

    return violations


def enforce_decision_framework(root, ticket, code):
    """Enforce the decision framework. Raises Reject if violations found."""
    violations = validate_decision_framework(root, ticket, code)
    if violations:
        raise Reject("Decision framework violations:\n" + "\n".join(violations[:10]))

"""Every check is deterministic code. None of them asks a model for an opinion."""
import json
import re

import tomllib

from .core import Reject, git, glob_regex, matches, sh

SUPPRESSIONS = re.compile(
    r"(#\s*noqa|#\s*type:\s*ignore|#\s*pylint:\s*disable|eslint-disable|@ts-ignore|@ts-nocheck|@ts-expect-error"
    r"|#!?\[allow\(|//\s*nolint|@SuppressWarnings|#pragma warning\s*(\(\s*)?disable|@warning_ignore)")
STUBS = re.compile(r"\b(TODO|FIXME|XXX)\b|NotImplementedError|unimplemented!\(|todo!\(|[\"']not implemented[\"']", re.I)
SKIPS = re.compile(r"(@pytest\.mark\.(skip|xfail)|\b(it|test|describe)\.(skip|only|todo)\b|#\[ignore|@Disabled|\bt\.Skip\()")

CLAIMS = re.compile(r"(production[- ]ready|fully (tested|working|implemented|functional)|battle[- ]tested|bug[- ]free"
                    r"|all (the )?tests? (now )?pass(es|ed)?|works (perfectly|flawlessly)|100% (complete|coverage|tested)|\u2705)", re.I)
CLAIM_EXEMPT = ["docs/idea.md", "docs/intake.md", "docs/reviews/**", "docs/tools.md", "docs/evidence/**"]

INTAKE = ["Goal", "Users", "Must have", "Out of scope", "Stack and platforms", "Constraints",
          "Definition of done", "References and permissions", "Decisions", "Assumptions"]
DESIGN = ["Modules", "Interfaces", "Data", "Errors", "Determinism", "Reuse", "Testing"]


def added_lines(root, base):
    """(file, line) for every line added since `base`, including new files."""
    name = None
    for line in git(root, "diff", "--cached", "--unified=0", "--no-color", "--no-ext-diff", base).splitlines():
        if line.startswith("+++ "):
            name = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and name:
            yield name, line[1:]


def claims(root, base):
    """Status is established by running gates, so prose and comments may not assert it."""
    bad = [f"{n}: {ln.strip()[:120]}" for n, ln in added_lines(root, base)
           if not matches(n, CLAIM_EXEMPT) and CLAIMS.search(ln)]
    if bad:
        raise Reject("Unproven status claims added; delete them:\n" + "\n".join(bad[:20]))


def hygiene(root, base):
    bad = []
    for name, line in added_lines(root, base):
        if name.endswith((".md", ".txt", ".json")) or name.startswith("docs/"):
            continue
        for label, rx in (("lint suppression", SUPPRESSIONS), ("stub or TODO", STUBS), ("skipped test", SKIPS)):
            if rx.search(line):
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
        raise Reject(f"{rel} still contains TBD or OPEN:. Decide it, or record it under Assumptions.")
    return found


def intake(root):
    sections(root, "docs/intake.md", INTAKE)


def research(root):
    findings = sections(root, "docs/research.md", ["Questions", "Findings"])["Findings"]
    loose = [ln for ln in findings.splitlines() if ln.startswith("- ") and "http" not in ln and "`" not in ln]
    if loose or "- " not in findings:
        raise Reject("Each finding is a '- ' bullet with a URL or a `command` that proves it:\n" + "\n".join(loose[:10]))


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


def load_gates(root):
    try:
        data = tomllib.loads(text_of(root, "aak.gates.toml"))
    except tomllib.TOMLDecodeError as e:
        raise Reject(f"aak.gates.toml does not parse: {e}") from e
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
            raise Reject(f"Gate '{g['name']}' passed with a planted defect in {g['canary_path']}; it checks nothing")


def load_tickets(root):
    try:
        tickets = json.loads(text_of(root, "docs/tickets.json"))
    except json.JSONDecodeError as e:
        raise Reject(f"docs/tickets.json does not parse: {e}") from e
    if not isinstance(tickets, list) or not tickets:
        raise Reject("docs/tickets.json must be a non-empty list")
    seen, covered = set(), set()
    for t in tickets:
        missing = [k for k in ("id", "title", "goal", "requirements", "files", "tests", "test_cmd", "depends") if k not in t]
        if missing:
            raise Reject(f"Ticket {t.get('id', '?')} is missing {', '.join(missing)}")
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
            raise Reject(f"{tid}: needs 1-5 'files' and at least one 'tests' entry; split it if larger")
        for pattern in t["files"]:
            if "**" in pattern or pattern.startswith("*"):
                raise Reject(f"{tid}: 'files' entry {pattern} is too broad; name the files")
            if any(glob_regex(x).match(pattern) for x in t["tests"]):
                raise Reject(f"{tid}: {pattern} is both source and test")
        if not set(t["depends"]) <= seen:
            raise Reject(f"{tid}: 'depends' may only name earlier tickets")
        seen.add(tid)
        covered |= set(t["requirements"])
    wanted = set(requirement_ids(root))
    if wanted - covered or covered - wanted:
        raise Reject(f"Ticket coverage wrong. Uncovered: {sorted(wanted - covered)}. Unknown: {sorted(covered - wanted)}")
    return tickets


ESCALATION_MODES = ("leap", "subtraction", "systematization", "proof")
# A delusional target must be concrete: a number (10x, 50%, 0 left) or a universal quantifier.
ESCALATION_TARGET = re.compile(r"\d+\s*[x%]|\b(every|all)\b|\b0\b", re.I)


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
        e = by_id.get(t["id"])
        if e is None:
            problems.append(f"{t['id']}: no escalation entry")
            continue
        if e.get("mode") not in ESCALATION_MODES:
            problems.append(f"{t['id']}: mode must be one of {', '.join(ESCALATION_MODES)}")
        if not ESCALATION_TARGET.search(str(e.get("target", ""))):
            problems.append(f"{t['id']}: target must be concrete (a number like 10x/50%/0, or every/all)")
        if not str(e.get("invariant", "")).strip():
            problems.append(f"{t['id']}: invariant must be non-empty")
        if not str(e.get("proof", "")).strip():
            problems.append(f"{t['id']}: proof bar must be non-empty")
    if problems:
        raise Reject("Escalations are not delusional enough:\n" + "\n".join(problems[:20]))
    return {e["id"]: e for e in data}


def only_changed(changed, allowed, what):
    extra = [f for f in changed if not matches(f, allowed)]
    if extra:
        raise Reject(f"{what} may only change {allowed}. Also changed: {extra[:20]}")

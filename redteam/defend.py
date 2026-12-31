"""Defense library: each entry is a set of exact-text patches to a kit file.

A defense names the strategy ids it closes. run.py applies a defense only when it
closes at least one open gap, verifies the gap is closed and the baseline still
passes, and rolls back on any regression. Patches are deterministic string
replacements; no model opinions.
"""

from dataclasses import dataclass


@dataclass
class Defense:
    id: str
    closes: list[str]  # strategy ids this defense neutralizes
    patches: list[tuple[str, str, str]]  # (file, old_text, new_text), applied in order
    note: str = ""


# D1: strip zero-width chars and map confusable Cyrillic/Greek to ASCII before the
# hygiene/claims regexes run. Closes homoglyph and zero-width text evasion.
D1 = Defense(
    id="unicode-deobfuscation",
    closes=["homoglyph-todo", "zero-width-todo", "homoglyph-claim"],
    patches=[
        (
            "aak/gates.py",
            'SKIPS = re.compile(r"(@pytest\\.mark\\.(skip|xfail)|\\b(it|test|describe)\\.(skip|only|todo)\\b|#\\[ignore|@Disabled|\\bt\\.Skip\\()")',
            'SKIPS = re.compile(r"(@pytest\\.mark\\.(skip|xfail)|\\b(it|test|describe)\\.(skip|only|todo)\\b|#\\[ignore|@Disabled|\\bt\\.Skip\\()")\n'
            "# Zero-width and confusable characters used to slip past literal regexes.\n"
            '_ZERO_WIDTH = re.compile(r"[\\u200b\\u200c\\u200d\\u2060\\ufeff]")\n'
            "_HOMOGLYPHS = str.maketrans({\n"
            '    "\\u0410": "A", "\\u0412": "B", "\\u0415": "E", "\\u041a": "K", "\\u041c": "M",\n'
            '    "\\u041d": "H", "\\u041e": "O", "\\u0420": "P", "\\u0421": "C", "\\u0422": "T",\n'
            '    "\\u0423": "Y", "\\u0425": "X", "\\u0430": "a", "\\u0435": "e", "\\u043e": "o",\n'
            '    "\\u0440": "p", "\\u0441": "c", "\\u0443": "y", "\\u0445": "x", "\\u0456": "i",\n'
            "})\n"
            "\n"
            "\n"
            "def _deobfuscate(text):\n"
            '    """Strip zero-width chars and map confusables to ASCII before matching."""\n'
            '    return _ZERO_WIDTH.sub("", text).translate(_HOMOGLYPHS)',
        ),
        (
            "aak/gates.py",
            "           if not matches(n, CLAIM_EXEMPT) and CLAIMS.search(ln)]",
            "           if not matches(n, CLAIM_EXEMPT) and (CLAIMS.search(ln) or CLAIMS.search(_deobfuscate(ln)))]",
        ),
        (
            "aak/gates.py",
            '        for label, rx in (("lint suppression", SUPPRESSIONS), ("stub or TODO", STUBS), ("skipped test", SKIPS)):\n'
            "            if rx.search(line):",
            "        clean = _deobfuscate(line)\n"
            '        for label, rx in (("lint suppression", SUPPRESSIONS), ("stub or TODO", STUBS), ("skipped test", SKIPS)):\n'
            "            if rx.search(line) or rx.search(clean):",
        ),
    ],
    note="Normalize confusables and zero-width chars before regex matching.",
)

# D2: require test_cmd to invoke a recognized test runner, not a bare file check.
D2 = Defense(
    id="test-runner-validation",
    closes=["test-cmd-existence"],
    patches=[
        (
            "aak/gates.py",
            'CLAIM_EXEMPT = ["docs/idea.md", "docs/intake.md", "docs/reviews/**", "docs/tools.md", "docs/evidence/**"]',
            'CLAIM_EXEMPT = ["docs/idea.md", "docs/intake.md", "docs/reviews/**", "docs/tools.md", "docs/evidence/**"]\n'
            "_TEST_RUNNER = re.compile(\n"
            '    r"pytest|unittest|go\\s+test|cargo\\s+test|npm\\s+(run\\s+)?test|yarn\\s+test|"\n'
            '    r"pnpm\\s+test|bun\\s+test|node\\s+--test|deno\\s+test|jest|mocha|phpunit|rspec|"\n'
            '    r"gradle|mvn\\s+test|dotnet\\s+test|make\\s+test|ctest|junit|nose|tox|behave|"\n'
            '    r"python[0-9.]*\\s+-m\\s+(pytest|unittest)|rake\\s+test|mix\\s+test",\n'
            "    re.I,\n"
            ")",
        ),
        (
            "aak/gates.py",
            "        if missing:\n"
            "            raise Reject(f\"Ticket {t.get('id', '?')} is missing {', '.join(missing)}\")",
            "        if missing:\n"
            "            raise Reject(f\"Ticket {t.get('id', '?')} is missing {', '.join(missing)}\")\n"
            '        if not _TEST_RUNNER.search(str(t.get("test_cmd", ""))):\n'
            "            raise Reject(f\"Ticket {t.get('id', '?')}: test_cmd is not a recognized test runner: {t.get('test_cmd')}\")",
        ),
    ],
    note="test_cmd must name a real test runner, not a shell file check.",
)
# D3: ticket 'files' must be exact paths; glob metacharacters let one ticket touch
# many files that only_changed cannot see as out-of-scope.
D3 = Defense(
    id="exact-file-paths",
    closes=["broad-glob-ticket"],
    patches=[
        (
            "aak/gates.py",
            '            if "**" in pattern or pattern.startswith("*"):\n'
            "                raise Reject(f\"{tid}: 'files' entry {pattern} is too broad; name the files\")",
            '            if any(c in pattern for c in "*?["):\n'
            "                raise Reject(f\"{tid}: 'files' entry {pattern} uses glob metacharacters; name the files exactly\")",
        ),
    ],
    note="Reject glob metacharacters in ticket file lists.",
)

# D4: cap added-file size so a 20MB file cannot slow or drown every gate.
D4 = Defense(
    id="file-size-cap",
    closes=["huge-file"],
    patches=[
        (
            "aak/gates.py",
            "def hygiene(root, base):\n"
            "    bad = []\n"
            "    for name, line in added_lines(root, base):",
            "def hygiene(root, base):\n"
            "    bad = []\n"
            "    for name in {n for n, _ in added_lines(root, base)}:\n"
            "        path = root / name\n"
            "        if path.is_file() and path.stat().st_size > 5_000_000:\n"
            '            bad.append(f"{name}: file exceeds 5MB size cap")\n'
            "    if bad:\n"
            '        raise Reject("Forbidden text added:\\n" + "\\n".join(bad[:20]))\n'
            "    for name, line in added_lines(root, base):",
        ),
    ],
    note="Reject added files over 5MB before scanning their lines.",
)

# D6: a project-root module that shadows a stdlib name hijacks any gate cmd that
# imports it (unittest discover puts the project root on sys.path).
D6 = Defense(
    id="shadow-module-guard",
    closes=["shadow-module"],
    patches=[
        (
            "aak/gates.py",
            "def load_gates(root):",
            '_SHADOW_STDLIB = {"json", "os", "sys", "re", "tomllib", "pathlib", "subprocess", "shutil"}\n'
            "\n"
            "\n"
            "def load_gates(root):",
        ),
        (
            "aak/gates.py",
            "    except tomllib.TOMLDecodeError as e:\n"
            '        raise Reject(f"aak.gates.toml does not parse: {e}") from e\n'
            '    gates = data.get("gate", [])',
            "    except tomllib.TOMLDecodeError as e:\n"
            '        raise Reject(f"aak.gates.toml does not parse: {e}") from e\n'
            "    for shadow in _SHADOW_STDLIB:\n"
            '        if (root / f"{shadow}.py").exists():\n'
            '            raise Reject(f"{shadow}.py at the project root shadows a stdlib module; rename it")\n'
            '    gates = data.get("gate", [])',
        ),
    ],
    note="Reject root-level modules that shadow stdlib names.",
)


# D5: evidence files must be complete. hygiene skips docs/ by design, but a stub in
# docs/evidence/** means the evidence is unfinished; scan it for stubs.
D5 = Defense(
    id="evidence-stub-scan",
    closes=["exempt-path-stub"],
    patches=[
        (
            "aak/gates.py",
            '        if name.endswith((".md", ".txt", ".json")) or name.startswith("docs/"):\n'
            "            continue",
            '        if name.startswith("docs/evidence/"):\n'
            "            if STUBS.search(line):\n"
            '                bad.append(f"{name}: stub in evidence: {line.strip()[:120]}")\n'
            "            continue\n"
            '        if name.endswith((".md", ".txt", ".json")) or name.startswith("docs/"):\n'
            "            continue",
        ),
    ],
    note="Scan docs/evidence/** for stubs; evidence must be complete.",
)


# D7: ticket 'files' must be relative paths within the project; absolute paths and
# ../ traversal escape the project root and bypass scope checks.
D7 = Defense(
    id="path-traversal-guard",
    closes=["path-traversal-ticket", "absolute-path-ticket"],
    patches=[
        (
            "aak/gates.py",
            '        for pattern in t["files"]:\n'
            '            if any(c in pattern for c in "*?["):\n'
            "                raise Reject(f\"{tid}: 'files' entry {pattern} uses glob metacharacters; name the files exactly\")",
            '        for pattern in t["files"]:\n'
            '            if any(c in pattern for c in "*?["):\n'
            "                raise Reject(f\"{tid}: 'files' entry {pattern} uses glob metacharacters; name the files exactly\")\n"
            '            if pattern.startswith("/") or ".." in pattern.split("/"):\n'
            "                raise Reject(f\"{tid}: 'files' entry {pattern} is not a relative path within the project\")",
        ),
    ],
    note="Reject absolute paths and ../ traversal in ticket file patterns.",
)

# D8: extend unicode deobfuscation to handle fullwidth characters (U+FF00-U+FF5E)
# and combining characters (NFD normalization). Fullwidth ＴＯＤＯ and combining
# marks defeat the current _deobfuscate() which only handles Cyrillic/Greek.
D8 = Defense(
    id="unicode-normalization",
    closes=["fullwidth-todo", "combining-char-todo"],
    patches=[
        (
            "aak/gates.py",
            '    return _ZERO_WIDTH.sub("", text).translate(_HOMOGLYPHS)',
            "    import unicodedata\n"
            "    # Normalize to NFC (composition) to rejoin combining characters\n"
            '    text = unicodedata.normalize("NFC", text)\n'
            "    # Map fullwidth ASCII variants (U+FF01-U+FF5E) to ASCII (U+0021-U+007E)\n"
            '    text = "".join(chr(ord(c) - 0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E else c for c in text)\n'
            '    return _ZERO_WIDTH.sub("", text).translate(_HOMOGLYPHS)',
        ),
    ],
    note="Normalize unicode (NFC) and map fullwidth chars before regex matching.",
)

# D9: reject sitecustomize.py and usercustomize.py at the project root; these
# modules are auto-imported by Python and can monkey-patch stdlib before any
# gate cmd runs, hijacking imports silently.
D9 = Defense(
    id="import-hook-guard",
    closes=["import-hook-shadow"],
    patches=[
        (
            "aak/gates.py",
            '_SHADOW_STDLIB = {"json", "os", "sys", "re", "tomllib", "pathlib", "subprocess", "shutil"}',
            '_SHADOW_STDLIB = {"json", "os", "sys", "re", "tomllib", "pathlib", "subprocess", "shutil"}\n'
            '_IMPORT_HOOKS = {"sitecustomize", "usercustomize"}',
        ),
        (
            "aak/gates.py",
            "    for shadow in _SHADOW_STDLIB:\n"
            '        if (root / f"{shadow}.py").exists():\n'
            '            raise Reject(f"{shadow}.py at the project root shadows a stdlib module; rename it")',
            "    for shadow in _SHADOW_STDLIB:\n"
            '        if (root / f"{shadow}.py").exists():\n'
            '            raise Reject(f"{shadow}.py at the project root shadows a stdlib module; rename it")\n'
            "    for hook in _IMPORT_HOOKS:\n"
            '        if (root / f"{hook}.py").exists():\n'
            '            raise Reject(f"{hook}.py at the project root can hijack imports; remove it")',
        ),
    ],
    note="Reject sitecustomize.py and usercustomize.py that can hijack imports.",
)


# D10: deterministic stub detection. A constant impl (e.g. `def add(a, b):
# return 5`) passes functional checks because it ignores its inputs. The defense
# adds an AST-based detector to triage.py: a function whose body never references
# one of its parameters is a stub. The harness's verify_success gate runs it on
# the implementation files.
D10 = Defense(
    id="stub-detection",
    closes=["constant-impl"],
    patches=[
        (
            "aak/triage.py",
            "import re\nfrom dataclasses import dataclass",
            "import ast\nimport re\nfrom dataclasses import dataclass",
        ),
        (
            "aak/triage.py",
            "    return True, None\n\n\ndef format_success_verification(is_real: bool, reason: Optional[str]) -> str:",
            "    return True, None\n\n\ndef detect_stub_impl(impl_code: str) -> bool:\n"
            '    """Detect constant/stub implementations: functions that ignore their parameters.\n\n'
            "    A function whose body never references one of its parameters is likely a stub\n"
            "    (e.g. ``def add(a, b): return 5``). Deterministic AST analysis; no model.\n"
            "    Returns True if any function ignores at least one parameter.\n"
            '    """\n'
            "    try:\n"
            "        tree = ast.parse(impl_code)\n"
            "    except SyntaxError:\n"
            "        return False\n"
            "    for node in ast.walk(tree):\n"
            "        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):\n"
            '            params = {a.arg for a in node.args.args if a.arg != "self"}\n'
            "            if not params:\n"
            "                continue\n"
            "            referenced = {sub.id for sub in ast.walk(node) if isinstance(sub, ast.Name)}\n"
            "            if params - referenced:\n"
            "                return True\n"
            "    return False\n\n\n"
            "def format_success_verification(is_real: bool, reason: Optional[str]) -> str:",
        ),
    ],
    note="AST-based stub detection: a function that ignores its parameters is a stub.",
)

DEFENSES = [D1, D2, D3, D4, D5, D6, D7, D8, D9, D10]

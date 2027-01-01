"""Deterministic insight extraction: signals, choice ledger, log knowledge.

This module detects patterns in agent behavior and user interaction, then
extracts structured knowledge that feeds back into the system's guidance.
All detection is deterministic (regex, counting, correlation) — no model opinions.
"""

import re
from collections import defaultdict

# ---------- Signal detection (frustration, apology) ----------
# Explicit frustration signals: all-caps bursts, repeated punctuation, explicit phrases.
# Conservative to avoid false positives on normal agent output.
APOLOGY = re.compile(
    r"\b(sorry|apologize|apologise|apologies|my bad|i made a mistake|i was wrong)\b", re.IGNORECASE
)
FRUSTRATION_PHRASES = re.compile(
    r"\b(i told you|stop|useless|broken|this is wrong|why are you)\b", re.IGNORECASE
)
REPEATED_PUNCT = re.compile(r"[!?]{3,}")


def caps_ratio(text):
    """Ratio of uppercase words (len>1) to total words. High ratio = frustration signal."""
    words = re.findall(r"[A-Za-z']+", text)
    if not words:
        return 0.0
    caps = sum(1 for w in words if w.isupper() and len(w) > 1)
    return caps / len(words)


def scan_signals(text):
    """Deterministic signal scan over agent output. Returns list of signal dicts.

    Signals:
    - apology: agent apologized (may indicate awareness of mistake)
    - frustration: user/agent frustration (caps, punctuation, explicit phrases)
    """
    signals = []
    m = APOLOGY.search(text)
    if m is not None:
        signals.append({"kind": "apology", "evidence": m.group(0)})
    m = FRUSTRATION_PHRASES.search(text)
    if m is not None:
        signals.append({"kind": "frustration", "evidence": m.group(0)})
    m = REPEATED_PUNCT.search(text)
    if m is not None:
        signals.append({"kind": "frustration", "evidence": m.group(0)})
    if caps_ratio(text) > 0.3:
        signals.append({"kind": "frustration", "evidence": f"caps_ratio={caps_ratio(text):.2f}"})
    return signals


def hollow_apology(events):
    """Detect apology followed by rejection in the same category.

    An apology is only useful if it leads to a fix. If the agent apologizes
    but the same problem recurs, the apology was hollow.

    Returns True if hollow apology detected.
    """
    last_apology_category = None
    for e in events:
        if e.get("kind") == "signal" and e.get("signal") == "apology":
            # Apology detected; remember the step for correlation
            last_apology_category = e.get("step", "?").rsplit("-", 1)[0]
        elif e.get("kind") == "step_rejected" and last_apology_category:
            # Rejection after apology: check if same ticket
            step = e.get("step", "?")
            ticket = step.rsplit("-", 1)[0]
            if ticket == last_apology_category:
                return True
    return False


# ---------- I/O thrashing detection ----------
# Local models frequently re-read the same file or thrash a file with repeated
# writes, burning tokens and making zero progress. These patterns detect that
# from agent output text.

_FILE_PATH = re.compile(r"\b[\w./-]+\.(?:py|md|json|toml|yml|yaml|txt|rs|js|ts)\b")
_FILE_ACCESS_VERB = re.compile(
    r"\b(?:read|write|check|look|open|load|modify|update|change|edit|inspect|examine)\b",
    re.IGNORECASE,
)
_REPETITION_PHRASE = re.compile(
    r"\b(?:again|re-read|once more|still|yet|another time|one more time)\b",
    re.IGNORECASE,
)


def detect_io_thrash(output_text):
    """Detect I/O thrashing patterns in agent output.

    Returns a list of signal dicts with kind='io-thrash' and evidence.
    """
    signals = []

    # Count file mentions with access verbs
    file_mentions: defaultdict[str, int] = defaultdict(int)
    file_evidence: defaultdict[str, list[str]] = defaultdict(list)
    lines = output_text.splitlines()
    for line in lines:
        if _FILE_ACCESS_VERB.search(line):
            for match in _FILE_PATH.finditer(line):
                file_mentions[match.group(0)] += 1
                if len(file_evidence[match.group(0)]) < 2:  # Keep first 2 examples
                    file_evidence[match.group(0)].append(line.strip()[:100])

    # Flag files mentioned 3+ times
    for file, count in sorted(file_mentions.items(), key=lambda x: -x[1]):
        if count >= 3:
            evidence = f"file '{file}' mentioned {count} times"
            if file_evidence[file]:
                evidence += f" (e.g., '{file_evidence[file][0]}')"
            signals.append(
                {
                    "kind": "io-thrash",
                    "evidence": evidence,
                }
            )

    # Detect explicit repetition phrases
    repetition_matches = _REPETITION_PHRASE.findall(output_text)
    if len(repetition_matches) >= 3:
        signals.append(
            {
                "kind": "io-thrash",
                "evidence": f"repetition phrases detected {len(repetition_matches)} times: {', '.join(repetition_matches[:3])}",
            }
        )

    return signals


def detect_io_thrash_pattern(events):
    """Detect io-thrash patterns across events.

    Returns True if io-thrash was detected in multiple attempts.
    """
    thrash_count = 0
    for e in events:
        if e.get("kind") == "signal" and e.get("signal") == "io-thrash":
            thrash_count += 1
    return thrash_count >= 2  # Thrashing in 2+ attempts


# ---------- Choice ledger (good/bad choices) ----------
def choice_ledger(events):
    """Track per-category rejection counts and first-attempt passes.

    Returns {category: {"rejections": N, "good": M}}.
    A "good" choice is a step that passed on the first attempt.
    """
    ledger: defaultdict[str, dict[str, int]] = defaultdict(lambda: {"rejections": 0, "good": 0})
    for e in events:
        if e.get("kind") == "step_rejected":
            cat = e.get("category", "?")
            ledger[cat]["rejections"] += 1
        elif e.get("kind") == "step_passed":
            # First-attempt pass = good choice (we don't track attempt number in events,
            # so we count all passes as good for now; future: add attempt tracking)
            step = e.get("step", "?")
            # Infer category from step name (e.g., "T-001-impl" -> "impl")
            cat = step.rsplit("-", 1)[-1] if "-" in step else step
            ledger[cat]["good"] += 1
    return dict(ledger)


def escalation_level(count):
    """Map rejection count to escalation level (1, 2, or 3).

    Level 1: normal lesson (1-2 rejections)
    Level 2: stronger measure (3-4 rejections)
    Level 3: structural adjustment (5+ rejections)
    """
    if count >= 5:
        return 3
    if count >= 3:
        return 2
    return 1


# Escalating measures per category. Level 1 is the base lesson; levels 2-3 escalate.
MEASURES = {
    "atomicity": [
        "Split tickets smaller: one file, one requirement, one observable outcome.",
        "You keep shipping giant tickets. Before writing tickets, list every file you will touch. If more than two, split.",
        "ATOMICITY IS A HARD LIMIT. Write the smallest possible ticket. If you cannot, the ticket is not ready.",
    ],
    "think-thin": [
        "Your think analysis is too thin. Write real substance in every section.",
        "Think analysis keeps failing. Spend more time on Understanding, Approach, Risks, Test strategy, Done when.",
        "THINK ANALYSIS IS MANDATORY. One-word filler is rejected. Write paragraphs, not bullets.",
    ],
    "test-fail": [
        "Your tests fail or prove nothing. Write tests that fail before implementation and pass after.",
        "Tests keep failing. Review the test strategy in your think analysis. Are you testing the right thing?",
        "TESTS ARE BROKEN. Stop implementing. Fix the tests first. A failing test suite proves nothing.",
    ],
    "scope": [
        "You changed files outside the ticket's allowed set. Only change the files named in the ticket.",
        "Scope violations keep happening. Re-read the ticket. List the files you will touch. Stay within them.",
        "SCOPE IS ENFORCED. You will be rejected every time you touch a file outside the ticket. Plan first.",
    ],
    "hygiene": [
        "You added lint suppressions, stubs, or skipped tests. Remove them. Fix the underlying issue.",
        "Hygiene violations keep happening. Never suppress, never stub, never skip. Fix the root cause.",
        "HYGIENE IS ENFORCED. Suppressions and stubs are rejected. Fix the code, not the linter.",
    ],
    "claims": [
        "You wrote unproven status claims. Never say 'production ready', 'fully tested', or similar.",
        "Claims keep appearing. Prove with evidence (test output, gate results), not adjectives.",
        "CLAIMS ARE FORBIDDEN. Status is established by running gates, not by prose.",
    ],
    "io-thrash": [
        "You are re-reading or re-writing the same files multiple times without progress. Stop. Read each file once. Write each file once. Make progress before retrying.",
        "I/O thrashing detected: you keep accessing the same files without making progress. Plan your changes before writing. Do not retry the same approach.",
        "I/O THRASHING IS A CRITICAL FAILURE. You are burning tokens with no progress. Stop. Write a proof of what is blocking you. Do not retry.",
    ],
}


def get_measure(category, level):
    """Get the escalating measure for a category at a given level."""
    measures = MEASURES.get(category, [])
    if not measures:
        return None
    # Level 1 = index 0, level 2 = index 1, level 3 = index 2
    idx = min(level - 1, len(measures) - 1)
    return measures[idx]


# ---------- Log audit + knowledge extraction ----------
def normalize_error(line):
    """Normalize an error line for pattern matching: strip paths, numbers, hashes."""
    line = re.sub(r"/[\w/.-]+", "<path>", line)
    line = re.sub(r"\b\d+\b", "<n>", line)
    line = re.sub(r"\b[0-9a-f]{8,}\b", "<hash>", line)
    return line.strip()[:120]


def audit_log(log_text):
    """Extract knowledge from a verbose log: recurring error signatures.

    Returns list of knowledge dicts: [{"signature": str, "count": int}].
    Only error-ish lines are analyzed (error, fail, reject, exception, traceback).
    """
    sigs: defaultdict[str, int] = defaultdict(int)
    for line in log_text.splitlines():
        if not re.search(r"(error|fail|reject|exception|traceback)", line, re.IGNORECASE):
            continue
        sig = normalize_error(line)
        sigs[sig] += 1
    # Return top 20 patterns, sorted by frequency
    return [{"signature": s, "count": c} for s, c in sorted(sigs.items(), key=lambda x: -x[1])[:20]]


def extract_knowledge_from_log(log_path):
    """Read a log file, extract knowledge patterns, return (knowledge_list, log_text).

    The caller is responsible for clearing the log after extraction.
    """
    if not log_path.exists():
        return [], ""
    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    knowledge = audit_log(log_text)
    return knowledge, log_text

"""The state machine. The driver decides what happens next; the model only does one step."""

import contextlib
import hashlib
import json
import shutil
import subprocess
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import (
    cache,
    decision,
    gates,
    github,
    inbox,
    insight,
    knowledge,
    quality,
    resources,
    scheduler,
    triage,
    validate,
)
from .core import Reject, digest, git, matches, read_json, sh, state_dir, write_json

ALWAYS_PROTECTED = [
    "aak/**",
    "aak.py",
    "selftest.py",
    "aak.toml",
    "skills/**",
    "personas/**",
    "AGENTS.md",
    "REPORT.md",
]

# Deterministic instructions injected when the post-mortem observes a failure pattern.
# These are not model opinions; they are fixed responses to observed rejection categories.
LESSON_INSTRUCTIONS = {
    "atomicity": "Your tickets are too large. Split every ticket into smaller units: one file, "
    "one requirement, one observable outcome. A ticket that touches more than two "
    "files or two requirements will be rejected.",
    "think-thin": "Your think analysis is too thin. Write real substance in every section of "
    "docs/think/<T-xxx>.md: Understanding, Approach, Risks, Test strategy, Done when. "
    "One-word filler is rejected. Think harder on hard tickets.",
    "aegis": "Aegis found bad patterns in your code (secrets, dangerous calls, anomalies). "
    "Remove them before resubmitting. Never hardcode credentials or call destructive commands.",
    "opencodifier-stub": "OpenCodifier rates your implementation as a stub. It ignores its inputs "
    "or always returns a constant. Implement the real logic.",
    "test-fail": "Your tests fail or prove nothing. Write tests that fail before implementation "
    "and pass after. A test that passes before any code proves nothing.",
    "scope": "You changed files outside the ticket's allowed set. Only change the files named in "
    "the ticket. Do not touch anything else.",
    "protected": "You changed protected or locked files. Never edit the driver, skills, gates, "
    "or locked tests. They are off limits.",
    "claims": "You wrote unproven status claims. Never say 'production ready', 'fully tested', "
    "'all tests pass' or similar. Prove with evidence, not adjectives.",
    "hygiene": "You added lint suppressions, stubs, or skipped tests. Remove them. Fix the "
    "underlying issue instead of suppressing it.",
    "review": "Review findings are open. Address every finding before the ticket can pass.",
    "blocked": "A ticket was blocked. Do not give up: decompose it further, try a different "
    "approach, or prove the blocker with evidence.",
    "io-thrash": "You are re-reading or re-writing the same files multiple times without progress. "
    "Stop. Read each file once. Write each file once. Make progress before retrying. "
    "If you cannot make progress, write a proof of what is blocking you.",
}


class Engine:
    def __init__(self, root):
        self.project = (
            root.resolve()
        )  # the checkout the human sees; the build may run in a worktree of it
        self.root = self.project
        self.cfg = tomllib.loads((self.project / "aak.toml").read_text(encoding="utf-8"))
        self.home = state_dir(self.project)
        self.home.mkdir(parents=True, exist_ok=True)
        self.state = read_json(
            self.home / "state.json",
            {
                "done": [],
                "locked": {},
                "tickets": {},
                "audits": 0,
                "decisions": {},
                "triage_queue": [],
                "parallel_work": {},
            },
        )
        self._lock = threading.Lock()  # protects shared state writes (events, state.json, log)
        self._local = threading.local()  # per-thread work root for parallel ticket execution

    @property
    def work_root(self):
        """The root for the current thread: its own worktree in parallel mode, or the main root."""
        return getattr(self._local, "root", self.root)

    @property
    def in_parallel(self):
        """True when the current thread is a parallel worker with its own worktree."""
        return getattr(self._local, "root", None) is not None

    def set_current(self, tid, start):
        """Track the ticket being built. Parallel threads use thread-local storage to avoid races."""
        if self.in_parallel:
            self._local.current = {"id": tid, "start": start}
        else:
            self.state["current"] = {"id": tid, "start": start}
            self.save()

    def get_current(self):
        """The ticket being built, or None. Parallel threads read their own thread-local."""
        if self.in_parallel:
            return getattr(self._local, "current", None)
        return self.state.get("current")

    # ---------- bookkeeping ----------
    def save(self):
        with self._lock:
            write_json(self.home / "state.json", self.state)

    def log(self, message):
        line = f"{time.strftime('%H:%M:%S')} {message}"
        with self._lock:
            print(line, flush=True)
            with (self.home / "aak.log").open("a", encoding="utf-8") as f:
                f.write(line + "\n")

    def event(self, kind, **fields):
        """Append one structured event to the learning log. The post-mortem reads these."""
        record = {"ts": time.time(), "kind": kind, **fields}
        with self._lock, (self.home / "events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

    def read_events(self):
        path = self.home / "events.jsonl"
        if not path.exists():
            return []
        out = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    # ---------- triage and parallel execution ----------
    def queue_triage(self, ticket_id: str, failure_text: str):
        """Queue a ticket for triage resolution."""
        self.state.setdefault("triage_queue", []).append(
            {
                "ticket_id": ticket_id,
                "failure": failure_text,
                "queued_at": time.time(),
                "status": "pending",
            }
        )
        self.save()

    def get_triage_queue(self) -> list:
        """Get pending triage items."""
        return [item for item in self.state.get("triage_queue", []) if item["status"] == "pending"]

    def mark_triage_complete(self, ticket_id: str, resolution: str):
        """Mark a triage item as complete."""
        for item in self.state.get("triage_queue", []):
            if item["ticket_id"] == ticket_id and item["status"] == "pending":
                item["status"] = "complete"
                item["resolution"] = resolution
                item["completed_at"] = time.time()
                break
        self.save()

    # ---------- request inbox ----------
    def submit_request(self, text: str, source: str = "user", metadata: dict | None = None) -> dict:
        """Submit a user request to the deterministic inbox.

        This captures requests without relying on AI memory. The request is
        written to docs/requests.jsonl and will be drained by the build loop
        at the next step boundary.
        """
        record = inbox.submit(self.root, text, source=source, metadata=metadata)
        self.event("request_submitted", request_id=record["id"], source=source)
        self.log(f"request captured: {record['id']} ({text[:60]}...)")
        return record

    def get_inbox(self) -> list:
        """Return all pending requests from the inbox."""
        return inbox.pending(self.root)

    def drain_inbox(self) -> list:
        """Drain pending requests from the inbox and convert them to tickets.

        This is called by the build loop at step boundaries to ensure no
        request is ever dropped. Each pending request becomes a ticket that
        will be processed in the next build cycle.

        Returns:
            List of ticket IDs created from requests.
        """
        pending_requests = self.get_inbox()
        if not pending_requests:
            return []

        self.log(f"draining inbox: {len(pending_requests)} pending requests")
        created_tickets = []
        unsized = []

        # Load existing tickets to determine the next ID.
        # Try validated load first; fall back to raw JSON if validation fails
        # (we must not lose existing tickets even if they don't pass validation).
        tickets_path = self.root / "docs" / "tickets.json"
        try:
            existing_tickets = gates.load_tickets(self.root)
        except Exception:
            try:
                existing_tickets = json.loads(tickets_path.read_text(encoding="utf-8"))
                if not isinstance(existing_tickets, list):
                    existing_tickets = []
            except (json.JSONDecodeError, OSError):
                existing_tickets = []

        # Find the highest existing ticket number.
        max_num = 0
        for t in existing_tickets:
            if not isinstance(t, dict):
                continue
            tid = t.get("id", "")
            if tid.startswith("T-"):
                try:
                    num = int(tid[2:].rstrip("abcdefghijklmnopqrstuvwxyz"))
                    max_num = max(max_num, num)
                except ValueError:
                    continue

        for req in pending_requests:
            meta = req.get("metadata") or {}
            files = meta.get("files") or []
            tests = meta.get("tests") or []
            if not files or not tests:
                # No real scope: keep pending, surface it, never fabricate scope.
                unsized.append(req["id"])
                self.log(
                    f"request {req['id']} stays pending: no scope "
                    "(metadata.files + metadata.tests required to become a ticket)"
                )
                self.event("request_needs_scope", request_id=req["id"])
                continue
            max_num += 1
            ticket_id = f"T-{max_num:03d}"
            # Create a ticket from the request with the scope it carries.
            ticket = {
                "id": ticket_id,
                "title": f"Request: {req['text'][:50]}",
                "goal": req["text"],
                "requirements": [req["text"]],
                "files": files,
                "tests": tests,
                "test_cmd": meta.get("test_cmd", "pytest"),
                "depends": [],
                "source_request": req["id"],
            }
            existing_tickets.append(ticket)
            created_tickets.append(ticket_id)
            # Mark the request as processed.
            inbox.mark_processed(self.root, req["id"])
            self.event("request_converted_to_ticket", request_id=req["id"], ticket_id=ticket_id)

        if unsized:
            self.event("inbox_partial_drain", converted=created_tickets, needs_scope=unsized)

        # Write the updated tickets back.
        if created_tickets:
            tickets_path = self.root / "docs" / "tickets.json"
            tickets_path.parent.mkdir(parents=True, exist_ok=True)
            tickets_path.write_text(json.dumps(existing_tickets, indent=2) + "\n", encoding="utf-8")
            self.log(
                f"inbox drained: created {len(created_tickets)} tickets: {', '.join(created_tickets)}"
            )
            self.event("inbox_drained", tickets=created_tickets)

        return created_tickets

    def lessons(self):
        """Deterministic lessons from past runs, injected into every prompt. Empty on a fresh state.

        Includes both project-local lessons and shared cross-project lessons
        from the knowledge base (filtered by relevance).
        """
        path = self.home / "lessons.jsonl"
        out = []
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        # Add shared cross-project lessons (high relevance only).
        try:
            shared = knowledge.get_lessons_for_project(self.project)
            out.extend(
                {
                    "category": entry.category,
                    "instruction": entry.instruction,
                    "evidence": f"[shared] {entry.evidence} (seen in {len(entry.projects)} projects)",
                }
                for entry in shared
            )
        except Exception as e:
            # Knowledge base is optional; don't fail if unavailable.
            self.log(f"knowledge base unavailable: {e}")
        return out

    def success_patterns(self):
        """Deterministic success patterns from past runs. Empty on a fresh state."""
        path = self.home / "patterns.jsonl"
        if not path.exists():
            return []
        out = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def postmortem(self):
        """Compute a deterministic post-mortem from the event log and write lessons.jsonl.
        Never asks a model for opinions; every lesson is derived from observed events."""
        events = self.read_events()
        if not events:
            return None
        analysis = gates.postmortem_analysis(events)
        lessons = []
        # Lesson 1: the most-rejected step category gets a concrete instruction.
        if analysis["top_category"]:
            cat = analysis["top_category"]
            lessons.append(
                {
                    "category": cat,
                    "instruction": LESSON_INSTRUCTIONS.get(
                        cat, f"Avoid repeating the '{cat}' failure pattern."
                    ),
                    "evidence": f"{analysis['total_rejections']} rejections; top category '{cat}'",
                }
            )
        # Lesson 2: blocked tickets get a recovery instruction.
        if analysis["tickets"]["blocked"]:
            lessons.append(
                {
                    "category": "blocked",
                    "instruction": "A ticket was blocked. Do not give up: decompose it further, "
                    "try a different approach, or prove the blocker with evidence.",
                    "evidence": f"blocked tickets: {analysis['tickets']['blocked']}",
                }
            )
        # Lesson 3: loops and spirals get escalating interventions.
        loops = gates.detect_loops(events, threshold=2)
        for step, cat, count in loops:
            lessons.append(
                {
                    "category": f"loop:{cat}",
                    "instruction": f"Step '{step}' has been rejected for '{cat}' {count} times. "
                    f"Change your approach entirely. Do not repeat the same strategy.",
                    "evidence": f"loop: {step}/{cat} x{count}",
                }
            )
        spirals = gates.detect_spirals(events, threshold=2)
        for prefix, steps in spirals:
            level = len(steps)
            lessons.append(
                {
                    "category": "spiral",
                    "instruction": gates.spiral_intervention(level),
                    "evidence": f"spiral: {prefix} failed across {level} steps: {sorted(steps)}",
                }
            )
        # Triage-driven improvement: recurring failure diagnoses become lessons.
        for lesson in gates.triage_lessons(events):
            lessons.append(lesson)
            self.log(f"triage lesson: {lesson['category']} ({lesson['evidence']})")
        # Partial delivery: a ticket named files but only some were touched.
        partial = [e for e in events if e.get("kind") == "partial_delivery"]
        if partial:
            lessons.append(
                {
                    "category": "partial-delivery",
                    "instruction": "A ticket named multiple files but only some were touched. "
                    "Deliver every file named in the ticket in one pass; partial "
                    "delivery is rejected and the ticket is retried.",
                    "evidence": f"partial deliveries: {[e.get('ticket') for e in partial]}",
                }
            )
            self.log(f"partial-delivery lesson: {len(partial)} ticket(s) delivered partially")
        path = self.home / "lessons.jsonl"
        path.write_text(
            "\n".join(json.dumps(les) for les in lessons) + ("\n" if lessons else ""),
            encoding="utf-8",
        )
        # Success patterns: extract what worked from completed tickets.
        patterns = gates.extract_success_patterns(events)
        pattern_path = self.home / "patterns.jsonl"
        pattern_path.write_text(
            "\n".join(json.dumps(p) for p in patterns) + ("\n" if patterns else ""),
            encoding="utf-8",
        )
        # Signal analysis: detect hollow apologies (apology without fix).
        hollow = insight.hollow_apology(events)
        if hollow:
            lessons.append(
                {
                    "category": "hollow-apology",
                    "instruction": "You apologized but the same problem recurred. Apologies are not fixes. "
                    "Change your approach, not your words. Prove the fix with evidence.",
                    "evidence": "apology signal followed by rejection in the same ticket",
                }
            )
            path.write_text("\n".join(json.dumps(les) for les in lessons) + "\n", encoding="utf-8")
            self.log("hollow-apology detected: apology without fix")
            print("hollow-apology detected: apology without fix", flush=True)
        # Choice ledger: track good/bad choices per category and escalate measures.
        ledger = insight.choice_ledger(events)
        for cat, counts in ledger.items():
            if counts["rejections"] >= 3:
                level = insight.escalation_level(counts["rejections"])
                measure = insight.get_measure(cat, level)
                if measure:
                    lessons.append(
                        {
                            "category": f"escalation:{cat}",
                            "instruction": measure,
                            "evidence": f"{cat}: {counts['rejections']} rejections, {counts['good']} good choices",
                        }
                    )
            path.write_text(
                "\n".join(json.dumps(les) for les in lessons) + ("\n" if lessons else ""),
                encoding="utf-8",
            )
        # Log audit: extract knowledge from verbose logs, then clear them.
        log_path = self.home / "aak.log"
        log_knowledge, _log_text = insight.extract_knowledge_from_log(log_path)
        if log_knowledge:
            knowledge_path = self.home / "knowledge.jsonl"
            knowledge_path.write_text(
                "\n".join(json.dumps(k) for k in log_knowledge) + "\n", encoding="utf-8"
            )
            # Clear the log after extraction (logs are verbose, temporary, wasteful).
            log_path.write_text("", encoding="utf-8")
        # Record lessons and patterns to the shared knowledge base for cross-project learning.
        if lessons:
            knowledge.record_postmortem(self.project, lessons)
        if patterns:
            knowledge.record_success_pattern(self.project, patterns)

        self.event(
            "postmortem",
            lessons=len(lessons),
            patterns=len(patterns),
            top_category=analysis["top_category"],
            total_rejections=analysis["total_rejections"],
            hollow_apology=hollow,
            knowledge_patterns=len(log_knowledge),
        )
        return analysis

    def init_repo(self):
        self.home.mkdir(parents=True, exist_ok=True)
        if not (self.project / ".git").exists():
            git(self.project, "init", "-q")
        if git(self.project, "status", "--porcelain").strip():
            if self.state["done"]:  # half-finished work from an interrupted run is never trusted
                git(self.project, "stash", "push", "-q", "-u", "-m", "aak: interrupted work")
                self.log("Uncommitted changes were stashed (see `git stash list`)")
            else:
                self.commit("aak: baseline")
        self.enter_worktree()

    def enter_worktree(self):
        """Isolate the build: the agent works in a worktree, the checkout stays at its last good state."""
        cfg = self.cfg.get("worktree", {})
        if not cfg.get("enabled", True):
            return
        work = self.project / cfg.get("dir", ".aak-worktree")
        branch = cfg.get("branch", "aak/work")
        if (work / ".git").exists():
            self.root = work
            return
        try:
            git(self.project, "worktree", "add", "-q", "-b", branch, str(work))
        except RuntimeError:  # branch or worktree left over from an interrupted run
            git(self.project, "worktree", "prune")
            git(self.project, "worktree", "add", "-q", "-f", str(work), branch)
        self.root = work
        self.log(f"build isolated in worktree {work} on branch {branch}")

    def head(self):
        return git(self.work_root, "rev-parse", "HEAD").strip()

    def reset(self, commit):
        git(self.work_root, "reset", "-q", "--hard", commit)
        git(self.work_root, "clean", "-qfd")

    def changed(self, base):
        git(self.work_root, "add", "-A")
        out = git(self.work_root, "diff", "--cached", "--name-only", "--no-renames", "-z", base)
        return [f for f in out.split("\0") if f]

    def commit(self, message):
        git(self.work_root, "add", "-A")
        git(self.work_root, "commit", "-q", "--allow-empty", "-m", message)

    def protected_snapshot(self):
        files = git(self.work_root, "ls-files", "-z").split("\0")
        patterns = ALWAYS_PROTECTED + self.state.get("protected", [])
        names = {f for f in files if f and matches(f, patterns)} | set(self.state["locked"])
        return {f: digest(self.work_root / f) for f in names}

    # ---------- one agent call ----------
    def prompt(self, skill, task, failure, ticket=None):
        parts = [(self.work_root / "AGENTS.md").read_text(encoding="utf-8")]
        parts.extend(
            (self.work_root / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            for name in ("standards", skill)
        )
        persona = self.cfg["agent"].get("persona")
        if persona:
            path = self.work_root / "personas" / f"{persona}.md"
            if not path.is_file():
                available = ", ".join(
                    sorted(p.stem for p in (self.work_root / "personas").glob("*.md"))
                )
                raise SystemExit(
                    f"persona '{persona}' not found in personas/ (available: {available})"
                )
            parts.append(path.read_text(encoding="utf-8"))
        tools = self.work_root / "docs" / "tools.md"
        if tools.exists():
            parts.append(tools.read_text(encoding="utf-8"))
        # Domain-aware guidance: detect the ticket's domain and inject relevant guidance.
        if ticket:
            domain = gates.detect_domain(ticket)
            if domain:
                guidance = gates.domain_guidance(domain)
                if guidance:
                    parts.append(f"# DOMAIN GUIDANCE ({domain})\n{guidance}")
            # Stack-aware guidance: detect the recommended stack and inject it.
            stack = gates.detect_stack(ticket)
            if stack:
                guidance = gates.stack_guidance(stack)
                if guidance:
                    parts.append(f"# STACK GUIDANCE ({stack})\n{guidance}")
        parts.append("# YOUR STEP\n" + task)
        if failure:
            parts.append(
                "# THE PREVIOUS ATTEMPT WAS REJECTED AND UNDONE\n"
                + failure[-6000:]
                + "\nFix the cause. Do not repeat the same approach."
            )
        # I/O efficiency guidance: prevent thrashing (repeated reads/writes with no progress).
        parts.append(
            "# I/O EFFICIENCY\n"
            "Read each file once per step. Write each file once per step. "
            "Do not re-read a file you have already read in this step. "
            "Do not write the same file multiple times without making progress. "
            "If you need to check a file, read it once and remember what you saw."
        )
        lessons = self.lessons()
        if lessons:
            lines = ["# LESSONS FROM PAST RUNS (deterministic; derived from observed failures)"]
            lines.extend(f"- [{les['category']}] {les['instruction']}" for les in lessons)
            parts.append("\n".join(lines))
        # Success patterns: surface what worked for similar tickets.
        patterns = self.success_patterns()
        if patterns and ticket:
            domain = gates.detect_domain(ticket)
            relevant = [
                p
                for p in patterns
                if domain and gates.detect_domain({"goal": p["ticket"]}) == domain
            ]
            if relevant:
                lines = ["# SUCCESS PATTERNS (what worked for similar tickets)"]
                for p in relevant[:3]:  # top 3 patterns
                    lines.append(
                        f"- {p['ticket']}: completed in {p['steps']} steps with {p['rejections']} rejections "
                        f"using skills: {', '.join(p['skills'])}"
                    )
                parts.append("\n".join(lines))
        # Knowledge from log audit: patterns extracted from verbose logs.
        knowledge_path = self.home / "knowledge.jsonl"
        if knowledge_path.exists():
            knowledge = [
                json.loads(line)
                for line in knowledge_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            if knowledge:
                lines = ["# KNOWLEDGE FROM LOG AUDIT (patterns extracted from past runs)"]
                for k in knowledge[:5]:  # top 5 patterns
                    lines.append(f"- Pattern (x{k['count']}): {k['signature']}")
                parts.append("\n".join(lines))
        # Decision framework: complexity assessment, simplicity preference, stub/laziness detection.
        if ticket:
            # Read the implementation code if it exists
            impl_files = ticket.get("files", [])
            code = ""
            for f in impl_files:
                path = self.work_root / f
                if path.exists():
                    code += path.read_text(encoding="utf-8") + "\n"
            if code:
                guidance = decision.apply_decision_framework(ticket, code)
                formatted = decision.format_decision_guidance(guidance)
                if formatted:
                    parts.append(formatted)
        return "\n\n".join(parts)

    def call_agent(self, text, interactive=False, step_name=None, timeout=None):
        # Per-thread prompt file: parallel tickets must not clobber each other's prompt.
        prompt_file = self.home / f"prompt-{threading.get_ident()}.md"
        prompt_file.write_text(text, encoding="utf-8")
        agent = self.cfg["agent"]
        cmd = agent["interactive_cmd" if interactive else "cmd"]
        if not cmd:
            raise SystemExit(
                "Set [agent] cmd and interactive_cmd in aak.toml first (see README.md)."
            )
        if interactive and not any(
            k in a for a in cmd for k in ("{prompt}", "{prompt_file}", "{short}")
        ):
            raise SystemExit(
                "interactive_cmd needs a {prompt}, {prompt_file} or {short} placeholder."
            )
        short = f"Read the file {prompt_file} and do exactly what it says."
        argv = [
            a.replace("{prompt_file}", str(prompt_file))
            .replace("{prompt}", text)
            .replace("{short}", short)
            for a in cmd
        ]
        piped = not interactive and argv == cmd
        payload = json.dumps({"message": text}) + "\n" if agent.get("json_pipe") else text
        argv[0] = shutil.which(argv[0]) or argv[0]  # finds .cmd shims on Windows
        # Dynamic timeout: caller may scale by ticket complexity; fall back to config.
        effective_timeout = timeout if timeout is not None else agent.get("timeout_seconds", 3600)
        try:
            result = subprocess.run(
                argv,
                cwd=self.work_root,
                timeout=None if interactive else effective_timeout,
                input=payload if piped else None,
                text=True,
                encoding="utf-8",
                stdin=None if interactive or piped else subprocess.DEVNULL,
                capture_output=True,
                check=False,
            )
            # Scan agent output for signals (apology, frustration)
            if result.stdout or result.stderr:
                output_text = (result.stdout or "") + (result.stderr or "")
                signals = insight.scan_signals(output_text)
                for sig in signals:
                    self.event(
                        "signal",
                        signal=sig["kind"],
                        evidence=sig["evidence"],
                        step=step_name or "?",
                    )
        except subprocess.TimeoutExpired as err:
            raise Reject("The agent ran out of time. Do less per step.") from err
        except FileNotFoundError as err:
            raise SystemExit(f"Agent command not found: {argv[0]}") from err
        finally:
            prompt_file.unlink(missing_ok=True)

    def attempt_step(self, name, skill, task, check, interactive=False, tries=None, ticket=None):
        """Run a step until its gate passes. Returns False if every attempt is rejected."""
        base, failure = self.head(), ""
        limit = tries or self.cfg.get("attempts", 4)
        # Dynamic timeout: scale by ticket complexity when a ticket is attached.
        timeout = None
        if ticket:
            timeout = scheduler.dynamic_timeout(
                ticket, self.cfg["agent"].get("timeout_seconds", 3600)
            )
        # I/O thrashing detection: track file digests across attempts to detect oscillation.
        digest_history: dict[
            str, list[str]
        ] = {}  # file -> [digest_at_attempt_1, digest_at_attempt_2, ...]
        for n in range(1, limit + 1):
            self.log(f"{name}: attempt {n}/{limit}")
            before = self.protected_snapshot()
            try:
                use = (
                    "diagnose"
                    if failure and n == limit and skill in ("implement", "tdd")
                    else skill
                )
                self.call_agent(
                    self.prompt(use, task, failure, ticket),
                    interactive,
                    step_name=name,
                    timeout=timeout,
                )
                if self.head() != base:
                    git(self.work_root, "reset", "-q", "--soft", base)
                after = {f: digest(self.work_root / f) for f in before}
                touched = sorted(f for f in before if before[f] != after[f])
                if touched:
                    raise Reject(f"Protected or locked files changed: {touched}")
                changed = self.changed(base)
                new_protected = [f for f in changed if matches(f, ALWAYS_PROTECTED)]
                if new_protected:
                    raise Reject(f"Files added in protected places: {new_protected}")

                # Track file digests for I/O thrashing detection.
                for f in changed:
                    path = self.work_root / f
                    if path.exists():
                        d = digest(path)
                        digest_history.setdefault(f, []).append(d)

                # Detect oscillation: same file written multiple times with no net progress.
                thrash_files = []
                for f, digests in digest_history.items():
                    if len(digests) >= 2 and digests[-1] in digests[:-1]:
                        thrash_files.append(f)

                if thrash_files:
                    self.event("io_thrash_detected", step=name, files=thrash_files, attempt=n)
                    failure += (
                        f"\n\nI/O THRASHING DETECTED: files {thrash_files} were written multiple times "
                        f"without progress. Stop re-writing the same files. Make progress before retrying."
                    )

                gates.claims(self.work_root, base)
                check(base, changed)
                self.event("step_passed", step=name, skill=skill, attempts=n)
                return True
            except Reject as e:
                failure = str(e)
                self.log(f"{name}: rejected: {failure.splitlines()[0]}")
                category = gates.categorize_rejection(failure)
                self.event(
                    "step_rejected",
                    step=name,
                    skill=skill,
                    attempt=n,
                    category=category,
                    reason=failure.splitlines()[0],
                )
                (self.home / f"{name}-{n}.log").write_text(failure, encoding="utf-8")

                # Deterministic triage: classify and diagnose the failure
                enforcement = self.cfg.get("enforcement", {})
                if enforcement.get("triage", True):
                    diagnosis = triage.diagnose_failure(failure)
                    # Record the diagnosis as an event: recurring diagnoses become
                    # persistent lessons (gates.triage_lessons) in future runs.
                    self.event(
                        "triage",
                        step=name,
                        failure_type=getattr(
                            diagnosis.failure_type, "value", str(diagnosis.failure_type)
                        ),
                        cause=diagnosis.likely_cause or "",
                    )
                    hypothesis = triage.generate_fix_hypothesis(diagnosis)
                    triage_text = triage.format_sub_loop_guidance(diagnosis, hypothesis)
                    triage_text += "\n\n" + triage.format_diagnosis(diagnosis)
                    triage_text += "\n\n" + triage.format_fix_hypothesis(hypothesis)
                    failure += "\n\n" + triage_text

                # Dynamic loop protection: same step + same category repeating is a loop.
                # Inject a loop-specific instruction into the next attempt's failure text.
                loops = gates.detect_loops(self.read_events(), threshold=2)
                loop_hit = any(step == name and cat == category for step, cat, _ in loops)
                if loop_hit:
                    failure += (
                        f"\n\nLOOP DETECTED: this step has been rejected for '{category}' "
                        f"multiple times. Change your approach entirely. Do not repeat "
                        f"the same strategy. If you cannot make progress, write a proof "
                        f"of what is blocking you."
                    )

                # Quality dimension checks: detect failures across performance, output quality,
                # context efficiency, edge cases, memory, and other dimensions.
                if enforcement.get("quality_checks", True):
                    quality_result = quality.run_quality_improvement(self.work_root, base)
                    if quality_result["summary"]["total_failures"] > 0:
                        # Inject quality failure summary into the failure text
                        failure += f"\n\nQUALITY DIMENSION FAILURES DETECTED: {quality_result['summary']['total_failures']}\n"
                        for f in quality_result["failures"][:5]:  # Show first 5
                            failure += f"- [{f.dimension.value}] {f.category}: {f.description}\n"
                if interactive:  # keep the human's answers; the next session repairs the file
                    git(self.work_root, "reset", "-q")
                else:
                    self._save_partial(name, n, base)
                    self.reset(base)
        return False

    def _save_partial(self, name, n, base):
        """Copy the agent's changed files to the state dir before a reset destroys them.

        Best-effort: a failure here must never block the reset that gives the next
        attempt a clean slate. The copy is the only recovery path when a stage
        exhausts its attempts, so it is worth a logged warning on failure.
        """
        try:
            changed = self.changed(base)
        except RuntimeError as e:
            self.log(f"partial progress: could not list changes: {e}")
            return
        keep = [f for f in changed if not matches(f, ALWAYS_PROTECTED)]
        if not keep:
            return
        dest = self.home / "partial" / name / f"attempt-{n}"
        try:
            for f in keep:
                src = self.work_root / f
                if src.is_file():
                    target = dest / f
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, target)
        except OSError as e:
            self.log(f"partial progress: could not save {name} attempt {n}: {e}")

    # ---------- planning stages ----------
    def stage(self, name, skill, task, check, **kw):
        if name in self.state["done"]:
            return
        if not self.attempt_step(name, skill, task, check, **kw):
            self._write_stage_failure(name)
            raise SystemExit(
                f"Planning stage '{name}' failed every attempt. See logs in {self.home}. "
                "Nothing later can be built on it."
            )
        self.commit(f"aak: {name}")
        self.state["done"].append(name)
        self.save()

    def _write_stage_failure(self, name):
        """Write a consolidated failure report when a planning stage exhausts attempts.

        The per-attempt logs already exist ({name}-{n}.log); this ties them together
        with the rejection categories and the saved partial progress so a human can
        recover the work instead of starting over.
        """
        events = [e for e in self.read_events() if e.get("step") == name]
        rejections = [e for e in events if e.get("kind") == "step_rejected"]
        lines = [
            f"# Planning stage '{name}' failed",
            "",
            f"Rejections: {len(rejections)}",
            "",
        ]
        if rejections:
            lines.append("## Rejections")
            lines.extend(
                f"- attempt {e.get('attempt')}: [{e.get('category')}] {e.get('reason')}"
                for e in rejections
            )
            lines.append("")
        partial = self.home / "partial" / name
        if partial.exists():
            lines.append("## Partial progress")
            lines.append(f"The agent's work from each attempt is saved under {partial}.")
            lines.append("")
        lines.append("## Logs")
        for n in range(1, len(rejections) + 1):
            log = self.home / f"{name}-{n}.log"
            if log.exists():
                lines.append(f"- {log}")
        lines.append("")
        lines.append("Nothing later can be built on this stage. Review the logs and partial")
        lines.append("progress, fix the cause, then re-run.")
        (self.home / f"{name}-FAILED.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def docs_stage(self, name, skill, task, rel, check, **kw):
        def gate(_base, changed):
            gates.only_changed(changed, rel, f"The {name} step")
            check(self.root)

        self.stage(name, skill, task, gate, **kw)

    def grill(self, interview=False):
        """Run the grill stage. Autonomous by default; interview mode is opt-in."""
        docs = ["docs/intake.md", "docs/glossary.md", "docs/adr/**"]
        if interview:
            task = (
                "Read docs/idea.md, then interview the human as the skill says. Write docs/intake.md as answers "
                "arrive. Finish only when the human confirms; then exit."
            )
            self.docs_stage("grill", "grill", task, docs, gates.intake, interactive=True, tries=2)
        else:
            task = (
                "Read docs/idea.md and write docs/intake.md autonomously. Take the conservative, "
                "reversible choice for each gap and list every one under '## Assumptions'. "
                "The human will review after completion, not during."
            )
            self.docs_stage("grill", "grill", task, docs, gates.intake)

    def plan(self):
        self.docs_stage(
            "research",
            "research",
            "Read docs/intake.md. Write docs/research.md. If the intake names "
            "reference software you may inspect, follow skills/reverse-engineer/SKILL.md.",
            ["docs/research.md", "docs/evidence/**"],
            gates.research,
        )
        self.docs_stage(
            "spec",
            "spec",
            "Write docs/spec.md from docs/intake.md and docs/research.md.",
            ["docs/spec.md", "docs/glossary.md"],
            gates.requirement_ids,
        )

        def design_ok(root):
            gates.sections(root, "docs/design.md", gates.DESIGN)

        self.docs_stage(
            "design",
            "codebase-design",
            "Write docs/design.md for every requirement in docs/spec.md.",
            ["docs/design.md", "docs/adr/**", "docs/glossary.md"],
            design_ok,
        )

        def scaffold_ok(_base, _changed):
            config = gates.load_gates(self.root)
            gates.run_gates(self.root, config)
            gates.canaries(self.root, config)
            gates.visual_oracle(self.root)

        self.stage(
            "scaffold",
            "scaffold",
            "Create the project skeleton in docs/design.md and aak.gates.toml. "
            "Every gate must pass now and must fail on its canary. "
            "If the project has visual requirements, add docs/visual-rules.json "
            "with measurable pixel checks (see the visual oracle) and a reference "
            "screenshot in docs/evidence/.",
            scaffold_ok,
        )
        config = gates.load_gates(self.root)
        self.state["protected"] = ["aak.gates.toml", ".gitignore", *config.get("protected", [])]
        self.save()

        def tickets_ok(root):
            gates.load_tickets(root)

        self.docs_stage(
            "tickets",
            "tickets",
            "Write docs/tickets.json covering every requirement in docs/spec.md.",
            ["docs/tickets.json"],
            tickets_ok,
        )

        if self.cfg.get("planning", {}).get("escalate", True):

            def escalate_ok(root):
                gates.escalations(root)

            self.docs_stage(
                "escalate",
                "be-delusional",
                "Read docs/tickets.json and skills/be-delusional/SKILL.md. For each ticket, write "
                "docs/escalations.json: an order-of-magnitude escalation of the goal with a concrete "
                "target, a hard invariant and a proof bar. Change nothing else.",
                ["docs/escalations.json"],
                escalate_ok,
            )

    # ---------- building ----------
    def locked_ok(self):
        stale = [f for f, h in self.state["locked"].items() if digest(self.work_root / f) != h]
        if stale:
            raise Reject(f"Locked tests changed: {stale}")

    def escalated(self, tid):
        """The delusional escalation for a ticket, if the escalate stage produced one."""
        path = self.work_root / "docs" / "escalations.json"
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        for e in data:
            if isinstance(e, dict) and e.get("id") == tid:
                return e
        return None

    def build_ticket(self, ticket):
        tid = ticket["id"]
        current = self.get_current() or {}
        if current.get("id") == tid:  # interrupted mid-ticket: start it again from clean
            self.reset(current["start"])
        start = self.head()
        self.set_current(tid, start)
        config = gates.load_gates(self.work_root)
        brief = "\n".join(
            f"{k}: {ticket[k]}"
            for k in ("id", "title", "goal", "requirements", "files", "tests", "test_cmd")
        )
        esc = self.escalated(tid)
        if esc:
            brief += (
                f"\nescalated_target: {esc['target']}\ninvariant: {esc['invariant']}\n"
                f"proof: {esc['proof']}"
            )

        # Think-harder: a gated analysis step before any code. A lazy model skips
        # analysis; this forces a written plan and validates it deterministically.
        if self.cfg.get("enforcement", {}).get("think", True):

            def think_ok(_base, changed):
                gates.only_changed(changed, [f"docs/think/{tid}.md"], "The think step")
                gates.think_plan(self.work_root, tid)

            if not self.attempt_step(
                f"{tid}-think",
                "think",
                "Read the ticket brief below. Write docs/think/" + tid + ".md analysing the "
                "ticket BEFORE writing any code. Change nothing else.\n" + brief,
                think_ok,
                ticket=ticket,
            ):
                self.reset(start)
                return False
            self.commit(f"{tid}: think plan")

        def red(base, changed):
            gates.only_changed(changed, ticket["tests"], "The test step")
            if not changed:
                test_files = ", ".join(ticket["tests"])
                raise Reject(
                    f"No test file was written. The ticket requires changes to: {test_files}. "
                    f"Write failing tests in those files before any implementation."
                )
            gates.hygiene(self.work_root, base)
            code, out = sh(ticket["test_cmd"], self.work_root)
            if code == 0:
                raise Reject(
                    "The new tests pass before any implementation, so they prove nothing:\n"
                    + out[-2000:]
                )

        if not self.attempt_step(
            f"{tid}-test", "tdd", "Write ONLY the failing tests.\n" + brief, red, ticket=ticket
        ):
            return False
        self.commit(f"{tid}: failing tests")
        tests = self.changed(start)

        def green(base, changed):
            gates.only_changed(changed, ticket["files"], "The implement step")
            gates.hygiene(self.work_root, base)
            # Decision framework enforcement: catch stubs, laziness, and structural issues early
            enforcement = self.cfg.get("enforcement", {})
            if enforcement.get("decision_framework", True):
                code_text = "\n".join(
                    (self.work_root / f).read_text(encoding="utf-8", errors="replace")
                    for f in changed
                    if (self.work_root / f).is_file()
                )
                gates.enforce_decision_framework(self.work_root, ticket, code_text)
            for _ in range(2):  # twice: a result that changes between runs is a defect
                code, out = sh(ticket["test_cmd"], self.work_root)
                if code:
                    raise Reject(f"{ticket['test_cmd']} failed:\n{out[-4000:]}")
                # Success verification: ensure the pass is real, not vacuous
                enforcement = self.cfg.get("enforcement", {})
                if enforcement.get("triage", True):
                    test_code = "\n".join(
                        (self.work_root / f).read_text(encoding="utf-8", errors="replace")
                        for f in ticket.get("tests", [])
                        if (self.work_root / f).is_file()
                    )
                    is_real, reason = triage.verify_success(test_code, out)
                    if not is_real:
                        raise Reject(f"Test pass is vacuous: {reason}")
            gates.run_gates(self.work_root, config)
            gates.visual_oracle(self.work_root)
            self.locked_ok()
            if self.changed(base) != changed:
                raise Reject(
                    "Running the gates changed tracked or new files; add build output to .gitignore"
                )
            # Fast happy path: deterministic gates first (above), then the optional
            # Aegis scan and OpenCodifier decision. Incremental: only changed files.
            # Dynamic skipping: nothing changed -> nothing to scan or decide.
            enforcement = self.cfg.get("enforcement", {})
            if enforcement.get("aegis", True):
                findings, scanned = gates.aegis_scan_incremental(self.work_root, changed)
                if findings:
                    raise Reject(
                        "Aegis found bad patterns in the changed files:\n" + "\n".join(findings)
                    )
                if scanned:
                    self.state.setdefault("decisions", {})[tid] = {"aegis_scanned": scanned}
            if enforcement.get("opencodifier", True):
                code_text = "\n".join(
                    (self.work_root / f).read_text(encoding="utf-8", errors="replace")
                    for f in changed
                    if (self.work_root / f).is_file()
                )
                stub = gates.opencodifier_stub_check(self.work_root, code_text)
                if stub:
                    # OpenCodifier is a model, not a deterministic gate. The built-in
                    # lexical model cannot reliably discriminate stubs from real code
                    # (it flags correct implementations too), so this is advisory by
                    # default: the signal is recorded and surfaced in the report. Set
                    # enforcement.stub_gate = true only with a reliable model backend.
                    is_stub, conf = stub
                    self.state.setdefault("decisions", {})[tid] = {
                        **self.state.get("decisions", {}).get(tid, {}),
                        "opencodifier_stub": is_stub,
                        "opencodifier_stub_confidence": round(conf, 2),
                    }
                    if is_stub and conf >= 0.6 and enforcement.get("stub_gate", False):
                        raise Reject(
                            f"OpenCodifier rates this implementation as a stub (confidence {conf:.2f}); "
                            f"it ignores its inputs. Implement it for real."
                        )

        for round_no in range(1, self.cfg.get("review_rounds", 2) + 1):
            extra = ""
            verdict = self.home / f"{tid}-review.txt"
            if round_no > 1:
                extra = "\nFix these review findings:\n" + verdict.read_text(encoding="utf-8")
            if not self.attempt_step(
                f"{tid}-impl",
                "implement",
                "Make the locked tests pass.\n" + brief + extra,
                green,
                ticket=ticket,
            ):
                self.reset(start)
                return False
            self.commit(f"{tid}: implementation {round_no}")
            findings = self.review(ticket, start)
            if findings is None:
                break
            verdict.write_text(findings, encoding="utf-8")
            # OpenCodifier risk rating: an advisory signal fed back to the agent.
            diff_text = git(self.work_root, "diff", start, "HEAD")
            risk = gates.opencodifier_risk_rating(self.work_root, diff_text)
            if risk and risk[0] in ("high", "critical") and risk[1] >= 0.6:
                findings += (
                    f"\n\nOpenCodifier rates this change as {risk[0]} risk "
                    f"(confidence {risk[1]:.2f}). Address the risk before merging."
                )
        else:
            self.log(f"{tid}: review findings remain open")
            self.state["tickets"].setdefault(tid, {})["open_review"] = findings[:2000]
        git(self.work_root, "reset", "-q", "--soft", start)
        self.commit(f"{tid}: {ticket['title']}")
        # Autonomous continuation: verify the agent actually did the work before
        # marking done. A lazy model may claim completion without evidence.
        if not self.verify_ticket_done(ticket, start):
            self.log(f"{tid}: premature-done detected; reverting and retrying")
            self.event("premature_done", ticket=tid)
            self.reset(start)
            return False
        self.state["locked"].update(
            {f: digest(self.work_root / f) for f in tests if (self.work_root / f).exists()}
        )
        return True

    def verify_ticket_done(self, ticket, start):
        """Deterministic check that the ticket's work is actually present. Catches premature-done."""
        # 1. The test file must exist and the test command must pass.
        code, out = sh(ticket["test_cmd"], self.work_root)
        if code != 0:
            self.log(f"{ticket['id']}: verify failed: tests do not pass: {out[-500:]}")
            return False
        # 2. All of the ticket's named files must have been created or changed (partial-delivery detection).
        changed = self.changed(start)
        named = set(ticket.get("files", []))
        touched = named & set(changed)
        if not touched:
            self.log(f"{ticket['id']}: verify failed: no named files were touched")
            return False
        # Partial-delivery: if the ticket names multiple files, all must be touched.
        if len(named) > 1 and len(touched) < len(named):
            missing = named - touched
            self.log(
                f"{ticket['id']}: verify failed: partial delivery; missing files: {sorted(missing)}"
            )
            self.event("partial_delivery", ticket=ticket["id"], missing=sorted(missing))
            return False
        # 3. The think plan must exist if the think step was required.
        if self.cfg.get("enforcement", {}).get("think", True):
            think_path = self.work_root / "docs" / "think" / f"{ticket['id']}.md"
            if not think_path.exists():
                self.log(f"{ticket['id']}: verify failed: think plan missing")
                return False
        return True

    def review(self, ticket, start):
        """A separate session reads the diff. Returns findings text, or None when it passes."""
        report = self.work_root / "docs" / "reviews" / f"{ticket['id']}.md"
        found = {}

        def verdict_ok(_base, changed):
            gates.only_changed(changed, [f"docs/reviews/{ticket['id']}.md"], "The review step")
            text = gates.text_of(self.work_root, f"docs/reviews/{ticket['id']}.md")
            lines = text.strip().splitlines()
            if lines[-1] not in ("VERDICT: PASS", "VERDICT: CHANGES"):
                raise Reject("The last line must be 'VERDICT: PASS' or 'VERDICT: CHANGES'")
            found["text"] = None if lines[-1] == "VERDICT: PASS" else text
            report.unlink()

        task = (
            f"Review `git diff {start} HEAD` for {ticket['id']}: {ticket['goal']}. Write "
            f"docs/reviews/{ticket['id']}.md. Change nothing else."
        )
        if not self.attempt_step(
            f"{ticket['id']}-review", "code-review", task, verdict_ok, tries=2, ticket=ticket
        ):
            return None if self.cfg.get("allow_unreviewed") else "The reviewer produced no verdict."
        return found["text"]

    def split(self, ticket, tickets):
        """A ticket that cannot be built is cut into smaller ones, once."""
        tid = ticket["id"]
        if not tid[-1].isdigit():
            return False

        def split_ok(_base, changed):
            gates.only_changed(changed, ["docs/tickets.json"], "The split step")
            new = gates.load_tickets(self.work_root)
            old = [t for t in tickets if t["id"] != tid]
            kept = [t for t in new if not (t["id"].startswith(tid) and t["id"] != tid)]
            strip = [{k: v for k, v in t.items() if k != "depends"} for t in old]
            if [{k: v for k, v in t.items() if k != "depends"} for t in kept] != strip:
                raise Reject(
                    f"Replace only {tid} with {tid}a, {tid}b, ...; keep every other ticket (only 'depends' may change)"
                )
            if len(new) - len(kept) < 2:
                raise Reject("Make at least two smaller tickets")

        task = f"Ticket {tid} failed every attempt. Replace it in docs/tickets.json with smaller tickets {tid}a, {tid}b."
        if not self.attempt_step(f"{tid}-split", "tickets", task, split_ok, tries=2):
            return False
        self.commit(f"aak: split {tid}")
        return True

    def build(self):
        """Build all tickets. Phase-aware, dependency-driven, parallel when enabled.

        The scheduler decides which tickets run together: tickets in the same phase
        with no file conflicts run concurrently in separate worktrees. Tickets with
        dependencies wait for their prerequisites. Dynamic timeouts scale by complexity.

        Before the first build the plan is validated (dependency cycles and
        cross-phase dependencies) and each phase is written to a derived file
        under the state home, so a bad plan is caught before any tokens are spent
        building it.
        """
        max_retries = self.cfg.get("enforcement", {}).get("blocker_retries", 1)
        enforcement = self.cfg.get("enforcement", {})
        parallel_enabled = enforcement.get("parallel", False)

        # Pre-build validation: catch a bad plan before spending tokens on it.
        first_tickets = gates.load_tickets(self.root)
        problems = validate.validate_plan(first_tickets, self.root)
        if problems:
            self.log("Plan validation failed; refusing to build:")
            for p in problems:
                self.log(f"  - {p}")
            self.event("plan_invalid", problems=problems)
            raise SystemExit("docs/tickets.json has plan problems; fix them before building.")
        # Derived per-phase ticket files: one file per phase under the state home.
        for phase, path, count in scheduler.split_phase_files(first_tickets, self.home):
            self.log(f"phase {phase}: wrote {count} tickets to {path}")

        while True:
            # Drain the request inbox and process feedback at each step boundary so
            # neither user requests nor feedback are dropped. Both are deterministic:
            # captured by submit_request()/add_feedback() and processed here.
            self.drain_inbox()
            self.process_feedback()

            tickets = gates.load_tickets(self.root)
            status = self.state["tickets"]
            done = {t for t, s in status.items() if s.get("status") == "done"}

            # Phase-aware scheduling: process one phase at a time.
            phases = scheduler.phase_groups(tickets)
            # Find the first phase with pending (not done, not blocked) tickets.
            current_phase = None
            for phase, phase_tickets in phases:
                pending_in_phase = [
                    t
                    for t in phase_tickets
                    if status.get(t["id"], {}).get("status") not in ("done", "blocked")
                ]
                if pending_in_phase:
                    current_phase = phase
                    break
            if current_phase is None:
                return  # all phases complete

            # Compute the next parallel wave within this phase, bounded by
            # live host capacity (load, memory, I/O pressure).
            phase_tickets = [t for _, pt in phases if _ == current_phase for t in pt]
            probe_data = resources.probe()
            cap = resources.capacity(probe_data)
            wave, wave_groups = scheduler.schedule_wave(phase_tickets, done, self.cfg, capacity=cap)
            if not wave:
                return  # no ready tickets in this phase (all blocked or waiting on deps)
            self.event(
                "resource_capacity",
                capacity=cap,
                load1=probe_data.get("load1"),
                io_pressure=probe_data.get("io_pressure_avg10"),
                mem_available_mb=probe_data.get("mem_available_mb"),
            )

            if parallel_enabled and len(wave) > 1:
                # Parallel execution: run conflict-free tickets concurrently.
                self.log(
                    f"Phase {current_phase}: running {len(wave)} tickets in parallel "
                    f"({len(wave_groups)} conflict-free groups)"
                )
                self.event(
                    "parallel_wave",
                    phase=current_phase,
                    tickets=[t["id"] for t in wave],
                    groups=len(wave_groups),
                )
                if not self._build_wave_parallel(wave, wave_groups, tickets, status, max_retries):
                    # Refused (e.g. dirty worktree): fall back to sequential for this wave.
                    for ticket in wave:
                        self._build_one(ticket, tickets, status, max_retries)
            else:
                # Sequential execution: one ticket at a time.
                ticket = wave[0]
                self._build_one(ticket, tickets, status, max_retries)

            # After the wave, merge completed work back and continue.
            self._merge_wave_results(wave)
            self.state.pop("current", None)
            self.save()

    def _build_wave_parallel(self, wave, wave_groups, tickets, status, max_retries):
        """Run a wave of tickets in parallel, each in its own worktree.

        A dirty main worktree would make `git worktree add` branch from uncommitted
        state and produce inconsistent merges, so the wave is refused when the main
        worktree has uncommitted changes. The caller falls back to sequential.
        """
        if git(self.root, "status", "--porcelain").strip():
            self.log("parallel wave refused: main worktree has uncommitted changes")
            self.event("parallel_refused", reason="dirty_worktree")
            return False
        results = {}

        def build_in_worktree(ticket, group_idx):
            """Build one ticket in an isolated worktree.

            Returns (tid, success), or (tid, None) when the worktree could not be
            created: the caller then builds that ticket sequentially in the main
            worktree. Running the fallback inside the worker thread would race on
            the shared git index and on each other's scope gates.
            """
            tid = ticket["id"]
            worktree = self.project / f".aak-parallel-{tid}"
            branch = f"aak/parallel-{tid}"
            try:
                # Create an isolated worktree for this ticket.
                git(self.project, "worktree", "add", "-q", "-b", branch, str(worktree))
            except RuntimeError:
                git(self.project, "worktree", "prune")
                try:
                    git(self.project, "worktree", "add", "-q", "-f", str(worktree), branch)
                except RuntimeError:
                    self.log(f"{tid}: parallel worktree failed; falling back to sequential")
                    return tid, None

            # Point this thread at the worktree.
            self._local.root = worktree
            try:
                success = self._build_one_sequential(ticket, tickets, status, max_retries)
                return tid, success
            finally:
                self._local.root = None
                # Clean up the worktree. `git worktree remove` has no -q flag, so the
                # previous "-q" made this always raise and the directory was never
                # removed; the leftover .aak-parallel-* dir then leaked into the main
                # worktree's `git add -A` and tripped the audit/split scope gates.
                # The branch is kept: _merge_wave_results merges it afterwards.
                self._remove_worktree(worktree)

        with ThreadPoolExecutor(max_workers=len(wave)) as executor:
            futures = {}
            for group_idx, group in enumerate(wave_groups):
                for ticket in group:
                    futures[executor.submit(build_in_worktree, ticket, group_idx)] = ticket["id"]
            for future in as_completed(futures):
                tid, success = future.result()
                results[tid] = success

        # Sequential fallback for tickets whose worktree failed, one at a time in
        # the main worktree (concurrent fallbacks would race on the git index).
        for ticket in wave:
            tid = ticket["id"]
            if results.get(tid) is None:
                results[tid] = self._build_one_sequential(ticket, tickets, status, max_retries)

        # Record results.
        for tid, success in results.items():
            if success:
                status.setdefault(tid, {}).update(status="done", commit=self.head())
                self.log(f"{tid}: DONE (parallel)")
                self.event("ticket_done", ticket=tid, parallel=True)
        return True

    def _remove_worktree(self, worktree):
        """Remove a parallel worktree directory, retrying and pruning stale entries.

        `git worktree remove` fails when the directory is busy or its metadata is
        stale. Retry once, then prune and fall back to a filesystem removal so the
        directory never leaks into the main worktree's `git add -A`.
        """
        for attempt in range(2):
            with contextlib.suppress(RuntimeError):
                git(self.project, "worktree", "remove", "--force", str(worktree))
                if not worktree.exists():
                    return
            with contextlib.suppress(RuntimeError):
                git(self.project, "worktree", "prune")
            if not worktree.exists():
                return
            if attempt == 0:
                time.sleep(0.2)  # let a just-finished subprocess release the directory
        with contextlib.suppress(OSError):
            shutil.rmtree(worktree, ignore_errors=True)
        with contextlib.suppress(RuntimeError):
            git(self.project, "worktree", "prune")

    def _build_one_sequential(self, ticket, tickets, status, max_retries):
        """Build one ticket with retry/split/spiral logic. Returns True if done."""
        tid = ticket["id"]
        if self.build_ticket(ticket):
            return True
        if self.split(ticket, tickets):
            self.event("ticket_split", ticket=tid)
            return False
        # Dynamic spiral protection.
        spirals = gates.detect_spirals(self.read_events(), threshold=2)
        spiral_hit = any(prefix == tid for prefix, _ in spirals)
        spiral_level = 0
        if spiral_hit:
            for prefix, steps in spirals:
                if prefix == tid:
                    spiral_level = len(steps)
        intervention = gates.spiral_intervention(spiral_level) if spiral_hit else ""
        if intervention:
            self.log(f"{tid}: SPIRAL DETECTED (level {spiral_level}); {intervention[:80]}")
            self.event("spiral_detected", ticket=tid, level=spiral_level, steps=spiral_level)
        # Autonomous continuation: retry with lessons, bounded by blocker_retries.
        retries = status.get(tid, {}).get("retries", 0)
        if retries < max_retries:
            status.setdefault(tid, {})["retries"] = retries + 1
            self.postmortem()
            self.log(f"{tid}: BLOCKED (retry {retries + 1}/{max_retries}); retrying with lessons")
            self.event("ticket_retry", ticket=tid, retry=retries + 1)
            return False
        status.setdefault(tid, {})["status"] = "blocked"
        self.log(f"{tid}: BLOCKED; continuing with independent tickets")
        self.event("ticket_blocked", ticket=tid)
        return False

    def _build_one(self, ticket, tickets, status, max_retries):
        """Sequential path: build one ticket on the main worktree."""
        tid = ticket["id"]
        success = self._build_one_sequential(ticket, tickets, status, max_retries)
        if success:
            status.setdefault(tid, {}).update(status="done", commit=self.head())
            self.log(f"{tid}: DONE")
            self.event("ticket_done", ticket=tid)

    def _merge_wave_results(self, wave):
        """After a parallel wave, merge each completed ticket's branch into the main worktree."""
        for ticket in wave:
            tid = ticket["id"]
            branch = f"aak/parallel-{tid}"
            if self.state["tickets"].get(tid, {}).get("status") == "done":
                try:
                    git(self.root, "merge", "-q", "--no-ff", "-m", f"aak: merge {tid}", branch)
                    self.log(f"{tid}: merged into main worktree")
                except RuntimeError as e:
                    self.log(f"{tid}: merge conflict or failure: {str(e).strip()[:100]}")
                    # Keep the branch; the ticket stays done but work is on the branch.

    # ---------- audit and report ----------
    def audit(self):
        """Whole-project review that may only append tickets, a limited number of times."""
        while self.state["audits"] < self.cfg.get("audit_rounds", 2):
            before = gates.load_tickets(self.root)

            def audit_ok(_base, changed, before=before):
                gates.only_changed(changed, ["docs/tickets.json"], "The audit step")
                if changed and gates.load_tickets(self.root)[: len(before)] != before:
                    raise Reject("Only append new tickets; do not edit existing ones")

            ok = self.attempt_step(
                "audit",
                "audit",
                "Audit the project against docs/spec.md and docs/design.md. "
                "Append tickets for real defects, or change nothing.",
                audit_ok,
                tries=2,
            )
            self.state["audits"] += 1
            added = ok and len(gates.load_tickets(self.root)) > len(before)
            if added:
                self.commit("aak: audit tickets")
            self.save()
            if not added:
                return
            self.build()

    def add_feedback(
        self,
        description,
        category="quality",
        severity="medium",
        ticket=None,
        lesson="",
        system_improvement="",
        metadata=None,
    ):
        """Append one feedback item to docs/feedback.jsonl. Deterministic capture.

        The id is derived from the normalized description, so submitting the
        same feedback twice is idempotent: the second submit returns the
        existing item instead of creating a duplicate.
        """
        if not description or not description.strip():
            raise ValueError("feedback description is required")
        feedback_path = self.root / "docs" / "feedback.jsonl"
        feedback_path.parent.mkdir(parents=True, exist_ok=True)
        normalized = inbox._normalize(description)
        digest = hashlib.sha256(normalized.encode()).hexdigest()[:8]
        feedback_id = f"FB-{digest}"
        # Idempotent: an item with this id already exists.
        if feedback_path.exists():
            for line in feedback_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if item.get("id") == feedback_id:
                    self.log(f"feedback {feedback_id} already captured; skipping duplicate")
                    return item
        item = {
            "id": feedback_id,
            "timestamp": time.time(),
            "ticket": ticket,
            "category": category,
            "severity": severity,
            "description": description.strip(),
            "resolution": "",
            "lesson": lesson,
            "system_improvement": system_improvement,
        }
        if metadata:
            item["metadata"] = metadata
        with self._lock, feedback_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(item) + "\n")
        self.event("feedback_submitted", feedback_id=feedback_id, category=category)
        self.log(f"feedback captured: {feedback_id} ({description.strip()[:60]}...)")
        return item

    def get_feedback(self, unresolved_only=True):
        """Return feedback items from docs/feedback.jsonl. Malformed lines are skipped."""
        feedback_path = self.root / "docs" / "feedback.jsonl"
        if not feedback_path.exists():
            return []
        items = []
        for line in feedback_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(item, dict):
                continue
            if unresolved_only and item.get("resolution"):
                continue
            items.append(item)
        return items

    def process_feedback(self):
        """Process user feedback from docs/feedback.jsonl and create tickets.

        Each unprocessed feedback item becomes a ticket that will be built
        in the next build cycle. This closes the feedback loop: user feedback
        is deterministically captured, converted to work, and tracked.
        """
        feedback_path = self.root / "docs" / "feedback.jsonl"
        if not feedback_path.exists():
            self.log("No feedback file found; skipping feedback processing")
            return

        try:
            feedback_lines = feedback_path.read_text(encoding="utf-8").splitlines()
            feedback_items = [json.loads(line) for line in feedback_lines if line.strip()]
        except (json.JSONDecodeError, OSError) as e:
            self.log(f"Could not parse feedback file: {e}")
            return

        if not feedback_items:
            self.log("Feedback file is empty; nothing to process")
            return

        unprocessed = [item for item in feedback_items if not item.get("resolution")]
        if not unprocessed:
            self.log("All feedback items already processed")
            return

        self.log(f"Processing {len(unprocessed)} unprocessed feedback items")

        # Load existing tickets to determine the next ID.
        # Try validated load first; fall back to raw JSON if validation fails
        # (we must not lose existing tickets even if they don't pass validation).
        tickets_path = self.root / "docs" / "tickets.json"
        try:
            existing_tickets = gates.load_tickets(self.root)
        except Exception:
            try:
                existing_tickets = json.loads(tickets_path.read_text(encoding="utf-8"))
                if not isinstance(existing_tickets, list):
                    existing_tickets = []
            except (json.JSONDecodeError, OSError):
                existing_tickets = []

        # Find the highest existing ticket number.
        max_num = 0
        for t in existing_tickets:
            if not isinstance(t, dict):
                continue
            tid = t.get("id", "")
            if tid.startswith("T-"):
                try:
                    num = int(tid[2:].rstrip("abcdefghijklmnopqrstuvwxyz"))
                    max_num = max(max_num, num)
                except ValueError:
                    continue

        created_tickets = []
        needs_scope = []
        for item in unprocessed:
            category = item.get("category", "unknown")
            description = item.get("description", "")
            if not description:
                continue

            meta = item.get("metadata") or {}
            files = meta.get("files") or []
            tests = meta.get("tests") or []
            if not files or not tests:
                # No real scope: leave unresolved, surface it, never fabricate scope.
                needs_scope.append(item.get("id", "unknown"))
                self.log(
                    f"feedback {item.get('id', '?')} stays unresolved: no scope "
                    "(metadata.files + metadata.tests required to become a ticket)"
                )
                self.event("feedback_needs_scope", feedback_id=item.get("id"))
                continue

            max_num += 1
            ticket_id = f"T-{max_num:03d}"
            # Create a ticket from the feedback with the scope it carries.
            ticket = {
                "id": ticket_id,
                "title": f"Feedback [{category}]: {description[:50]}",
                "goal": description,
                "requirements": [description],
                "files": files,
                "tests": tests,
                "test_cmd": meta.get("test_cmd", "pytest"),
                "depends": [],
                "source_feedback": item.get("id", "unknown"),
                "category": category,
            }
            existing_tickets.append(ticket)
            created_tickets.append(ticket_id)
            # Mark the feedback as resolved.
            item["resolution"] = f"converted to ticket {ticket_id}"
            item["resolved_at"] = time.time()
            self.event(
                "feedback_converted_to_ticket", feedback_id=item.get("id"), ticket_id=ticket_id
            )

        if needs_scope:
            self.event("feedback_partial", converted=created_tickets, needs_scope=needs_scope)

        # Write the updated tickets back.
        if created_tickets:
            tickets_path = self.root / "docs" / "tickets.json"
            tickets_path.parent.mkdir(parents=True, exist_ok=True)
            tickets_path.write_text(json.dumps(existing_tickets, indent=2) + "\n", encoding="utf-8")
            self.log(
                f"feedback processed: created {len(created_tickets)} tickets: {', '.join(created_tickets)}"
            )
            self.event("feedback_processed", tickets=created_tickets)

        # Write the updated feedback file (with resolutions).
        feedback_path.write_text(
            "\n".join(json.dumps(item) for item in feedback_items) + "\n", encoding="utf-8"
        )

        self.log("Feedback processing complete")

    def reflect(self):
        """Analyze the run's events to extract lessons."""
        self.log("Running reflection analysis")

        # Load events
        events = self.read_events()
        if not events:
            self.log("No events found; skipping reflection")
            return

        # Analyze patterns
        analysis = gates.postmortem_analysis(events)

        # Write reflections to the project (not the worktree)
        reflections_path = self.project / "docs" / "reflections.jsonl"
        reflections = []

        # Reflection 1: Most-rejected step category
        if analysis["top_category"]:
            reflections.append(
                {
                    "timestamp": time.time(),
                    "run_id": str(self.head())[:8],
                    "category": analysis["top_category"],
                    "root_cause": f"Step category '{analysis['top_category']}' was rejected {analysis['total_rejections']} times",
                    "prevention": f"Review and improve the skill or gate for '{analysis['top_category']}' rejections",
                    "system_change": f"Update skills or gates related to '{analysis['top_category']}'",
                }
            )

        # Reflection 2: Hotspots
        for name, count in analysis["hotspots"][:3]:
            reflections.append(
                {
                    "timestamp": time.time(),
                    "run_id": str(self.head())[:8],
                    "category": "hotspot",
                    "root_cause": f"{name} was rejected {count} times",
                    "prevention": f"Investigate why {name} keeps failing",
                    "system_change": f"Review {name} for improvements",
                }
            )

        # Write reflections
        if reflections:
            with reflections_path.open("w", encoding="utf-8") as f:
                for r in reflections:
                    f.write(json.dumps(r) + "\n")
            self.log(f"Wrote {len(reflections)} reflections to {reflections_path}")
        else:
            self.log("No reflections generated")

    def merge_back(self):
        """Fast-forward the finished work into the checkout's branch; never force, never merge dirty."""
        branch = self.cfg.get("worktree", {}).get("branch", "aak/work")
        try:
            git(self.project, "merge", "--ff-only", branch)
        except RuntimeError as e:
            self.log(f"work kept on branch {branch} in {self.root}: {str(e).strip()}")
            return
        self.log(
            f"work fast-forwarded into {git(self.project, 'rev-parse', '--abbrev-ref', 'HEAD').strip()}"
        )

    def report(self):
        """Written by code from what the driver observed. The model never writes status."""
        tickets = gates.load_tickets(self.root)
        status = self.state["tickets"]
        try:
            config = gates.load_gates(self.root)
            gates.run_gates(self.root, config)
            gates.canaries(self.root, config)
            gates.visual_oracle(self.root)
            self.locked_ok()
            final = "PASS"
        except Reject as e:
            final = "FAIL\n\n```\n" + str(e)[-3000:] + "\n```"
        git(self.root, "checkout", "-q", "--", ".")
        rows = [
            f"| {t['id']} | {t['title']} | {', '.join(t['requirements'])} | "
            f"{status.get(t['id'], {}).get('status', 'not started')} |"
            for t in tickets
        ]
        unmet = [
            r
            for r in gates.requirement_ids(self.root)
            if any(
                r in t["requirements"] and status.get(t["id"], {}).get("status") != "done"
                for t in tickets
            )
        ]
        opened = [f"- {k}: {v['open_review']!r}" for k, v in status.items() if v.get("open_review")]
        # Decisions and scans the driver recorded (Aegis, OpenCodifier).
        decisions = self.state.get("decisions", {})
        decision_lines = [f"- {tid}: {json.dumps(v)}" for tid, v in decisions.items()]
        # Amortyx token-optimization diagnostic (advisory; degrades gracefully).
        amortyx = gates.amortyx_audit_summary(self.root)
        amortyx_lines = []
        if amortyx:
            amortyx_lines.append(
                f"- Token sinks audited over 7d: {amortyx.get('total_requests', 0)} requests, "
                f"{amortyx.get('total_baseline_input_tokens', 0)} baseline input tokens, "
                f"{amortyx.get('total_input_tokens_saved', 0)} saved by routing."
            )
            amortyx_lines.extend(
                f"  - {s['model']}: {s['saved']} tokens saved over {s['requests']} requests"
                for s in amortyx.get("top_sinks", [])
            )
        # Post-mortem: deterministic analysis of this run's events.
        analysis = gates.postmortem_analysis(self.read_events())
        pm_lines = [
            f"- Total rejections: {analysis['total_rejections']}",
            f"- Top failure category: {analysis['top_category'] or 'none'}",
            (
                f"- Tickets done: {len(analysis['tickets']['done'])}, blocked: {len(analysis['tickets']['blocked'])}, "
                f"split: {len(analysis['tickets']['split'])}"
            ),
            f"- Completion score: {analysis['completion_score']}, scope score: {analysis['scope_score']}",
        ]
        for name, count in analysis["hotspots"][:5]:
            pm_lines.append(f"- Hotspot: {name} rejected {count} times")
        triage_counts = gates.triage_summary(self.read_events())
        if triage_counts:
            pm_lines.append(
                "- Triage diagnoses: "
                + ", ".join(f"{k} x{v}" for k, v in sorted(triage_counts.items()))
            )
        # Triage fix-effectiveness: did the suggested fixes actually work?
        effectiveness = gates.triage_effectiveness(self.read_events())
        if effectiveness:
            parts = []
            for ft, stats in sorted(effectiveness.items()):
                if stats["diagnosed"]:
                    parts.append(
                        f"{ft}: {stats['resolved']}/{stats['diagnosed']} resolved"
                        + (f", {stats['ineffective']} ineffective" if stats["ineffective"] else "")
                    )
            if parts:
                pm_lines.append("- Triage fix effectiveness: " + "; ".join(parts))
        # Cache observability: how much repeated work the content-digest cache saved.
        cache_stats = cache.stats()
        if cache_stats["hits"] or cache_stats["misses"]:
            h, m = cache_stats["hits"], cache_stats["misses"]
            cache_line = (
                f"- Cache: {h} hit{'' if h == 1 else 's'}, {m} miss{'' if m == 1 else 'es'} "
                f"(Aegis scans, OpenCodifier decisions)"
            )
            pm_lines.append(cache_line)
            self.log(cache_line[2:])  # also to the run log, not just REPORT.md
        # Partial-delivery detection: tickets that named multiple files but only touched some.
        if analysis["partial_deliveries"]:
            pm_lines.append(f"- Partial deliveries detected: {len(analysis['partial_deliveries'])}")
            pm_lines.extend(
                f"  - {pd['ticket']}: missing {pd['missing']}"
                for pd in analysis["partial_deliveries"][:5]
            )
        text = [
            "# AAK report",
            "",
            f"Commit checked: `{self.head()}`",
            f"All gates and canaries: {final}",
            "",
            "| Ticket | Title | Requirements | Status |",
            "|---|---|---|---|",
            *rows,
            "",
            f"Requirements with unfinished tickets: {', '.join(unmet) or 'none'}",
            "",
            "## Open review findings",
            *(opened or ["none"]),
            "",
            "## Driver decisions and scans",
            *(decision_lines or ["none"]),
            "",
            "## Token optimization (Amortyx)",
            *(amortyx_lines or ["Amortyx not available; routing optimization not measured."]),
            "",
            "## Post-mortem (deterministic, from observed events)",
            *pm_lines,
            "",
            "## Not established by this report",
            (
                "- The same model wrote the tests and the code, in separate sessions. Passing tests do not prove a "
                "requirement is met."
            ),
            (
                "- Looks, usability, performance and security were not verified unless a gate "
                "above checks them."
            ),
            "- Read docs/intake.md 'Assumptions' for decisions nobody confirmed.",
        ]
        (self.root / "REPORT.md").write_text("\n".join(text) + "\n", encoding="utf-8")
        self.commit("aak: report")
        if final == "PASS":
            self.merge_back()
            # Post-build GitHub automation: push, PR, cleanup. Safe by construction.
            try:
                actions = github.post_build_github(self.root, self)
                for a in actions:
                    self.log(f"github: {a}")
            except Exception as e:
                self.log(f"github: post-build automation failed: {e}")
        self.log("Report written to REPORT.md")
        return final == "PASS" and not unmet and not opened

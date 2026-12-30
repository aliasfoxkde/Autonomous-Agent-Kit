"""The state machine. The driver decides what happens next; the model only does one step."""
import json
import shutil
import subprocess
import time

import tomllib

from . import gates
from .core import Reject, digest, git, matches, read_json, sh, state_dir, write_json

ALWAYS_PROTECTED = ["aak/**", "aak.py", "selftest.py", "aak.toml", "skills/**", "personas/**", "AGENTS.md", "REPORT.md"]


class Engine:
    def __init__(self, root):
        self.project = root.resolve()  # the checkout the human sees; the build may run in a worktree of it
        self.root = self.project
        self.cfg = tomllib.loads((self.project / "aak.toml").read_text(encoding="utf-8"))
        self.home = state_dir(self.project)
        self.state = read_json(self.home / "state.json", {"done": [], "locked": {}, "tickets": {}, "audits": 0})

    # ---------- bookkeeping ----------
    def save(self):
        write_json(self.home / "state.json", self.state)

    def log(self, message):
        line = f"{time.strftime('%H:%M:%S')} {message}"
        print(line, flush=True)
        with (self.home / "aak.log").open("a", encoding="utf-8") as f:
            f.write(line + "\n")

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
        return git(self.root, "rev-parse", "HEAD").strip()

    def reset(self, commit):
        git(self.root, "reset", "-q", "--hard", commit)
        git(self.root, "clean", "-qfd")

    def changed(self, base):
        git(self.root, "add", "-A")
        out = git(self.root, "diff", "--cached", "--name-only", "--no-renames", "-z", base)
        return [f for f in out.split("\0") if f]

    def commit(self, message):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--allow-empty", "-m", message)

    def protected_snapshot(self):
        files = git(self.root, "ls-files", "-z").split("\0")
        patterns = ALWAYS_PROTECTED + self.state.get("protected", [])
        names = {f for f in files if f and matches(f, patterns)} | set(self.state["locked"])
        return {f: digest(self.root / f) for f in names}

    # ---------- one agent call ----------
    def prompt(self, skill, task, failure):
        parts = [(self.root / "AGENTS.md").read_text(encoding="utf-8")]
        for name in ("standards", skill):
            parts.append((self.root / "skills" / name / "SKILL.md").read_text(encoding="utf-8"))
        persona = self.cfg["agent"].get("persona")
        if persona:
            path = self.root / "personas" / f"{persona}.md"
            if not path.is_file():
                available = ", ".join(sorted(p.stem for p in (self.root / "personas").glob("*.md")))
                raise SystemExit(f"persona '{persona}' not found in personas/ (available: {available})")
            parts.append(path.read_text(encoding="utf-8"))
        tools = self.root / "docs" / "tools.md"
        if tools.exists():
            parts.append(tools.read_text(encoding="utf-8"))
        parts.append("# YOUR STEP\n" + task)
        if failure:
            parts.append("# THE PREVIOUS ATTEMPT WAS REJECTED AND UNDONE\n" + failure[-6000:]
                         + "\nFix the cause. Do not repeat the same approach.")
        return "\n\n".join(parts)

    def call_agent(self, text, interactive=False):
        prompt_file = self.home / "prompt.md"
        prompt_file.write_text(text, encoding="utf-8")
        agent = self.cfg["agent"]
        cmd = agent["interactive_cmd" if interactive else "cmd"]
        if not cmd:
            raise SystemExit("Set [agent] cmd and interactive_cmd in aak.toml first (see README.md).")
        if interactive and not any(k in a for a in cmd for k in ("{prompt}", "{prompt_file}", "{short}")):
            raise SystemExit("interactive_cmd needs a {prompt}, {prompt_file} or {short} placeholder.")
        short = f"Read the file {prompt_file} and do exactly what it says."
        argv = [a.replace("{prompt_file}", str(prompt_file)).replace("{prompt}", text).replace("{short}", short)
                for a in cmd]
        piped = not interactive and argv == cmd
        payload = json.dumps({"message": text}) + "\n" if agent.get("json_pipe") else text
        argv[0] = shutil.which(argv[0]) or argv[0]  # finds .cmd shims on Windows
        try:
            subprocess.run(argv, cwd=self.root, timeout=None if interactive else agent.get("timeout_seconds", 3600),
                           input=payload if piped else None, text=True, encoding="utf-8",
                           stdin=None if interactive or piped else subprocess.DEVNULL)
        except subprocess.TimeoutExpired as err:
            raise Reject("The agent ran out of time. Do less per step.") from err
        except FileNotFoundError as err:
            raise SystemExit(f"Agent command not found: {argv[0]}") from err

    def attempt_step(self, name, skill, task, check, interactive=False, tries=None):
        """Run a step until its gate passes. Returns False if every attempt is rejected."""
        base, failure = self.head(), ""
        limit = tries or self.cfg.get("attempts", 4)
        for n in range(1, limit + 1):
            self.log(f"{name}: attempt {n}/{limit}")
            before = self.protected_snapshot()
            try:
                use = "diagnose" if failure and n == limit and skill == "implement" else skill
                self.call_agent(self.prompt(use, task, failure), interactive)
                if self.head() != base:
                    git(self.root, "reset", "-q", "--soft", base)
                after = {f: digest(self.root / f) for f in before}
                touched = sorted(f for f in before if before[f] != after[f])
                if touched:
                    raise Reject(f"Protected or locked files changed: {touched}")
                changed = self.changed(base)
                new_protected = [f for f in changed if matches(f, ALWAYS_PROTECTED)]
                if new_protected:
                    raise Reject(f"Files added in protected places: {new_protected}")
                gates.claims(self.root, base)
                check(base, changed)
                return True
            except Reject as e:
                failure = str(e)
                self.log(f"{name}: rejected: {failure.splitlines()[0]}")
                (self.home / f"{name}-{n}.log").write_text(failure, encoding="utf-8")
                if interactive:  # keep the human's answers; the next session repairs the file
                    git(self.root, "reset", "-q")
                else:
                    self.reset(base)
        return False

    # ---------- planning stages ----------
    def stage(self, name, skill, task, check, **kw):
        if name in self.state["done"]:
            return
        if not self.attempt_step(name, skill, task, check, **kw):
            raise SystemExit(f"Planning stage '{name}' failed every attempt. See logs in {self.home}. "
                             "Nothing later can be built on it.")
        self.commit(f"aak: {name}")
        self.state["done"].append(name)
        self.save()

    def docs_stage(self, name, skill, task, rel, check, **kw):
        def gate(_base, changed):
            gates.only_changed(changed, rel, f"The {name} step")
            check(self.root)
        self.stage(name, skill, task, gate, **kw)

    def grill(self, assume):
        docs = ["docs/intake.md", "docs/glossary.md", "docs/adr/**"]
        if assume:
            task = ("No human is available. Read docs/idea.md and write docs/intake.md. Take the conservative, "
                    "reversible choice for each gap and list every one under '## Assumptions'.")
            self.docs_stage("grill", "grill", task, docs, gates.intake)
        else:
            task = ("Read docs/idea.md, then interview the human as the skill says. Write docs/intake.md as answers "
                    "arrive. Finish only when the human confirms; then exit.")
            self.docs_stage("grill", "grill", task, docs, gates.intake, interactive=True, tries=2)

    def plan(self):
        self.docs_stage("research", "research", "Read docs/intake.md. Write docs/research.md. If the intake names "
                        "reference software you may inspect, follow skills/reverse-engineer/SKILL.md.",
                        ["docs/research.md", "docs/evidence/**"], gates.research)
        self.docs_stage("spec", "spec", "Write docs/spec.md from docs/intake.md and docs/research.md.",
                        ["docs/spec.md", "docs/glossary.md"], gates.requirement_ids)

        def design_ok(root):
            gates.sections(root, "docs/design.md", gates.DESIGN)

        self.docs_stage("design", "codebase-design", "Write docs/design.md for every requirement in docs/spec.md.",
                        ["docs/design.md", "docs/adr/**", "docs/glossary.md"], design_ok)

        def scaffold_ok(_base, _changed):
            config = gates.load_gates(self.root)
            gates.run_gates(self.root, config)
            gates.canaries(self.root, config)

        self.stage("scaffold", "scaffold", "Create the project skeleton in docs/design.md and aak.gates.toml. "
                   "Every gate must pass now and must fail on its canary.", scaffold_ok)
        config = gates.load_gates(self.root)
        self.state["protected"] = ["aak.gates.toml", ".gitignore", *config.get("protected", [])]
        self.save()

        def tickets_ok(root):
            gates.load_tickets(root)

        self.docs_stage("tickets", "tickets", "Write docs/tickets.json covering every requirement in docs/spec.md.",
                        ["docs/tickets.json"], tickets_ok)

        if self.cfg.get("planning", {}).get("escalate", True):
            def escalate_ok(root):
                gates.escalations(root)

            self.docs_stage("escalate", "be-delusional",
                            "Read docs/tickets.json and skills/be-delusional/SKILL.md. For each ticket, write "
                            "docs/escalations.json: an order-of-magnitude escalation of the goal with a concrete "
                            "target, a hard invariant and a proof bar. Change nothing else.",
                            ["docs/escalations.json"], escalate_ok)

    # ---------- building ----------
    def locked_ok(self):
        stale = [f for f, h in self.state["locked"].items() if digest(self.root / f) != h]
        if stale:
            raise Reject(f"Locked tests changed: {stale}")

    def escalated(self, tid):
        """The delusional escalation for a ticket, if the escalate stage produced one."""
        path = self.root / "docs" / "escalations.json"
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
        current = self.state.get("current") or {}
        if current.get("id") == tid:  # interrupted mid-ticket: start it again from clean
            self.reset(current["start"])
        start = self.head()
        self.state["current"] = {"id": tid, "start": start}
        self.save()
        config = gates.load_gates(self.root)
        brief = "\n".join(f"{k}: {ticket[k]}" for k in ("id", "title", "goal", "requirements", "files", "tests", "test_cmd"))
        esc = self.escalated(tid)
        if esc:
            brief += (f"\nescalated_target: {esc['target']}\ninvariant: {esc['invariant']}\n"
                      f"proof: {esc['proof']}")

        def red(base, changed):
            gates.only_changed(changed, ticket["tests"], "The test step")
            if not changed:
                raise Reject("No test file was written")
            gates.hygiene(self.root, base)
            code, out = sh(ticket["test_cmd"], self.root)
            if code == 0:
                raise Reject("The new tests pass before any implementation, so they prove nothing:\n" + out[-2000:])

        if not self.attempt_step(f"{tid}-test", "tdd", "Write ONLY the failing tests.\n" + brief, red):
            return False
        self.commit(f"{tid}: failing tests")
        tests = self.changed(start)

        def green(base, changed):
            gates.only_changed(changed, ticket["files"], "The implement step")
            gates.hygiene(self.root, base)
            for _ in range(2):  # twice: a result that changes between runs is a defect
                code, out = sh(ticket["test_cmd"], self.root)
                if code:
                    raise Reject(f"{ticket['test_cmd']} failed:\n{out[-4000:]}")
            gates.run_gates(self.root, config)
            self.locked_ok()
            if self.changed(base) != changed:
                raise Reject("Running the gates changed tracked or new files; add build output to .gitignore")

        for round_no in range(1, self.cfg.get("review_rounds", 2) + 1):
            extra = ""
            verdict = self.home / f"{tid}-review.txt"
            if round_no > 1:
                extra = "\nFix these review findings:\n" + verdict.read_text(encoding="utf-8")
            if not self.attempt_step(f"{tid}-impl", "implement", "Make the locked tests pass.\n" + brief + extra, green):
                self.reset(start)
                return False
            self.commit(f"{tid}: implementation {round_no}")
            findings = self.review(ticket, start)
            if findings is None:
                break
            verdict.write_text(findings, encoding="utf-8")
        else:
            self.log(f"{tid}: review findings remain open")
            self.state["tickets"].setdefault(tid, {})["open_review"] = findings[:2000]
        git(self.root, "reset", "-q", "--soft", start)
        self.commit(f"{tid}: {ticket['title']}")
        self.state["locked"].update({f: digest(self.root / f) for f in tests if (self.root / f).exists()})
        return True

    def review(self, ticket, start):
        """A separate session reads the diff. Returns findings text, or None when it passes."""
        report = self.root / "docs" / "reviews" / f"{ticket['id']}.md"
        found = {}

        def verdict_ok(_base, changed):
            gates.only_changed(changed, [f"docs/reviews/{ticket['id']}.md"], "The review step")
            text = gates.text_of(self.root, f"docs/reviews/{ticket['id']}.md")
            lines = text.strip().splitlines()
            if lines[-1] not in ("VERDICT: PASS", "VERDICT: CHANGES"):
                raise Reject("The last line must be 'VERDICT: PASS' or 'VERDICT: CHANGES'")
            found["text"] = None if lines[-1] == "VERDICT: PASS" else text
            report.unlink()

        task = (f"Review `git diff {start} HEAD` for {ticket['id']}: {ticket['goal']}. Write "
                f"docs/reviews/{ticket['id']}.md. Change nothing else.")
        if not self.attempt_step(f"{ticket['id']}-review", "code-review", task, verdict_ok, tries=2):
            return None if self.cfg.get("allow_unreviewed") else "The reviewer produced no verdict."
        return found["text"]

    def split(self, ticket, tickets):
        """A ticket that cannot be built is cut into smaller ones, once."""
        tid = ticket["id"]
        if not tid[-1].isdigit():
            return False

        def split_ok(_base, changed):
            gates.only_changed(changed, ["docs/tickets.json"], "The split step")
            new = gates.load_tickets(self.root)
            old = [t for t in tickets if t["id"] != tid]
            kept = [t for t in new if not (t["id"].startswith(tid) and t["id"] != tid)]
            strip = [{k: v for k, v in t.items() if k != "depends"} for t in old]
            if [{k: v for k, v in t.items() if k != "depends"} for t in kept] != strip:
                raise Reject(f"Replace only {tid} with {tid}a, {tid}b, ...; keep every other ticket (only 'depends' may change)")
            if len(new) - len(kept) < 2:
                raise Reject("Make at least two smaller tickets")

        task = f"Ticket {tid} failed every attempt. Replace it in docs/tickets.json with smaller tickets {tid}a, {tid}b."
        if not self.attempt_step(f"{tid}-split", "tickets", task, split_ok, tries=2):
            return False
        self.commit(f"aak: split {tid}")
        return True

    def build(self):
        while True:
            tickets = gates.load_tickets(self.root)
            status = self.state["tickets"]
            done = {t for t, s in status.items() if s.get("status") == "done"}
            todo = [t for t in tickets if status.get(t["id"], {}).get("status") not in ("done", "blocked")
                    and set(t["depends"]) <= done]
            todo.sort(key=lambda t: (t.get("phase", 0), t.get("priority", "P2"), t["id"]))
            if not todo:
                return
            ticket = todo[0]
            tid = ticket["id"]
            if self.build_ticket(ticket):
                status.setdefault(tid, {}).update(status="done", commit=self.head())
                self.log(f"{tid}: DONE")
            elif not self.split(ticket, tickets):
                status.setdefault(tid, {})["status"] = "blocked"
                self.log(f"{tid}: BLOCKED; continuing with independent tickets")
            self.state.pop("current", None)
            self.save()

    # ---------- audit and report ----------
    def audit(self):
        """Whole-project review that may only append tickets, a limited number of times."""
        while self.state["audits"] < self.cfg.get("audit_rounds", 2):
            before = gates.load_tickets(self.root)

            def audit_ok(_base, changed, before=before):
                gates.only_changed(changed, ["docs/tickets.json"], "The audit step")
                if changed and gates.load_tickets(self.root)[:len(before)] != before:
                    raise Reject("Only append new tickets; do not edit existing ones")

            ok = self.attempt_step("audit", "audit", "Audit the project against docs/spec.md and docs/design.md. "
                                   "Append tickets for real defects, or change nothing.", audit_ok, tries=2)
            self.state["audits"] += 1
            added = ok and len(gates.load_tickets(self.root)) > len(before)
            if added:
                self.commit("aak: audit tickets")
            self.save()
            if not added:
                return
            self.build()

    def merge_back(self):
        """Fast-forward the finished work into the checkout's branch; never force, never merge dirty."""
        branch = self.cfg.get("worktree", {}).get("branch", "aak/work")
        try:
            git(self.project, "merge", "--ff-only", branch)
        except RuntimeError as e:
            self.log(f"work kept on branch {branch} in {self.root}: {str(e).strip()}")
            return
        self.log(f"work fast-forwarded into {git(self.project, 'rev-parse', '--abbrev-ref', 'HEAD').strip()}")

    def report(self):
        """Written by code from what the driver observed. The model never writes status."""
        tickets = gates.load_tickets(self.root)
        status = self.state["tickets"]
        try:
            config = gates.load_gates(self.root)
            gates.run_gates(self.root, config)
            gates.canaries(self.root, config)
            self.locked_ok()
            final = "PASS"
        except Reject as e:
            final = "FAIL\n\n```\n" + str(e)[-3000:] + "\n```"
        git(self.root, "checkout", "-q", "--", ".")
        rows = [f"| {t['id']} | {t['title']} | {', '.join(t['requirements'])} | "
                f"{status.get(t['id'], {}).get('status', 'not started')} |" for t in tickets]
        unmet = [r for r in gates.requirement_ids(self.root)
                 if any(r in t["requirements"] and status.get(t["id"], {}).get("status") != "done" for t in tickets)]
        opened = [f"- {k}: {v['open_review']!r}" for k, v in status.items() if v.get("open_review")]
        text = ["# AAK report", "", f"Commit checked: `{self.head()}`", f"All gates and canaries: {final}", "",
                "| Ticket | Title | Requirements | Status |", "|---|---|---|---|", *rows, "",
                f"Requirements with unfinished tickets: {', '.join(unmet) or 'none'}", "",
                "## Open review findings", *(opened or ["none"]), "", "## Not established by this report",
                "- The same model wrote the tests and the code, in separate sessions. Passing tests do not prove a "
                "requirement is met.", "- Looks, usability, performance and security were not verified unless a gate "
                "above checks them.", "- Read docs/intake.md 'Assumptions' for decisions nobody confirmed."]
        (self.root / "REPORT.md").write_text("\n".join(text) + "\n", encoding="utf-8")
        self.commit("aak: report")
        if final == "PASS":
            self.merge_back()
        self.log("Report written to REPORT.md")
        return final == "PASS" and not unmet and not opened

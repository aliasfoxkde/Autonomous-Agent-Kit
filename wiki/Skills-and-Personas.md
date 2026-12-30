# Skills and Personas

## Skills

Skills are markdown files in `skills/*/SKILL.md` that guide the agent through specific tasks. Each skill has:
- A contract (what the agent must do)
- Steps (what to do in order)
- Examples (what good looks like)

### Core skills

- **grill**: Autonomous intake — close every gap, record assumptions (interview is opt-in)
- **research**: Investigate the problem space, find existing solutions
- **spec**: Write the specification (what, not how)
- **codebase-design**: Create the design (how)
- **scaffold**: Set up the project structure
- **tickets**: Generate atomic tickets (≤16 points, ≤2 files, ≤2 requirements)
- **think**: Analyze before coding (understanding, approach, risks, test strategy, done when)
- **tdd**: Write failing tests first
- **implement**: Write the code
- **code-review**: Review the implementation
- **audit**: Final quality check
- **standards**: Code quality rules applied to every step

### Improvement skills

- **diagnose**: Find the root cause after repeated failure
- **hill-climb**: Improve one measurable thing at a time, keep gains, revert losses
- **loop-engineering**: Design repeatable loops with stop conditions and budgets
- **audit-feedback**: Process user feedback after audit; fix project, extract lessons
- **reflect**: Analyze run events and write reflections
- **system-refine**: Propose and validate system improvements from feedback patterns

### Specialized skills

- **be-delusional**: Push goals by an order of magnitude (metric leap, radical subtraction, total systematization, exhaustive proof)
- **browser**: Web automation with lightpanda
- **browser-test**: End-to-end browser validation with Playwright
- **vision**: OCR and image analysis
- **model3d**: 3D model generation with sculta (B-rep CAD)
- **blender**: 3D modeling, animation, and rendering with bpy
- **godot**: Headless game testing and scene validation
- **stack-selection**: Deterministic stack decision table
- **sandbox**: Sandboxed command execution with bwrap
- **reverse-engineer**: Learn how existing software behaves, only where permitted
- **pr-workflow**: Drive pull requests to merge with proof
- **redteam**: Adversarial harness for testing gates

## Personas

Personas inject domain-specific guidance into every prompt. They shape how the agent thinks about the problem.

### Built-in personas

- **backend**: API design, database schema, server-side logic, performance
- **frontend**: UI components, state management, accessibility, responsiveness
- **data**: ETL pipelines, data quality, analytics, visualization
- **security**: Authentication, authorization, cryptography, vulnerability scanning
- **python**: ML, data science, prototyping, automation
- **rust**: Performance-critical binaries, systems, WASM
- **web**: Frontend (CSR/SSR), backend APIs, deployment

### Custom personas

Create `personas/your-persona.md`:

```markdown
# Your Persona

You are an expert in [domain]. When building:
- [guidance 1]
- [guidance 2]
- [guidance 3]
```

Set in `aak.toml`:
```toml
[agent]
persona = "your-persona"
```

## Installing skills

```bash
aak install
```

This copies `skills/` and `personas/` to `~/.agents/` for your agent to read.

---

[← Tickets and Escalation](Tickets-and-Escalation) · [Home](Home) · [Stack Selection →](Stack-Selection)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*

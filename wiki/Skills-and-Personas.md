# Skills and Personas

## Skills

Skills are markdown files in `skills/*/SKILL.md` that guide the agent through specific tasks. Each skill has:
- A contract (what the agent must do)
- Steps (what to do in order)
- Examples (what good looks like)

### Core skills

- **grill**: Interview the user to understand the goal
- **research**: Investigate the problem space, find existing solutions
- **spec**: Write the specification (what, not how)
- **design**: Create the design (how)
- **scaffold**: Set up the project structure
- **tickets**: Generate atomic tickets (≤16 points, ≤2 files, ≤2 requirements)
- **think**: Analyze before coding (understanding, approach, risks, test strategy, done when)
- **tdd**: Write failing tests first
- **implement**: Write the code
- **code-review**: Review the implementation
- **audit**: Final quality check

### Specialized skills

- **be-delusional**: Push goals by an order of magnitude (metric leap, radical subtraction, total systematization, exhaustive proof)
- **browser**: Web automation with lightpanda
- **vision**: OCR and image analysis
- **model3d**: 3D model generation
- **sandbox**: Sandboxed command execution with bwrap
- **redteam**: Adversarial harness for testing gates

## Personas

Personas inject domain-specific guidance into every prompt. They shape how the agent thinks about the problem.

### Built-in personas

- **backend**: API design, database schema, server-side logic, performance
- **frontend**: UI components, state management, accessibility, responsiveness
- **data**: ETL pipelines, data quality, analytics, visualization
- **security**: Authentication, authorization, cryptography, vulnerability scanning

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

## Next steps

- [Learning System](Learning-System)
- [Custom Skills](Custom-Skills)

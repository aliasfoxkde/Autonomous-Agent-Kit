# Custom Skills

## Creating a skill

Skills are markdown files in `skills/your-skill/SKILL.md`.

### Structure

```markdown
# Skill Name

## Contract

What the agent must do. Be specific and measurable.

## Steps

1. First step
2. Second step
3. Third step

## Examples

### Good example

```python
# Code that demonstrates the skill
```

### Bad example

```python
# Code that violates the skill
```
```

### Example: custom-skill/SKILL.md

```markdown
# Performance Optimization

## Contract

Identify and fix performance bottlenecks. Every optimization must:
- Have a measurable before/after benchmark
- Not break existing tests
- Document the improvement in comments

## Steps

1. Profile the code to find bottlenecks
2. Write a benchmark that measures the bottleneck
3. Optimize the code
4. Verify the benchmark shows improvement
5. Run all tests to ensure no regression

## Examples

### Good example

```python
# Before: O(n²)
def find_duplicates(items):
    result = []
    for i in items:
        for j in items:
            if i == j and i not in result:
                result.append(i)
    return result

# After: O(n)
def find_duplicates(items):
    seen = set()
    result = []
    for item in items:
        if item in seen and item not in result:
            result.append(item)
        seen.add(item)
    return result
```

### Bad example

```python
# Optimized without benchmark
def find_duplicates(items):
    return list(set(items))  # Might change order, breaks tests
```
```

## Installing custom skills

```bash
aak install
```

This copies all skills (including custom ones) to `~/.agents/`.

## Skill best practices

1. **Be specific**: vague contracts lead to vague implementations
2. **Show examples**: good and bad examples clarify expectations
3. **Make it measurable**: the agent should be able to verify it followed the skill
4. **Keep it focused**: one skill per task, not one skill for everything

---

[← Skills and Personas](Skills-and-Personas) · [Home](Home) · [Learning System →](Learning-System)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*

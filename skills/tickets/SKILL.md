---
name: tickets
description: Cut the spec into small vertical slices a small model can finish.
---

# Tickets

`docs/tickets.json` is a list:

```json
[{"id": "T-001", "title": "Parse one record", "goal": "Observable outcome in one sentence",
  "requirements": ["R-001"], "files": ["src/parse.py"], "tests": ["tests/test_parse.py"],
  "test_cmd": "python -m pytest -q tests/test_parse.py", "depends": [],
  "priority": "P1", "complexity": "S", "phase": 1}]
```

- Each ticket is a thin end-to-end slice with its own new test file; finished test files are locked forever.
- Plan with the optional fields: `priority` (`P1` most important, `P2` default, `P3`), `complexity` (`S`, `M`, `L`), `phase` (integer; lower phases build first). The driver orders by `(phase, priority, id)` within each dependency level.
- At most 5 files, named individually; aim for one or two and under about 150 new lines.
- Order by `depends` (earlier tickets only). Riskiest assumption first. Every requirement appears in some ticket.
- `goal` must be enough for someone who sees only this ticket, design.md and the code.
- To change a shared signature safely: add the new form, move callers, then remove the old one, in separate tickets.

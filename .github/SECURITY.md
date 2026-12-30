# Security Policy

## Reporting a Vulnerability

1. **Do NOT** open a public issue for a security vulnerability.
2. Use GitHub private vulnerability reporting: Security → "Report a vulnerability".
3. Include: description, steps to reproduce, potential impact, and any suggested fix.

## Scope notes

The harness is explicitly **not a security boundary**: an agent with a shell can
reach anything the user can. Guards in `aak/gates.py` stop shortcuts, not a
hostile program. Reports about that design are not vulnerabilities; reports
about a guard being bypassable in a way the README does not document are.

## Response timeline

- Acknowledgment within 48 hours.
- A fix or mitigation plan within 14 days for confirmed issues.
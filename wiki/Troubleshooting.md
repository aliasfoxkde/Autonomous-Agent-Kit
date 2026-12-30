# Troubleshooting

## Common issues

### "Could not find the kit"

**Problem**: Running `aak` from outside the kit directory.

**Solution**: Set `AAK_KIT` environment variable:
```bash
export AAK_KIT=/path/to/Autonomous-Agent-Kit
aak run
```

Or run from the kit directory:
```bash
cd /path/to/Autonomous-Agent-Kit
python aak.py run
```

### "Python 3.11 or newer is required"

**Problem**: Python version too old.

**Solution**: Install Python 3.11+:
```bash
# Ubuntu/Debian
sudo apt install python3.11

# macOS
brew install python@3.11

# Windows
# Download from python.org
```

### Agent command not found

**Problem**: The agent command in `aak.toml` is not installed.

**Solution**: Install the agent or change the command:
```toml
[agent]
cmd = ["your-agent", "{prompt}"]
```

### Ticket blocked repeatedly

**Problem**: Ticket keeps failing and getting blocked.

**Solution**: 
1. Check `~/.aak/<project>/aak.log` for failure details
2. Retry with lessons: `aak retry T-004` then `aak run`
3. Decompose the ticket further in `docs/tickets.json`
4. Check `~/.aak/<project>/lessons.jsonl` for patterns

### Gates failing

**Problem**: Gates reject the implementation.

**Solution**:
1. Read the gate output in `~/.aak/<project>/aak.log`
2. Fix the issue (e.g., remove TODO, fix claim, stay in scope)
3. Run gates manually: `aak gates`
4. Check `docs/redteam.md` for gate details

### Tests pass before implementation

**Problem**: Tests pass before any code is written.

**Solution**: This is a vacuous pass. The harness should catch it, but if it doesn't:
1. Check the test file for `assert True` or similar
2. Write tests that fail before implementation
3. Run `python3 -m redteam.run` to test gate robustness

### Agent not following skills

**Problem**: Agent ignores skill instructions.

**Solution**:
1. Check `~/.aak/<project>/aak.log` to see what the agent did
2. Make skill contracts more specific
3. Add more examples to skills
4. Try a different agent or persona

## Debug mode

### Verbose logging

Check logs:
```bash
tail -f ~/.aak/<project>/aak.log
```

### Event log

Check structured events:
```bash
cat ~/.aak/<project>/events.jsonl | jq .
```

### State inspection

Check state:
```bash
cat ~/.aak/<project>/state.json | jq .
```

## Getting help

1. Check `docs/tools.md` for available tools
2. Run `python selftest.py` to verify harness
3. Read `docs/redteam.md` for gate details
4. Check GitHub issues: https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues

---

[← Docker Deployment](Docker-Deployment) · [Home](Home) · [FAQ →](FAQ)

*AAK — Autonomous Agent Kit · MIT License · [Report an issue](https://github.com/aliasfoxkde/Autonomous-Agent-Kit/issues)*

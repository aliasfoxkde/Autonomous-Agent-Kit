# Autonomous Workflow Plan

## Vision

Transform the Autonomous Agent Kit from a human-in-the-loop system into a **fully autonomous, agent-first platform** where:

1. **The agent works end-to-end without human intervention**
2. **The user audits after completion, not during**
3. **Feedback improves both the project and the system itself**
4. **The system learns and refines itself over time**

## Current State

### What exists
- **Skills**: 23 skills covering implement, think, audit, research, etc.
- **Grill skill**: Has both `assume` mode (autonomous) and interview mode (human-in-the-loop)
- **Lessons system**: Extracts patterns from past runs (`lessons.jsonl`)
- **Knowledge system**: Log audit extracts patterns (`knowledge.jsonl`)
- **Quality loop**: Real detectors, fixes, and validation (just rewritten)
- **Postmortem**: Deterministic analysis of run events

### What's missing
- **Autonomous by default**: Grill still defaults to interview mode
- **Feedback integration**: No mechanism to process user audit feedback
- **System self-improvement**: No loop to refine skills/gates/engine based on feedback
- **Reflection**: No mechanism to analyze what went wrong and why

## Comprehensive Plan

### Phase 1: Autonomous-First Defaults

**Goal**: Make the system fully autonomous by default, with human involvement as optional.

**Changes**:
1. **Grill skill**: Default to `assume=True` (autonomous mode)
   - Remove interview mode as the default
   - Keep interview mode as an opt-in flag (`--interview`)
   - Update `docs/idea.md` template to encourage detailed autonomous intake

2. **Engine changes**:
   - `grill()` method: Default to autonomous mode
   - Add `--interview` flag to CLI for opt-in human involvement
   - Ensure all stages can run without human intervention

3. **Documentation**:
   - Update README to emphasize autonomous workflow
   - Clarify that human review happens after completion, not during

### Phase 2: Audit Feedback Loop

**Goal**: Create a mechanism to process user feedback after audit and improve both project and system.

**New skill: `audit-feedback`**
- Processes user feedback after audit
- Implements feedback in the project
- Reflects on what could have been done better
- Extracts lessons to improve the system

**Feedback format** (`docs/feedback.jsonl`):
```json
{
  "timestamp": 1234567890,
  "ticket": "T-001",
  "category": "quality|performance|accuracy|etc",
  "severity": "critical|high|medium|low",
  "description": "User feedback description",
  "resolution": "How it was fixed",
  "lesson": "What could have been done better",
  "system_improvement": "How to improve the system"
}
```

**Workflow**:
1. User audits the completed project
2. User writes feedback to `docs/feedback.jsonl`
3. System processes feedback:
   a. Implements fixes in the project
   b. Reflects on root causes
   c. Extracts lessons for future runs
   d. Suggests system improvements (skills, gates, engine)

### Phase 3: System Self-Improvement

**Goal**: Create a loop where the system learns from feedback and improves itself.

**New skill: `system-refine`**
- Analyzes feedback patterns
- Suggests improvements to skills, gates, engine
- Applies improvements (with validation)

**Improvement categories**:
1. **Skill improvements**: Update skill instructions based on feedback
2. **Gate improvements**: Add new gates or tighten existing ones
3. **Engine improvements**: Optimize workflow based on patterns
4. **Quality loop improvements**: Add new detectors or fixes

**Validation**: All system improvements must be validated:
- Selftest passes (19/19)
- Dogfood passes
- Redteam hill-climb stays green
- No regressions in existing functionality

### Phase 4: Reflection Mechanism

**Goal**: Create a mechanism to analyze what went wrong and why.

**New skill: `reflect`**
- Analyzes run events and feedback
- Identifies patterns of failure
- Suggests concrete improvements

**Reflection output** (`docs/reflections.jsonl`):
```json
{
  "timestamp": 1234567890,
  "run_id": "abc123",
  "category": "quality|performance|accuracy|etc",
  "root_cause": "Why this happened",
  "prevention": "How to prevent this in the future",
  "system_change": "What to change in the system"
}
```

## Implementation Strategy

### Step 1: Create new skills
1. `audit-feedback` — Process user feedback
2. `system-refine` — Improve the system based on feedback
3. `reflect` — Analyze what went wrong

### Step 2: Update engine
1. Make grill autonomous by default
2. Add feedback processing stage
3. Add reflection stage
4. Add system refinement stage

### Step 3: Update CLI
1. Add `--interview` flag for opt-in human involvement
2. Add `feedback` command to process user feedback
3. Add `reflect` command to generate reflections

### Step 4: Update documentation
1. Update README to emphasize autonomous workflow
2. Document feedback format
3. Document reflection process

### Step 5: Testing
1. Test autonomous workflow end-to-end
2. Test feedback processing
3. Test system refinement
4. Verify all gates pass

## Success Criteria

1. **Fully autonomous**: System can run end-to-end without human intervention
2. **Feedback integration**: User feedback is processed and improves the system
3. **Self-improvement**: System learns from feedback and refines itself
4. **Reflection**: System analyzes what went wrong and prevents future issues
5. **All gates pass**: Selftest 19/19, dogfood PASSED, redteam green

## Timeline

- **Phase 1**: Autonomous-first defaults (1-2 hours)
- **Phase 2**: Audit feedback loop (2-3 hours)
- **Phase 3**: System self-improvement (2-3 hours)
- **Phase 4**: Reflection mechanism (1-2 hours)
- **Phase 5**: Testing and documentation (1-2 hours)

**Total**: 7-12 hours

## Risks and Mitigations

### Risk 1: Breaking existing functionality
**Mitigation**: All changes must pass selftest, dogfood, and redteam. Use feature flags for new functionality.

### Risk 2: Feedback processing introduces bugs
**Mitigation**: Validate all feedback processing with tests. Use the quality loop to detect issues.

### Risk 3: System refinement makes things worse
**Mitigation**: All system improvements must be validated. Use the hill-climb approach: keep gains, revert losses.

### Risk 4: Autonomous mode produces poor results
**Mitigation**: Keep interview mode as opt-in. Ensure autonomous mode has good defaults and validation.

## Next Steps

1. Review and approve this plan
2. Implement Phase 1 (autonomous-first defaults)
3. Test and verify
4. Implement Phase 2-4 (feedback loop, self-improvement, reflection)
5. Test and verify
6. Update documentation
7. Merge and deploy

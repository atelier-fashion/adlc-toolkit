# Adversary report

- Target: `.adlc/specs/REQ-742-per-phase-cost-on-run-outcome/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 0 critical, 7 major, 3 minor

## Coverage

Lenses run: omissions, untestable rules, contradictory rules, unstated assumptions, scope holes

Lenses skipped:

None.

Rules:

- BR-1: attacked
- BR-2: attacked
- BR-3: attacked
- BR-4: attacked
- BR-5: attacked
- BR-6: attacked
- BR-7: attacked
- BR-8: attacked
- BR-9: attacked
- AC-1: attacked
- AC-2: attacked
- AC-3: attacked
- AC-4: attacked
- AC-5: attacked
- AC-6: attacked

## Findings

### A1 major BR-1 (high confidence)

- Break scenario: In a solo run the Gate Protocol writes startedAt and phaseHistory to the worktree copy of pipeline-state.json; the primary-path copy that R5 reads only receives them from R4 (record-carry) in Phase 8 Step 8b. A pr-ready terminal (Step 8c) and every blocked or failed halt emit R5 without R4, so the emitter finds no phaseHistory and the line carries no phaseSeconds, exactly on the slow or stuck runs this REQ exists to diagnose. No rule says the line must carry phaseSeconds at every terminal.
- Refutation attempt (survived): Checked proceed/phases-telemetry.md R4 and R5 and proceed/phases-6-8-ship.md Step 8b/8c: R4 runs only in Step 8b, and its own text lists startedAt and phaseHistory among the keys the primary-path copy lacks. elapsed_s already prints '-' on those terminals for the same reason, so the gap is real, not hypothetical.
- Disposition: fixed
- Note: BR-1 gains: phaseSeconds at every terminal, reading the worktree copy s phaseHistory when the primary-path copy lacks it new AC

### A2 major BR-9 (high confidence)

- Break scenario: BR-9 says the /sprint --workflow engine records the same phaseSeconds from the same state keys, but workflows/adlc-sprint.workflow.js writes no per-phase phaseHistory completion entry (its only phaseHistory write is the phase-8 entry at close-out). Derived from its state, a workflow run yields at most one key, so the cost report compares a full solo breakdown with an empty workflow one, and BR-9 passes vacuously.
- Refutation attempt (survived): Grepped the workflow script for phaseHistory, completedAt, completedPhases and currentPhase: the only writer is the close-out prompt at line 5696. No rule in the spec asks the engine to start writing per-phase entries.
- Disposition: fixed
- Note: BR-9 requires the workflow engine to write a phaseHistory completion entry at each phase transition

### A3 major BR-4 (medium confidence)

- Break scenario: BR-4 and AC-6 rest on the /sprint --workflow runtime returning each agent() leaf's usage to the script. The runtime's documented contract returns the agent's final text or schema object, and exposes only budget.spent(), an aggregate of output tokens shared by the main loop and every concurrent agent. An implementer meeting AC-6 must then either invent per-agent figures from deltas of that shared counter (wrong under concurrency, BR-4 forbids estimates) or fail AC-6. The spec also does not say whether phaseAgents agents counts only panel reviewers or every agent leaf dispatched in the phase (arbiter, state-writer leaves).
- Refutation attempt (survived): The operator's answer says usage is reported under the workflow runtime, which may hold for a runtime version newer than the documented contract; that is why confidence is medium. Even so, no rule says what the engine records when a leaf's result carries no usage figure, so the gap survives either way.
- Disposition: fixed
- Note: BR-4 records tokens only from a figure returned with that agent s own result, else null agents counts every agent leaf dispatched in the phase AC-6 reworded

### A4 major BR-5 (high confidence)

- Break scenario: AC-3 requires a state file from before this REQ to emit a line byte-identical to the current emitter's. Every pre-REQ state file of a run that passed Step 0 already holds phaseHistory and startedAt, so BR-1 derives phaseSeconds from it and the line gains a key: AC-3 cannot hold for any real pre-REQ state file with history. elapsed_s also depends on the emit time, so byte-identity needs a fixed clock the AC does not name.
- Refutation attempt (survived): BR-5's 'without them' could mean without the new keys, but phaseSeconds is not a state key, it is derived from an old one, so the old file is not 'without' its input. No reading makes both BR-1 and AC-3 hold for a file that has phaseHistory.
- Disposition: fixed
- Note: BR-5 and AC-3 restated: byte-identity for a state with no phaseHistory and no agentUsage at a fixed emit time

### A5 major BR-3 (high confidence)

- Break scenario: BR-3 says an interval spanning a gap where no session was running counts once. phaseHistory records completions only; nothing records when a session started or stopped, so code cannot find such a gap, and 'counts once' does not say whether the idle time is included. Two implementations, one counting wall-clock and one trying to subtract idle time, both claim BR-3, and no test can tell which is right.
- Refutation attempt (survived): Looked for a session-start marker in the state schema (proceed/phases-state.md) and in run_outcome.py: there is none, and exec.startedAt exists only on exec runs. The rule is untestable as written.
- Disposition: fixed
- Note: BR-3 says intervals are wall-clock, idle gaps included once, no idle subtraction active-time measurement moved to Out of Scope

### A6 major BR-4 (high confidence)

- Break scenario: record-harness --fresh clears validateAttempts, verify, lessonsWritten, crossFamilyReview, arbiter and specAttack from the primary-path copy so a re-run of a REQ does not inherit them. agentUsage is new and no rule adds it to that list, so a second fresh run of the same REQ appends to the first run's agentUsage and phaseAgents reports the sum of both runs' agents and tokens.
- Refutation attempt (survived): Checked RUN_KEYS in tools/delegate/run_outcome.py: it is a closed tuple, and the spec's BRs never mention --fresh. A key absent from it survives a fresh run.
- Disposition: fixed
- Note: New BR-10: record-harness --fresh clears agentUsage with the other run keys

### A7 major BR-5 (medium confidence)

- Break scenario: check-run-outcomes.sh parses the flat line with text scans: it reads the arbiter object as the last ' arbiter : ' with no ' ' after it and the cross-family block by scanning ' status : ' to the end of the line. phaseAgents carries nested objects; emitted after arbiter it breaks both readers, so existing Recurrence and harness-fidelity reports change on every line with the new keys. The System Model also types the values as int while every other line value is a string ('counts are quoted decimals or -'). No rule says the existing reports stay unchanged on a log with the new keys.
- Refutation attempt (survived): BR-5 says no reader uses the keys for control flow, which is about control flow, not about the readers' parsers. KEYS in run_outcome.py documents the ordering constraint as load-bearing, and the spec says nothing of it.
- Disposition: fixed
- Note: New BR-11: existing check-run-outcomes reports unchanged on a log carrying the new keys values encoded as the line s strings

### A8 minor BR-7 (high confidence)

- Break scenario: BR-7 and AC-5 ask for the median and p90 per phase but define neither for small or even counts: with 3 REQs, p90 by nearest rank is the maximum, by linear interpolation it is between the two largest. Two correct implementations print different numbers and AC-5 cannot say which passes.
- Refutation attempt (survived): Checked whether check-run-outcomes.sh already defines a percentile helper to inherit: it has none.
- Disposition: fixed
- Note: BR-7 defines median mean of the two middle values, floored and p90 by nearest rank

### A9 minor BR-4 (medium confidence)

- Break scenario: For the exec engine BR-4 names the session transcript as the source but gives no rule for which phase a usage record belongs to or which agent name it carries: the exec session is one process running every phase, and its transcript records usage per message, not per phase.
- Refutation attempt (survived): A natural rule exists (attribute by the phase whose interval holds the record's timestamp), but the spec states none, so two implementations differ.
- Disposition: fixed
- Note: BR-4 attributes an exec transcript usage record to the phase whose interval holds its timestamp, agent named session

### A10 minor BR-2 (high confidence)

- Break scenario: BR-2 says an escalated entry starts a new interval, but that entry carries 'at', not 'completedAt' (proceed/phases-lite.md Escalation), and 'the previous phase's completedAt' is ambiguous once history repeats phases after an escalation. BR-2 also does not say what happens to an interval whose end precedes its start (a clock step or hand edit), or to the phase in progress when a halt emits the line.
- Refutation attempt (survived): BR-6 covers a malformed timestamp but not a well-formed one that goes backwards, and nothing covers the in-flight phase.
- Disposition: fixed
- Note: BR-2 defines the previous entry in history order, an escalation s at, a backwards interval dropped with a stderr line, and no key for the in-flight phase

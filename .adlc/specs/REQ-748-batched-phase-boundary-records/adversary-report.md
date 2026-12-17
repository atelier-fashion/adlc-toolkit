# Adversary report

- Target: `.adlc/specs/REQ-748-batched-phase-boundary-records/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 0 critical, 3 major, 2 minor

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
- BR-10: attacked
- BR-11: attacked
- AC-1: attacked
- AC-2: attacked
- AC-3: attacked
- AC-4: attacked
- AC-5: attacked
- AC-6: attacked
- AC-7: attacked
- AC-8: attacked

## Findings

### A1 major BR-9 (high confidence)

- Break scenario: Phase 3 ended, so the state holds currentPhase 4 and 3 in completedPhases. A resumed run calls adlc phase end 3 again. BR-2 says a wrong currentPhase stops the call with the Gate Protocol's STOP message and a non-zero exit, while BR-9 and AC-6 say the same call is a no-op that reprints its lines. The spec never says which check runs first or what the no-op exits with, so an implementation that follows BR-2 literally halts every resume that replays a boundary.
- Refutation attempt (survived): Looked for an ordering rule in BR-1, BR-2, BR-9 and the ACs; AC-6 says only that nothing changes, and BR-2's 'wrong currentPhase' covers this state exactly. Nothing reconciles them.
- Disposition: fixed
- Note: BR-9 says the already-recorded check runs before the gate check and exits 0

### A2 major BR-8 (high confidence)

- Break scenario: The workflow engine has no Gate Protocol of its own: it never maintains currentPhase or completedPhases, and writes phaseHistory through record-phase (proceed/phases-state.md, agentUsage). If its one boundary leaf runs adlc phase end N with BR-2's gate check, the check fails on every boundary (currentPhase unset), BR-2 stops the call before any write, and the engine loses the phaseHistory and agentUsage entries it records today, so phaseSeconds disappears from every workflow run-outcome line.
- Refutation attempt (survived): Checked whether BR-8 or BR-1 says the engine's call skips the gate or carries the engine's agentUsage entries; neither does. BR-1's 'every write the current skill text makes' describes the solo skill, not the engine.
- Disposition: fixed
- Note: BR-8 says the engine s call writes only what the engine writes today, with no gate check

### A3 major BR-1 (medium confidence)

- Break scenario: Today the Gate Protocol and phase4 writes go to the state file in the primary worktree (Step 0 item 6 makes it the cwd), while R1-R5 and the lessons records go to the primary-path copy. One process that writes all of them must pick a file for each. The spec does not say which, so an implementation that writes everything to one copy passes BR-1's 'identical result' test on a fixture where both paths are the same file and diverges on a real run, where /status and resume read the worktree copy's currentPhase.
- Refutation attempt (survived): Searched the BRs and ACs for 'primary-path' or 'worktree copy'; the spec names neither. A single-file fixture would hide the gap, so AC-1 does not catch it.
- Disposition: fixed
- Note: BR-1 names which state copy each record goes to

### A4 minor BR-1 (high confidence)

- Break scenario: R4 runs in Phase 8 after the merge and before /wrapup, which is neither a phase start or end nor a task boundary. The closed verb set has no verb for that moment, yet AC-4 says no separate R4 write remains, so an implementer must invent where R4 goes and could move it after /wrapup's teardown, where the worktree copy it reads is gone.
- Refutation attempt (survived): Considered whether start 8 or terminal obviously carries it: terminal runs after teardown, and the spec names no verb for R4 at all.
- Disposition: fixed
- Note: BR-1 places R4 in the terminal-record step before /wrapup with its own verb moment

### A5 minor AC-1 (medium confidence)

- Break scenario: AC-1 asks for a state file byte-identical to 'today's separate fences', but today's Gate Protocol and phase4 writes are model file edits, not fences, so their byte layout (key order, indentation) is whatever the model wrote. The criterion cannot be checked mechanically as worded.
- Refutation attempt (survived): The R-records are code writes with a fixed layout, so for those bytes are well defined; the gate writes are not, and AC-1 covers them too.
- Disposition: fixed
- Note: AC-1 compares parsed JSON, ignoring timestamps

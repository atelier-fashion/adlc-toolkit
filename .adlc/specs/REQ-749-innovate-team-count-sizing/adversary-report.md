# Adversary report

- Target: `.adlc/specs/REQ-749-innovate-team-count-sizing/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 0 critical, 4 major, 1 minor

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
- BR-12: attacked
- AC-1: attacked
- AC-2: attacked
- AC-3: attacked
- AC-4: attacked
- AC-5: attacked
- AC-6: attacked
- AC-7: attacked
- AC-8: attacked
- AC-9: attacked
- AC-10: attacked
- AC-11: attacked
- AC-12: not-attacked (restates BR-12)
- AC-13: attacked
- AC-14: not-attacked (a text-presence check with no rule of its own)

## Findings

### A1 major BR-9 (high confidence)

- Break scenario: The operator answers proceed-instead, then later decides a bake-off is worth it after all and runs /innovate REQ-xxx with the brief unchanged. BR-9 says a new run whose brief is unchanged reuses the recorded sizing and its answer, so the reused answer proceed-instead ends the run before Phase 0 again, and the operator can only get a bake-off by editing the brief.
- Refutation attempt (survived): Looked for a rule that limits reuse to the sizing itself, or that asks again after proceed-instead; BR-8 and BR-9 both say the answer stays recorded and is reused, and nothing exempts proceed-instead.
- Disposition: fixed
- Note: BR-9: a recorded proceed-instead answer is never reused a later /innovate asks the halt again with the recorded sizing

### A2 major BR-8 (high confidence)

- Break scenario: After proceed-instead the innovate record is left as it was (drafting). The operator runs /proceed REQ-xxx, and while it is in Phase 1 a second session runs /innovate REQ-xxx: preflight treats a drafting record as this run's own draft and skips the in-flight check (ADR-11), so it does not refuse a REQ that /proceed is building. The run-outcome line of that /proceed run also carries an innovate object whose outcome no rule names.
- Refutation attempt (survived): Checked whether BR-8 or BR-11 name the record's status or outcome after proceed-instead: they say the sizing and answer stay recorded and that the /proceed line carries the fields, but neither says what state the record ends in or what its outcome reads, and the validation PR flagged the same gap for /architect.
- Disposition: fixed
- Note: BR-8 and BR-11 name the record s end state after proceed-instead: neither a mark nor a draft, with outcome proceed-instead

### A3 major BR-5 (medium confidence)

- Break scenario: The sizer proposes an add whose directive holds a newline or a character. It passes every check BR-5 lists, the operator answers apply, and the stance table written into the brief is read back by the brief parser as a different table (a broken row or an extra cell), so the confirmed stances are not the ones the operator approved.
- Refutation attempt (survived): BR-7 runs the brief check again after apply, which catches a broken row, but not a directive that parses into a different but valid directive; BR-5 says nothing about the directive's shape or length.
- Disposition: fixed
- Note: BR-5 constrains an add s directive to one line with no and a length cap, and BR-7 requires apply to read back as the proposed stances

### A4 major BR-6 (medium confidence)

- Break scenario: The sizing recommends no-bake-off, or is recorded skipped while BR-3 fired, and the halt offers apply. Applying a no-bake-off proposal or a skipped sizing has no stance table to write, so the answer's effect is undefined and code must invent one.
- Refutation attempt (survived): BR-6 lists the same four answers at each halt and BR-9 only removes apply after the second sizing; no rule ties apply to a bake-off proposal that differs from the brief.
- Disposition: fixed
- Note: BR-6 offers apply only for a bake-off proposal that differs from the brief

### A5 minor BR-9 (medium confidence)

- Break scenario: Sizing happens before start, but the run number only increments at start, so 'at most twice per run' has no run to count against on a fresh REQ, and it is unclear whether a new run after a stop gets two fresh sizings.
- Refutation attempt (survived): The intent (an apply cannot loop) is clear, but the counter's scope is not; a reader could count per record or per invocation.
- Disposition: fixed
- Note: BR-9 counts sizings per brief step, reset when start starts a run

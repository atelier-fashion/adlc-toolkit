# Adversary report

- Target: `.adlc/specs/REQ-750-innovate-benchmark-criteria-ranked-by-code/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 0 critical, 0 major, 3 minor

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
- BR-10: attacked
- BR-9: attacked
- AC-1: attacked
- AC-2: attacked
- AC-3: attacked
- AC-4: attacked
- AC-5: attacked
- AC-6: attacked
- AC-7: attacked
- AC-8: attacked
- AC-9: attacked

## Findings

### A1 minor System Model (high confidence)

- Break scenario: BR-4 makes a test: criterion measured, but the System Model defines a measured value only as a number copied from gateResults.benchmarks name . A test: criterion has no benchmark value, so an implementer has no rule for what its scorecard value is: one writes null and the pick shows '(no value)', another invents text, and AC-4's 'holds both orders' passes either way.
- Refutation attempt (survived): Looked for a value rule for test: criteria in BR-4, BR-7 and the ACs; BR-4 speaks only of the rank group and BR-7 only of benchmark criteria.
- Disposition: fixed
- Note: System Model and BR-4 say what a test: criterion s measured value is

### A2 minor BR-8 (medium confidence)

- Break scenario: BR-8 says the report marks each criterion measured or judged, and BR-9 says a scorecard recorded before this REQ (no source on its criteria) is shown as recorded. For AC-9's dogfood scorecard the report must either invent a source for each criterion, which re-labels a recorded scorecard, or leave it out, which BR-8 forbids.
- Refutation attempt (survived): Checked whether BR-9's 'shown as it was recorded' already settles it; it does not say what the report's measured/judged mark reads for a criterion with no source.
- Disposition: fixed
- Note: BR-9 says how the report marks a criterion with no recorded source

### A3 minor BR-5 (medium confidence)

- Break scenario: A survivor's record lacks a benchmark value (a hand-edited or partly written state). The scorecard build refuses, as BR-5 says, but the run is at stage compare with no rule for what the operator does next, so the bake-off cannot reach the pick and only a stop clears it.
- Refutation attempt (survived): BR-5 argues the case cannot occur because the gate eliminates an entry whose benchmark does not finish; that makes the refusal rare, not its way forward defined, and the refusal message is the only guidance the operator gets.
- Disposition: fixed
- Note: BR-5 names the way forward after the refusal

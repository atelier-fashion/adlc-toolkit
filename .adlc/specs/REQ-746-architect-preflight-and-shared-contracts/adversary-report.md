# Adversary report

- Target: `.adlc/specs/REQ-746-architect-preflight-and-shared-contracts/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 0 critical, 5 major, 1 minor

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
- AC-1: attacked
- AC-2: attacked
- AC-3: attacked
- AC-4: attacked
- AC-5: attacked
- AC-6: attacked

## Findings

### A1 major BR-1 (high confidence)

- Break scenario: BR-1 says each moved check keeps its current severity, but validate/SKILL.md gives a severity only to the REQ-595 checks and to circular deps; frontmatter fields, unknown dependency ids, the at-most-3-dependencies rule (an /architect checklist item that /validate does not hold at all), every-file-covered and the cross-repo items have none. It also leaves open which checks are mechanical: the vacuous-run check needs a runner's output, not task files, and every-file-covered names no list the files are covered from. Two implementers can ship one task_lint.py that blocks /architect on 3+ dependencies and another that only warns, and both meet BR-1.
- Refutation attempt (survived): Looked for a severity per item in validate/SKILL.md Step 3 and the Validating Tasks list; only circular deps, vacuous run and the two REQ-595 advisories are named. Searched the spec for an enumeration of the checks; the Description lists seven, with no severity and no source for the file list.
- Disposition: fixed
- Note: BR-1 gains the enumerated check set with a severity per check, the file-coverage source, and the vacuous-run check left with /validate

### A2 major BR-2 (high confidence)

- Break scenario: BR-2 says /architect does not return while task_lint.py reports a blocker, with no bound. When a blocker cannot be fixed by editing tasks (a contract the REQ really needs that the architecture cannot name, a lint bug, an unreadable file), /architect loops forever inside Phase 2, which has no halt point. Nor does the spec say what an exit code other than 0 or 1 means (a usage error or an unreadable task directory), so a crash could be read as clean.
- Refutation attempt (survived): Checked whether Phase 2 or the Autonomous Execution Contract bounds a Phase-2 loop; only Phases 1 and 3 have the 3-attempt rule. BR-4's fail-closed covers an unparseable line, not a missing directory or a traceback.
- Disposition: fixed
- Note: BR-2 gains a three-run bound, the exit-code contract 0 clean, 1 blocker, 2 error, never a pass , and the hand-off to Phase 3

### A3 major BR-6 (high confidence)

- Break scenario: /validate reuses task_lint.py for every REQ (BR-3), including REQs architected before this change whose architecture.md has no Shared Contracts section, whose tasks have no contracts list, or which have no architecture.md at all (/architect Step 3 writes one only if needed). The spec does not say whether the lint blocks those, so either every in-flight REQ fails Phase 3 the day this merges, or a new /architect run that omits the section passes. BR-5 also cannot be met when no architecture.md is created.
- Refutation attempt (survived): Searched for a legacy or absent-section rule in the BRs, Assumptions and Out of Scope; none. REQ-595 handled the same transition with an explicit advisory epoch, which this spec does not mention.
- Disposition: fixed
- Note: BR-5 and BR-6 gain the legacy rule: absent section or contracts list is a warning, a cited contract with no section blocks, and /architect creates architecture.md when absent

### A4 major BR-8 (medium confidence)

- Break scenario: The blocking scan has no definition of a string literal for the files this repo mostly changes (Markdown, where apostrophes and backticks are everywhere), and no rule for a literal that is exactly a listed value of a different contract. This toolkit spells severity Major in verify findings and major in spec-attack findings; if both are contracts, a correct literal major is a case variant of Major and blocks the tier. The scan also reads the REQ's own architecture.md and task files in the tier's diff, where the contract values and their wrong spellings are quoted as documentation, so it can block on its own spec.
- Refutation attempt (survived): The operator's answer fixes the scan as language-agnostic over string literals, but says nothing on what a literal is, on exact matches elsewhere, or on excluding the spec directory. No benign-path rule is written for this detector.
- Disposition: fixed
- Note: BR-8 gains the literal definition, the exact-match exemption across all contracts, and the spec-directory exclusion, plus a benign-path AC

### A5 major BR-7 (medium confidence)

- Break scenario: BR-7 has task-implementer report a needed value that Shared Contracts does not list, but no rule says what happens next. The orchestrator can neither let the tier check pass a value the section does not hold nor stop: Phase 4 has no halt for it. Two tasks in the next tier then invent the missing value separately, which is the REQ-740 mismatch this REQ exists to stop.
- Refutation attempt (survived): Looked in BR-8 and the Phase-4 text for a step that adds a contract entry mid-phase or escalates; none. The test-failure error handling covers failing tests, not a missing contract.
- Disposition: fixed
- Note: BR-7 gains the orchestrator s path: add the entry to Shared Contracts in a docs commit before the next tier, recorded for Phase 5

### A6 minor AC-3 (medium confidence)

- Break scenario: AC-3 is satisfied by reading a transcript, and AC-6 by running Phase 3 on a fixture REQ; neither reports an executed-case or scanned-file count, so neither can be mapped to a test-case or structural-check obligation, and the vacuous-run gate cannot judge them.
- Refutation attempt (survived): The verification obligation kinds exclude dogfood on purpose (REQ-595). AC-3's intent can be held by a structural check that /architect's preflight fence gates on the exit code, and AC-6's by task_lint and /validate agreeing on a fixture, but the ACs are not written that way.
- Disposition: fixed
- Note: AC-3 and AC-6 reworded as a structural check and a fixture test

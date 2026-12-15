# Adversary report

- Target: `.adlc/specs/REQ-744-phase-5-diff-digest-and-single-owner-panel/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 0 critical, 6 major, 3 minor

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
- AC-7: attacked

## Findings

### A1 major BR-1 (high confidence)

- Break scenario: In subagent mode (a /sprint pipeline-runner), on a harness with no subagents, or when the Haiku explorer errors or returns nothing, BR-1's surface step cannot run, and BR-9 requires those engines to use the same digest. No rule says what the digest holds then, so one engine blocks Phase 5 and another ships a digest with silently empty surfaces.
- Refutation attempt (survived): Looked for an explorer-unavailable path in BR-1, BR-9 and Out of Scope. BR-1's code check drops surfaces that do not match, which handles a wrong reply but not a missing one; nothing names the case.
- Disposition: fixed
- Note: BR-1 gains the explorer-unavailable path: surfaces empty with a recorded reason, never a block

### A2 major BR-1 (high confidence)

- Break scenario: BR-1 says a file missing from the digest fails the build, but no rule says what Phase 5 does next. It is not one of /proceed's five halt points, so the orchestrator either stops the run without a sanctioned halt or dispatches the panel on a digest it knows is incomplete.
- Refutation attempt (survived): Searched the BRs and ACs for the consequence of a failed build; AC-1 only tests that validation fails, not what the pipeline does after.
- Disposition: fixed
- Note: BR-1 gains the failed-build path: the panel runs without slices, every reviewer gets the full file list, and the failure is recorded

### A3 major BR-2 (high confidence)

- Break scenario: BR-2 and AC-2 require each non-correctness reviewer to receive its slice, but no rule says which paths a slice holds. A slice of zero paths, or of every path, satisfies AC-2, so the implementation can ship any routing and still pass, and the reviewer that lost its files has no rule to cite.
- Refutation attempt (survived): The Description names a slice 'of its own domain' and the proposal sketches domains, but the spec carries no rule for slice membership or for a domain with no matching paths.
- Disposition: fixed
- Note: New BR-11 defines each slice s membership by code, and an empty slice falls back to every changed file

### A4 major BR-4 (high confidence)

- Break scenario: /reflect dispatches the same reflector agent standalone and documents it as owning Correctness, Convention Compliance, Architecture, Testing and Completeness. Narrowing the reflector's checklist under BR-4 silently turns /reflect into a completeness-only check while its SKILL.md still promises the full self-review.
- Refutation attempt (survived): Checked Out of Scope for /reflect or /review; neither is named, and reflect/SKILL.md line 49 lists the five sections the agent owns today.
- Disposition: fixed
- Note: BR-4 says /reflect becomes the completeness-and-intent check, and reflect/SKILL.md is updated to say so

### A5 major AC-3 (medium confidence)

- Break scenario: AC-3 asks a lint to confirm each agent's checklist covers only its owned concerns, but a lint cannot read what a free-text section is about. Without a rule tying concerns to named checklist headings, any implementation of the lint either checks nothing or is a judgment call.
- Refutation attempt (survived): Looked for a mapping from concern to checklist section in BR-4 and the System Model; ConcernOwner maps concern to agent only, with no section names.
- Disposition: fixed
- Note: BR-4 and AC-3 tie each concern to named checklist headings, which the lint checks

### A6 major BR-10 (high confidence)

- Break scenario: BR-10 says the old checklists may be removed only after 3-5 REQs are reviewed by both panels with REQ-742's token figures, and AC-6 needs that report committed, yet BR-4 removes the old sections in this same change and REQ-742 has not landed. The REQ can never satisfy both, and nothing says where the old panel comes from once its sections are deleted.
- Refutation attempt (survived): External Dependencies names REQ-742, but no rule orders the comparison after it or names the old panel's source (for example the agent files at the merge base).
- Disposition: fixed
- Note: BR-10 and AC-6: the comparison runs after REQ-742 merges, the old panel is the agent files at this REQ s merge base, and AC-6 stays open until then

### A7 minor BR-8 (high confidence)

- Break scenario: BR-8 says verify.panel is 'shared with REQ-744/REQ-745', naming this REQ as its own sibling, so a reader cannot tell which other REQ shares the schema.
- Refutation attempt (survived): REQ-745's BR-8 has the identical sentence, so the shared partner is REQ-745; the self-reference is still wrong here.
- Disposition: fixed
- Note: BR-8 names REQ-745 as the sharing REQ

### A8 minor BR-5 (medium confidence)

- Break scenario: BR-5 and AC-4 require a row for 'every numbered rule', but the spec's acceptance criteria are not numbered, so the reflector can omit every AC row and still pass AC-4.
- Refutation attempt (survived): conventions.md 'Verification obligations' addresses ACs by 1-based ordinal, but BR-5 does not say it uses that addressing.
- Disposition: fixed
- Note: BR-5 addresses ACs by 1-based ordinal as AC-n

### A9 minor Out of Scope (medium confidence)

- Break scenario: Step D re-runs reviewers after Step C changed the diff. The spec says Step D is unchanged but not whether the re-verify gets the Step-A digest, which no longer describes the diff, so a re-run may review stale hunks.
- Refutation attempt (survived): Description says Step D is unchanged, which implies its inputs stay the full diff, but no rule forbids reusing the stale digest.
- Disposition: fixed
- Note: Out of Scope says Step D keeps its full-diff inputs and never reuses the Step-A digest

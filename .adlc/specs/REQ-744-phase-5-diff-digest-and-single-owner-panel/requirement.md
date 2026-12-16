---
id: REQ-744
title: "Phase 5 builds one digest of the diff and gives each reviewer its own slice, and each review concern has exactly one owner on the panel"
status: cancelled
deployable: false
created: 2026-12-15
updated: 2026-12-16
component: "adlc/proceed"
domain: "adlc"
stack: ["markdown", "javascript", "python"]
concerns: ["verify-quality", "cost", "performance"]
tags: ["phase-5", "review-panel", "review-agents", "review", "reflector", "token", "adversarial-review"]
lane: "full"
lane_reason: "changes five reviewer agents' checklists and the Phase-5 dispatch contract in proceed and the workflow engine (criteria 1 and 5)"
lane_forced: false
---

## Outcome (2026-12-16): cancelled after its BR-10 pilot failed

Built on PR #446 (branch `feat/REQ-744-diff-digest-single-owner-panel`, head `f5b9805`).
The PR is closed and unmerged. Before merging, BR-10 was piloted on one REQ: REQ-740's
diff, `f626aac^1..f626aac`, 70 files. Each panel ran in its own cloud session, its six
reviewers were dispatched as subagents with the agent files verbatim, and tokens came
from each subagent's own usage report. The `/sprint --workflow` engine BR-10 names
records no per-agent tokens (REQ-742). The evidence is in `pilot/` and `pilot-rerun/`.

| Run | Six-reviewer tokens | vs old | With the digest explorer | Upheld blocking findings matched |
|---|---|---|---|---|
| Old panel (main `a4220b2`) | 1,299,030 | — | — | 3 of 3 (arbiter upheld F1–F3) |
| New panel (`769d6f6`) | 794,344 | −38.9% | −29.0% | 2 of 3 (F1 missed) |
| New panel, reflector given every hunk and a correctness second look (`f5b9805`) | 944,231 | −27.3% | −15.3% | 2 of 3 (F1 missed) |

Both BR-10 thresholds fail on the revised panel, and the no-loss threshold fails on
both. F1 (BUG-333) was raised by the old reflector and correctness-reviewer. Neither
new panel's correctness-reviewer found it, although it had every hunk. The digest's
surfaces explorer cost 128–156k tokens a run, about what the slices saved. The two
new-panel runs also disagreed with each other on which must-fix Major they found, so a
single run per panel cannot settle "no loss" (LESSON-965).

The pilot also found real defects in REQ-740's merged code: BUG-333, BUG-334, BUG-335
and BUG-336. Reopen this REQ, or write a narrower one, only with a design that keeps
the old reflector's breadth, and with a comparison over several runs per panel.

## Description

Phase 5 of a full-lane `/proceed` sends the reflector and five reviewers the same diff and the same context, and each one reads every changed file in full. On REQ-740 (about 70 changed files) each took 4–5 minutes and 200–240k tokens, so the panel spent about 1.3M tokens reading the same files six times.

The checklists overlap by design:
- The reflector re-covers correctness, conventions, architecture and testing.
- correctness-reviewer also checks security.
- architecture-reviewer also checks test coverage and mocks.

So the same defect came back from up to three reviewers (the workflow attempt-numbering issue on REQ-740), and Step B's dedupe ran only after every token was spent.

This REQ makes Phase 5 read once and judge many times:
- **A digest built once.** It holds the changed files grouped by component, the hunks, the public surfaces touched, and the BR/AC → file map from the tasks' `## Verification` blocks.
- **A slice per reviewer** of its own domain.
- **One owner per concern** in the checklists, with correctness-reviewer kept as the full-diff generalist and the reflector narrowed to completeness and intent: the job LESSON-330 credits it with.

The cross-family reviewer (REQ-722), the arbiter (REQ-723) and Step D are unchanged.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| DiffDigest | files | [{ path, repo, component, hunks, surfaces[] }] | lists every changed file of every touched repo; nothing omitted |
| DiffDigest | coverageMap | { "BR-n" \| "AC-n": [path] } | from task `## Verification` blocks; empty map allowed for a REQ without obligations |
| ReviewerSlice | agent, paths[], rationale | per dispatch | a minimum the reviewer starts from, never a limit on what it may read |
| ConcernOwner | concern → agent | table in conventions.md | exactly one owner per concern |
| PanelRecord | verify.panel | see BR-8 | written to state at dispatch |

## Business Rules

- [ ] BR-1: The digest is built once per REQ before Step A. Code builds the file list, components and hunks. One read-only Haiku explorer adds only the public surfaces touched, and code checks every surface it names against a changed file and hunk, dropping any that do not match. It lists every changed file of every touched repo, and a file missing from it fails the build (informed by LESSON-010).
- [ ] BR-2: Each reviewer receives the digest and its slice. A slice is a starting set; every reviewer keeps Read/Grep over the whole worktree.
- [ ] BR-3: correctness-reviewer receives every hunk and keeps a full-diff mandate. No routing or slicing ever narrows it.
- [ ] BR-4: Each concern has one owner: logic/edge cases → correctness; security → security-auditor; test coverage and mocks → test-auditor; conventions → quality-reviewer; architecture and contracts → architecture-reviewer; BR/AC completeness and intent → reflector. Checklist sections that duplicate another owner's concern are removed from the other agents.
- [ ] BR-5: The reflector produces a BR/AC table with each rule marked met, partial or unmet, citing the file, plus a list of what the change leaves out. `unmet` and `partial` rows are must-fix, as on the lite lane (informed by LESSON-330, REQ-652).
- [ ] BR-6: The reflector still receives no delegate advisory block. Its independence is kept (`proceed/SKILL.md` Phase 5).
- [ ] BR-7: The reflector moves to the Sonnet tier and security-auditor stays on Opus, both through `agents_render.py` shipped defaults. The arbiter and correctness-reviewer stay on Opus.
- [ ] BR-8: The panel's dispatch is recorded so a later reader can audit what each reviewer was given, in `verify.panel` (shared with REQ-744/REQ-745, one schema): `[{ agent, status: "dispatched" | "skipped", rule, reason, slicePaths, model }]`, one entry per panel member per run. `rule` and `reason` are set only on a skip; `slicePaths` and `model` only on a dispatch. Whichever REQ lands first creates the key, and the other adds its fields without renaming any.
- [ ] BR-9: The workflow engine (`/sprint --workflow`) and subagent-mode inline checklists use the same digest, slices and owners, so the engines stay in parity.
- [ ] BR-10: Acceptance is empirical. Before the old checklists are removed, 3–5 recorded REQs are reviewed by both panels. The new panel may ship only if it misses no Critical or must-fix finding that the old panel raised and the arbiter upheld, and its Phase-5 panel tokens are at least 35% lower (measured by REQ-742).

## Acceptance Criteria

- [ ] On a fixture diff, the digest lists every changed file, and removing one file from the digest's output fails its validation.
- [ ] Each of the six dispatch prompts contains the digest, and each non-correctness prompt contains its slice.
- [ ] The concern-owner table exists in conventions.md, and each agent file's checklist covers only its owned concerns, which a lint check confirms.
- [ ] The reflector's output contains a BR/AC row for every numbered rule in the spec, in the same row format as `lite-reviewer`'s coverage table (REQ-652).
- [ ] `verify.panel` written by this REQ validates against the shared schema in BR-8.
- [ ] The side-by-side comparison report for at least 3 REQs is committed under the spec directory and meets BR-10's thresholds.
- [ ] `adlc agents render --check` reports no drift after the shipped default for reflector becomes Sonnet, and every other reviewer's model is unchanged.

## External Dependencies

- REQ-742, to measure tokens per phase for BR-10.

## Assumptions

- REQ id allocated without remote verification: the allocator's reservation push was refused from this session, so the id is local-only. Verify before the PR (no `refs/adlc/ids/req/744` on `origin`; REQ-740 and REQ-741 were checked as taken).
- Most panel tokens go to re-reading whole files rather than to reasoning. The REQ-742 measurement should confirm this before the slice sizes are tuned.

## Open Questions

- None open. Resolved by the operator on 2026-12-15: code builds the digest's file list, components and hunks; a Haiku explorer adds only the public surfaces, and code validates them (BR-1).

## Out of Scope

- Skipping reviewers. That is REQ-745.
- Changes to the arbiter, the cross-family reviewer, Step D or the lite lane.

## Retrieved Context

- REQ-723 (spec, score 12): A separate arbiter adjudicates Phase-5 findings on evidence, so the session that must fix them no longer decid
- REQ-740 (spec, score 11): /proceed attacks every validated spec with the adversary before architecture, and every engine that runs the p
- REQ-652 (spec, score 11): A lite lane for minor changes: /spec triages every request, /proceed runs a short pipeline for small ones and
- REQ-722 (spec, score 10): A reviewer from a different model family sits on the Phase-5 panel, with findings no same-family reviewer can
- LESSON-906 (lesson, score 9): A fix pass is new code: narrowing a detector to drop one false positive opened false negatives that only the c
- REQ-647 (spec, score 9): Lessons reach every pipeline phase: per-task retrieval in /proceed Phase 4, the full Phase 5 panel, /bugfix An
- BUG-299 (bug, score 8): The Phase-5 delegate pre-pass disagrees with itself in four places: a local-main diff base, a temp file the fe
- LESSON-751 (lesson, score 8): A spec's measured figures go stale while sibling REQs land — re-measure at Phase 1, and treat any rule conditi
- LESSON-960 (lesson, score 7): A long /proceed run should fetch its integration branch at each phase boundary, not only at the merge gate
- LESSON-729 (lesson, score 7): Split parallel fix groups so a contract's writer and its readers land in the same group — file ownership alone
- LESSON-330 (lesson, score 7): The Phase-5 review catches OMITTED requirements, not just bugs — cross-check every BR against the diff
- LESSON-934 (lesson, score 6): In mirrored multi-repo configs, a value inferred from a repo's config signals may be another repo's echo: conf
- LESSON-764 (lesson, score 6): A parallel REQ landing turns \"in flight\" and \"not shipped yet\" into false statements, and a clean rebase w
- REQ-670 (spec, score 6): Hugging Face Space that turns pasted notes into a draft ADLC requirement and gap list, using the visitor's own
- LESSON-719 (lesson, score 6): Decide resume from the progress record, not from whether a setup object exists — and check that a sub-step's s

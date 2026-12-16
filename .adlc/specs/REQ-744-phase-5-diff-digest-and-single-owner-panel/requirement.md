---
id: REQ-744
title: "Phase 5 builds one digest of the diff and gives each reviewer its own slice, and each review concern has exactly one owner on the panel"
status: complete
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

- [ ] BR-1: The digest is built once per REQ before Step A. Code builds the file list, components and hunks. One read-only Haiku explorer adds only the public surfaces touched, and code checks every surface it names against a changed file and hunk, dropping any that do not match. It lists every changed file of every touched repo, and a file missing from it fails the build (informed by LESSON-010). When the explorer cannot run (subagent mode, a harness with no subagents) or returns no usable reply, the digest is still built, with every file's `surfaces` empty and the reason recorded in the digest (`surfacesSkipped`), and Phase 5 continues. When the build fails, Phase 5 is not halted (it is not one of the five halt points): the panel is dispatched without slices, every reviewer receives the full changed-file list as before this REQ, and the failure is recorded in `verify.panel` (`digest: "failed"` with the reason on each entry).
- [ ] BR-2: Each reviewer receives the digest and its slice. A slice is a starting set; every reviewer keeps Read/Grep over the whole worktree.
- [ ] BR-3: correctness-reviewer and the reflector each receive every hunk and keep a full-diff mandate. No routing or slicing ever narrows either. (Amended 2026-12-16 from the REQ-740 pilot: the reflector was sliced; see BR-4.)
- [ ] BR-4: Each concern has one owner: logic/edge cases → correctness; security → security-auditor; test coverage and mocks → test-auditor; conventions → quality-reviewer; architecture and contracts → architecture-reviewer; BR/AC completeness and intent → reflector. Checklist sections that duplicate another owner's concern are removed from the other agents, with one deliberate exception: the reflector keeps an independent second look at logic and edge cases, as a `second look:` row in the table, not a second owner. No other agent may hold a second look, and the lint holds both. The concern-owner table in conventions.md names, for each concern, its owner and the checklist headings (`###` or `####` under the agent's checklist) that carry it, and a heading may appear in exactly one row. Standalone `/reflect` dispatches the same reflector, so it becomes the completeness-and-intent check with a second look at correctness, and `reflect/SKILL.md` says so and points to `/review` for conventions, architecture, testing and security.
- [ ] BR-5: The reflector produces a BR/AC table with each rule marked met, partial or unmet, citing the file, plus a list of what the change leaves out, and its second-look correctness findings (logic, edge cases, error paths, state and resume handling) over every hunk. Every numbered BR gets a row as `BR-n`, and every acceptance criterion gets a row as `AC-n`, its 1-based ordinal in `## Acceptance Criteria` (conventions.md "Verification obligations"). `unmet` and `partial` rows are must-fix, as on the lite lane (informed by LESSON-330, REQ-652).
- [ ] BR-6: The reflector still receives no delegate advisory block. Its independence is kept (`proceed/SKILL.md` Phase 5).
- [ ] BR-7: The reflector moves to the Sonnet tier and security-auditor stays on Opus, both through `agents_render.py` shipped defaults. The arbiter and correctness-reviewer stay on Opus.
- [ ] BR-8: The panel's dispatch is recorded so a later reader can audit what each reviewer was given, in `verify.panel` (shared with REQ-745, one schema): `[{ agent, status: "dispatched" | "skipped", rule, reason, slicePaths, model }]`, one entry per panel member per run. `rule` and `reason` are set only on a skip; `slicePaths` and `model` only on a dispatch. This REQ adds one optional field, `digest`, set to `"failed"` with a `digestReason` only when BR-1's build failed; it is absent otherwise. Whichever REQ lands first creates the key, and the other adds its fields without renaming any.
- [ ] BR-9: The workflow engine (`/sprint --workflow`) and subagent-mode inline checklists use the same digest, slices and owners, so the engines stay in parity.
- [ ] BR-10: Acceptance is empirical. 3–5 recorded REQs are reviewed by both panels: the old panel is the six agent files and `proceed/SKILL.md` Phase 5 as they stand at this REQ's merge base, and the new panel is this REQ's. The new panel may ship only if it misses no Critical or must-fix finding that the old panel raised and the arbiter upheld, and its Phase-5 panel tokens are at least 35% lower (measured by REQ-742). REQ-742 has not landed, so this REQ's PR builds everything else and is held from merge until the comparison is run; the PR and `verification.md` record exactly what remains to run, and BR-10 and its acceptance criterion stay unchecked until then.
- [ ] BR-11: Code computes each slice from the digest, never the model. security-auditor: files whose hunks touch a subprocess, shell fence, path, credential, network call or input parsing; test-auditor: changed source files with their paired test files, and changed test files; architecture-reviewer: files that change a public surface, a contract (state key, schema, CLI flag, vocabulary token) or more than one component; quality-reviewer: every changed file. The reflector gets no slice (BR-3); its block carries the `coverageMap`. A slice that its rule leaves empty falls back to every changed file, and its `rationale` says so.

## Acceptance Criteria

- [ ] On a fixture diff, the digest lists every changed file, and removing one file from the digest's output fails its validation.
- [ ] Each of the six dispatch prompts contains the digest, and each non-correctness prompt contains its slice.
- [ ] The concern-owner table exists in conventions.md, and a lint check confirms that each panel agent's checklist headings are exactly the headings its rows name, and that no heading appears in two rows.
- [ ] The reflector's output contains a BR/AC row for every numbered rule in the spec, in the same row format as `lite-reviewer`'s coverage table (REQ-652).
- [ ] `verify.panel` written by this REQ validates against the shared schema in BR-8.
- [ ] After REQ-742 merges, the side-by-side comparison report for at least 3 REQs is committed under the spec directory and meets BR-10's thresholds. Until then this criterion is open, and the PR is not merged.
- [ ] `adlc agents render --check` reports no drift after the shipped default for reflector becomes Sonnet, and every other reviewer's model is unchanged.
- [ ] On a fixture digest, each slice holds exactly the paths BR-11's rule selects, and a docs-only diff gives security-auditor its every-file fallback with a `rationale` saying so.
- [ ] A digest built with no explorer reply lists every changed file with empty `surfaces` and a `surfacesSkipped` reason, and a failed build is recorded on every `verify.panel` entry; neither stops Phase 5. This is the benign path.

## External Dependencies

- REQ-742, to measure tokens per phase for BR-10.

## Assumptions

- REQ id allocated without remote verification: the allocator's reservation push was refused from this session, so the id is local-only. Verify before the PR (no `refs/adlc/ids/req/744` on `origin`; REQ-740 and REQ-741 were checked as taken).
- Most panel tokens go to re-reading whole files rather than to reasoning. The REQ-742 measurement should confirm this before the slice sizes are tuned.

## Pilot evidence (2026-12-16)

LESSON-751: these figures, measured after the spec was approved, changed BR-3, BR-4, BR-5 and BR-11. The BR-10 pilot reviewed REQ-740 (`f626aac^1..f626aac`, 70 files) with both panels (`pilot/README.md`).

- **Tokens, the six reviewers:** old 1,299,030, new 794,344, −38.9%. The cost threshold passes. With the surfaces explorer (127,400) counted, −29.0%.
- **No loss: failed.** The arbiter upheld three blocking findings from the old panel. F2 and F3 have new-panel counterparts (N3, N4). F1 has none: `workflows/adlc-sprint.workflow.js:3311`, `attackSpec` ignores the recorded `specAttack.stage`, so a re-run after an `adversary-findings` hold re-dispatches the adversary and the REQ cannot leave Phase 1. The old reflector and the old correctness-reviewer raised it; the new correctness-reviewer, with every hunk, did not.
- **The reflector's share.** The old reflector raised 13 of the old panel's 35 findings; the narrowed reflector raised 1.

So the reflector regains its correctness pass over every hunk, on Sonnet (BR-7 unchanged), and the new-panel half of the pilot is re-run against this revision. BR-10 stays open until that re-run, and the rest of the comparison, meets both thresholds.

## Open Questions

- None open. Resolved by the operator on 2026-12-15: code builds the digest's file list, components and hunks; a Haiku explorer adds only the public surfaces, and code validates them (BR-1).

## Out of Scope

- Skipping reviewers. That is REQ-745.
- Changes to the arbiter, the cross-family reviewer, Step D or the lite lane. Step D keeps its full-diff inputs: a re-verify never reuses the Step-A digest, which no longer describes the diff after Step C.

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

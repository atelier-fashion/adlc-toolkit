---
id: REQ-746
title: "/architect runs the mechanical task checks as code before it returns, writes the shared contracts every task must spell exactly, and Phase 4 checks each tier against them"
status: complete
deployable: false
created: 2026-12-15
updated: 2026-12-17
component: "adlc/architect"
domain: "adlc"
stack: ["python", "markdown"]
concerns: ["verification", "structural-enforcement", "correctness"]
tags: ["validator", "validation", "spec-validation", "task-breakdown", "shared-contracts", "phase-2", "phase-4", "lint"]
lane: "full"
lane_reason: "moves /validate checks into a shared validator and adds a section to the architecture and task templates (criterion 1), across architect, validate, templates, task-implementer and proceed phase 4 (criterion 5)"
lane_forced: false
---

## Description

On REQ-740, Phase 3 needed two attempts and found five blockers that `/architect` could have caught before it returned.

Most of `/validate`'s "Validating Tasks" checklist is mechanical:
- frontmatter fields;
- a dependency graph with no cycles;
- dependency IDs that exist;
- BR/AC → `## Verification` coverage;
- `repo:` validity;
- every listed file covered by a task;
- at most 3 dependencies per task.

`/architect`'s own Quality Checklist lists the same items, but the model ticks them for itself. That is the honor system LESSON-012 warns about, so a second model pass found the gaps. Each NEEDS REVISION costs a fix pass and a full re-validate.

Separately, Phase 4's implementers each see only their own task. Values that several tasks produce or consume, such as a severity scale or a blocked-reason token, were spelled differently by different tasks on REQ-740, and the orchestrator had to add fix-up commits. Phase 5 then reported the mismatches as findings.

This REQ does three things:
1. Puts the mechanical checks into one validator that `/architect` must pass and `/validate` reuses.
2. Adds a `## Shared Contracts` section that names every cross-task value with its exact spelling.
3. Adds a check after each Phase-4 tier that the tier's code uses only those spellings and that its tests pass together.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| TaskLint result | blockers[], warnings[] | from `tools/adlc/task_lint.py` | exit 1 on any blocker; each item names the task and the rule |
| SharedContract | name, kind, values[], producers[], consumers[] | entry in `architecture.md` `## Shared Contracts` | `kind` ∈ enum, token, key, flag, schema, format; `values` spelled exactly |
| Task | contracts[] | list in the task file | each name must exist in Shared Contracts |
| TierCheck | tier, contractViolations[], testResult | after each Phase-4 tier | violations block the next tier |

## Business Rules

- [ ] BR-1: `task_lint.py` implements the mechanical task checks below, each with the severity given. Every item `validate/SKILL.md` "Validating Tasks" lists without a stated severity fails validation today, so it is a blocker; the REQ-595 coverage and benign-path checks stay advisory; and the checks only `/architect`'s Quality Checklist holds are advisory (informed by REQ-595).
  - Blockers: a task file whose frontmatter lacks `id`, `title`, `status`, `parent`, `created`, `updated` or `dependencies`, whose `id` is not the file's `TASK-` id, or whose `parent` is not the REQ; a dependency id that names no task in the REQ's task set; a dependency cycle; a task with no path under `## Files to Create/Modify`; in cross-repo mode, a task with no `repo:` or a `repo:` the primary's `.adlc/config.yml` does not declare; a task that names a contract missing from Shared Contracts (BR-6).
  - Warnings: a numbered BR or AC no task's `## Verification` block cites (REQ-595); a rule whose text matches a detector stem (`detect`, `refus`, `halt`, `reject`, `block`, `flag`, case-insensitive, no word anchors) with no `benign_path: yes` row (REQ-595 BR-4); a task with more than 3 dependencies; in cross-repo mode, no task targeting the primary; a path listed under `architecture.md`'s `## Files` section that no task lists (skipped, with a notice, when the section is absent); an `architecture.md` with no `## Shared Contracts` section (BR-5).
  - Not moved: the vacuous-run check needs a runner's output, not task files, and stays in `/validate`; "no task modifies files outside its `repo:`" and "cross-repo dependencies make sense" are judgement items and stay in `/validate`'s prose.
- [ ] BR-2: `/architect` runs `task_lint.py` before Step 6. Exit 0 means no blocker; exit 1 means at least one blocker; exit 2 means the lint could not run (a usage error or an unreadable path) and is never a pass. On exit 1 or 2 `/architect` fixes the task set (or the path) and runs it again, at most three runs in all. It returns after a run that exits 0, or after the third run with the remaining blockers listed in its Step 7 report, which under `/proceed` Phase 3's `/validate` then reports again through its own three-attempt loop (halt #1). The check is the exit code, not the model's reading of the output (informed by LESSON-616).
- [ ] BR-3: `/validate` calls the same `task_lint.py` for those items and keeps its judgement items (pattern fit, scope, ADR rationale) in prose. One implementation decides every mechanical item, and nothing re-implements it (informed by LESSON-945).
- [ ] BR-4: The validator parses task frontmatter the way the pipeline's readers do, and fails closed on a line it cannot parse, as a blocker naming the file and line (informed by LESSON-716).
- [ ] BR-5: `/architect` always writes `architecture.md`, creating a short one when the REQ needs no other design text, and it always holds `## Shared Contracts`. Every value two or more tasks produce or consume gets an entry there. A REQ with no such value writes the heading with `None — no value crosses a task boundary.` An `architecture.md` without the section, from a REQ architected before this change, is a warning, never a blocker.
- [ ] BR-6: Each task lists the contracts it uses in a `contracts:` frontmatter list. An absent list means the task uses none. `task_lint.py` blocks a task that names a contract missing from the section, including when the section or `architecture.md` is absent.
- [ ] BR-7: `task-implementer` uses contract values exactly as written in Shared Contracts. A needed value that is not listed is reported back, never invented. The orchestrator then adds the entry to Shared Contracts, commits it as `docs(REQ-xxx): shared contract <name>`, and sets the tasks that use it to cite it, before the next tier starts; the tier check reads the amended section, and Phase 5 reviews the amendment with the rest of the diff. This is not a halt point.
- [ ] BR-8: After each Phase-4 tier, the orchestrator runs the tier check:
  - a language-agnostic scan of the string literals on the lines the tier's commits added, outside `.adlc/specs/`. A literal is the text between a matching pair of `"`, `'` or backticks on one line. It is a spelling variant of a listed value when the two are not equal but are equal after lowercasing, removing `-`, `_` and spaces, and dropping one trailing `s`, such as `major` for `Major` or `blocked_reason` for `blocked-reason`. A variant blocks, unless the literal is exactly a listed value of any contract. A literal in a file a contract's producer or consumer tasks list, that is no listed value but within an edit distance of 2 of one after the same normalisation, is listed as advisory;
  - the tier's targeted tests together (REQ-743 when present, else the repo's suite).
  A violation is fixed before the next tier starts.
- [ ] BR-9: The workflow engine runs the same tier check after each serial task group, so the engines stay in parity.
- [ ] BR-10: Phase 3 still runs `/validate` in full. This REQ adds no way to skip it.

## Acceptance Criteria

- [ ] A task set with a dependency cycle, an unknown dependency ID, an uncovered BR and a task missing `repo:` in cross-repo mode makes `task_lint.py` exit 1, naming all four (the uncovered BR as a warning).
- [ ] A clean task set exits 0, and `/validate` on it reports the same mechanical results as `task_lint.py`.
- [ ] `/architect`'s preflight runs `task_lint.py` before Step 6 and gates on its exit code with at most three runs, which a structural check in `tools/lint-skills` holds; on a fixture that fails lint, `task_lint.py` exits 1 before the fix and 0 after it.
- [ ] `architecture.md` for a fixture REQ with a shared severity scale contains a Shared Contracts entry with exact values, and both tasks cite it.
- [ ] A tier whose code writes `"major"` where the contract says `"Major"` fails the tier check before the next tier starts.
- [ ] A fixture task set whose only defects are ones `task_lint.py` covers exits 0 once the defects it names are fixed, and leaves no mechanical item for `/validate` to fail.
- [ ] The tier check does not block a literal that is exactly a listed value of another contract (`"major"` when one contract lists `major` and another `Major`), nor any line under `.adlc/specs/`.
- [ ] `task_lint.py` exits 2 on an unreadable task directory, and exits 1 naming the file and line on an unparseable frontmatter line; on a legacy task set with no `## Shared Contracts` section and no `contracts:` lists, it warns and does not block.

**Success measure (after release, not a merge gate):** across 5 or more REQs measured with REQ-742, the median `validateAttempts.phase3` is 1.

## External Dependencies

- REQ-743 for targeted tier tests (optional; the check falls back to the repo's suite).

## Assumptions

- REQ id allocated without remote verification: the allocator's reservation push was refused from this session, so the id is local-only. Verify before the PR (no `refs/adlc/ids/req/746` on `origin`; REQ-740 and REQ-741 were checked as taken).
- Most Phase-3 blockers are mechanical. REQ-740's five should be classified at Phase 1 to confirm this (informed by LESSON-751).

## Open Questions

- None open. Resolved by the operator on 2026-12-15: the tier scan is language-agnostic, over string literals, and blocks only on spelling variants of a listed value (BR-8). Per-stack extractors are deferred until the advisory output proves too noisy.

## Out of Scope

- Changing the judgement items of `/validate`.
- The REQ-740 adversary spec attack in Phase 1.

## Deferred

- **Quote pairing in the tier check (Phase 5 observation, deferred).** `tier-check` pairs quotes per line, so on a shell or regex line a pair can span two arguments and yield a padded literal that reads as a `VARIANT`. During this run it fired on `workflows/tests/helpers.test.js` assertions, which were rewritten. Measure how often it fires on real branches before narrowing BR-8's literal rule.

## Retrieved Context

- REQ-740 (spec, score 8): /proceed attacks every validated spec with the adversary before architecture, and every engine that runs the p
- LESSON-716 (lesson, score 8): A validator for a format another reader consumes must parse the way that reader does — enumerate last-wins key
- REQ-610 (spec, score 8): Guard the two-level partial-sourcing pattern so a missing repo-local partial is not fatal under POSIX sh
- REQ-595 (spec, score 8): BR→verification obligations: /architect emits the tests, not just the tasks
- LESSON-961 (lesson, score 7): A state step that records a claim about an artifact must check the artifact, or the session's word becomes the
- LESSON-845 (lesson, score 7): A reach audit of code the permission check cannot see must follow every executable a fence runs through a vari
- LESSON-780 (lesson, score 7): A mock returns the shape its author assumed: run each new forge field once, read-only, against the real CLI
- REQ-657 (spec, score 7): Harness adapter framework — shipping the `claude` adapter only
- LESSON-749 (lesson, score 7): When two checks split one pattern, hand a line over only where the receiving check reads the file, or the rece
- REQ-603 (spec, score 7): Single-source the delegation authorization arms — the gate may veto, only Python may authorize
- REQ-425 (spec, score 7): Pre-merge detection of corrupted shell constructs in SKILL.md files (catches REQ-424-style substitution disast
- LESSON-945 (lesson, score 6): A preflight that re-filters its list with a different tool than the loop it guards can wave a name through: ha
- REQ-738 (spec, score 6): The exec engine reads each Codex launch's own version from its rollout and refuses a run whose session ran on
- LESSON-940 (lesson, score 6): A setup step that creates a pair (worktree and branch) needs every early teardown site to undo both — the fina
- LESSON-941 (lesson, score 6): Create no remote footprint (push, PR) for a unit whose scope is still assumed: an automatic prune undoes only

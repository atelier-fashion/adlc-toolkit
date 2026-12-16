---
id: REQ-746
title: "/architect runs the mechanical task checks as code before it returns, writes the shared contracts every task must spell exactly, and Phase 4 checks each tier against them"
status: draft
deployable: false
created: 2026-12-15
updated: 2026-12-15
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

- [ ] BR-1: `task_lint.py` implements every mechanical check now in `validate/SKILL.md` "Validating Tasks" and the cross-repo task checks, plus the benign-path stem check (REQ-595 BR-4). Each keeps its current severity: the blocker stays a blocker and the advisory checks stay advisory (informed by REQ-595).
- [ ] BR-2: `/architect` runs `task_lint.py` before Step 6 and does not return while it reports a blocker. The check is the exit code, not the model's reading of the output (informed by LESSON-616).
- [ ] BR-3: `/validate` calls the same `task_lint.py` for those items and keeps its judgement items (pattern fit, scope, ADR rationale) in prose. One implementation decides every mechanical item, and nothing re-implements it (informed by LESSON-945).
- [ ] BR-4: The validator parses task frontmatter the way the pipeline's readers do, and fails closed on a line it cannot parse (informed by LESSON-716).
- [ ] BR-5: `/architect` writes `## Shared Contracts` in `architecture.md` whenever two or more tasks produce or consume the same value. A REQ with no such value writes the heading with `None — no value crosses a task boundary.`
- [ ] BR-6: Each task lists the contracts it uses, and `task_lint.py` blocks a task that names a contract missing from the section.
- [ ] BR-7: `task-implementer` uses contract values exactly as written in Shared Contracts. A needed value that is not listed is reported back, never invented.
- [ ] BR-8: After each Phase-4 tier, the orchestrator runs the tier check:
  - a language-agnostic scan of the string literals in the tier's diff for spelling variants of a listed contract value (a case, separator or plural difference, such as `major` for `Major` or `blocked_reason` for `blocked-reason`), which blocks, plus a list of other suspect literals near a contract's producers and consumers, which is advisory;
  - the tier's targeted tests together (REQ-743 when present, else the repo's suite).
  A violation is fixed before the next tier starts.
- [ ] BR-9: The workflow engine runs the same tier check after each serial task group, so the engines stay in parity.
- [ ] BR-10: Phase 3 still runs `/validate` in full. This REQ adds no way to skip it.

## Acceptance Criteria

- [ ] A task set with a dependency cycle, an unknown dependency ID, an uncovered BR and a task missing `repo:` in cross-repo mode makes `task_lint.py` exit 1, naming all four.
- [ ] A clean task set exits 0, and `/validate` on it reports the same mechanical results as `task_lint.py`.
- [ ] `/architect` on a fixture that initially fails lint fixes the task set and returns only after a clean run, which its transcript shows.
- [ ] `architecture.md` for a fixture REQ with a shared severity scale contains a Shared Contracts entry with exact values, and both tasks cite it.
- [ ] A tier whose code writes `"major"` where the contract says `"Major"` fails the tier check before the next tier starts.
- [ ] A fixture REQ whose task set has only the mechanical defects `task_lint.py` covers passes Phase 3 on its first `/validate` attempt once `/architect` has run the preflight.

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

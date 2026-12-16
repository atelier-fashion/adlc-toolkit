---
id: REQ-743
title: "Pipelines judge tests against a cached baseline of what already fails on the integration branch, run only the tests a change can affect while building, and run the full suite once before the PR"
status: complete
deployable: false
created: 2026-12-15
updated: 2026-12-15
component: "adlc/tools/adlc"
domain: "adlc"
stack: ["python", "shell"]
concerns: ["testing", "verification", "performance", "structural-enforcement"]
tags: ["pytest", "partials-tests", "tests", "baseline", "regression-test", "vacuous-test", "pre-existing-failure", "test-selection"]
lane: "full"
lane_reason: "adds a test-baseline tool and a new full-suite gate before Phase 6, touching tools/adlc, task-implementer, proceed phase 4 and 5 text, conventions and the workflow engine (criterion 5)"
lane_forced: false
---

## Description

`task-implementer` step 7 and `/proceed` Phase 4 say "run the test suite", and Phase 5 Step C says "run that repo's test suite after each related cluster of fixes". Neither says which tests, and nothing records what already fails on the integration branch. On REQ-740 this meant whole-suite runs (about 1,900 delegate tests, 5,000 adlc tests, `partials/tests/run.sh` and about 1,500 lint-skills checks) after each task and fix cluster, and 238 pre-existing failures (18 + 96 + 124) re-diffed against `main` by the model each time to show they were not new. This repo has no CI, so local runs are its only test gate.

LESSON-616 already says to give agents targeted runs and to run the whole suite once at the end. This REQ makes that the pipeline's mechanism:

1. A baseline of failing test IDs at the integration branch's commit, built once per commit and stored outside the branch.
2. A diff mode that reports only new failures and new passes against it.
3. Targeted selection while building.
4. One full-suite gate before Phase 6.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| TestBaseline | baseSha | string (40 hex) | the base commit it was built at: the merge-base of the branch's `HEAD` and `origin/<integrationBranch>` |
| TestBaseline | suites | object `{ suite: { covered: [selector], failing: [testId], ran: int, builtAt } }` | `ran > 0` for every suite (vacuous-run rule); `covered` lists the selectors run at base, or the whole suite |
| TestBaseline | toolSha | string | hash of the baseline tool's own files; a mismatch invalidates the baseline |
| TestDiff | newFailures / newPasses / stillFailing | [testId] | derived, never stored on the branch |
| TestMap | path → [suite, selector] | config | which tests a changed path can affect; an unmapped path selects the full suite |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| baseline_built | first `adlc tests diff` for a base SHA with no valid baseline | baseSha, per-suite counts |
| full_suite_gate | end of Phase 5, before Phase 6 | newFailures count, pass/fail |

## Business Rules

- [ ] BR-1: A baseline is keyed by the exact base SHA and the tool's own hash. The base SHA is the merge-base of the branch's `HEAD` and `origin/<integrationBranch>`, the commit the branch's tree is built on, so a test that main fixed after the branch was cut is never charged to the branch. It is built in a detached worktree at that SHA, never in the REQ's worktree, and stored outside every working copy (`${ADLC_HOME}` cache). A branch cannot write, edit or select its own baseline (informed by LESSON-718). The tool runs from ToolkitRoot, never from the branch's copy, and its hash is taken from the copy that runs. Cache writes are atomic (write a temporary file, then rename): a reader never loads a partial file, and two runs that build the same key at once never leave an entry covering less than either of them cached.
- [ ] BR-2: A failure counts as pre-existing only when the same test ID fails in the baseline. Comparing message text or counts is not enough.
- [ ] BR-3: `adlc tests diff` exits non-zero on any new failure and on any suite that ran zero tests (informed by REQ-595 BR-5).
- [ ] BR-4: `TestMap` is derived from naming conventions (a test file named after its module, or a test directory beside its source), and `.adlc/config.yml` can override or extend it per project for runners whose layout does not follow the convention. Targeted mode selects tests from `TestMap` for the changed paths against the base. A changed path that `TestMap` does not cover selects every suite, so selection never silently shrinks coverage. A selector that names a test file absent from the branch's tree (a deleted module and its test) is dropped, not run as an empty selection; when dropping leaves a suite with nothing selected while a changed path still maps to it, that suite runs whole.
- [ ] BR-5: `task-implementer`, `/proceed` Phase 4 and Phase 5 Step C use targeted mode, and gate each commit on its exit code (informed by LESSON-616).
- [ ] BR-6: A new gate after Step C and before Phase 6 runs every suite in diff mode on the committed tree, after every writer has committed (informed by LESSON-947). Any new failure sends the run back to Step C. It is not a new halt point.
- [ ] BR-7: When the base SHA moves during a run (the merge-base changes because the branch merged `origin/<integrationBranch>`, as REQ-747 and LESSON-960 do), the next diff builds or loads the baseline for the new SHA. It never compares against a stale one.
- [ ] BR-8: Test IDs are each runner's own stable identifiers: pytest node IDs, `run.sh` check names, lint-skills `check:file` pairs, `node --test` test names. The map from runner to ID format lives in one place, and a runner it does not know falls back to a whole-suite pass/fail with no per-test baseline. A failing suite on that fallback is always reported as a failure, never as still failing, even when it also failed at base: a suite-level ID cannot show a second failure inside it.
- [ ] BR-9: A baseline build failure, such as an unfetched base or a broken suite at base, is reported as such and the full-suite run proceeds without a baseline. In that case every failure is reported, and none is called new or old. Diff then exits with its own non-zero status whenever any test fails, distinct from the new-failure status, and never exits 0 on a failing run it could not judge. The full-suite gate does not send that run back to Step C, which cannot supply a baseline: it is the existing "test failures" error handling at once (a question to the operator in a solo run, `blocked` under `/sprint`).
- [ ] BR-10: A baseline is built lazily and only for what is asked: a targeted run builds the baseline for its selected tests only, and a cached entry answers only for the selectors it covers. A later selection the entry does not cover builds the missing part and adds it to the entry; a test outside an entry's coverage is never read as passing at base. The full suite at base is one more selection, built only when the full-suite gate (BR-6) first needs it for that SHA. A base that moves mid-run (REQ-747) therefore costs at most one more full build, and only if the gate runs after the move.
- [ ] BR-11: The full-suite gate sends the run back to Step C at most twice. A third gate failure is the existing "test failures" error handling (`proceed/SKILL.md` Error Handling): a question to the operator in a solo run, `blocked` under `/sprint`. It is not a new halt point.

## Acceptance Criteria

- [ ] On a fixture repo with 2 known-failing tests at base and 1 new failing test on the branch, `adlc tests diff` lists exactly the 1 new failure and exits non-zero.
- [ ] Re-running diff at the same base SHA reuses the cached baseline (no rebuild), and moving the base SHA triggers one rebuild.
- [ ] A branch commit that edits the cache path or the tool's files does not change which baseline is used.
- [ ] A changed file with no `TestMap` entry makes targeted mode run every suite.
- [ ] A targeted run builds a baseline only for its selected tests, and a second targeted run at the same base with a different selection builds only the tests the cached entry does not cover; a test that fails at base in the second selection is reported as still failing, not new.
- [ ] With the base unbuildable (an unfetched base SHA in a fixture), diff reports every failure as unclassified and exits with the no-baseline status, not 0 and not the new-failure status.
- [ ] Deleting a module and its test file in a fixture branch does not fail targeted mode with a zero-test suite.
- [ ] A suite that collects zero tests fails diff mode.
- [ ] `task-implementer.md` and `proceed/phase-4-implementation.md` name targeted mode, and the Phase-5 full-suite gate appears before Phase 6 in `proceed/SKILL.md` and in the workflow engine, with its limit of two returns to Step C before the "test failures" error handling (BR-11).

## External Dependencies

- None required. The tool wraps the runners the repo already uses. It composes with REQ-747, which moves the base mid-run (BR-7).

## Assumptions

- REQ id allocated without remote verification: the allocator's reservation push was refused from this session, so the id is local-only. Verify before the PR (no `refs/adlc/ids/req/743` on `origin`; REQ-740 and REQ-741 were checked as taken).
- Each runner in this repo can report per-test IDs: pytest by `-rA`/junit, `run.sh` per check, lint-skills per check and file, and `node --test` through its reporter. This should be re-checked at Phase 1 (informed by LESSON-751).
- The failure counts on `main` (18, 96, 124) were reported by the operator for REQ-740 and will have moved. The design does not depend on them.

## Open Questions

- None open. Resolved by the operator on 2026-12-15: `TestMap` is derived from naming conventions, with a per-project override in `.adlc/config.yml` (BR-4).

## Out of Scope

- Fixing the pre-existing failures on `main`. File them separately (ETHOS #6).
- Flaky-test detection or retries.
- Pruning old baselines from the `${ADLC_HOME}` cache. Entries accumulate, one per base SHA and tool hash; a retention rule is a follow-up.

## Retrieved Context

- LESSON-908 (lesson, score 8): A regex copied from sed or grep into Python or JavaScript keeps its text and loses its cost: time the copy at
- LESSON-782 (lesson, score 8): Do not commit a test that says a file is unchanged against origin/main: it passes on main and fails the next R
- LESSON-752 (lesson, score 8): Before moving text out of a SKILL.md, list every harness that reads it by path — the readers you may not edit
- REQ-738 (spec, score 7): The exec engine reads each Codex launch's own version from its rollout and refuses a run whose session ran on
- REQ-725 (spec, score 7): Probe run integrity: one harness version per result, proof of submission from the harness's own transcript, on
- LESSON-911 (lesson, score 7): A lookbehind that anchors a repeat to the start of its run keeps a search's answer and can change a substituti
- LESSON-912 (lesson, score 7): An anchored search can replace finditer exactly, with no bound: after each match, try the old pattern with mat
- LESSON-913 (lesson, score 7): Linear patterns do not make a linear function: whatever runs once for each hit and reads the line from its sta
- LESSON-914 (lesson, score 7): A test that hands a fence its inputs cannot see that the fence never makes them: run an extracted fence with n
- LESSON-846 (lesson, score 7): With git stubbed, the id allocator cannot find the main worktree and walks every repo under `/`: a test that r
- LESSON-780 (lesson, score 7): A mock returns the shape its author assumed: run each new forge field once, read-only, against the real CLI
- LESSON-754 (lesson, score 7): A harness that runs a skill's fence must substitute its argument placeholders and copy every directory the fen
- LESSON-742 (lesson, score 7): A skill-text edit is input to the harnesses that parse skill text — a clean lint is not the gate; run partials
- REQ-610 (spec, score 7): Guard the two-level partial-sourcing pattern so a missing repo-local partial is not fatal under POSIX sh
- LESSON-947 (lesson, score 6): With parallel agents editing one worktree, a test failure is not a verdict until it reproduces on a committed

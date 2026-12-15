---
id: TASK-393
title: "Skill and agent text: targeted mode in Phase 4 and Step C, the full-suite gate before Phase 6"
status: complete
parent: REQ-743
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-392]
---

## Description

Wire the engine into the pipeline's text: `task-implementer` and Phase 4 run targeted
mode and gate each commit on its exit code; Phase 5 Step C runs targeted mode after each
fix cluster; a full-suite gate runs after Step C and Step D, before Phase 6, with its
limit of two returns to Step C. Document the `testsGate` state key, the convention and
the CLI.

## Files to Create/Modify

- `agents/task-implementer.md` — step 7 and the rules: targeted mode through `adlc_tests diff`, commit only on exit 0
- `proceed/phase-4-implementation.md` — step 4: the targeted fence and the exit-code handling
- `proceed/SKILL.md` — Step C item 1 names targeted mode; a short "Full-suite gate" paragraph after Step D's "Record the fixes", pointing at the companion; Error Handling's test-failures line names the gate
- `proceed/phases-tests.md` — new companion: targeted fence, gate fence, exit codes, the loop back to Step C and its limit
- `proceed/phases-state.md` — the additive `testsGate` key
- `.adlc/context/conventions.md` — new section "Test runs in the pipeline"
- `tools/adlc/README.md` — the `tests` command
- `.adlc/config.yml` — new: this repo's `tests.map` entry sending `.adlc/specs/*` to the lint (read at the base commit, so it applies after merge)
- `tools/adlc/exec_prompt.py` — `PIPELINE_SOURCES` gains `proceed/phases-tests.md` (the closed pipeline file set)
- `tools/adlc/fence_census.py`, `harness/*/exec-fence-census.json` — `$adlc_tst_py` in `EXTERNAL` and `TOOLKIT_EXECUTABLES`; `build_at_base`'s one `git worktree remove` declared reach; goldens rewritten with `--write`

## Acceptance Criteria

- [ ] `agents/task-implementer.md` and `proceed/phase-4-implementation.md` name targeted mode (`adlc_tests diff`) and gate the commit on its exit code
- [ ] `proceed/SKILL.md` carries the full-suite gate between Step D and Phase 6, with the two-return limit and the "test failures" handling
- [ ] `proceed/SKILL.md` stays under 500 lines; `tools/lint-skills` passes with no new findings
- [ ] `partials/tests/run.sh` harnesses that read `proceed/` text still pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-5 | structural-check | `tools/lint-skills` (all checks) over `agents/task-implementer.md`, `proceed/phase-4-implementation.md`, `proceed/SKILL.md` | no |
| BR-6 | structural-check | `tools/lint-skills`: skill-line-budget, toolkit-root-line, unguarded-source, cross-fence-fn over `proceed/phases-tests.md` | no |
| BR-11 | structural-check | `tools/lint-skills` over `proceed/phases-tests.md`, `proceed/SKILL.md` | no |
| AC-9 | structural-check | `tools/lint-skills` (all checks); text of `agents/task-implementer.md`, `proceed/phase-4-implementation.md`, `proceed/SKILL.md` | no |

## Technical Notes

- Every fence uses the canonical root line and the guarded source of
  `partials/tests-diff.sh`, and calls `adlc_tests` in the same fence.
- REQ-744 edits `proceed/SKILL.md` Phase 5 Step A and other sections of
  `conventions.md`: keep edits to Step C, the new gate paragraph and Error Handling.
- Run `partials/tests/run.sh` after the edit (LESSON-742), at least the harnesses that
  read `proceed/` text.

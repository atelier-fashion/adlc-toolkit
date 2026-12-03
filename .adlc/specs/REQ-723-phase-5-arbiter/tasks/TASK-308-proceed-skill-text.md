---
id: TASK-308
title: "`/proceed` skill text: the arbiter companion, the fifth halt, Steps B–D and Phase 6"
status: complete
parent: REQ-723
created: 2026-12-02
updated: 2026-12-02
dependencies: [TASK-305, TASK-306, TASK-307]
---

## Description

Wire the arbiter into the solo and legacy pipelines (architecture "Skill text", ADR-2,
ADR-6).

## Files to Create/Modify

- `proceed/phases-arbiter.md` — new companion: Step B (proposed declines, `scope`, the dispatch and its prompt contents, writing the reply to `arbiter-pass-<n>.json`, `record`), Step C (binding, the dispute halt), Step D (pass 2), subagent mode (`skip subagent-mode`), a harness that cannot dispatch (`skip no-subagents`), Phase 6 (`check`, `pr-section`)
- `proceed/SKILL.md` — five halts in the Autonomous Execution Contract; pointer lines in Phase 5 Steps B, C, D, subagent mode and Phase 6
- `proceed/phases-telemetry.md` — R3 passes `mustFix` on every must-fix finding; R5 lists `arbiter-dispute`
- `proceed/phases-cross-family.md` — Step C decline needs a `refuted` verdict; the "keeps its four" line corrected
- `proceed/phases-6-8-ship.md` — `## Arbiter` placed after `## Cross-family review`; Phase 6 precondition names `arbiter.py check`
- `proceed/phases-state.md` — the `arbiter` key and `verify.findings[].verdict`
- `agents/pipeline-runner.md` — subagent mode runs the record-only skip fence, declines nothing
- `tools/adlc/exec_prompt.py` — `PIPELINE_SOURCES` gains the companion
- `tools/adlc/fence_census.py` — closed placeholders the new fences use, if any
- `harness/claude/exec-fence-census.json`, `harness/codex/exec-fence-census.json` — regenerated
- `tools/adlc/tests/test_phase7_text.py` — five halts
- `proceed/phase-0-setup.md` — the "four legitimate halt points" / "four-halt quota" sentence
- `tools/adlc/exec_prompt.py` — the halt-count text (~line 249) and the excision anchors for the new companion
- `tools/adlc/fence_census.py` — `EXEC_AGENTS` gains `arbiter`
- `tools/lint-skills/tests/test_lite_lane_contract.py`, `tools/lint-skills/tests/test_cross_family_skill_text.py` — pinned "four" text moves to five
- `.gitignore` — `.adlc/specs/*/arbiter-pass-*.json`
- `tools/lint-skills/tests/test_arbiter_skill_text.py` — new: pointer lines, the companion's fences, the dispatch prompt carries the Phase-5 LessonSet, subagent-mode skip, the lite lane untouched

## Acceptance Criteria

- [ ] The Autonomous Execution Contract says five and lists the dispute halt (solo only, token `arbiter-dispute`); `/sprint` and exec runs fix instead
- [ ] Phase 5's arbiter dispatch prompt names the Phase-5 LessonSet, the scope, the diff against `origin/<integrationBranch>`, the changed files and the spec's BRs and ACs; the dispatch uses the canonical dispatch paragraph's agent-name rule and says its inline arm is never used for the arbiter
- [ ] Subagent mode and a harness with no subagents record a skip and decline nothing
- [ ] `proceed/phases-lite.md` is unchanged and the lite Phase 5 names no arbiter step
- [ ] Every fence in the companion says beside it that it does not run on reading (LESSON-899) and routes through the exec fence runner; the census goldens match
- [ ] `tools/lint-skills/check.sh` and `partials/tests/run.sh` pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_one_fresh_arbiter_dispatch` | no |
| BR-2 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_step_b_names_proposed_declines_before_dispatch` | no |
| BR-7 | test-case | `tools/adlc/tests/test_phase7_text.py::test_contract_lists_five_halts` | yes |
| BR-9 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_subagent_mode_records_skip` | no |
| BR-15 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_dispatch_prompt_carries_lesson_set` | no |
| BR-16 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_lite_lane_has_no_arbiter` | yes |
| BR-17 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_inline_arm_never_arbitrates` | no |
| AC-7 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_subagent_mode_records_skip` | no |
| AC-11 | test-case | `tools/adlc/tests/test_phase7_text.py::test_contract_lists_five_halts` | yes |
| AC-15 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_dispatch_prompt_carries_lesson_set` | no |
| AC-18 | test-case | `tools/lint-skills/tests/test_arbiter_skill_text.py::test_lite_lane_has_no_arbiter` | yes |
| AC-19 | structural-check | `tools/lint-skills/check.sh`, `partials/tests/run.sh` | no |

## Technical Notes

- `proceed/SKILL.md` is at 463 of 500 lines: keep its additions to pointer lines.
- The reply file is `<the primary path's spec dir>/arbiter-pass-<n>.json`, written by the orchestrator's file tool, gitignored by the `pipeline-state.json` pattern's neighbour (add `.adlc/specs/*/arbiter-pass-*.json` to `.gitignore`).
- Grep `tools/*/tests partials/tests` for tests pinning the files changed here (LESSON-742).

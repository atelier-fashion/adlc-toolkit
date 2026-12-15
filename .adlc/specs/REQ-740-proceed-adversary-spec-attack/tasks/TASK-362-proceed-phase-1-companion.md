---
id: TASK-362
title: "proceed: the phases-adversary companion, Phase 1's pointer, contract item 2, state schema and telemetry text"
status: complete
parent: REQ-740
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-359, TASK-360, TASK-361]
---

## Description

Write the procedure the solo and subagent `/proceed` runs follow (architecture "Skill
text", the resume table, ADR-2, ADR-7, ADR-8), and wire it into Phase 1.

## Files to Create/Modify

- `proceed/phases-adversary.md` — new read-and-follow companion: no fence runs on reading; config read with the file tool (ADR-7); dispatch or inline arm with the canonical dispatch paragraph; the JSON reply contract; fences for `skip`, `record`, `propose`, `scope`, `judge`, `settle`, `report`, `answer`, `done`, `check`; the halt; the re-validation loop with R2 numbering continued; the resume table; subagent and exec arms
- `proceed/SKILL.md` — Phase 1 pointer sentence; contract item 2 extended to the adversary's open questions (still five items)
- `proceed/phases-1-3-validation.md` — Phase 1 item 2 runs the companion before marking `approved`; item 3 names the second loop
- `proceed/phases-state.md` — the `specAttack` schema and the Gate Protocol rule for Phase 1's end and resume
- `proceed/phases-telemetry.md` — R1's `--fresh` list and R5's token list, beside the anchored spans
- `tools/lint-skills/tests/test_adversary_skill_text.py` — new: runs the companion's fences against a temporary git repo and state (the `test_arbiter_skill_text.py` helpers)
- `tools/lint-skills/tests/test_check.py` — the companion joins `DISPATCHING_FILES`

## Acceptance Criteria

- [ ] `proceed/SKILL.md` stays under its 500-line budget (at most 5 added lines), and names the companion with "Read `proceed/phases-adversary.md` and follow it before you continue."
- [ ] The companion carries ``Companion to `proceed/SKILL.md` ``
- [ ] The contract still says "exactly **five**" and lists items 1 to 5. Item 2 names the Phase-1 open questions and the token `adversary-questions`
- [ ] Each companion fence, run in order against a fixture, takes a recorded reply through to `done`; run from each recorded stage, it resumes at the next step without a second `record`
- [ ] The re-validation text numbers attempts on from `validateAttempts.phase1`, and a third failure is halt #1
- [ ] No fence is added to `proceed/SKILL.md`, or to `phases-telemetry.md` before R3
- [ ] Every `exec_prompt` anchor in these files still matches exactly once

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_phase1_runs_attack_after_validate` | no |
| BR-2 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_resume_from_each_stage` | yes |
| BR-5 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_contract_item_two_names_phase1_questions` | yes |
| BR-6 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_revalidation_numbers_continue` | yes |
| BR-8 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_config_off_records_skip` | yes |
| BR-9 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_phase1_end_requires_check` | no |
| BR-10 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_report_committed_with_spec` | no |
| BR-13 | test-case | `tools/lint-skills/tests/test_check.py::test_dispatch_paragraph_present` | no |
| BR-14 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_session_writes_reply_with_file_tool` | no |
| AC-5 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_revalidation_numbers_continue` | no |
| AC-6 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_no_open_question_no_halt` | yes |
| AC-9 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_resume_from_each_stage` | no |

## Technical Notes

- Read `tools/adlc/exec_prompt.py`'s `_SKILL_PAIRS`, `_STATE_PAIRS`, `_TELEMETRY_PAIRS` and `_VALIDATION_PAIRS` before editing; insert beside anchored text, never inside it.
- The tests that pin the contract: `tools/adlc/tests/test_phase7_text.py:468-515`, `tools/lint-skills/tests/test_lite_lane_contract.py:25-33`, `test_cross_family_skill_text.py:447-452`. Extend item 2's wording only.
- Reply files are written with the file tool to `<spec dir>/adversary-reply.json`, `adversary-dispositions.json` and `adversary-verdicts.json`; never a heredoc (REQ-723 ADR-2).
- The Gate Protocol rule is numbered after item 8 of `phases-state.md`: items 7 and 8 are `_STATE_PAIRS` anchors whose text includes their numbers.
- `test_arbiter_skill_text.py:619` and `:623` pin the `--fresh` wording in `phases-state.md` and `phases-telemetry.md`; update them with the new key.
- The companion commits `requirement.md` before `record` when the `/validate` loop left it changed, and tells the session to copy each open question's break scenario from the reply verbatim, tagged `(adversary A<n>)`.
- Run the suites that read these files before committing: `grep -rl 'proceed/' partials/tests tools/*/tests` (LESSON-742).

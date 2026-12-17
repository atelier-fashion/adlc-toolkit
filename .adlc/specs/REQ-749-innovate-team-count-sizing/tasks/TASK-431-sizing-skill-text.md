---
id: TASK-431
title: "/innovate's skill text runs the sizing step in the brief step"
status: complete
parent: REQ-749
created: 2026-12-17
updated: 2026-12-17
dependencies: [TASK-428, TASK-429, TASK-430]
repo: adlc-toolkit
---

## Description

`innovate/SKILL.md`'s order and resume table, and `innovate/references/setup-and-gate.md`'s
brief step: `size`, the sizer dispatch with `size-prompt`, `size-record`, the `brief`
and `sizing` halts with their answers, `apply-sizing`, the `proceed-instead` end, and the
cost halt's question naming the sizing. README and CHANGELOG lines.

## Files to Create/Modify

- `innovate/SKILL.md`
- `innovate/references/setup-and-gate.md`
- `tools/lint-skills/tests/test_innovate_skill_text.py` — sizing order and halt checks
- `README.md`
- `CHANGELOG.md`

## Acceptance Criteria

- [ ] The text sizes after the brief is drafted or found complete and before `start`.
- [ ] Every verb, flag and halt key the text names exists; each answer fence offers the code's `ANSWERS`.
- [ ] The dispatch carries the explicit-stop block and no inline arm.
- [ ] The BR-24 census and `fence_census.py --check` pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_sizing_runs_before_start` | no |
| BR-6 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_named_verbs_flags_and_halt_keys_exist` | no |
| AC-14 | test-case | `tools/lint-skills/tests/test_innovate_skill_text.py::test_sizing_runs_before_start` | no |
| AC-14 | test-case | `tools/lint-skills/tests/test_innovate_census.py::test_every_skill_listed` | yes |

## Technical Notes

- New fences take their values as whole-quoted placeholders (LESSON-972); run
  `python3 tools/adlc/fence_census.py --check` before the commit.
- Run `partials/tests`' harnesses that read the innovate text (LESSON-742).

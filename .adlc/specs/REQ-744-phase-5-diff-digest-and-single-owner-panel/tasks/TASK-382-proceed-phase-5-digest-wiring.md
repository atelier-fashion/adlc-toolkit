---
id: TASK-382
title: "/proceed Phase 5 builds the digest once and hands each panel member the digest and its slice, in main and subagent mode"
status: complete
parent: REQ-744
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-380, TASK-381]
repo: adlc-toolkit
---

## Description

Wire the digest into `/proceed` Phase 5. A new companion,
`proceed/phases-digest.md`, holds the fences: build, the Haiku surfaces explorer
(or its skip), slices, per-member render and the `verify.panel` record, and the
failed-build path. `proceed/SKILL.md` Phase 5 gains a pointer before Step A, and
Step A's six items and the subagent-mode paragraph say each member gets the digest
and its slice. Step B, Step C, Step D and the arbiter are not changed.

## Files to Create/Modify

- `proceed/phases-digest.md` — new companion: the digest steps and fences
- `proceed/SKILL.md` — Phase 5 pointer before Step A, Step A items 1–6, subagent mode
- `.adlc/context/conventions.md` — "Parallel review" names the digest and slices
- `tools/lint-skills/tests/test_digest_skill_text.py` — new; skill-text pins

## Acceptance Criteria

- [ ] Each of Step A's six items says the member receives the digest; items 1, 3–6 also name its slice; item 2 says every hunk.
- [ ] The companion's failed-build path dispatches the panel without slices and records `panel --failed`; it is not a halt.
- [ ] Subagent mode records the explorer skipped (`subagent-mode`) and reads each member's rendered block before its checklist.
- [ ] `proceed/SKILL.md` stays under 500 lines; lint-skills passes (`dispatch-has-fallback`, `toolkit-root-line`, `cross-fence-*`).

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/lint-skills/tests/test_digest_skill_text.py::test_failed_build_is_not_a_halt` | yes |
| BR-2 | test-case | `tools/lint-skills/tests/test_digest_skill_text.py::test_step_a_items_carry_digest_and_slice` | no |
| BR-3 | test-case | `tools/lint-skills/tests/test_digest_skill_text.py::test_correctness_gets_every_hunk` | no |
| BR-6 | test-case | `tools/lint-skills/tests/test_digest_skill_text.py::test_reflector_still_gets_no_advisory_block` | no |
| BR-9 | test-case | `tools/lint-skills/tests/test_digest_skill_text.py::test_subagent_mode_uses_the_digest` | no |
| AC-2 | test-case | `tools/lint-skills/tests/test_digest_skill_text.py::test_step_a_items_carry_digest_and_slice` | no |

## Technical Notes

- Every fence carries the root line and runs `command python3 -E "$ADLC_TOOLKIT_ROOT/tools/delegate/diff_digest.py" …`.
- Values substituted as single-quoted literals (conventions "Substituting a value").
- The explorer's reply is written with the file tool, never through a heredoc (REQ-723 ADR-2).
- REQ-743 edits Step C and a gate before Phase 6: touch only the Phase 5 text before Step B.

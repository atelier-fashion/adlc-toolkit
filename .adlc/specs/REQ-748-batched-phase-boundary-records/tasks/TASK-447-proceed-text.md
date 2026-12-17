---
id: TASK-447
title: "The proceed companions call `adlc phase` once per boundary"
status: complete
parent: REQ-748
created: 2026-12-17
updated: 2026-12-17
dependencies: [TASK-446]
repo: adlc-toolkit
---

## Description

Replace the per-record boundary writes in the proceed text with one
`adlc phase` fence each, keeping R2, R3, the Phase-5 pre-pass marks, the arbiter,
cross-family and spec-attack records, the lessons `select` fences and every
REQ-747 base-check fence as they are (BR-3, BR-11). Regenerate the fence census.

## Files to Create/Modify

- `proceed/phases-state.md` — Gate Protocol items 2–4 name the verbs, with the fence.
- `proceed/phases-telemetry.md` — R1, R4 and R5 fences become `adlc phase end 0`, `carry` and `terminal`, in place.
- `proceed/phase-0-setup.md` — R1 runs in Step 0's `end 0`; "After completing Step 0" calls it.
- `proceed/phase-4-implementation.md` — `task-start`/`task-done`; the per-task log-line fence goes.
- `proceed/phases-6-8-ship.md` — Step 8b: `carry`, `end 8`, `terminal merged`.
- `proceed/phases-1-3-validation.md` — the gate lines name `end 1`, `end 2`, `end 3`.
- `proceed/SKILL.md` — the gate reminder names the call.
- `harness/*/exec-fence-census.json` — regenerated goldens.
- `tools/lint-skills/tests/test_phase_boundary_text.py` — new: structural test.

## Acceptance Criteria

- [ ] No proceed companion holds a separate R1, R4, R5, Gate Protocol, `phase4` or task log-line write.
- [ ] Every `adlc phase` fence says beside it that it does not run when the file is read.
- [ ] Every REQ-747 base-check fence is byte-identical to `main`'s.
- [ ] `python3 tools/adlc/fence_census.py --check` and the lint pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-3 | test-case | `tools/lint-skills/tests/test_phase_boundary_text.py::test_event_records_stay` | yes |
| BR-5 | test-case | `tools/lint-skills/tests/test_phase_boundary_text.py::test_fence_runs_installed_cli` | no |
| BR-7 | test-case | `tools/lint-skills/tests/test_phase_boundary_text.py::test_fences_say_not_on_read` | no |
| BR-11 | test-case | `tools/lint-skills/tests/test_phase_boundary_text.py::test_event_records_stay` | yes |
| AC-4 | test-case | `tools/lint-skills/tests/test_phase_boundary_text.py::test_no_separate_boundary_writes` | no |
| AC-8 | test-case | `tools/lint-skills/tests/test_phase_boundary_text.py::test_base_check_fences_unchanged` | yes |

## Technical Notes

Fence bodies use double-quoted placeholders so the census can route them.
Keep R3 at ordinal `#3` in `phases-telemetry.md`: `fence_census.EXCISED` keys on it.

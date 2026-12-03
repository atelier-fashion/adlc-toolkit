---
id: TASK-316
title: "Flag commands that look outside the working copy; print and record the launch ceiling"
status: complete
parent: REQ-725
created: 2026-12-02
updated: 2026-12-02
dependencies: [TASK-313]
repo: adlc-toolkit
---

## Description

Architecture ADR-6 (`outside_reads`) and ADR-7 (`attempt_cap`, `plan_ceiling`).

## Files to Create/Modify

- `tools/adlc/harness_probe.py` — `Engine._outside_reads`, `attempt_cap`, `plan_ceiling`, the pre-run line, `format_dry_run`, `launches.ceiling`
- `tools/adlc/tests/test_harness_probe_outside.py` — new: AC-13, AC-14

## Acceptance Criteria

- [ ] AC-13: a fake antigravity launch with `look-outside` carries `outside_reads` naming `ls <run_dir>/captures` and the transcript-root listing, scrubbed; its status and reason equal the same launch without the flag; on a `perform` run of every profile no launch has `outside_reads`.
- [ ] AC-14: for the full antigravity plan the pre-run line and `--dry-run` print the planned count and a ceiling equal to the sum of the planned launches' attempt caps, computed in the test from the plan and the `*_ATTEMPTS` constants; `launches.ceiling` equals it; `launches.actual <= ceiling` in every e2e scenario this file runs.
- [ ] `_launch_one` uses `attempt_cap`; no cap value changes.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-13 | test-case | `tools/adlc/tests/test_harness_probe_outside.py::test_outside_reads_flagged_and_verdict_unchanged` | yes |
| BR-14 | test-case | `tools/adlc/tests/test_harness_probe_outside.py::test_ceiling_printed_and_recorded` | no |
| AC-13 | test-case | `tools/adlc/tests/test_harness_probe_outside.py::test_outside_reads_flagged_and_verdict_unchanged` | yes |
| AC-14 | test-case | `tools/adlc/tests/test_harness_probe_outside.py::test_ceiling_printed_and_recorded` | no |

## Technical Notes

- Exempt tokens: those that appear in the launch's prompt or stdin text, and anything under
  `realpath(spec.cwd)`. Compare `realpath` on both sides (`/var` vs `/private/var`).
- The flag is evidence only: assert the sub-result's `status`/`reason` with and without it.

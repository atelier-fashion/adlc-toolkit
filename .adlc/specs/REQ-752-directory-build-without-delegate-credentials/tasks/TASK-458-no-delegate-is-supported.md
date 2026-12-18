---
id: TASK-458
title: "Make an install without the delegate files a supported state on main"
status: draft
parent: REQ-752
created: 2026-12-18
updated: 2026-12-18
dependencies: []
contracts: [delegate-only-files, delegation-absent-line]
---

## Description

On main, make every shipped consumer of the delegate-only files treat their absence as "delegation is not part of this install" (ADR-2), and confirm every delegate-reaching skill and workflow completes through its fallback.

## Files to Create/Modify

- `tools/adlc/checks.py` — doctor's delegate check: missing `_common.py` or `requirements.txt` → one info line, no failure
- `tools/adlc/exec_safety.py` — `INSTALL_FILES`: delegate entries optional when absent
- `tools/adlc/tests/test_checks.py` — case: delegate files removed → info, exit unaffected
- `tools/adlc/tests/test_exec_safety.py` — case: install manifest without delegate files
- `partials/tests/cross-family-review.test.sh` — case: no adlc-read → recorded `skipped`
- `analyze/SKILL.md` — add a fallback to any delegated step that lacks one (audit result)
- `wrapup/SKILL.md` — same
- `harness/claude/exec-fence-census.json` — regenerate if a skill fence changes

## Acceptance Criteria

- [ ] `adlc doctor` on a tree without the delegate files exits as it does today and prints one info line about delegation
- [ ] The exec engine launches with the delegate files absent
- [ ] With `delegate.enabled: true` and no `adlc-read`, `/spec`, `/analyze`, `/proceed` Phase 5, `/wrapup` and the `/sprint` workflow's delegated steps take their fallback; telemetry records `unavailable`; nothing reads a key
- [ ] With the delegate files present and delegation enabled (symlink route), behavior and the delegate test suites are unchanged

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-2 | test-case | `partials/tests/cross-family-review.test.sh` | yes |
| BR-3 | test-case | `partials/tests/delegate-gate.test.sh` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_checks.py::test_doctor_without_delegate_files` | yes |
| AC-2 | test-case | `tools/adlc/tests/test_exec_safety.py::test_install_manifest_without_delegate` | yes |
| AC-3 | test-case | `tools/delegate/tests` | yes |

## Technical Notes

The gate already returns 2 (`no-binary`) without the CLI, and the gate may veto but never grant (LESSON-008), so no gate change is expected. Write the audit of every delegated step (file, step, fallback present or added) into the commit message or the REQ's notes.

---
id: TASK-392
title: "partials/tests-diff.sh: run the installed engine from skill fences"
status: complete
parent: REQ-743
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-391]
---

## Description

Add `partials/tests-diff.sh` (`adlc_tests <select|diff|gate> [args]`) and its contract
`partials/tests-diff.md`, modelled on `partials/regression-check.sh`: run
`<ToolkitRoot>/tools/adlc/test_baseline.py` through `_adlc_forge_python -E`, pass the
verdict and exit code through when they match, otherwise print the two-line error
contract and return 2. Add its harness to `partials/tests/run.sh` on its own line.

## Files to Create/Modify

- `partials/tests-diff.sh` — new: the wrapper (POSIX, dash-clean, prefixed globals)
- `partials/tests-diff.md` — new: the contract (verbs, verdict lines, exit codes)
- `partials/tests/tests-diff.test.sh` — new: pass-through and error-contract cases with a stub engine in a sandbox ToolkitRoot
- `partials/tests/run.sh` — register the harness on its own line (LESSON-738)

## Acceptance Criteria

- [ ] A stub engine's `tests-diff: pass` / exit 0, `fail` / 1, `unjudged` / 3 pass through unchanged
- [ ] An exit code outside a verb's contract, or a first line that does not match it, becomes `tests-diff: error` (or `tests-gate: error`) and 2
- [ ] An unknown verb and a non-absolute `ADLC_TOOLKIT_ROOT` return 2 with the error contract
- [ ] The harness passes under every shell `run.sh` drives

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `partials/tests/tests-diff.test.sh` (case `engine_is_toolkit_root_copy`) | yes |
| BR-3 | test-case | `partials/tests/tests-diff.test.sh` (case `exit_codes_pass_through`) | yes |

## Technical Notes

- Source `forge.sh` only from ToolkitRoot when `_adlc_forge_python` is undefined, as
  `regression-check.sh` does.
- `gate` verdict lines start `tests-gate:`; `select` prints `tests-select:`.

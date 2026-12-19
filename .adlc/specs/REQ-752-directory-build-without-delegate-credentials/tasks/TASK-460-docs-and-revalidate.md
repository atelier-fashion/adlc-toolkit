---
id: TASK-460
title: "State the no-delegation difference and re-validate"
status: complete
parent: REQ-752
created: 2026-12-18
updated: 2026-12-18
dependencies: [TASK-458, TASK-459]
contracts: [delegation-absent-line]
---

## Description

Say in `README.md`'s install section and `RELEASING.md` step 8 that the Claude directory install has no delegation, run the release gates, publish and re-validate, and append the result to `docs/directory-submission.md`.

## Files to Create/Modify

- `README.md` — one sentence in the install section; install commands byte-identical
- `RELEASING.md` — step 8: the directory build ships without delegation
- `docs/directory-submission.md` — append the REQ-752 validation record

## Acceptance Criteria

- [x] Portal re-validation shows no credential finding on a delegate file and no cross-surface finding naming a delegate surface
- [x] `test_manifest_parity.py`, `test_newcomer_docs.py` and `space/tests/build.test.js` pass
- [x] `RELEASING.md` step 1 gates pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-4 | structural-check | `tools/lint-skills/tests/test_newcomer_docs.py` | no |
| BR-8 | structural-check | `tools/lint-skills/tests/test_newcomer_docs.py` | no |
| BR-9 | structural-check | `docs/directory-submission.md` | no |
| AC-4 | structural-check | `docs/directory-submission.md` | no |
| AC-5 | structural-check | `tools/lint-skills/tests/test_manifest_parity.py` | no |
| AC-6 | test-case | `RELEASING.md` | no |

## Technical Notes

Re-validation as in REQ-751 TASK-456. The page is excluded from the build, so quoting provider names there is safe.

## Implementation Notes

- README: the plugin-route `Delegation` bullet states the one directory/marketplace difference and links the symlink install and the repository; the scaffold paragraph says the directory build rewrites the comment. Install commands unchanged.
- RELEASING.md step 8 says the build leaves delegation out and what a directory install cannot do.
- `docs/directory-submission.md`: a REQ-752 F4 row in the findings table and a validation row for the orchestrator's portal check of `plugin-probe` @ `ea6c24f` (built from `590b9ebe`): 6 blocking, 6 refused, 4 warnings, no delegate credential finding.

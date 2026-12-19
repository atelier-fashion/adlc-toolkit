---
id: TASK-456
title: "Write the appeal notes and validation record, then re-validate"
status: complete
parent: REQ-751
created: 2026-12-18
updated: 2026-12-18
dependencies: [TASK-454, TASK-455]
contracts: [publish-branch-flag, scan-guard-patterns]
---

## Description

Create the maintainer page for appeal notes and validation records (ADR-4), link it from `RELEASING.md` step 8 and the launch checklist, run the release gates, publish the `plugin` branch from the merged change and record the portal's result.

## Files to Create/Modify

- `docs/directory-submission.md` — new: appeal notes per kept finding (matched text, what the code does, why it stays) and dated validation records (plugin commit, main commit, counts by level, remaining findings)
- `tools/plugin-dist/build.py` — exclude `docs/directory-submission.md`
- `tools/plugin-dist/tests/test_plugin_dist_build.py` — pin the new exclusion
- `RELEASING.md` — step 8 links the page
- `docs/launch-checklist.md` — the `directory-submission` row links the page

## Acceptance Criteria

- [ ] Every finding still reported has an appeal note — notes A to F cover every finding that may remain after TASK-451 to TASK-454; which ones the portal still reports is pending orchestrator portal check
- [ ] A validation record from a `plugin` build of the merged change is on the page, and the launch checklist row links it — the row links the page (done); the record is a `pending: orchestrator portal check` placeholder row the orchestrator fills from the PR head's build before merge
- [ ] `RELEASING.md` step 1 gates pass on the merged change — run on the PR head before merge (see the Phase 5 record); the run on the merged commit is the orchestrator's
- [x] `tools/launch` checklist tests pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-8 | structural-check | `tools/launch/tests/test_launch_checklist.py` | no |
| BR-10 | test-case | `RELEASING.md` | no |
| BR-11 | structural-check | `tools/launch/tests/test_launch_checklist.py` | no |
| AC-1 | structural-check | `docs/directory-submission.md` | no |
| AC-4 | test-case | `RELEASING.md` | no |
| AC-6 | structural-check | `tools/launch/tests/test_launch_checklist.py` | no |

## Technical Notes

The re-validation runs after merge, from the merged commit: `build.py --check --ref <merge>`, then `publish.sh <merge> --push`, then Re-validate in the portal with Branch `plugin`. REQ-752 TASK-460 appends its own record to the same page.

## Implementation record

- `docs/directory-submission.md` (new): how a build is checked (build, publish, re-validate with Branch `plugin`, the `plugin-probe` route), a table of every finding and what REQ-751 did, appeal notes A to F (A: the README Copilot install pair, kept; B: `sprint_exec.py` deploy and `base_check.py` trial merge; C: `forge.sh`; D: `checks.py` and `exec_safety.py`; E: README line 5, `lesson-check.md`, `plugin.json`'s `init`/`analyze`; F: F5 and F6 on the innovate workflow), and a "Validation record" table with one `pending: orchestrator portal check` row.
- `tools/plugin-dist/build.py` excludes `docs/directory-submission.md`; `test_maintainer_paths_are_excluded` pins it.
- `RELEASING.md` step 8: a "Scan findings" item links the page; the build description names the dev-only strip and its closure check; the `--check` comment says "checks only"; the "Hooks" item describes the command-and-args hook.
- `docs/launch-checklist.md`: the `directory-submission` row links the page.
- Not done here, by the runner's brief: publishing `plugin` from the merged change and re-validating in the portal (the orchestrator's).
- Tests: `tools/launch/tests/test_launch_checklist.py` and `tools/plugin-dist` (170 passed); `launch_checklist.py` reports 12 rows, 0 violations; lint passes.

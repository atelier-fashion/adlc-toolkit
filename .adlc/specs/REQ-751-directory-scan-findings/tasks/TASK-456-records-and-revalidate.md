---
id: TASK-456
title: "Write the appeal notes and validation record, then re-validate"
status: draft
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

- [ ] Every finding still reported has an appeal note
- [ ] A validation record from a `plugin` build of the merged change is on the page, and the launch checklist row links it
- [ ] `RELEASING.md` step 1 gates pass on the merged change
- [ ] `tools/launch` checklist tests pass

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

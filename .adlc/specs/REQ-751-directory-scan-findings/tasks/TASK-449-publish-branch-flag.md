---
id: TASK-449
title: "publish.sh publishes a build to a named branch for portal probes"
status: complete
parent: REQ-751
created: 2026-12-18
updated: 2026-12-18
dependencies: []
contracts: [publish-branch-flag]
---

## Description

Give `tools/plugin-dist/publish.sh` a `--branch <name>` option, defaulting to `plugin`, so a trial build can be published to a scratch branch such as `plugin-probe` and validated in the portal without moving the branch the submission tracks (ADR-1).

## Files to Create/Modify

- `tools/plugin-dist/publish.sh` — parse `--branch <name>`, validate it as a git ref name (reject `..`, then charset `^[A-Za-z0-9._/-]+$`), commit to `refs/heads/<name>` with its own history
- `tools/plugin-dist/tests/test_publish.py` — new: publish into a temp clone with and without `--branch`, check the ref moved and `plugin` did not
- `RELEASING.md` — step 8: one line on `--branch` for probe builds

## Acceptance Criteria

- [ ] `publish.sh <ref> --branch plugin-probe` creates or updates `refs/heads/plugin-probe` only; `refs/heads/plugin` is unchanged
- [ ] Without `--branch` the behavior is byte-identical to today
- [ ] A branch name holding `..`, a space or a leading `-` is refused with a message and exit 2, and nothing is written
- [ ] `pytest tools/plugin-dist` passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-11 | test-case | `tools/plugin-dist/tests/test_publish.py::test_branch_flag_targets_named_ref` | no |
| BR-11 | test-case | `tools/plugin-dist/tests/test_publish.py::test_default_branch_unchanged` | yes |

## Technical Notes

POSIX sh, as today. The refusal of a bad name is a detector, so the default-branch test is its benign path. Never check anything out and never push without `--push`, matching the script's current contract.

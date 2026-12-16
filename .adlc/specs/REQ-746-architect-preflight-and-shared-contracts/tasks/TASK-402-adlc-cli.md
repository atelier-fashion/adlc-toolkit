---
id: TASK-402
title: "adlc task-lint: register the engine in the umbrella CLI and document it"
status: complete
parent: REQ-746
created: 2026-12-16
updated: 2026-12-16
repo: adlc-toolkit
dependencies: [TASK-400, TASK-401]
contracts: [lint-cli]
tier: 2
---

## Description

Register `task-lint` in `tools/adlc/adlc.py`'s `SUBCOMMANDS` (lazy import, as
`test_baseline` is) and add its row and a short section to `tools/adlc/README.md`.

## Files to Create/Modify

- `tools/adlc/adlc.py` — `task-lint` entry calling `task_lint.main(argv)`
- `tools/adlc/README.md` — subcommand row and a `task_lint.py` section
- `tools/adlc/tests/test_task_lint.py` — a dispatch test through `adlc.py`

## Acceptance Criteria

- [ ] `python3 tools/adlc/adlc.py task-lint lint --spec <fixture>` prints the same output and exit code as `task_lint.py lint`.
- [ ] `adlc --help` lists `task-lint`.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-3 | test-case | `tools/adlc/tests/test_task_lint.py::test_adlc_dispatch_is_the_same_engine` | no |

## Technical Notes

Follow `_cmd_tests` in `adlc.py` exactly.

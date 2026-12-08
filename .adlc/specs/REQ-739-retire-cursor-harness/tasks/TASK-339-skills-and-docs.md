---
id: TASK-339
title: "Skills and docs: /init preflight, template-drift, README, tools READMEs, context docs, CHANGELOG"
status: complete
parent: REQ-739
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-338]
repo: adlc-toolkit
---

## Description

Stop offering Cursor anywhere in skills and docs. `/init` Step 8 runs
`adlc harness check-name` over the whole `--harness` list before writing anything (ADR-3).
The README gets the hand-cleanup note (BR-9). CHANGELOG gets a `### Removed` entry.

## Files to Create/Modify

- `init/SKILL.md` — drop the cursor rows and paragraph; Step 8 preflight with `check-name`
- `template-drift/SKILL.md` — drop `.cursor/cli.json` and `.cursor/permissions.json`
- `README.md` — every harness list drops Cursor; the retirement and cleanup note
- `tools/adlc/README.md` — drop cursor from the lists and the REQ-656 Cursor column; document `check-name`
- `.adlc/context/architecture.md`, `.adlc/context/project-overview.md` — drop Cursor; one sentence recording its retirement
- `partials/forge.md` — drop Cursor's `cli.json`
- `tools/adlc/adlc.py` — the `harness` help string lists `check-name`
- `tools/adlc/README.md` line naming `harness/cursor.yml` (left by TASK-335)
- `tools/adlc/tests/test_init_harness_preflight.py` — new: runs Step 8's fence (AC-4)
- `CHANGELOG.md` — `### Removed` under `## [Unreleased]`: the retirement, the reason, `/template-drift` for `session-record.sh` and `session-transcript.sh`, the `.cursor/` hand cleanup

## Acceptance Criteria

- [x] `/init --harness claude,cursor` stops before writing any file and shows the retirement message (fence run against a scratch project)
- [x] No skill or doc offers `--harness cursor`
- [x] `sh tools/lint-skills/check.sh` passes; the skill-text and README lint tests pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-8 | structural-check | `tools/lint-skills`: full run | no |
| BR-9 | structural-check | `tools/lint-skills`: full run (README cleanup note) | no |
| AC-4 | test-case | `tools/adlc/tests/test_init_harness_preflight.py::test_init_fence_writes_nothing` | yes |
| AC-12 | structural-check | `tools/lint-skills`: changelog checks | no |
| BR-11 | structural-check | `git diff --stat` over CHANGELOG (only an added section) | no |

## Technical Notes

`test_init_fence_writes_nothing` extracts Step 8's fence from `init/SKILL.md` and runs it
in a temp project with `claude,cursor`, then `claude` alone as the benign path.
`check-name` refuses any name with no shipped adapter, `gemini` included (TASK-335), so the
Step 8 text must not imply `--harness gemini` is accepted. The CHANGELOG entry names both
vendored partials TASK-337 changed: `partials/session-record.sh` and `partials/session-transcript.sh`.

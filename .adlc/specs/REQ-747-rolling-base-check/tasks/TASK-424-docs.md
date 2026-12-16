---
id: TASK-424
title: "Docs: CHANGELOG, architecture context, the CLI and workflow READMEs"
status: complete
parent: REQ-747
created: 2026-12-16
updated: 2026-12-16
dependencies: [TASK-421, TASK-422, TASK-423]
repo: adlc-toolkit
tier: 3
---

## Description

Document the rolling base check where readers look for it.

## Files to Create/Modify

- `CHANGELOG.md` — one bullet under Unreleased
- `.adlc/context/architecture.md` — the companion in the read-and-follow list; the engine in the tools list
- `tools/adlc/README.md` — the `base_check.py` verbs and exit codes
- `workflows/README.md` — the base-check leaves

## Acceptance Criteria

- [ ] `python3 tools/lint-skills/check.py` reports no new finding

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-10 | structural-check | `tools/lint-skills` (all checks) over `.adlc/context/architecture.md` | no |

## Technical Notes

- Keep the CHANGELOG bullet to the house style of the REQ-743 entry.

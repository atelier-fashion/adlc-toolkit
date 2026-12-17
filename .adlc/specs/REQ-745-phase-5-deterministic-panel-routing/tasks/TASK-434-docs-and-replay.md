---
id: TASK-434
title: "Docs, CHANGELOG, and the BR-13 replay over the REQ-744 pilot"
status: complete
parent: REQ-745
created: 2026-12-17
updated: 2026-12-17
dependencies: [TASK-430, TASK-431, TASK-432, TASK-433]
repo: adlc-toolkit
---

## Description

Run the BR-13 replay over `REQ-744/pilot/old-panel.json` on `f626aac^1..f626aac`, record the
result beside the spec for the PR body, and document the router.

## Files to Create/Modify

- `.adlc/specs/REQ-745-phase-5-deterministic-panel-routing/replay.md` — new: the replay's output and its reading
- `CHANGELOG.md`, `.adlc/context/architecture.md`, `tools/adlc/README.md`, `workflows/README.md`, `tools/delegate/README.md` — the router, `verify.panel`, `panelSkips`, `--skips`

## Acceptance Criteria

- [ ] The replay lists no lost upheld finding (or the rule that drops one is narrowed first)
- [ ] `replay.md` names each rule no recorded run exercised

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-13 | structural-check | `tools/lint-skills`: replay.md present and read by the PR body | no |
| AC-13 | test-case | `tools/adlc/tests/test_panel_route.py::test_replay_pilot_old_panel` | yes |

## Technical Notes

`test_replay_pilot_old_panel` runs only when the REQ-740 commits are in the clone, and says
so when they are not (never a silent skip).

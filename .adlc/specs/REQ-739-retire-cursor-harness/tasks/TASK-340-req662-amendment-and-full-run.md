---
id: TASK-340
title: "REQ-662 amendment, residue check, full lint and sharded test run"
status: complete
parent: REQ-739
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-336, TASK-337, TASK-339]
repo: adlc-toolkit
---

## Description

Add REQ-662's Amendments entry withdrawing the Cursor exec stage (BR-12), confirm the
history is otherwise untouched, run the residue grep, the lint, and the full test suite
sharded per test directory.

## Files to Create/Modify

- `.adlc/specs/REQ-662-exec-adapters-copilot-codex-gemini-cursor/requirement.md` — Amendments entry, newest first; `updated:` date

## Acceptance Criteria

- [ ] The amendment withdraws the Cursor stage, names Antigravity and Copilot as the stages owed, says the REQ is complete when they close, and says clauses naming Cursor or counting four adapters read without it
- [ ] `git diff --stat origin/main -- .adlc/specs .adlc/knowledge .adlc/research .adlc/bugs` shows only REQ-662's requirement.md and REQ-739's directory
- [ ] `git grep -il cursor` outside the history and CHANGELOG lists only the AC-1 and ADR-5 residue
- [ ] `sh tools/lint-skills/check.sh` passes; every test directory passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-10 | test-case | `tools/adlc/tests/test_lane_check.py` `.cursor/**` cases and its non-blocked-path cases | yes |
| BR-11 | structural-check | `git diff --stat` over the history paths | no |
| BR-12 | structural-check | REQ-662 Amendments entry, reviewed | no |
| AC-1 | structural-check | `git grep -il cursor` residue list | no |
| AC-10 | structural-check | `git diff --stat` over the history paths | no |
| AC-11 | test-case | `sh tools/lint-skills/check.sh`; pytest per test directory; partial tests | no |

## Technical Notes

The full run is over an hour single-process: shard per test directory, in the background.

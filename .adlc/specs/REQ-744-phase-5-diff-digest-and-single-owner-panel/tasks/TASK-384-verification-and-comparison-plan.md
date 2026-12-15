---
id: TASK-384
title: "verification.md records what this REQ proves now and the BR-10 comparison that waits for REQ-742"
status: complete
parent: REQ-744
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-382, TASK-383]
repo: adlc-toolkit
---

## Description

Write `verification.md` beside the spec: each BR and AC with the artifact that
proves it, and for BR-10 / AC-6 the exact comparison to run once REQ-742 merges
(which REQs, how the old panel is read from the merge base, what is measured and
the thresholds). Mark BR-10 and AC-6 open. Update `architecture.md` context's
review-panel line.

## Files to Create/Modify

- `.adlc/specs/REQ-744-phase-5-diff-digest-and-single-owner-panel/verification.md` — new
- `.adlc/context/architecture.md` — the review panel reads a digest; one owner per concern
- `CHANGELOG.md` — Unreleased entry

## Acceptance Criteria

- [ ] `verification.md` lists every BR-1..BR-11 and AC-1..AC-9 with its artifact or "open".
- [ ] The BR-10 section names the candidate REQs, the `git show <merge-base>:agents/<name>.md` source of the old panel, the REQ-742 field read, and both thresholds.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-10 | structural-check | `verification.md` "BR-10 — what remains to run" | no |
| AC-6 | structural-check | `verification.md` "BR-10 — what remains to run" | no |

## Technical Notes

- Do not mark BR-10 or AC-6 met.

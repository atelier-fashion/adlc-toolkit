---
id: TASK-366
title: "Docs, the dogfood run and final verification"
status: complete
parent: REQ-740
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-364, TASK-365]
---

## Description

Record the step where the project documents its pipeline, run the one live dogfood
criterion, and run every suite on the final tree (BR-15).

## Files to Create/Modify

- `.adlc/context/architecture.md` — the pipeline shape (Phase 1 now attacks), the companion list, and a `spec_attack.py` entry beside the arbiter's
- `README.md` — the `/proceed` row and the flow line; the `/adversary` row says the pipeline runs it in Phase 1
- `CHANGELOG.md` — `## [Unreleased]`
- `.adlc/specs/REQ-740-proceed-adversary-spec-attack/architecture.md` — `## Implementation notes` for every deviation Phase 4 finds

## Acceptance Criteria

- [x] A full-lane `/proceed` dogfood run on a fixture spec whose BRs never say who may perform its one destructive action produces `adversary-report.md` with a finding naming the omission, and the spec gains a rule or an open question before Phase 2; the run is recorded in the PR
- [x] The census in this REQ's architecture matches the tree: every site it lists changed or is marked not applicable
- [x] `tools/lint-skills`, `partials/tests/run.sh`, `node --test workflows/tests`, `tools/adlc/tests`, `tools/delegate/tests` and `tools/lint-skills/tests` pass on the final tree, each reporting a non-zero count of work done (no regression; the failures that also fail on `origin/main` in this environment are listed in the architecture's Implementation notes)

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-12 | structural-check | `tools/lint-skills`: companion list and architecture census reviewed against `git diff --stat origin/main` | no |
| BR-15 | structural-check | `tools/lint-skills`, `partials/tests/run.sh` and every `tools/*/tests` suite on the final tree | no |
| AC-1 | structural-check | the dogfood run's `adversary-report.md`, checked by `spec_attack.py check` | no |
| AC-12 | structural-check | `tools/lint-skills`: architecture census reviewed against the diff | no |
| AC-13 | structural-check | `tools/lint-skills`, `partials/tests/run.sh` and every `tools/*/tests` suite on the final tree | no |

## Technical Notes

- The adversary and the arbiter may not be dispatchable on this REQ's own run if the agents are installed from `main` (REQ-723's note); the dogfood run happens after the branch's agents are in place, and the report says which venue ran.
- Commit only behind the suites' exit codes, not a reading of their tails (LESSON-616).

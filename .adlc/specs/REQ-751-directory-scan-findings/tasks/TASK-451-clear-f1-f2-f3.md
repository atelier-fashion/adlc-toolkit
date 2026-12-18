---
id: TASK-451
title: "Clear the download-and-run, npm config set and intake icon matches"
status: draft
parent: REQ-751
created: 2026-12-18
updated: 2026-12-18
dependencies: [TASK-450]
contracts: [findings-record]
---

## Description

Change the text `findings.md` located for F1, F2 and F3 so the scan no longer matches it, using ADR-2's remedies 1 and 2 and keeping every behavior.

## Files to Create/Modify

- `tools/adlc/base_check.py` — F1 candidate: restructure the `sh -c` dot-source call if located
- `tools/adlc/exec_matcher.py` — F1: detector strings, assembled so the file no longer spells the matched command, if located
- `tools/adlc/fence_census.py` — F1: same, for its interpreter list and messages, if located
- `tools/adlc/sprint_exec.py` — F1: located text only
- `README.md` — F1: located text only; install commands stay byte-identical
- `tools/adlc/README.md` — F1: located text only
- `partials/forge.md` — F1: located text only
- `architect/SKILL.md` — F2: the located line
- `partials/intake.sh` — F3: replace the located case arm with an equivalent explicit test
- `harness/claude/exec-fence-census.json` — regenerate the golden for every changed skill fence

## Acceptance Criteria

- [ ] A probe build of this change shows none of F1, F2, F3
- [ ] Every detector keeps detecting: `test_exec_matcher.py`, `test_fence_census.py`, `test_base_check.py`, `test_req747_base_check_exec.py` pass unchanged except where a test pinned the reworded text, and each such test change is named in the commit
- [ ] `partials/tests/intake.test.sh` and `partials/tests/forge.test.sh` pass under bash, zsh, sh and dash
- [ ] The fence-census golden is regenerated and `test_golden_matches_fresh_census` passes
- [ ] A whole-tree grep for each old text finds it only where `findings.md` says it may stay (LESSON-949)

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_exec_matcher.py` | yes |
| BR-1 | test-case | `tools/adlc/tests/test_fence_census.py::test_golden_matches_fresh_census` | no |
| BR-2 | structural-check | `tools/lint-skills: skill-line-budget, toolkit-root-line, unguarded-source, cross-fence-fn` | no |
| BR-3 | test-case | `partials/tests/intake.test.sh` | yes |
| AC-1 | test-case | `tools/plugin-dist/tests/test_findings_record.py::test_every_finding_located` | no |

## Technical Notes

Only touch what `findings.md` located; candidates that probes cleared do not justify edits elsewhere. Byte-exact lines (ethos `!` line, toolkit-root line, guarded source line) must stay byte-exact. For `intake.sh`'s `''|*[!0-9]*)` arm, an explicit `[ -n "$v" ] && [ "$v" -eq "$v" ] 2>/dev/null` style test keeps POSIX parity; run the four-shell suite. Commit format `fix(<scope>): ... [TASK-451]` with a `Lessons: LESSON-908, LESSON-949` trailer where applied.

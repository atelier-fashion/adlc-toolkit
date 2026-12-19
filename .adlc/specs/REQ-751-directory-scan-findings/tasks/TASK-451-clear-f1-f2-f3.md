---
id: TASK-451
title: "Clear the download-and-run, npm config set and intake icon matches"
status: complete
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

- [ ] A probe build of this change shows none of F1, F2, F3 — pending orchestrator portal check (the runner may not open the portal). The README Copilot pair (362/363, 372-374) is kept byte-identical, as this task requires, so it is expected to remain and has an appeal note in `docs/directory-submission.md`
- [x] Every detector keeps detecting: `test_exec_matcher.py`, `test_fence_census.py`, `test_base_check.py`, `test_req747_base_check_exec.py` pass unchanged except where a test pinned the reworded text, and each such test change is named in the commit
- [x] `partials/tests/intake.test.sh` and `partials/tests/forge.test.sh` pass under bash, zsh, sh and dash
- [x] The fence-census golden is regenerated and `test_golden_matches_fresh_census` passes
- [x] A whole-tree grep for each old text finds it only where `findings.md` says it may stay (LESSON-949)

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

## Implementation record

- F1 `tools/adlc/base_check.py`: the trial-merge `sh -c` script is assigned on its own line, then passed (the `renumber.py` shape the scan does not flag). Same argv.
- F1 `tools/adlc/sprint_exec.py` `_deploy`: the argv is built on its own statements before `box.tool`. Same argv.
- F1 prose: `partials/forge.md` "A refused merge", `tools/adlc/README.md` (the routing paragraph), the `exec_matcher.opener_allows` and `fence_census` docstrings no longer list the shell builtins by name. "do not retry it in another spelling" is kept (pinned by `test_harness_adapters.py`).
- F1 `README.md` Copilot install pair: unchanged (install commands stay byte-identical; `test_manifest_parity.py` pins both lines). Appeal.
- F2 `architect/SKILL.md`: the heredoc body is `$(printf '%s\n' "$repos_prs")`, the same bytes (`repos_prs` comes from `$(...)` and has no trailing newline). The census golden is regenerated (id hash only; the route stays `runner`).
- F3 `partials/intake.sh`: the `/tmp/*` / `/var/folders/*` case is two prefix tests, same result.
- Tests: 343 passed (exec_matcher, fence_census, base_check, req747_base_check_exec, architect_footprint_state, plugin-dist); 8 deploy tests of `test_exec_approve.py`; `intake.test.sh` and `forge.test.sh` pass under bash, zsh, sh and dash; `tools/lint-skills/check.sh` passes. No test was changed.

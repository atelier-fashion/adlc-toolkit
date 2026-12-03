---
id: TASK-318
title: "README, CHANGELOG, spec amendments, and the sandbox and nothing-else-moves guards"
status: complete
parent: REQ-725
created: 2026-12-02
updated: 2026-12-02
dependencies: [TASK-314, TASK-315, TASK-316]
repo: adlc-toolkit
---

## Description

BR-10's and BR-17's documentation and amendments, BR-15's sandbox guards, and BR-16's
comparison of every other profile's result before and after.

## Files to Create/Modify

- `tools/adlc/README.md` — in the `adlc harness probe` section (no new `## ` heading): the version rule and exit code, the three proof sources, the baseline rule with both bases (written once), records removed between launches and the three named leftovers, `outside_reads` and its limit, the ceiling; the memory-inspection residual
- `CHANGELOG.md` — Unreleased entry
- `.adlc/specs/REQ-664-harness-capability-probes/requirement.md` — dated amendment citing REQ-725 BR-9 for the catalogue row, BR-17's lead and (a), AC-6, AC-16 (AC-16's `runs-all` readings)
- `.adlc/specs/REQ-662-exec-adapters/requirement.md` — BR-11's pointing sentence (path per the repo)
- `.adlc/specs/REQ-658-*/requirement.md` — `## Deferred`: the four probe follow-ups delivered, the rest owed
- `.adlc/research/antigravity-compatibility.md` — `## Owed` items 2 and 3 delivered
- `tools/adlc/tests/test_harness_probe_docs.py` — README names equal `VERSION_REFUSALS`, `SUBMISSION_PROOFS`, `BASES`; amendment greps of AC-17
- `tools/adlc/tests/test_harness_probe_sandbox.py` — new: AC-15's no-real-binary guard and credential canaries; AC-16's before/after comparison

## Acceptance Criteria

- [ ] AC-15: a test fails if a probe test's sandbox PATH resolves any of `agy`, `gemini`, `codex`, `claude`, `copilot`, `agent` outside the sandbox bin, and two canaries in the sandbox HOME (`~/.gemini/oauth_creds.json`, `~/.gemini/google_accounts.json`) are byte-identical after every scenario that test runs and appear in no result file; the probe module imports only the standard library.
- [ ] AC-16: on every fake profile but antigravity, a `perform` result, with `ran_at`, `date`, run paths and nonces normalised, differs from the result of the same run at `origin/main`'s probe module (loaded from `git show` into a temp dir) only by `version_checks`, `launches.ceiling`, `submission_proof` and `basis`. `git diff origin/main --stat` shows nothing under `harness/`, no `tools/adlc/exec_*.py`, and `harness_render.py` / `harness_doctor.py` changed only in the record check.
- [ ] AC-17: README carries each BR-17 item; REQ-664's amendment cites BR-9 and `grep "allow not required"` in REQ-664 hits only inside that amendment's account of the change and the lines it amends; REQ-662 BR-11 carries the pointing sentence; REQ-658 and the compatibility note marked as BR-17 says; `antigravity.json` untouched.
- [ ] `sh tools/lint-skills/check.sh` clean; `sh partials/tests/run.sh` exits 0.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-10 | test-case | `tools/adlc/tests/test_harness_probe_docs.py::test_readme_states_the_baseline_rule_once` | no |
| BR-15 | test-case | `tools/adlc/tests/test_harness_probe_sandbox.py::test_no_real_harness_and_canaries_untouched` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_harness_probe_sandbox.py::test_other_profiles_differ_only_by_new_fields` | yes |
| BR-17 | test-case | `tools/adlc/tests/test_harness_probe_docs.py::test_req725_docs_and_amendments` | no |
| AC-15 | test-case | `tools/adlc/tests/test_harness_probe_sandbox.py::test_no_real_harness_and_canaries_untouched` | yes |
| AC-16 | test-case | `tools/adlc/tests/test_harness_probe_sandbox.py::test_other_profiles_differ_only_by_new_fields` | yes |
| AC-17 | test-case | `tools/adlc/tests/test_harness_probe_docs.py::test_req725_docs_and_amendments` | no |

## Technical Notes

- The README probe section is split on `"\n## "` by the docs test: add `###` headings only.
- The AC-16 comparison runs the old module in-process from a temp copy of `origin/main`'s
  `tools/adlc` and the new one from the tree, each against its own sandbox with the same
  fake; skip with a reason when `origin/main` is not fetched.

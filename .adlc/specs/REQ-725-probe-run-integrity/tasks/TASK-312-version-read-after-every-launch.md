---
id: TASK-312
title: "Read the harness version after every launch; a moved or unread version stops the run"
status: complete
parent: REQ-725
created: 2026-12-02
updated: 2026-12-02
dependencies: [TASK-311]
repo: adlc-toolkit
---

## Description

Architecture ADR-1: the first version read refuses on `unknown`; a read after every launch
(up to three tries while unread) stops the run on a change or an unconfirmed read, with the
cleanup of an interrupt and no result or fixture written; a normal run records
`version_checks`.

## Files to Create/Modify

- `tools/adlc/harness_probe.py` — `VERSION_REFUSALS`, `VERSION_READ_TRIES`, `VERSION_RETRY_DELAY`, `_VersionStop`, `Engine.version_reads`, `Engine._check_version`, the stop in `run()`, the first-read refusal in `main`, `version_checks` in `write_result`
- `tools/adlc/tests/test_harness_probe_version.py` — new: AC-1 to AC-4

## Acceptance Criteria

- [ ] AC-1: version moves during launch 1, and during the last launch: exit 1, stderr names both versions and the launch id, the fake's log shows the launches made, the sandbox repo's result file and fixture are byte-identical to before (absent if absent), no run directory under the temp root, no marker.
- [ ] AC-2: a stable full `perform` run on fake antigravity writes `version_checks.reads == launches.actual + 1`, `stable: true`; `touch-binary` with the same version is not refused.
- [ ] AC-3: first read `FAIL` → refused before any launch, exit 1, naming the binary; one `FAIL` after launch 2 then success → not refused; three `FAIL`s after launch 2 → `version-unconfirmed`, no result, AC-1's cleanup.
- [ ] AC-4: `exec_verify.verdict`, `adlc harness detect` and `adlc harness doctor` output equal for a result file with and without `version_checks` and `launches.ceiling`; `--only` carries entries forward on the same fake and tool version and replaces them with `unknown / not-run-this-version` when the fake version is bumped.
- [ ] Readings printed on a stop are marked `(not recorded)`; events `version_checked`, `version_moved`, `run_refused` are emitted.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_harness_probe_version.py::test_version_moved_during_first_launch_stops_the_run` | no |
| BR-1 | test-case | `tools/adlc/tests/test_harness_probe_version.py::test_stable_run_is_not_refused` | yes |
| BR-2 | test-case | `tools/adlc/tests/test_harness_probe_version.py::test_unread_versions` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_harness_probe_version.py::test_stable_run_is_not_refused` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_harness_probe_version.py::test_readers_ignore_the_new_keys` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_harness_probe_version.py::test_version_moved_during_first_launch_stops_the_run` | no |
| AC-2 | test-case | `tools/adlc/tests/test_harness_probe_version.py::test_stable_run_is_not_refused` | yes |
| AC-3 | test-case | `tools/adlc/tests/test_harness_probe_version.py::test_unread_versions` | yes |
| AC-4 | test-case | `tools/adlc/tests/test_harness_probe_version.py::test_readers_ignore_the_new_keys` | yes |

## Technical Notes

- Use `--only` with a small probe set (`stdin-prompt`, two launches) wherever the rule
  does not need a full plan, to keep the suite fast; AC-1's "last launch" case and AC-2's
  full run use the full antigravity plan once each.
- The version-script lines are: read 0 (start), then one per launch made, plus retries of
  an unread check. Build the sequence in the test from `harness_probe.plan(...)`.
- `VERSION_RETRY_DELAY` is a module constant; tests monkeypatch nothing (they run the CLI
  as a subprocess), so keep it at 1.0 s and accept 2 s in the three-FAIL case.
- `main` already prints the pre-run line after the first read; refuse before it.

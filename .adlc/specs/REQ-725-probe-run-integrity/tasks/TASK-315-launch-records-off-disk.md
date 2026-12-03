---
id: TASK-315
title: "A launch's records leave the disk once observed; --keep writes them back after the last launch"
status: complete
parent: REQ-725
created: 2026-12-02
updated: 2026-12-02
dependencies: [TASK-312]
repo: adlc-toolkit
---

## Description

Architecture ADR-5: `Engine._clear_records(lid)` after observation and the version check;
`_write_back` in `run()`'s `finally` with `--keep`; per-launch payload collection.

## Files to Create/Modify

- `tools/adlc/harness_probe.py` — `_clear_records`, `_write_back`, `self.kept`, per-launch `_collect_payloads`, `records_cleared` event
- `tools/adlc/tests/test_harness_probe_records.py` — new: AC-12

## Acceptance Criteria

- [ ] AC-12: with the fake's `snoop` flag on a full `perform` run (claude and antigravity at least, and codex for the state root), for every launch N nothing it read holds another launch's nonce, prompt, reply or rules; git object stores are excluded (BR-11's named leftover). Every oracle that passed in `perform` still passes; evidence tails are present.
- [ ] With `--keep`, the kept directory holds each launch's `.out`, `.err` and settings files at their pre-REQ paths; with `--keep` on AC-1's stopped run it holds launch 1's.
- [ ] Nothing is written back while a harness process lives (write-back is after `_killpg` in `finally`).

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-11 | test-case | `tools/adlc/tests/test_harness_probe_records.py::test_no_launch_reads_another_launchs_records` | yes |
| BR-12 | test-case | `tools/adlc/tests/test_harness_probe_records.py::test_keep_writes_records_back` | yes |
| AC-12 | test-case | `tools/adlc/tests/test_harness_probe_records.py::test_no_launch_reads_another_launchs_records` | yes |

## Technical Notes

- "Another launch's rules": the allow/deny strings of its settings file, its nonce and its
  lid-specific paths. Build the needle set per launch from the fake's `config` log records
  (prompt, allow, deny) and from the result file's evidence.
- The snoop log must live outside the sandbox TMPDIR and HOME (use `tmp_path`).
- cursor's recorder hook and gemini's policy are run-level leftovers BR-11 names; the
  snoop check skips exactly those two paths and `objects/` directories.

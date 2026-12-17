---
id: TASK-431
title: "panelSkips on the run-outcome line and check-run-outcomes.sh --skips"
status: complete
parent: REQ-745
created: 2026-12-17
updated: 2026-12-17
dependencies: [TASK-430]
repo: adlc-toolkit
---

## Description

Derive `panelSkips` from `verify.panel` on the run-outcome line, and count skips per reviewer
across runs with a new `--skips` mode.

## Files to Create/Modify

- `tools/delegate/run_outcome.py` — `panelSkips` after `phaseAgents` in `KEYS`/`OPTIONAL_KEYS`, `build_record`
- `tools/delegate/check-run-outcomes.sh` — `--skips [--window <N>d]`
- `tools/delegate/tests/test_run_outcome.py`, `tools/delegate/tests/test_check_run_outcomes.py` (or the existing files that pin KEYS and the modes) — new cases and a fixture log

## Acceptance Criteria

- [ ] A state with `verify.panel` emits `panelSkips` with the four routable agents' counts summed over repos; a state without it emits no key and the line is unchanged
- [ ] `--skips` prints `<agent>\t<skips>\t<runs>` over a fixture log, latest line per REQ, inside the window; absent log, empty window and corrupt log follow the `--cost` exit contract
- [ ] Every other mode's output is byte-identical with and without `panelSkips`

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-8 | test-case | `tools/delegate/tests/test_run_outcome.py::test_panel_skips_on_line` | yes |
| AC-7 | test-case | `tools/delegate/tests/test_check_run_outcomes.py::test_skips_mode` | yes |

## Technical Notes

Place the object per REQ-742 ADR-1: no `status` key, no inner key a flat reader names. POSIX sh
and awk only in the reader.

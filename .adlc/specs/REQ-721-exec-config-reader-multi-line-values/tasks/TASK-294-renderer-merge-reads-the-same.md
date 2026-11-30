---
id: TASK-294
title: "The renderer's merge, list union and drift check read the same constructs"
status: complete
parent: REQ-721
created: 2026-11-27
updated: 2026-11-30
dependencies: [TASK-291]
---

## Description

Adapt `tools/adlc/harness_render.py` to TASK-291's reader and prove, through the CLI, that the
renderer reads a config holding multi-line values and writes nothing inside one (`architecture.md`
ADR-2, "What does not change"). The merge and the union are in `toml_merge.py` and were adapted
by TASK-291; this task adapts the three call sites and their messages, and carries the renderer's
tests (LESSON-756: this caller has never met these constructs).

## Files to Create/Modify

- `tools/adlc/harness_render.py` — `_config_drift` reads `Value`; `merge_toml` and `add_writable_root` give the reader's action where it has one
- `tools/adlc/tests/test_harness_codex.py` — the two render refusals that become readings; new cases for BR-5, BR-9, BR-14

## Acceptance Criteria

- [ ] Into a project config holding a top-level multi-line array, a multi-line string whose content includes a line spelling `[a]`, and a table with multi-line `args`: `adlc harness render` inserts the owned keys before the first real header and every other byte is unchanged; a second render changes nothing; the drift check reads the result as in step
- [ ] `adlc harness install --harness codex --writable-root <path>` into a user config holding multi-line `args` in another table adds its entry and every other byte is unchanged
- [ ] An owned key written as a multi-line string refuses (`is not a plain string`), exits non-zero and writes nothing
- [ ] The owned list (`writable_roots`) written across lines refuses, names the key, says to write the array on one line, and writes nothing
- [ ] `_config_drift` reports an owned key with no one-line text as stale, using `describe(value)`, and never raises on a `Value`
- [ ] Every other refusing row of the render table in `test_harness_codex.py` still refuses (AC-25)
- [ ] No rendered golden changes: `adlc harness render --check` is clean
- [ ] `python3 -m pytest tools/adlc/tests/test_harness_codex.py -q` passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-5 | test-case | `tools/adlc/tests/test_harness_codex.py::test_the_merge_reads_a_config_holding_multi_line_values` | yes |
| BR-9 | test-case | `tools/adlc/tests/test_harness_codex.py::test_an_owned_value_that_spans_lines_refuses_and_writes_nothing` | yes |
| BR-14 | test-case | `tools/adlc/tests/test_harness_codex.py::test_the_merge_reads_a_config_holding_multi_line_values` | yes |
| AC-11 | test-case | `tools/adlc/tests/test_harness_codex.py::test_the_merge_reads_a_config_holding_multi_line_values` | yes |

## Technical Notes

Read `architecture.md`, then `harness_render.py` lines 1120-1184 and 1676-1695. The rest of the
module is not touched.

- `_config_drift`: `value = found.top.get(key)`; `have = toml_merge.plain_string(value.raw) if
  value is not None else None`; the detail line uses `toml_merge.describe(value)` when a value is
  there.
- `merge_toml` and `add_writable_root` format a `TomlConstructError`. Append `exc.action` when it
  is set, so the owned-list refusal reads `… writable_roots is not a one-line array of strings:
  write that array on one line; nothing written`. Keep the existing words around it; tests pin
  `cannot be merged` and `nothing written`.
- The existing rows to change: `test_harness_codex.py` near 434-435 (`note = """…"""` and
  `roots = [` across lines were render refusals; they now read). Move them to a reading test and
  keep the table's other rows.
- Use the file's own helpers (`sandbox`, `git_repo`, `_render`, `run_cli`); they run the real CLI
  in a subprocess under a temporary `HOME`. Compare bytes before and after, not parsed values.
- Placeholder paths only (`/srv/work/repo`, `/elsewhere`).
- `harness/codex.yml` and the goldens under `harness/codex/rendered/` do not change. If
  `adlc harness render --check` reports drift, stop and report it.

Do not edit `toml_merge.py` (report a reader defect to the orchestrator), `exec_surfaces.py`,
`exec_trust.py` or `sprint_exec.py`. Do not run git commands that write.

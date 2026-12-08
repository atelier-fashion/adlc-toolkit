---
id: TASK-335
title: "Core retirement: RETIRED entry, CLI refusals and check-name, adapter and formats removed, via:/also: fixture"
status: complete
parent: REQ-739
created: 2026-12-08
updated: 2026-12-08
dependencies: []
repo: adlc-toolkit
---

## Description

Remove the Cursor adapter and its two render formats, add the one RetiredHarness entry,
and make render, install, doctor and drift refuse `cursor` with it (ADR-1, ADR-2). Add
`adlc harness check-name` for `/init` (ADR-3). Move the `via:` and `also:` coverage onto a
test-only adapter (ADR-4).

## Files to Create/Modify

- `tools/adlc/harness.py` — drop the `cursor` row from `HARNESSES` and its docstring sentence; add `RetiredHarness`, `RETIRED`, `retired_message()`
- `tools/adlc/harness_adapter.py` — drop the two `cursor-*` FORMATS entries; `HarnessRetired(AdapterError)` raised in `resolve_adapter()` before the table lookup; reword the schema-history comments
- `tools/adlc/harness_render.py` — delete `format_cursor_cli`, `format_cursor_terminal`, their FORMATS rows, the `terminalAllowlist` read in `_settings_sets`; reword the `.cursor/` comments
- `tools/adlc/harness_cli.py` — `_refuse_retired()` at the top of `cmd_render` (project and exec), `cmd_install` (whole list first), `cmd_doctor`, `cmd_drift`; new `check-name` verb; reword the `CURSOR_TRACE_ID` example
- `tools/adlc/checks.py` — drop "and Cursor" from the skills-view and mount messages
- `harness/cursor.yml`, `harness/cursor/` — delete
- `harness/claude.yml` — `read_by: [copilot]` and its comment
- `harness/claude/README.md` — drop the Cursor mentions
- `templates/hooks.yml` — comment drops Cursor
- `tools/adlc/tests/fixtures/harness/viafix.yml` — new test-only adapter with `via:claude` agents/hooks and a permissions `also:`
- `tools/adlc/tests/test_harness_retired.py` — new: the refusal tests
- `tools/adlc/tests/test_harness_adapters.py`, `test_harness.py`, `test_checks_home.py`, `test_harness_codex.py`, `test_harness_antigravity.py`, `test_harness_copilot_render.py`, `test_harness_framework.py`, `test_harness_family.py`, `test_exec_adapter.py`, `test_session_record_table.py` — drop Cursor; rewrite shared-behaviour cases onto copilot or the fixture

## Acceptance Criteria

- [x] `render`, `install`, `doctor` and `drift` with `--harness cursor` exit 2, print the RETIRED text, and write nothing (tree and `$HOME` unchanged)
- [x] `--harness nosuch` prints today's unknown-harness error
- [x] `check-name claude copilot` exits 0; `check-name claude cursor` exits 2 with the RETIRED text; `check-name nosuch` exits 2 with the unknown error
- [x] `detect` reports claude, copilot, codex, gemini, antigravity and never probes `agent`/`cursor-agent`
- [x] The fixture adapter loads via `--adapter-path`; a `via:claude` surface renders nothing of its own and an `also:` file is rendered; the loader refusals for a bad `also:` still fire on it
- [x] With `.cursor/cli.json` and `.cursor/permissions.json` in a consumer fixture, `adlc doctor` and `adlc harness drift --opted-in` report nothing about either and leave both untouched
- [x] `python3 -m pytest tools/adlc/tests -q` passes for every file this task touches

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_harness_adapters.py::test_adapters_load` | no |
| BR-2 | test-case | `tools/adlc/tests/test_harness_adapters.py` via/also fixture cases | no |
| BR-3 | test-case | `tools/adlc/tests/test_harness_retired.py::test_every_cli_verb_refuses_with_the_one_entry` | no |
| BR-3 | test-case | `tools/adlc/tests/test_harness_retired.py::test_a_shipped_harness_is_not_refused` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_harness.py` detect table cases (shipped harnesses still detected) | yes |
| BR-9 | test-case | `tools/adlc/tests/test_harness_retired.py::test_consumer_cursor_files_are_not_checked` | yes |
| AC-2 | test-case | `tools/adlc/tests/test_harness_retired.py::test_every_cli_verb_refuses_with_the_one_entry` | no |
| AC-3 | test-case | `tools/adlc/tests/test_harness_retired.py::test_unknown_name_keeps_its_error` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_harness.py` detect table cases | no |
| AC-6 | test-case | `tools/adlc/tests/test_harness_adapters.py` viafix cases | no |
| AC-9 | test-case | `tools/adlc/tests/test_harness_retired.py::test_consumer_cursor_files_are_not_checked` | yes |

## Technical Notes

- `claude.yml`'s `read_by` is validated against `detect_table()`; edit it in the same commit as the table row.
- `cmd_install` must check every name of its list before writing the first file.
- `HarnessRetired` must not subclass `AdapterNotShipped` (that one is a SKIP).
- The probe half of BR-3 is TASK-336; the test there asserts the same text as this task's.
- Remove `harness/cursor/rendered/` only together with its golden assertions (`test_shipped_goldens_name_the_rendered_files`).
- The fixture's `name:` must equal the `--harness` value it is loaded with.

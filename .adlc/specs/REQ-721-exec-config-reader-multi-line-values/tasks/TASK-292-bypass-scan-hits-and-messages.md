---
id: TASK-292
title: "The bypass scan reads the new reader: a watched key that spans lines is a hit, and every refusal gives a true action"
status: complete
parent: REQ-721
created: 2026-11-27
updated: 2026-11-27
dependencies: [TASK-291]
---

## Description

Adapt the bypass scan in `tools/adlc/exec_surfaces.py` to TASK-291's reader (`architecture.md`
ADR-3, ADR-5, ADR-6). A watched key whose value has no one-line text is a hit that names the key
and its lines. A refusal of an unreadable TOML config takes its action from the reader, and the
sentence about the reader no longer says each value sits on one line.

## Files to Create/Modify

- `tools/adlc/exec_surfaces.py` — `Hit` gains `lines`; `_toml_lookup` compares tuples; `_toml_hits`, `hit_text`, `_TOML_READER`, `_toml_advice` and the docstrings that describe the reader
- `tools/adlc/tests/test_exec_surfaces.py` — the cases that pinned the old refusals and messages; new cases for BR-8, BR-9, BR-16, BR-17

## Acceptance Criteria

- [ ] `Hit = namedtuple("Hit", "path key value lines")` with `lines` defaulting to `None`; a JSON hit and a one-line TOML hit are as today with `lines` `None`
- [ ] A watched key whose `Value.raw` is `None` is a hit with `value` `None` and `lines` from `Value.where()`; `hit_text` then reads `… sets <key> (<lines>), a bypass_config_keys key that relaxes approval or sandboxing, so the run is refused (REQ-662 BR-16)` and holds no text from the value
- [ ] These are hits, and none of their texts contains `cannot be read`: `writable_roots` under `[sandbox_workspace_write]` as a multi-line array, the same array empty across two lines, `sandbox_permissions` as a multi-line array, `sandbox_mode = """workspace-write"""`, `approval_policy` as a `'''` string. The same cases hit in a working copy's `.codex/config.toml` against its own key list
- [ ] These are not hits: `sandbox_permissions` as a multi-line array under `[profiles.fast]`; an unlisted key under `[sandbox_workspace_write]` as a multi-line array; `sandbox_mode = "workspace-write"` on one line; a watched key name written inside a multi-line string or array
- [ ] `["sandbox_workspace_write.x"]` (one quoted part holding a dot) is neither the watched table nor a table under it
- [ ] `_toml_lookup` splits the adapter's key on dots and looks up tuples; no dot-joined table name remains in the module
- [ ] A TOML refusal's text holds the file, the construct, `at line N` (or `in the whole file` for a BOM or a carriage return), and the reader's `action` for that construct. No refusal from this module says `on one line`
- [ ] The sentence about the reader says what it reads: a plain `key = value` at the top level or under its `[table]` header, and a multi-line array or string followed to its end
- [ ] With a marker string inside an MCP table's `env` (inline table), its multi-line `args`, and a multi-line string, no refusal or hit text from any case above contains the marker
- [ ] `python3 -m pytest tools/adlc/tests/test_exec_surfaces.py -q` passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-8 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_a_watched_key_that_spans_lines_is_a_hit` | yes |
| BR-9 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_a_compared_value_equals_only_on_one_line` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_a_toml_refusal_names_file_construct_line_and_action` | yes |
| BR-17 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_no_refusal_or_hit_quotes_an_unwatched_value` | yes |
| BR-18 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_no_refusal_says_on_one_line` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_the_key_after_a_multi_line_value_is_a_hit` | yes |
| AC-6 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_bypass_scan_on_the_shipped_codex_block` | yes |
| AC-9 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_a_watched_key_that_spans_lines_is_a_hit` | yes |

## Technical Notes

Read `architecture.md` ADR-3, ADR-5 and ADR-6, then `exec_surfaces.py` lines 74-84 and 928-1131.
The rest of the module (1338 lines) is not touched.

- `_toml_hits` still adds a final newline to a file that has none before it scans.
- `same` for an owned value: `plain_string(value.raw) == want` for a string, `value.raw ==
  json.dumps(want)` otherwise. A value with no `raw` is never the same.
- `unreadable_text(path, what, advice)` keeps its three parameters and its JSON use. For TOML,
  `what` is the construct and where; `advice` is the reader sentence plus `exc.action`. Take the
  action from `toml_merge`; delete the per-construct advice table here so there is one source
  (BR-16). An error with no action (none of the constructs `scan(text)` raises with no owned
  arguments should lack one) falls back to the `line` action.
- `sprint_exec.py` logs `Hit._asdict()`; do not edit that file. The event gains a `lines` key.
  `test_exec_surfaces.py` near line 318 pins the event payload: update it to carry `lines`.
- The existing cases to change, found by exploration: near lines 268-271 (`approval_policy =
  """never"""` was an unreadable-file refusal and is now a hit), 891-900 (`multi-line array at
  line 2` is now a hit), 912-913 and 933-935 (`strict line reader`, `on one line`). Keep every
  other refusal refusing (AC-25).
- Config text in tests uses placeholder paths (`/srv/work/repo`, `/elsewhere`) and the marker
  `MARKER-721` for the BR-17 test. No real home path, email or key shape.
- This module may name harnesses in comments as it does today; add no branch on a harness name.

Do not edit `toml_merge.py` (report a reader defect to the orchestrator instead),
`exec_trust.py`, `harness_render.py` or `sprint_exec.py`. Do not run git commands that write.

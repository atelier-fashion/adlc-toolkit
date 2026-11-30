---
id: TASK-293
title: "The trust grant, revoke and the check after it tell the block from a copy inside a value"
status: complete
parent: REQ-721
created: 2026-11-27
updated: 2026-11-27
dependencies: [TASK-291]
---

## Description

Adapt `tools/adlc/exec_trust.py` to TASK-291's reader (`architecture.md` ADR-2 to ADR-5). The
entry for a path is looked up by parts. The block is found where its lines stand outside every
multi-line value, in `grant` (for `adopted`) and in `revoke`, which must still work on a file the
strict reader refuses. `trust_snapshot` in `sprint_exec.py` lists only real table headers.

## Files to Create/Modify

- `tools/adlc/exec_trust.py` — `_scan` message with the action; `_entry` by parts; `_block_offsets`; `grant`'s `adopted`; `revoke`; `_ends_table`; new `project_tables(text)`
- `tools/adlc/sprint_exec.py` — the body of `trust_snapshot` only, and the `_PROJECT_TABLE_RE` constant above it, which moves to `exec_trust.py`
- `tools/adlc/tests/test_exec_trust.py` — tuple names; the multi-line refusal that becomes a reading; new cases for BR-9 to BR-13, BR-16, BR-25
- `tools/adlc/tests/test_trust_snapshot_tables.py` — new: BR-15 on `sprint_exec.trust_snapshot` and `exec_trust.project_tables`

## Acceptance Criteria

- [ ] `_entry` looks up `("projects", path)`; under `("projects",)`, the key `(path, "trust_level")` is read and any other key whose first part is the path refuses the grant as the operator's own entry. `[projects."/a".b]` with `trust_level = "trusted"` says nothing about the path `/a.b`: the grant appends the block, is not `pre_existing`, and the revoke restores the file byte for byte
- [ ] A `trust_level` with no one-line text in the path's table (for example `"""trusted"""`) refuses the grant, names the entry and its line, quotes nothing from the value, and writes nothing. `trust_level = "trusted"` on one line still records `pre_existing` and the revoke leaves it
- [ ] A refusal from `_scan` holds the file, the construct, the line (or `in the whole file`) and the reader's action, in the same words the bypass scan uses for the construct name and action
- [ ] `grant` on a config holding each of the three constructs anywhere, including as the last value with and without a final newline: the file after is the file before plus the block (plus one newline where there was none); the revoke returns it byte-identical with its mode unchanged
- [ ] A file that ends inside an open string or array is refused before a byte is written
- [ ] A copy of the block's exact bytes inside a multi-line string: the grant appends the real block and is neither `pre_existing` nor `adopted`; the revoke removes the appended block only; the same holds for a revoke built from the path alone (`Grant` with `created=False`, `newline_added=False`). A config holding only the comment line and header inside a string, with no real block, is `gone`, not `edited`
- [ ] `revoke` removes the block when a construct the strict reader refuses was added during the run: an `[[x]]` header appended after the block, and a top-level inline table inserted before the first header. A key appended directly after the block still leaves it as `edited` (REQ-662's rule, kept)
- [ ] With a `"""` opened above the block and never closed, `revoke` writes nothing, returns `EDITED`, and its warning names `[projects."<path>"]`. No new status word
- [ ] `project_tables(text)` returns the sorted paths of `[projects."…"]` headers on lines outside every multi-line value; `trust_snapshot` uses it, and a `[projects."/elsewhere"]` line inside a multi-line string is not listed while the same line as a real header is
- [ ] `exec_trust.py` still names no harness (`test_the_module_names_no_harness`), is standard library only, and the block's bytes are unchanged
- [ ] `python3 -m pytest tools/adlc/tests/test_exec_trust.py tools/adlc/tests/test_trust_snapshot_tables.py -q` passes

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-9 | test-case | `tools/adlc/tests/test_exec_trust.py::test_a_trust_level_that_spans_lines_is_not_trusted` | yes |
| BR-10 | test-case | `tools/adlc/tests/test_exec_trust.py::test_grant_and_revoke_are_byte_exact_around_multi_line_values` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_exec_trust.py::test_a_file_that_ends_inside_a_value_is_refused_unwritten` | yes |
| BR-12 | test-case | `tools/adlc/tests/test_exec_trust.py::test_a_copy_of_the_block_inside_a_string_is_content` | yes |
| BR-13 | test-case | `tools/adlc/tests/test_exec_trust.py::test_revoke_does_not_wait_for_the_whole_file_to_read` | yes |
| BR-15 | test-case | `tools/adlc/tests/test_trust_snapshot_tables.py::test_only_real_headers_are_named` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_exec_trust.py::test_a_trust_refusal_names_file_construct_line_and_action` | yes |
| BR-25 | test-case | `tools/adlc/tests/test_exec_trust.py::test_a_header_part_is_not_joined_into_the_path` | yes |
| AC-10 | test-case | `tools/adlc/tests/test_exec_trust.py::test_a_trust_level_that_spans_lines_is_not_trusted` | yes |
| AC-12 | test-case | `tools/adlc/tests/test_exec_trust.py::test_grant_and_revoke_are_byte_exact_around_multi_line_values` | yes |
| AC-13 | test-case | `tools/adlc/tests/test_exec_trust.py::test_a_copy_of_the_block_inside_a_string_is_content` | yes |
| AC-14 | test-case | `tools/adlc/tests/test_exec_trust.py::test_revoke_does_not_wait_for_the_whole_file_to_read` | yes |
| AC-15 | test-case | `tools/adlc/tests/test_trust_snapshot_tables.py::test_only_real_headers_are_named` | yes |
| AC-26 | test-case | `tools/adlc/tests/test_exec_trust.py::test_a_header_part_is_not_joined_into_the_path` | yes |

## Technical Notes

Read `architecture.md` ADR-3 and ADR-4, then `exec_trust.py` whole (461 lines).

- `_block_offsets(text, block)`: every offset `at` where `text` holds `block` and `at + 1` (the
  comment line's start) is in `outline(text).starts`. Return the offsets and the outline.
- `grant`: `adopted = len(offsets) == 1`, in place of `text.count(block) == 1`. Everything else
  in `grant` stays, including the read-back of its own output through the strict `_scan`.
- `revoke`: remove when exactly one offset exists and `_ends_table(text[end:])` holds, with the
  `newline_added` adjustment as today. Otherwise classify by top-level lines (the lines at
  `starts`): `edited` when a real block exists, or when a top-level line equals the block's
  comment line and a top-level line holds the header; `edited` with the cannot-know warning when
  `unknown_from` is set and the block's bytes or the header appear at or after it; else `gone`.
- `_ends_table` splits on `\n`, not `splitlines`.
- `_scan` still adds a final newline to a file that has none before it scans.
- `project_tables`: apply the header pattern that `sprint_exec.py` has today
  (`^[ \t]*\[projects\."((?:[^"\\\n]|\\.)*)"\][ \t]*(?:#.*)?$`, one line at a time) to the line at
  each offset in `starts`. Lines at or after `unknown_from` are not listed.
- **`sprint_exec.py` is being changed by another run (REQ-720).** Touch nothing in it but the
  `_PROJECT_TABLE_RE` constant (delete it and its comment) and the last statement of
  `trust_snapshot`, which becomes `et.project_tables(text)` in place of the regex `findall`. Keep
  `_ENGINE_BLOCK_RE` and the sha256 half. Do not reformat or reorder anything else in that file.
- Put the BR-15 tests in the new file, not in `test_exec_launch.py`, which the other run may
  edit. Call `trust_snapshot` on a file under `tmp_path`.
- Existing cases to change, found by exploration: `test_exec_trust.py` near 92-95 and 461-466
  (dot-joined names), 515-521 (`x = """\nmulti\n"""` was refused by `preflight` and `grant`; it
  now reads, so replace it with a never-closed string and add the reading beside it).
- Paths in tests come from the `env` fixture or are placeholders. No real home path.

Do not edit `toml_merge.py` (report a reader defect to the orchestrator), `exec_surfaces.py` or
`harness_render.py`. Do not run git commands that write.

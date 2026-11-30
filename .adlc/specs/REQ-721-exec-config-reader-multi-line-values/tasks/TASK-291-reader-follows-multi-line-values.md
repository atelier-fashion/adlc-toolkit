---
id: TASK-291
title: "The reader follows multi-line arrays and strings, names tables by their parts, and carries an action on each refusal"
status: complete
parent: REQ-721
created: 2026-11-27
updated: 2026-11-27
dependencies: []
---

## Description

Rework `tools/adlc/toml_merge.py` as `architecture.md` ADR-1 to ADR-5 describe. `scan` walks the
text by offset, split on `\n` only, and one function, `_follow`, takes a value from its first
character to its last. `scan` returns `Value` objects and names tables and in-table keys by
tuples of parts. A lenient walk, `outline`, shares `_follow`. `merge_owned` and `union_list` keep
their behaviour on every config that read before, and now read a config that holds multi-line
values elsewhere.

After this task the three callers (`exec_surfaces.py`, `exec_trust.py`, `harness_render.py`) do
not yet match the new return types; TASK-292 to TASK-294 adapt them. Run only
`tools/adlc/tests/test_toml_merge.py` here.

## Files to Create/Modify

- `tools/adlc/toml_merge.py` — `_follow`, `Value`, tuple names, `TomlConstructError.kind` and `.action`, `ACTIONS`, `name()`, `describe()`, `outline()`, `Outline`; `scan`, `plain_string`, `merge_owned`, `_array_items` and `union_list` adapted
- `tools/adlc/tests/test_toml_merge.py` — the two multi-line refusals become readings; table names become tuples; new cases for every rule below

## Acceptance Criteria

- [ ] `_follow(text, i, lineno, strict)` implements the table in ADR-1 exactly, and is the only code that decides where a value ends, for `scan` and for `outline`
- [ ] `scan` splits lines on `\n` only: a form feed, `\x85` or ` ` inside a comment or a string starts no line
- [ ] After a string or a bracketed value only blanks and a comment may follow on its closing line; anything else raises `unclassifiable line` naming that line
- [ ] `Value(raw, line, end_line, begin, end)`: `raw` is the text as today for a value on one line with no `"""` or `'''` in it, else `None`; `where()` gives `line N` or `lines N to M`; `describe(value)` gives `raw` or `a value on <where>`
- [ ] `Scan.top` maps `str -> Value`; `Scan.headers` is a list of tuples; `Scan.table_keys` maps a table tuple to an ordered map of key tuple to `Value`; `Scan.table_begin` and `Scan.table_end` map a table tuple to the offset of its header line and the offset just past it; `first_header_offset` is unchanged
- [ ] `[projects."/a".b]` and `[projects."/a.b"]` are two tables and may stand in one file; the same header twice still raises `duplicate [..] header`; in a table, `"/a".b = 1` and `"/a.b" = 1` are two keys
- [ ] `scan(owned_table="t")` still refuses a quoted or spaced spelling of `[t]` and a dotted key inside it, comparing parts
- [ ] `TomlConstructError(construct, line=None, kind=None)` has `.kind` and `.action`; `str()` of an error is unchanged for every construct that exists today; `ACTIONS` holds the table of ADR-5
- [ ] New constructs: `inline table spanning lines` (line of the opening brace), `multi-line string never closed` and `multi-line array never closed` (opening line). `scan` no longer raises `multi-line array` or `multi-line string`
- [ ] `plain_string(None)` is `None`, and a text opening with `"""` or `'''` is `None`
- [ ] `merge_owned`: inserts before the first real header (a `[a]` line inside a multi-line string above it is not one); an owned key whose `raw` is `None` raises `<key> is not a plain string`; both post-conditions kept
- [ ] `union_list`: an owned list whose `raw` is `None` raises `<key> is not a one-line array of strings` with kind `owned list`; the three arms and the read-back are kept; the result is byte-identical outside the insertion for a config holding multi-line values in other tables
- [ ] `outline(text)` returns `Outline(starts, unknown_from)` as ADR-4 describes and never raises
- [ ] Standard library only, runs on Python 3.9, imports no `tomllib`
- [ ] `python3 -m pytest tools/adlc/tests/test_toml_merge.py -q` passes, with a non-zero count of executed cases

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_toml_merge.py::test_multi_line_arrays_read` | yes |
| BR-2 | test-case | `tools/adlc/tests/test_toml_merge.py::test_multi_line_basic_strings_end_where_toml_ends_them` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_toml_merge.py::test_multi_line_literal_strings_end_where_toml_ends_them` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_toml_merge.py::test_the_line_after_a_multi_line_value_is_read` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_toml_merge.py::test_each_fail_closed_construct` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_toml_merge.py::test_nothing_is_skipped_or_guessed` | yes |
| BR-25 | test-case | `tools/adlc/tests/test_toml_merge.py::test_tables_and_keys_are_named_by_their_parts` | yes |
| AC-2 | test-case | `tools/adlc/tests/test_toml_merge.py::test_multi_line_arrays_read` | yes |
| AC-3 | test-case | `tools/adlc/tests/test_toml_merge.py::test_multi_line_basic_strings_end_where_toml_ends_them` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_toml_merge.py::test_an_inline_table_spanning_lines_is_named_as_that` | yes |
| AC-8 | test-case | `tools/adlc/tests/test_toml_merge.py::test_never_closed_names_the_opening_line` | yes |

## Technical Notes

Read `architecture.md` in this spec directory first; it is the design. Read the current
`toml_merge.py` whole (343 lines) before changing it.

**`_follow` contract.** `_follow(text, i, lineno, strict=True)` returns `(j, end_line, multi)`:
`j` the offset just past the value's last character, `end_line` the line `j - 1` is on, `multi`
true when a `"""` or `'''` delimiter was met anywhere in the value. Raise one internal exception
type carrying `construct`, `line` and `open` (true when a multi-line string or a bracket was open
at the fault); `scan` turns it into `TomlConstructError`, `outline` reads `open`.

The rules that decide where a string ends, each of which needs a case whose reading differs
without the rule (AC-18, used by TASK-295):

- basic multi-line: `\` consumes the next character, so `\"""` does not close and `\\"""` does;
  a `\` at a line end consumes the newline; a run of three to five quotes closes, the first one
  or two of four or five belonging to the string; a sixth quote is text after the delimiter.
- literal multi-line: no escapes, so `\'''` closes; three to five apostrophes close the same way.
- one-line basic string: `\` escapes; one-line literal: nothing escapes; a newline before the
  closing quote is `unterminated string`.

Inside brackets a `#` outside a string runs to the end of its line and opens nothing, whatever it
holds. A bare token inside brackets is skipped character by character and not checked.

**A value's form.** `raw` is kept when `end_line == line` and not `multi`. A one-line array that
holds a `"""x"""` element therefore has no `raw`.

**`scan` loop.** Keep every refusal and its order of checks for a key line: key parts, `=`, the
value, then the top-level checks (dotted key, quoted owned key, refused key, top-level inline
table, duplicate) or the table checks. `key with no value` is raised when nothing follows `=` on
the key's line. A value whose first character is `{` at the top level is `top-level inline table`
when it closes on its line, and `inline table spanning lines` when it does not (AC-7). Offsets: `begin` is the key's line start; `end` is the end
of the value's last line with the newline excluded.

**Names.** `name(parts)` joins with dots, quoting a part that is not `[A-Za-z0-9_-]+`. Use it in
`duplicate [%s] header`. Keep `quoted [%s] header` and `spaced [%s] header` spelled with the
adapter's own string.

**`union_list(text, table, key, item)`** keeps its string parameters; look up
`tuple(table.split("."))` and `(key,)`. It still writes `[%s]` from the string it was given.

**`outline`.** Per line outside a value: blank, comment or a line opening with `[` is one line.
Otherwise find the first `=` outside quotes on the line (a quoted key may hold one); none means
one line. Follow the value with `strict=False`. A fault with `open` false: the unit ends at the
end of the line the fault is on. A fault with `open` true: set `unknown_from` to the unit's first
line and stop. `starts` holds the offset of each unit's first line, in order, and nothing at or
after `unknown_from`. A final unit with no trailing newline still counts.

**Tests.** Rewrite the rows in `test_each_fail_closed_construct` that expected `multi-line
string` and `multi-line array` as readings, and keep every other row refusing (AC-25). Assert
`headers` as tuples. Add a must-read case beside every must-refuse case (LESSON-440). For BR-7
assert that a line the reader cannot place refuses even after a multi-line value, and that no
case reads past a refused construct. Use placeholder paths such as `/srv/work/repo`, never a real
home path. The suite's `conftest.py` already moves `HOME` to a temporary directory.

Do not edit `exec_surfaces.py`, `exec_trust.py`, `harness_render.py` or `sprint_exec.py`. Do not
run git commands that write (no add, commit, checkout, stash): the orchestrator commits.

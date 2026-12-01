# Architecture — REQ-721: the config reader follows multi-line arrays and strings

## Evidence first

Read on this branch (base `913cae3`) on 2026-11-27, before any design.

| Fact | Source |
|---|---|
| `scan` walks `text.splitlines(True)` and gives each line to `_value_end`, which refuses `"""`, `'''` and an array still open at the end of the line | `tools/adlc/toml_merge.py` 56-88, 166-227 |
| `str.splitlines` also splits on `\x0b`, `\x0c`, `\x1c` to `\x1e`, `\x85`, ` ` and ` `, which TOML does not read as line ends | Python's documented behaviour; `toml_merge.py` 177, `exec_trust.py` 410 |
| A header's name and a key's name are both `".".join(parts)` | `toml_merge.py` 157, 206 |
| The trust entry is looked up as `"projects." + path`, and a dotted key under `[projects]` as `path + ".trust_level"` | `tools/adlc/exec_trust.py` 254, 261-264 |
| A key under `[projects]` whose only part is the path (an inline table, say) is not seen by `_entry`, so the grant would append a second definition of the same table | `exec_trust.py` 260-265 |
| `grant` decides `adopted` with `text.count(block) == 1`, and `revoke` never calls the reader: it counts and finds the block's bytes in the raw text | `exec_trust.py` 390, 443-456 |
| `trust_snapshot` finds `[projects."…"]` tables with a multi-line regex over the raw text | `tools/adlc/sprint_exec.py` 411-427 |
| The bypass scan's messages say "a strict line reader, which takes each value on one line" on every TOML refusal, and "put that value on one line" for three constructs | `tools/adlc/exec_surfaces.py` 1017-1037 |
| A hit's value is logged as it is written: `Hit._asdict()` goes into the `adapter_refused` event | `sprint_exec.py` 1233-1242 |
| The trust refusal names the construct and the line and gives no action | `exec_trust.py` 247 |
| The renderer reads through the same `scan`: `merge_owned`, `union_list`, `_config_drift` | `tools/adlc/harness_render.py` 1127, 1172, 1684 |
| Watched keys are bare dotted strings in the adapter; only `harness/codex.yml` has any. `harness/antigravity.yml` has no config surface and no `bypass_config_keys` | `harness/codex.yml` 302-304; `harness/antigravity.yml` 129-130 |
| `exec_trust.py` may name no harness, and a test holds it | `tools/adlc/tests/test_exec_trust.py` 547-551 |
| The interpreters here: `python3` is 3.9.6 with no `tomllib`; `python3.11` and `python3.14` have it | `python3 --version`, `which` |
| The stage-1 live script reads and writes the operator's real `~/.codex/config.toml`. It takes no argument and has no way to be given a config | `tools/adlc/tests/e2e/codex-exec-live.py` 72-87 |
| The owner's `~/.codex/config.toml` holds no line opening with `[[` (a count, 0) | measured 2026-11-27; the file was not printed |

## Approach

One module does the reading, as today: `tools/adlc/toml_merge.py`. Its line loop becomes a walk over
the text by offset, and one new function follows a value from its first character to its last. Every
caller keeps calling `scan`. No second reader, no mode, no new module, no `tomllib` outside the
tests.

Three things change in what `scan` returns, and each caller is adapted to them in the same change:

1. A key's value is a `Value` that carries its text only in one-line form (ADR-2).
2. A table and a key inside a table are named by a tuple of parts (ADR-3).
3. A refusal carries the action the operator can take (ADR-5).

A second, lenient walk, `outline`, shares the value follower and answers one question for callers
that must act on a file `scan` refuses: which lines stand outside every multi-line value (ADR-4).
`exec_trust.revoke` and the check after the revoke use it.

## ADR-1: one value follower, a pushdown matcher that does not interpret values

`_follow(text, i, lineno, strict)` starts at the first character of a value and returns where the
value ends, the line it ends on, and whether it met a multi-line string delimiter. It decides by
the first character:

| Opens with | Followed how |
|---|---|
| `"""` | to the first `"""` not consumed by an escape; a backslash consumes the character after it, a newline included. Up to two more `"` directly after the delimiter belong to the string |
| `'''` | to the first `'''`; nothing is an escape. Up to two more `'` directly after belong to the string |
| `"` or `'` | to its closing quote on the same line (`\` escapes in a basic string only); a newline first is `unterminated string` |
| `[` or `{` | a stack of open brackets. Inside: the four string forms as above, `#` to the end of its line, a newline, nested `[` and `{`; a closer must match the top of the stack (`unbalanced bracket`). The value ends when the stack empties |
| anything else | a bare scalar: to `#` or the end of the line. A quote, bracket or brace inside it is `unclassifiable line` |

`strict` adds one refusal: a newline while a `{` is on the stack is `inline table spanning lines`,
naming the line that brace opened on. The end of the text with anything open is
`multi-line string never closed` or `multi-line array never closed`, naming the opening line (the
value's first line for brackets).

After a string or a bracketed value, `scan` allows only blanks and a comment on the closing line;
anything else is `unclassifiable line` at that line (BR-4). This applies to one-line strings and
arrays too, where the old reader kept the trailing text as part of the value. Such a line was
never valid TOML.

**Why a matcher and not an element parser.** The reader has one job inside a value: know where it
ends, the way any TOML parser must. Strings, comments and bracket nesting decide that; commas and
the spelling of a number do not. A matcher has fewer rules to get wrong, and every rule it has is
one TOML itself has. So `a = [1 2]` reads, as `a = 12abc` reads today.

**Declared residual.** The reader does not check what is inside a value: an escape sequence a
string does not allow, a control character, a malformed number or date, a missing comma. A TOML
parser rejects such a file whole, and a config Codex cannot parse relaxes nothing (the spec's
second assumption). The extent the reader computes is the extent any successful parse gives. BR-21
(c) is amended to name this class, and the corpus marks each such case.

**Lines are split on `\n` only.** A carriage return anywhere still refuses the whole file. The
walk no longer uses `str.splitlines`, so a form feed or ` ` inside a string or comment is not
a line start.

## ADR-2: a value carries its text only in one-line form

`Value` has `raw`, `line`, `end_line`, `begin`, `end`. `raw` is the value's text exactly as today
when the value sits on one line and holds no `"""` or `'''` delimiter; otherwise it is `None`.
`begin` is the offset of the key's line and `end` the offset of the end of the value's last line,
newline excluded, as the tuple in `table_keys` had them.

- **BR-17 by construction.** The `Scan` never holds text from inside a multi-line value, so no
  caller can put it in a message, an event or a note. `Value.where()` gives `line 5` or
  `lines 5 to 9`, and `describe(value)` gives the raw text or that phrase.
- **BR-9 by construction.** Every comparison goes through `raw`. A value with no `raw` equals
  nothing: `sandbox_mode = """workspace-write"""` is a hit, `trust_level = """trusted"""` is not
  `trusted`, an owned key is `not a plain string`, the owned list is `not a one-line array of
  strings`. `plain_string(None)` is `None`.
- **A string opened with `"""` or `'''` is never one-line form, even closed on its line.** The
  spec's BR-8 and BR-9 name both multi-line string forms by their syntax, and the old
  `plain_string` would have read `"""x"""` as the string `""x""`.
- **A one-line array keeps its raw text**, so `--writable-root`'s union and the one-line compare
  of `sandbox_permissions` work as today.

`Scan.top` maps a key to its `Value`; `Scan.table_keys[table]` maps a key tuple to its `Value`.

## ADR-3: tables and the keys inside them are named by their parts

`Scan.headers`, `table_keys`, `table_end` and the new `table_begin` are keyed by a tuple of the
header's parts. A key inside a table is a tuple of its parts too. `top` stays keyed by a string,
because a top-level dotted key still refuses.

The owner's answer covers the header (BR-25). The same join exists one level down, and it has the
same effect: under `[projects]`, `"/a".b.trust_level = "trusted"` was read as `trust_level` for
the path `/a.b`. BR-21 (b) would fail on it, so the key is fixed in the same change and BR-25 says
so.

Lookups compare tuples:

- `exec_surfaces._toml_lookup` splits the adapter's watched key on dots (they are bare names) and
  looks up `table_keys[parts[:i]][parts[i:]]`.
- `exec_trust._entry` looks up `("projects", path)`, then walks `("projects",)` for a key whose
  first part is the path: `(path, "trust_level")` is read; any other key for the path, an inline
  table included, is the operator's own entry and refuses the grant. The second half is new and
  closes the gap in the evidence table.
- `scan(owned_table=…)`, `merge_owned` and `union_list` take the adapter's table name as a string
  and compare its split form.

`name(parts)` spells a tuple for a message, quoting a part that is not a bare key.

## ADR-4: `outline`, for callers that act on a file `scan` refuses

`revoke` must not depend on the whole file classifying (BR-13), and the check after the revoke
warns about whatever it finds (BR-15). Both need less than `scan` gives: which lines stand outside
every multi-line value.

`outline(text)` walks the text with the same `_follow`, `strict=False`, and returns `starts` (the
offsets of every line that begins outside a multi-line value) and `unknown_from` (`None`, or the
offset of the line from which nothing is known). It raises nothing.

- A blank line, a comment and a line that opens with `[` are one line each. Any other line is
  followed from the first `=` outside quotes; a line with none is one line.
- A fault with nothing open is confined to its line: an unterminated one-line string, a stray
  closer, text after a closing delimiter. The walk goes on at the next line.
- A fault with something open (a string or bracket never closed, a mismatched closer inside an
  array) ends the walk: `unknown_from` is that value's first line, and no later line is in
  `starts`.
- An inline table may span lines here. `scan` refuses it; `outline` only needs its end.

One follower serves both walks, so they cannot disagree about where a value ends (LESSON-716: two
readings of one file is the fault).

**In `exec_trust`.** `_block_offsets(text, block)` returns the offsets where the block's bytes
stand with their comment line in `starts`. `grant` uses it for `adopted` in place of the byte
count. `revoke` removes the block when exactly one such offset exists and `_ends_table` holds, as
today. A copy inside a string is never in `starts`, so it is never counted and never removed
(BR-12). When the block's bytes or its header appear only after `unknown_from`, revoke cannot
know, writes nothing and returns `EDITED` with a warning that names the header (no new status).
`gone` and `edited` are told apart by top-level lines, not substrings.

**In `sprint_exec.trust_snapshot`.** The list of project paths comes from
`exec_trust.project_tables(text)`: the lines in `starts` only, each read as a header the way
`scan` reads one (`toml_merge.header_parts`), so the check after the revoke and the grant's own
lookup name the same spellings as the table for a path (changed in the verify pass: the header
pattern `sprint_exec.py` had took only one spelling). The sha256 half is unchanged. This is the
one-function edit the owner agreed to on 2026-11-27; `_PROJECT_TABLE_RE`, which only that function
used, is gone.

## ADR-5: a refusal carries its kind and its action, in the reader

`TomlConstructError` gains `kind` (a stable category) and `action` (what the operator can write
instead). `ACTIONS` in `toml_merge.py` is the System Model's table as data, and both checks read
it, so they cannot give different advice for one construct (BR-16).

| kind | construct text (unchanged where it exists today) | action |
|---|---|---|
| `top-level inline table` | `top-level inline table` | write that table as a `[table]` header with each key on a line of its own |
| `top-level dotted key` | `dotted key` | write that key under its `[table]` header |
| `array of tables` | `[[array-of-tables]]` | write those entries as one array of inline tables, each on one line, under the parent table's key |
| `inline table spanning lines` | `inline table spanning lines` | put the inline table on one line, or write it as a `[table]` |
| `never closed` | `multi-line string never closed`, `multi-line array never closed` | close it |
| `line` | `unclassifiable line`, `unbalanced bracket`, `unterminated string`, `unterminated table header` | write that line as `key = value`, a `[table]` header, a comment or a blank line |
| `no value` | `key with no value` | start the value on the key's line |
| `duplicate` | `duplicate key <k>`, `duplicate [<t>] header` | keep one |
| `escaped key` | `escaped key` | spell the key without an escape |
| `encoding` | `BOM`, `CRLF line endings` | save the file as UTF-8 with no BOM and with LF line endings |
| `owned list` | `<key> is not a one-line array of strings`, when the value has no one-line form | write that array on one line, each entry a plain quoted string |

The renderer-only refusals (`quoted key spelling of`, `top-level <refused key>`, `owned key …
inside a table`, `quoted [t] header`, `spaced [t] header`, `… is not a plain string`,
`re-classification failed`) keep their text and carry no action.

`multi-line array` and `multi-line string` are no longer constructs `scan` raises.

The bypass scan's sentence about the reader becomes true: it reads a plain `key = value` at the
top level or under its `[table]` header, and follows a multi-line array or string to its end. A
whole-file refusal says `in the whole file` where a line would be. The trust refusal gains the
action. "On one line" is said in one place, the owned list (BR-18).

## ADR-6: a hit on a value that spans lines names its lines

`Hit` gains a fourth field, `lines`. For a one-line value it is `None` and `value` is the raw
text, as today. For a value with no `raw`, `value` is `None` and `lines` is `Value.where()`.
`hit_text` then says `sets <key> (<lines>)` in place of `sets <key> = <value>`. The event log
takes `Hit._asdict()` unchanged, so it gains a `lines` key and never the content; `sprint_exec.py`
needs no edit for it.

## ADR-7: the corpus is data with recorded readings; the differential test reads the same data

`tools/adlc/tests/toml_corpus.py` holds the cases: each a config text and either its expected
reading (tables in order, each table's keys, each key's form and one-line text) or its expected
refusal (construct and line). Expectations are written with the case, never computed by the
reader. A small builder composes the families BR-20 asks for (each construct at the top level, in
a table, last in the file, with and without a final newline, followed by a watched key, a header,
the trust block) from a snippet and its own expected keys.

- `test_toml_corpus.py` asserts every case against `scan` on every interpreter.
- `test_toml_differential.py` checks BR-21 (a), (b), (c) against `tomllib`. Without `tomllib` it
  skips with a reason naming the module; `ADLC_REQUIRE_TOMLLIB=1` turns the skip into a failure
  that names it, as `ADLC_REQUIRE_PYYAML=1` does in `test_lane_check.py`.
- A static test walks `tools/` with `ast` and fails on any import of `tomllib` outside a `tests`
  directory (the docstring of `toml_merge.py` names the module, so a text search would be wrong).
- A fixtures test scans the corpus and the new test files for an email address, a real home path
  and a credential shape, and checks each new test module runs under the sandbox `HOME`.

`RELEASING.md` step 1 gains one line: the two TOML test files under an interpreter that has
`tomllib`, with the switch set.

## ADR-8: a name is defined one way, and a watched key written as a table is a hit

Found while building the corpus (TASK-295), where BR-21 (b) and (c) failed on configs outside
the three constructs.

- **(c): a name defined two ways.** `a = 1` then `[a]`, a header that re-opens a table a dotted
  key made, a key whose name is already a table: a TOML parser rejects each, and the reader read
  them. One of them, a value for the path under `[projects]` followed by `[projects."<path>"]`,
  read as an existing trust entry. `scan` now keeps every defined name as a full path, by how it
  was defined (a value, a table a header names, a table a longer header implies, a table a dotted
  key made), and refuses a second definition as `duplicate [..] header` or `duplicate key ..`,
  with the action "keep one". The rules are the parser's own: an implied table may be named once
  by a header, a dotted key may add to an implied table but not to one a header named, and a
  sub-table of a dotted-key table may be opened. A structural fuzz of 300,000 configs against
  `tomllib` (headers, dotted keys and values in each form; no control characters) found no config
  one accepts and the other does not, apart from the constructs BR-6 refuses on purpose. A seeded
  run of 4,000 such configs is kept in `test_toml_differential.py`.
- **(b): a watched key written as a table.** `[sandbox_mode]`,
  `[sandbox_workspace_write.writable_roots]` and `writable_roots.x = 1` under
  `[sandbox_workspace_write]` each make the watched key exist for a parser, and the scan's lookup
  found no value. `exec_surfaces._toml_table_line` now makes each a hit on the line that makes
  the key a table. Codex would most likely fail to load such a file; the scan does not rely on
  that.
- **(b): `trust_level` written as a table.** `[projects."<path>".trust_level]`, or a table under
  it, with no table for the path, gives a parser a `trust_level` for the path. `exec_trust._entry`
  refuses it as the operator's own entry, naming the table. Before, the grant's read-back of its
  own output refused it, naming a line of the grant's block. Any other table under the path
  (`[projects."<path>".notes]`) still leaves room for the block.

Both callers ask the reader one question, `Scan.line_of(parts)`: the line of the first header or
key whose name is `parts` or lies under it. Neither walks the scan's tables itself.

### Added in the verify pass

- **(c): a control character in a comment.** TOML forbids every control character but a tab in a
  comment, a parser rejects the file, and a comment is not inside a value, so BR-21 (c)'s
  exception does not cover it. `scan` refuses it as `control character in a comment`, kind `line`,
  on the comment's line: a comment line, a comment after a value or a header, and a comment
  inside a multi-line array. `outline` does not: a comment changes no value's end.
- **A deep array costs time linear in the text.** The strict walk looked through the whole stack
  of open brackets at every newline, so a repository's `.codex/config.toml` with 15,000 nested
  `[` across 15,000 lines took seconds and grew quadratically. The walk now keeps a count of
  open `{` and the line of the outermost one.
- **A conflict the merge would create is refused before it is made.** An owned key, or the owned
  list, that the file already writes as a table is refused as `<key> is written as a table`,
  naming the operator's line. A refusal of the merge's own output is `re-classification failed`
  with no line and no action: it used to carry a line of text nobody wrote and "keep one".
- **A top-level inline table with another fault** (a string in it never closed) is refused as
  that fault, not as a top-level inline table.
- **`outline` takes a `#` before any `=` as a comment**, as `scan` does, so `a # = """` opens no
  string in either walk.
- **Revoke leaves the newline that ends the line above the block** when the blank line above
  the block was deleted by hand; it used to join two lines. When the grant added the file's final
  newline and nothing follows the block, that byte still goes with the block.

## What does not change

- The trust block's bytes, the lock, the recovery-marker refusal, `check_path`, the grant's
  read-back, the atomic replace and the mode restore.
- `merge_owned`'s insertion point (before the first real header, which `scan` now finds past any
  multi-line value) and its two post-conditions; `union_list`'s three arms and its read-back.
- The bypass key lists, `harness/codex.yml`, `harness/antigravity.yml`, every rendered golden.
- The fake harness's own trust pattern (`tests/fake_harness/exec_harness.py`): it stands for the
  harness, not for the engine's reader.
- `tools/adlc/tests/e2e/codex-exec-live.py`. See AC-23 below.

## AC-23 is owed

The owner decided on 2026-11-27 to ship with AC-23 unchecked. The live script works on the
operator's real `~/.codex/config.toml`, where the login also lives, and has no way to take a
config. Running AC-1's config through it needs either a sandbox `HOME` that holds a login, which
this run may not make (credentials are not read or copied), or the operator's own config changed
for the run. That choice is the owner's, with the run, after 2026-11-30. No task maps AC-23.

Run on 2026-12-01. The script does take a config: it reads every Codex path from `$HOME` at run
time, so a throwaway `HOME` holding AC-1's config is enough. The operator signed in to that
`HOME` themselves, and nothing read or copied a credential. The record is in
`.adlc/research/harness-probes/codex-exec-manual.md`, "REQ-721 AC-23".

## Spec refinements made here, for the owner to see

- **BR-25 extended to keys** (ADR-3): the same join at key level.
- **AC-14's first case restated.** A key appended after the block belongs to the block's table,
  so it is not a top-level inline table and REQ-662's rule leaves the block as edited. The case
  becomes an `[[array-of-tables]]` header appended after the block (a construct BR-6 refuses that
  does end the block's table), and a top-level inline table inserted before the first header.
- **BR-21 (c)'s exception names the class** (ADR-1): a fault inside a value the reader does not
  interpret.
- **BR-22 and AC-20's "the suite" is two files in the release step** (ADR-7): `RELEASING.md` runs
  `test_toml_corpus.py` and `test_toml_differential.py` under an interpreter that has `tomllib`
  with the switch set. They are the only files the switch changes, and the whole suite on that
  interpreter is over an hour. The full suite still runs on the default interpreter.
- **One refusal the spec's table does not list** (ADR-8): `control character in a comment`, with
  the action for a line.

## Lessons applied

- LESSON-716: model the consumer; fail closed; pin each rule with a positive and a negative case.
  ADR-1's rules are TOML's own, and AC-18 asks for a case per ending rule whose reading differs
  without the rule.
- LESSON-440: every refusing rule has a must-not-refuse case beside it (the spec's own rule).
- LESSON-756: the renderer's merge has never met these constructs, so TASK-294 runs them through
  the CLI, not only through `scan`.
- LESSON-889, LESSON-891: AC-23's real run is recorded as owed, not replaced by a double.
- LESSON-395: the reader stays standard library on Python 3.9.

## Task graph

```
TASK-291 reader
   ├── TASK-292 bypass scan ──┐
   ├── TASK-293 trust ────────┼── TASK-295 corpus, differential, static tests
   └── TASK-294 renderer ─────┤
                              └── TASK-296 documents and amendments
```

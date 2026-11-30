---
id: TASK-295
title: "A corpus of configs with recorded readings, the differential test against tomllib, and the static tests"
status: complete
parent: REQ-721
created: 2026-11-27
updated: 2026-11-27
dependencies: [TASK-292, TASK-293, TASK-294]
---

## Description

Add the test corpus and the tests that hold the reader to it (`architecture.md` ADR-7). The
corpus is data: each case is a config and its recorded reading or refusal. One test asserts every
case against the reader on every interpreter. A second checks every case against `tomllib` where
the interpreter has it, and cannot only skip. Static tests hold `tomllib` out of the engine and
real data out of the fixtures. End-to-end tests run the realistic config and the marker config
through the bypass scan and the trust grant together.

This task adds test files only. It changes no module under `tools/adlc/` outside `tests/`.

## Files to Create/Modify

- `tools/adlc/tests/toml_corpus.py` — new: the cases and the small builder that composes the families
- `tools/adlc/tests/test_toml_corpus.py` — new: every case against `toml_merge.scan`, and the corpus's own coverage checks
- `tools/adlc/tests/test_toml_differential.py` — new: BR-21 (a), (b), (c) against `tomllib`, with the `ADLC_REQUIRE_TOMLLIB=1` switch
- `tools/adlc/tests/test_toml_reader_end_to_end.py` — new: AC-1, AC-4, AC-16, AC-17 through `exec_surfaces.bypass_scan` and `exec_trust` together; AC-21 and AC-22 as static tests

## Acceptance Criteria

- [ ] Each corpus case has a name, a config text, and either `reading` (tables in order as tuples; per table, including the top level, each key with its form `one-line` or `spans-lines` and its one-line text) or `refusal` (construct and line, the line `None` for a whole-file construct). Expectations are written in the case or composed from its parts, never produced by calling the reader
- [ ] The corpus holds: AC-1's realistic config; every case AC-2 to AC-9 name; each of the three constructs at the top level, in a table, and as the last value in the file, with and without a final newline; each of those followed by a watched key, by a table header, and by the trust block; AC-26's header cases
- [ ] For each ending rule of BR-2 and BR-3 and for BR-4, a pair of cases whose readings differ exactly because of the rule (for example `\"""` not closing against `\\"""` closing, each followed by a watched key line), and a test that names the pairs and asserts they differ
- [ ] `test_toml_corpus.py` asserts every case on Python 3.9 and passes; a case with no final newline is read as the callers read it (one newline added)
- [ ] `test_toml_differential.py`: (a) every case expected to read parses with `tomllib`, and the reader's tables and keys are the ones `tomllib` yields, compared part by part, with every one-line string or boolean equal to `tomllib`'s value; (b) for every watched key of the shipped Codex block and for `trust_level` under each `projects` table, the reader reports the key exactly when `tomllib` has it; (c) every case `tomllib` rejects is one the reader refuses, except the cases the corpus marks `unparsed_value=True`, each of which must be rejected by `tomllib` and read by the reader
- [ ] A case the reader refuses and `tomllib` accepts is allowed only when its expected refusal names a construct from the spec's BR-6 table; the test asserts that
- [ ] Without `tomllib` the differential tests are reported skipped with a reason that names the module; with `ADLC_REQUIRE_TOMLLIB=1` they fail with a message that names it. A test that needs no `tomllib` proves both arms by making the import fail
- [ ] AC-1 end to end, under the sandbox `HOME`: the bypass scan of the realistic config returns no hit and no refusal, the trust pre-flight passes, a grant appends exactly the block, and the revoke leaves the file byte-identical
- [ ] AC-4 end to end: with the watched-key lines, a watched table and the whole trust block for the run's path written inside each of the three constructs, the bypass scan returns no hit, the reading holds no such table, and the path is not read as trusted
- [ ] AC-16 end to end: for every refusing case of AC-6, AC-7 and AC-8, the bypass scan's message and the trust check's message each hold the file path, the construct, the line (or `in the whole file`) and the action, and the two use the same construct name and action
- [ ] AC-17: a config whose MCP `env`, `args` and a multi-line string each hold a marker, run through every refusing and hitting case: no refusal, hit text, `Hit` field or trust warning contains the marker
- [ ] AC-21: an `ast` walk of every `.py` file under `tools/` outside a `tests` directory finds no import of `tomllib` or `tomli`, and the test fails if the walk visits zero files. The same walk over `tools/adlc/tests/test_toml_differential.py` does find the import there, which is allowed and not reported (the must-not-fire case)
- [ ] AC-22: no file this task adds holds an email address, a path under `/Users/<name>` or `/home/<name>`, or a credential-shaped string; every test module this task adds runs with `HOME` under a temporary directory, which a test asserts
- [ ] `python3 -m pytest tools/adlc/tests/test_toml_corpus.py tools/adlc/tests/test_toml_differential.py tools/adlc/tests/test_toml_reader_end_to_end.py -q` passes on Python 3.9, and the same three files pass under an interpreter with `tomllib` and `ADLC_REQUIRE_TOMLLIB=1`, with no skip

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-19 | test-case | `tools/adlc/tests/test_toml_reader_end_to_end.py::test_no_tomllib_in_the_engine` | yes |
| BR-20 | test-case | `tools/adlc/tests/test_toml_corpus.py::test_the_corpus_holds_the_cases_it_owes` | no |
| BR-20 | test-case | `tools/adlc/tests/test_toml_corpus.py::test_every_case_reads_as_recorded` | yes |
| BR-21 | test-case | `tools/adlc/tests/test_toml_differential.py::test_a_reading_is_what_tomllib_reads` | yes |
| BR-22 | test-case | `tools/adlc/tests/test_toml_differential.py::test_the_skip_names_the_module_and_the_switch_fails` | yes |
| BR-23 | test-case | `tools/adlc/tests/test_toml_reader_end_to_end.py::test_fixtures_hold_placeholders_only` | no |
| AC-1 | test-case | `tools/adlc/tests/test_toml_reader_end_to_end.py::test_the_realistic_config` | yes |
| AC-4 | test-case | `tools/adlc/tests/test_toml_reader_end_to_end.py::test_content_is_not_structure` | yes |
| AC-16 | test-case | `tools/adlc/tests/test_toml_reader_end_to_end.py::test_both_checks_say_the_same_thing` | yes |
| AC-17 | test-case | `tools/adlc/tests/test_toml_reader_end_to_end.py::test_nothing_is_quoted` | yes |
| AC-18 | test-case | `tools/adlc/tests/test_toml_corpus.py::test_every_case_reads_as_recorded` | yes |
| AC-19 | test-case | `tools/adlc/tests/test_toml_differential.py::test_a_reading_is_what_tomllib_reads` | yes |
| AC-20 | test-case | `tools/adlc/tests/test_toml_differential.py::test_the_skip_names_the_module_and_the_switch_fails` | yes |
| AC-21 | test-case | `tools/adlc/tests/test_toml_reader_end_to_end.py::test_no_tomllib_in_the_engine` | yes |
| AC-22 | test-case | `tools/adlc/tests/test_toml_reader_end_to_end.py::test_fixtures_hold_placeholders_only` | no |
| AC-25 | test-case | `tools/adlc/tests/test_toml_corpus.py::test_every_case_reads_as_recorded` | yes |

## Technical Notes

Read `architecture.md` (ADR-1, ADR-2, ADR-3, ADR-7) and the spec's BR-19 to BR-23 and AC-1 to
AC-9, AC-16 to AC-22, AC-26. Read `toml_merge.py`, and the tests TASK-291 to TASK-293 wrote, for
how the reader and the two checks are called.

- **The corpus is a Python module**, not a directory of files: the families are compositions (a
  snippet with its own expected keys, placed in a context that adds its own), and a composed
  expectation is still a recorded one because nothing in it comes from the reader. Keep the
  builder small and obvious: string concatenation and list concatenation. Give every case a
  unique name; the tests parametrize on it.
- **Reading shape.** Compare with a helper that turns a `Scan` into the same shape:
  `{"tables": [tuple, …], "keys": {table tuple or (): {key tuple: ("one-line", raw) or
  ("spans-lines", None)}}}`. A top-level key is the one-part tuple of its name. A value with no
  `raw` is `spans-lines`, including a `"""x"""` closed on its line (ADR-2).
- **Differential, (a).** Flatten `tomllib`'s result into paths. Every reader key path (table
  parts plus key parts) must exist in it. Every `tomllib` path must be at, under, or a prefix of
  a reader key path or a reader table. A one-line value is compared when it is a basic or literal
  string with no escape (`plain_string`) or `true`/`false`; anything else is compared for
  presence only. The reader does not look inside an inline table or an array.
- **Differential, (b).** Watched keys come from `exec_adapter.load("codex", TOOLKIT)`'s
  `bypass_config_keys` for the user config; look each up with `exec_surfaces._toml_lookup`.
  `trust_level` under each `projects.<path>`: the reader side is `("projects", path)` holding
  `("trust_level",)`, or `("projects",)` holding `(path, "trust_level")`. An inline table under
  `[projects]` is the one spelling the reader does not report as a key; `exec_trust._entry`
  refuses the grant for it, so assert that instead for such a case.
- **The switch**: model it on `test_lane_check.py` lines 55-65. One helper returns the module or
  skips/fails; write the failure message yourself so it names `tomllib` and the switch.
- **Interpreters here**: `python3` is 3.9 (no `tomllib`); `python3.11` has it but may lack
  pytest. Try `python3.11 -m pytest`; if pytest is missing, say so in your report and do not
  install anything. The orchestrator runs that pass.
- **End-to-end helpers**: build the adapter and environment the way `test_exec_surfaces.py` and
  `test_exec_trust.py` do (`ea.load("codex", TOOLKIT)`, the `env` fixture's pattern). Do not
  import from those test modules; copy the few lines needed.
- **AC-22's scan** covers the four files this task adds. Use `/srv/work/repo`, `/elsewhere`,
  `/opt/tools/bin/server`, `PLACEHOLDER` and `MARKER-721`. The credential shapes to reject are
  the ones `tools/adlc/tests/test_credential_redact.py` uses as its corpus; build any shape you
  must name in the test from pieces so the test file itself does not match.
- The suite's `conftest.py` moves `HOME` for every test. Assert it; do not add a second fixture.

Do not edit any file outside the four listed. If a case shows a defect in the reader or a
caller, report it to the orchestrator with the failing config; do not change the expectation to
match. Do not run git commands that write.

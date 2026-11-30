---
id: TASK-296
title: "Documents: the reader's new limit, the release gate, and the amendments to REQ-655 and REQ-662"
status: complete
parent: REQ-721
created: 2026-11-27
updated: 2026-11-27
dependencies: [TASK-292, TASK-293, TASK-294]
---

## Description

State the reader's limit where the documents state the old one, add the differential test to the
release gates, and amend the two recorded rules this requirement narrows (BR-18, BR-22, BR-24).

## Files to Create/Modify

- `README.md` — the Codex "Bypass keys" row: which constructs still refuse, and that a multi-line array or string no longer does
- `tools/adlc/README.md` — the `adlc harness render` row, the `exec_trust.py` and `exec_surfaces.py` paragraphs, and "Running the tests" (the `ADLC_REQUIRE_TOMLLIB=1` pass)
- `RELEASING.md` — step 1's gate list: the TOML tests under an interpreter that has `tomllib`, with the switch
- `CHANGELOG.md` — one entry under `## [Unreleased]`, `### Changed`
- `.adlc/context/architecture.md` — the Codex adapter and exec-engine paragraphs, only where they describe the reader
- `.adlc/specs/REQ-655-codex-harness-adapter/requirement.md` — a dated amendment under BR-5
- `.adlc/specs/REQ-662-exec-adapters-copilot-codex-gemini-cursor/requirement.md` — a dated amendment under BR-16; the deferral note marked as taken up
- `tools/adlc/tests/test_exec_docs.py` — the pinned README sentence, and a new test that holds the documents to this task

## Acceptance Criteria

- [ ] `README.md`'s Bypass keys row no longer says "strict line reader" or "put such a value on one line". It says: the engine follows a multi-line array or string to its end; a watched key written as one refuses the run as that key; and a top-level inline table, a top-level dotted key, `[[array-of-tables]]`, an inline table that spans lines, and a string or array never closed refuse the run with a message naming the line and what to write instead
- [ ] `tools/adlc/README.md` states the same limit once, in the `exec_surfaces.py` paragraph, and says the renderer's merge reads through the same reader. "Running the tests" names `ADLC_REQUIRE_TOMLLIB=1` and the command that uses it
- [ ] `RELEASING.md` step 1 runs `tools/adlc/tests/test_toml_corpus.py` and `tools/adlc/tests/test_toml_differential.py` under an interpreter that has `tomllib` (Python 3.11 or later) with `ADLC_REQUIRE_TOMLLIB=1`, and one sentence says why (a differential test that only skips proves nothing)
- [ ] `CHANGELOG.md` gains exactly one entry, appended at the end of the `### Changed` list of `## [Unreleased]`, in the list's own form (`- **Title (REQ-721).** text`), with nothing else in the file changed
- [ ] REQ-655 BR-5 gains an indented `- **Amended 2026-11-30 (REQ-721):** …` line saying the reader now follows a multi-line array, a multi-line basic string and a multi-line literal string, that the merge's writes never land inside one, and that the other refusals stand. The rule's own text is not edited
- [ ] REQ-662 BR-16 gains an amendment line in the same form: a config holding those three constructs is read; a watched key written as one is a hit, not an unreadable file. The deferral note's "a tolerant reader for the user config" is marked as taken up by REQ-721, with the note that the reader is not tolerant: it reads three constructs and refuses the rest
- [ ] `.adlc/context/architecture.md` says nothing false about the reader; the needles `tools/lint-skills/tests/test_harness_lints.py` `EXEC_DOCS` requires in it, in both READMEs and in `CHANGELOG.md` are all still present
- [ ] `test_exec_docs.py`: the assertion on the old README sentence is replaced by one on the new sentence, and a new test asserts the RELEASING gate, the README switch and both amendments
- [ ] No sentence added says a value must be put on one line, except for the renderer's owned list (`writable_roots` under `--writable-root`)
- [ ] `python3 -m pytest tools/adlc/tests/test_exec_docs.py tools/lint-skills/tests/test_harness_lints.py -q` and `bash tools/lint-skills/check.sh` pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-18 | test-case | `tools/adlc/tests/test_exec_docs.py::test_req721_the_documents_state_the_readers_limit` | no |
| BR-22 | test-case | `tools/adlc/tests/test_exec_docs.py::test_req721_the_documents_state_the_readers_limit` | no |
| BR-24 | test-case | `tools/adlc/tests/test_exec_docs.py::test_req721_the_documents_state_the_readers_limit` | no |
| AC-20 | test-case | `tools/adlc/tests/test_exec_docs.py::test_req721_the_documents_state_the_readers_limit` | no |
| AC-24 | test-case | `tools/adlc/tests/test_exec_docs.py::test_req721_the_documents_state_the_readers_limit` | no |

## Technical Notes

Read `architecture.md` in this spec directory, then the spec's BR-18, BR-22, BR-24. Read the
messages TASK-292 and TASK-293 wrote (`exec_surfaces.py` `_TOML_READER` and `unreadable_text`,
`exec_trust.py` `_scan`) so the documents use the same words for the constructs.

- Where the old text is: `README.md` line 729 (one long table row; change only the sentence about
  the reader, keep the key lists, which `test_exec_docs.py` checks against the adapter);
  `tools/adlc/README.md` near 619, 737-754, 1211-1217 and 1377-1385; `RELEASING.md` 16-28;
  `CHANGELOG.md` `### Changed` starts near 627 and ends before `### Fixed`.
- **Another run (REQ-720) is editing `tools/adlc/README.md` and `CHANGELOG.md` at the same
  time.** Keep each edit small. In `CHANGELOG.md` add one bullet and touch no other line. Do not
  reflow paragraphs you are not changing.
- Do not edit `sprint/references/exec-engine.md` or `sprint/SKILL.md`; the other run owns them.
  Exploration found no statement of the reader's limit in either.
- Amendments follow the form REQ-662 already uses for its own (search it for `amended`): a dated
  line under the rule, the rule's text left as it was written.
- The spec's own style applies to every sentence added: plain statements, no "strict line
  reader", and "write the array on one line" only for the owned list.
- This repo's lint (`bash tools/lint-skills/check.sh`) reads the README's Codex section against
  the adapter (`harness-loss-table`); run it after the README edit.
- `.adlc/context/architecture.md`: search for `toml_merge`, `line reader`, `multi-line` and
  `cannot classify`; change only a sentence that is now false.

Do not edit any Python module outside `tools/adlc/tests/test_exec_docs.py`. Do not run git
commands that write.

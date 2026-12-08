---
id: TASK-337
title: "Knowledge loop drops Cursor: extract-chat, model_family, session partials, census goldens"
status: complete
parent: REQ-739
created: 2026-12-08
updated: 2026-12-08
dependencies: []
repo: adlc-toolkit
---

## Description

`extract-chat --format cursor` stops being accepted; `cursor` leaves the known-harness
lists of the two vendored partials; a sidecar holding `harness=cursor` is read like any
unrecognised value. `model_family.py` and `tools/delegate/README.md` stop naming Cursor.

## Files to Create/Modify

- `tools/delegate/extract-chat` — drop `cursor` from `FORMATS` and its comment
- `tools/delegate/model_family.py` — reword the docstring
- `tools/delegate/README.md` — drop cursor from the format list and the alias sentence
- `tools/delegate/tests/test_extract_chat.py` — expected `FORMATS`; `--format cursor` is an unknown format
- `partials/session-record.sh` — drop `cursor` from the harness list and comments
- `partials/session-transcript.sh` — drop `|cursor` from the case arm and comments
- `partials/tests/hooks.test.sh`, `partials/tests/session-transcript.test.sh` — use a remaining harness where cursor was an example; add the `harness=cursor` sidecar read-without-error case
- `partials/tests/cross-family-review.test.sh` — comment only
- `tools/adlc/tests/test_session_record_table.py` — the partial's tuple without cursor
- fence census goldens — regenerate if `fence_census` reports a change

## Acceptance Criteria

- [x] `extract-chat --format cursor` exits non-zero as an unknown format; the other formats are unchanged
- [x] Neither partial lists `cursor`; a sidecar with `harness=cursor` is read without error, as an unrecognised value
- [x] Partial tests, `test_extract_chat.py`, `test_session_record_table.py` and the fence census test pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `tools/delegate/tests/test_extract_chat.py` unknown-format case | no |
| BR-7 | test-case | `partials/tests/session-transcript.test.sh`: harness=cursor sidecar | yes |
| BR-13 | test-case | `tools/adlc/tests/test_fence_census.py` | no |
| AC-8 | test-case | `tools/delegate/tests/test_extract_chat.py`, `partials/tests/session-transcript.test.sh` | yes |

Cases: `test_format_cursor_is_an_unknown_format` (exit 2, argparse's invalid choice,
not the unproven-format refusal); `retired_harness_sidecar` runs `cursor` beside the
out-of-enum `nonsense` and asserts the same find, format and good-sidecar results for
both; `hooks.test.sh` adds `cursor` to the names `--harness` records as `unknown`.
`test_fence_census.py` passed unchanged, so no census golden moved.
`test_session_record_table.py` passes against this change and is left to TASK-335,
which owns its edit. Lessons: LESSON-748 (the Cursor spelling is deleted; the portable
rule, that an unrecognised harness or format is refused, is kept and now tested with it).

## Technical Notes

Bash is zsh in this environment; partial tests run under `sh`. Regenerate census goldens
with the project's documented command only if the census test fails (memory: goldens move
when a partial's commands change).

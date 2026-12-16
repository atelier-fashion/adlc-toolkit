---
id: TASK-385
title: "diff_digest.py builds, validates, slices and renders the digest; verify_panel.py owns the shared verify.panel schema"
status: complete
parent: REQ-744
created: 2026-12-15
updated: 2026-12-15
dependencies: []
repo: adlc-toolkit
---

## Description

Add the code half of the digest: `tools/delegate/diff_digest.py` (subcommands
`build`, `validate`, `surfaces`, `slices`, `render`, `panel`) and
`tools/delegate/verify_panel.py` (the `verify.panel` validator and atomic writer,
shared with REQ-745). Make `run_outcome.py record-verify` keep `verify.panel`
when it rewrites `verify` (LESSON-729: the writer and its reader change together).

## Files to Create/Modify

- `tools/delegate/diff_digest.py` — new; the digest per architecture.md "The digest"
- `tools/delegate/verify_panel.py` — new; schema validation and `record`
- `tools/delegate/run_outcome.py` — `record-verify` keeps `verify.panel`
- `tools/delegate/tests/test_diff_digest.py` — new; fixture git repos
- `tools/delegate/tests/test_verify_panel.py` — new
- `tools/delegate/tests/test_run_outcome.py` — a case that `record-verify` keeps `panel`
- `tools/delegate/README.md` — the two new modules

## Acceptance Criteria

- [ ] `build` on a fixture repo lists every changed file with component, status and hunks; a digest with one file removed fails `validate` naming that file.
- [ ] `surfaces` keeps only surfaces whose path is a digest file and whose name is in that file's hunks; `--skipped` leaves every `surfaces` empty and records `surfacesSkipped`.
- [ ] `slices` follows BR-11 for each of the five non-correctness members; a docs-only diff gives security-auditor every changed file with a fallback `rationale`, and a diff with a subprocess call does not fall back.
- [ ] `render` for correctness-reviewer holds every hunk; for any other member it holds the digest summary, its slice and that slice's hunks, and says the slice is a starting set.
- [ ] `panel` writes one entry per member that `verify_panel.validate_entries` accepts; `--failed` adds `digest: "failed"` and `digestReason` on every entry.
- [ ] `record-verify` after `panel --state` leaves `verify.panel` unchanged.
- [ ] The delegate test suite passes.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/delegate/tests/test_diff_digest.py::test_validate_fails_when_a_file_is_missing` | yes |
| BR-1 | test-case | `tools/delegate/tests/test_diff_digest.py::test_skipped_surfaces_keep_every_file` | yes |
| BR-3 | test-case | `tools/delegate/tests/test_diff_digest.py::test_render_correctness_holds_every_hunk` | no |
| BR-8 | test-case | `tools/delegate/tests/test_verify_panel.py::test_dispatched_entry_validates` | yes |
| BR-11 | test-case | `tools/delegate/tests/test_diff_digest.py::test_security_slice_takes_subprocess_file` | yes |
| AC-1 | test-case | `tools/delegate/tests/test_diff_digest.py::test_validate_fails_when_a_file_is_missing` | no |
| AC-5 | test-case | `tools/delegate/tests/test_verify_panel.py::test_panel_output_validates` | no |
| AC-8 | test-case | `tools/delegate/tests/test_diff_digest.py::test_docs_only_security_slice_falls_back` | yes |
| AC-9 | test-case | `tools/delegate/tests/test_diff_digest.py::test_failed_build_is_recorded_on_every_entry` | yes |

## Technical Notes

- Stdlib only (the plugin route runs it with the system `python3`); every git call
  is an argv list, never a shell string; run it as `python3 -E`.
- `--repo ID WORKTREE BASE` repeats per touched repo; refuse an id outside
  `^[A-Za-z0-9._-]{1,64}$` and a path segment `..` in any digest path (LESSON-008).
- Atomic state write: tempfile in the same directory, `os.replace`, read-modify-
  write of the one key (the `run_outcome.py` `_update` pattern).
- Exit codes: 0 ok, 1 a validation or build failure (named on stderr), 2 usage.

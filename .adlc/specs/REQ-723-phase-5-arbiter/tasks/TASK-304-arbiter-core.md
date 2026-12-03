---
id: TASK-304
title: "`arbiter.py` core: scope, record, skip, the per-citation evidence check, and the verdict-to-finding rule"
status: complete
parent: REQ-723
created: 2026-12-02
updated: 2026-12-02
dependencies: []
---

## Description

The stdlib-only core both engines call. It decides which findings the arbiter sees,
admits or rewrites each verdict the arbiter returns, and writes every verdict and the
pass record into the primary-path state at the moment it decides (architecture
"`tools/delegate/arbiter.py`", "The evidence check", "What a verdict does to a
finding", ADR-1 to ADR-5).

## Files to Create/Modify

- `tools/delegate/arbiter.py` — new: `VERDICTS`, `SKIP_REASONS`, `PASSES`; `EvidenceChecker`; `effective()`; subcommands `scope`, `record`, `skip`, `check-evidence`; loads `cross_family.py`, `model_family.py` and `run_outcome.py` by path
- `tools/delegate/tests/test_arbiter.py` — new: one test class per subcommand plus `TestEvidenceChecker` and `TestEffective`

## Acceptance Criteria

- [ ] `scope --pass 1` lists every `verify` finding that is Critical or `mustFix`, plus each `--declines` entry matched by dedupe key, each with a ref `F<n>`; an unmatched decline entry exits 2; the scope is written to `arbiter.passes[0]` before the command prints
- [ ] An empty scope records `skipped` / `no-blocking-findings`, prints one stderr line and `{"findings": []}`, and exits 0
- [ ] `scope --pass 2` takes only blocking findings new since pass 1 or upheld in pass 1 and still present; it refuses (exit 2) when pass 1 is not recorded; `--pass 3` is a usage error
- [ ] `record` returns exactly one verdict per scoped ref: a missing ref is `upheld` with `missing: true`, a verdict for an unknown ref is discarded and counted
- [ ] `refuted` or `downgraded` with no evidence, with one entry naming a missing file, an out-of-range line, a `..` path, an untracked file, or a test the file does not define, is rewritten to `upheld` with `proposed` and `rejected` recorded; every entry must check out, not one
- [ ] `downgraded` whose severity is not strictly lower is rewritten to `upheld` and recorded rejected; `cannot-decide` resolves to `upheld` at the finding's severity
- [ ] A finding whose `source` is exactly `["cross-family"]` is refuted or downgraded only with a test citation that checks out; a `path:line` alone is rejected
- [ ] Observations land in `arbiter.observations` and never in `verify.findings`
- [ ] Output that is not JSON or fails the closed shape records `skipped` / `invalid-output` and exits 3; nothing is applied
- [ ] Each verdict is on its `verify` entry, matched by dedupe key, in the same atomic write as the pass record, before anything is printed; nothing runs in the worktree (a planted `conftest.py` is never imported)
- [ ] `check-evidence` prints a JSON object with one boolean per citation, by the same check

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-2 | test-case | `tools/delegate/tests/test_arbiter.py::TestScope` | yes |
| BR-3 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_missing_ref_is_upheld_and_unknown_ref_discarded` | no |
| BR-4 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_observations_never_enter_verify` | no |
| BR-5 | test-case | `tools/delegate/tests/test_arbiter.py::TestEvidenceChecker` | yes |
| BR-6 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_cannot_decide_resolves_to_upheld` | no |
| BR-8 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_cross_family_only_needs_test_evidence` | yes |
| BR-9 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_invalid_output_is_skipped` | no |
| BR-10 | test-case | `tools/delegate/tests/test_arbiter.py::TestScope::test_pass_two_scope_and_no_pass_three` | no |
| BR-11 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_verdict_written_before_print` | no |
| AC-1 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_valid_refutation_recorded` | yes |
| AC-2 | test-case | `tools/delegate/tests/test_arbiter.py::TestEvidenceChecker` | no |
| AC-3 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_cannot_decide_resolves_to_upheld` | no |
| AC-4 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_missing_ref_is_upheld_and_unknown_ref_discarded` | no |
| AC-5 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_observations_never_enter_verify` | no |
| AC-6 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_cross_family_only_needs_test_evidence` | yes |
| AC-8 | test-case | `tools/delegate/tests/test_arbiter.py::TestScope::test_empty_scope_records_no_blocking_findings` | yes |
| AC-13 | test-case | `tools/delegate/tests/test_arbiter.py::TestRecord::test_verdict_written_before_print` | no |

## Technical Notes

- Reuse `cross_family.Tree`, `path_ok`, `cut`, `test_file_kind`, `defined_tests`, `_cites`, `_PATH_CITE_RE`, `_TEST_CITE_RE`, `read_state`; and `run_outcome.dedupe_key`, `_update`, `write_state`. Load each by path (see `cross_family._model_family`); do not copy them.
- An evidence entry must `fullmatch` one token of the grammar. A string holding a citation plus prose is not an entry.
- `reason` is free text: cut with `cross_family.cut`, then redacted through `run_outcome`'s redaction for free text (the `declineReason` path).
- `--arbiter-family` goes through `model_family.parse_family`; any error is `unknown`. BR-8 applies to every cross-family-only finding regardless (architecture, BR-8 paragraph).
- Closed output shape: top-level keys `verdicts` (list, at most 200) and `observations` (list, at most 50); verdict keys `ref` (`^F[0-9]{1,4}$`), `verdict`, `severity`, `evidence` (list of strings, at most 10), `reason` (string). Any other key fails the shape.
- Tests build a throwaway git repo (copy `test_cross_family.py`'s `_make_repo`/`_commit_tests` helpers' approach) and run every subcommand through `main(argv)`.

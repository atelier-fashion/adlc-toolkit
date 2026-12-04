---
id: TASK-305
title: "`arbiter.py check` and `pr-section`, and REQ-722's decline routed through a refutation"
status: complete
parent: REQ-723
created: 2026-12-02
updated: 2026-12-02
dependencies: [TASK-304]
---

## Description

The Phase-6 half: the binding check that keeps Step C to the verdicts (BR-7, BR-10), the
PR body section (BR-12), and the two changes to REQ-722's disposition check (architecture
"REQ-722 integration", ADR-7).

## Files to Create/Modify

- `tools/delegate/arbiter.py` — add subcommands `check` and `pr-section`
- `tools/delegate/cross_family.py` — `DISPOSITIONS` gains `unresolved`; `outstanding()` refuses a `declined` finding without a `refuted` verdict, and accepts `unresolved` only on a pass-2 `upheld` verdict
- `tools/delegate/tests/test_arbiter.py` — `TestCheck`, `TestPrSection`
- `tools/delegate/tests/test_cross_family.py` — cases for the two `outstanding()` changes

## Acceptance Criteria

- [ ] `check` exits 1 naming each finding whose final verdict is `upheld` and that is blocking at its resulting severity but is `deferred`, `declined`, or has no disposition; exits 0 when each is `fixed` or (pass 2 only) `unresolved`
- [ ] `check` exits 1 on any `declined` finding, panel or cross-family, without a `refuted` verdict; a refuted finding recorded `declined` passes
- [ ] An `upheld` Minor recorded `deferred` passes; a `downgraded` Major→Minor recorded `deferred` passes; an `upheld` Critical recorded `deferred` fails
- [ ] `check` on a state file with no `arbiter` key and no `verdict` keys exits 0 unless a finding is `declined` (a skipped arbiter declines nothing, BR-9)
- [ ] `pr-section` prints `## Arbiter` with each pass's status or skip reason, counts by verdict, every refuted finding with its evidence and reason, cross-family-only refutations under their own heading, rejected verdicts, unresolved findings and observations; byte-stable for a given state; every state-derived field is validated or cut
- [ ] `cross_family.py check-dispositions` refuses a `declined` cross-family finding with a qualifying `declineReason` and no `refuted` verdict, and passes one the arbiter refuted

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `tools/delegate/tests/test_arbiter.py::TestCheck` | yes |
| BR-9 | test-case | `tools/delegate/tests/test_arbiter.py::TestCheck::test_skipped_arbiter_declines_nothing` | yes |
| BR-10 | test-case | `tools/delegate/tests/test_arbiter.py::TestCheck::test_unresolved_only_after_pass_two` | yes |
| BR-12 | test-case | `tools/delegate/tests/test_arbiter.py::TestPrSection` | no |
| AC-1 | test-case | `tools/delegate/tests/test_arbiter.py::TestPrSection::test_refuted_listed_with_evidence` | no |
| AC-6 | test-case | `tools/delegate/tests/test_arbiter.py::TestPrSection::test_cross_family_refutations_heading` | no |
| AC-9 | test-case | `tools/delegate/tests/test_arbiter.py::TestCheck::test_minor_deferral_kept_and_upheld_critical_not_deferrable` | yes |
| AC-10 | test-case | `tools/delegate/tests/test_arbiter.py::TestCheck::test_unresolved_only_after_pass_two` | no |
| AC-12 | test-case | `tools/delegate/tests/test_cross_family.py::TestCheckDispositions::test_decline_needs_refuted_verdict` | yes |

## Technical Notes

- "Final verdict" is the latest pass's verdict on the entry (`verdict.pass` 2 wins).
- Blocking at the resulting severity uses `effective()` from TASK-304.
- Keep the `check-dispositions` output format; add one problem string for the missing refutation.
- `pr-section` follows `cross_family.pr_section` (fixed headings, `describe()`-style safe lines).

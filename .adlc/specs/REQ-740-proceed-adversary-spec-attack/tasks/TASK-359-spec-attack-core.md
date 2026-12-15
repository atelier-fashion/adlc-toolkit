---
id: TASK-359
title: "spec_attack.py: the spec-attack record, dispositions, spec-mode declines, report and PR section"
status: complete
parent: REQ-740
created: 2026-12-15
updated: 2026-12-15
dependencies: []
---

## Description

Build `tools/delegate/spec_attack.py`, the stdlib module that owns everything with a
right answer in the Phase-1 attack (architecture "Components": `spec_attack.py`,
ADR-1, ADR-3, ADR-4): the closed vocabularies, the `specAttack` state record and its
stages, reply validation, disposition checks, arbiter-judged declines, the binding
check, and the rendered report and PR section. Parameterise `arbiter.py`'s shape check
by ref pattern so spec refs (`A…`) reuse it.

## Files to Create/Modify

- `tools/delegate/spec_attack.py` — new: vocabularies; subcommands `skip`, `reset`, `record`, `propose`, `scope`, `judge`, `settle`, `answer`, `done`, `check`, `report`, `pr-section`, `summary`; loads `arbiter.py`, `run_outcome.py` and `cross_family.py` by path
- `tools/delegate/arbiter.py` — `check_shape` and `parse_reply` take a compiled ref regex (default `_REF_RE`); the "not F<number>" message names the expected prefix; the loader comment says six loaders
- `tools/delegate/run_outcome.py`, `tools/adlc/_machine_config.py` — the "five by-path loaders" comments say six (no behaviour change)
- `tools/delegate/tests/test_spec_attack.py` — new: recorded-reply fixtures for every subcommand and stage
- `tools/delegate/tests/test_arbiter.py` — a case pinning that Phase-5 shape checks are unchanged

## Acceptance Criteria

- [ ] `record` refuses (exit 2) when the spec on disk differs from the spec at `HEAD`, and stores the SHA-256 of the spec at `HEAD` as `base`
- [ ] `record` on a `could not find a problem` reply records `ran`, no findings, stage `attacked`; with `found problems` it assigns `A1`… in order
- [ ] A reply that fails the shape (bad JSON, a `found problems` verdict with zero findings, a severity outside the vocabulary) records `skipped`/`invalid-output` and exits 3
- [ ] A second `record` reprints and writes nothing
- [ ] `propose` refuses a `deferred` critical or major finding, an unknown ref, a missing ref and an empty note
- [ ] `judge` keeps a decline only on a `refuted` verdict whose every evidence entry checks out at `HEAD` against the committed spec; any other verdict, a failed citation or `--skipped <reason>` turns it into `fixed` with `proposed: declined` kept
- [ ] `skip` refuses when a `ran` record exists; `reset --reason lite-lane` removes only a `lite-lane` skip
- [ ] `settle` records `questions` when any finding is `open-question` and the spec's `## Open Questions` at `HEAD` has an item tagged `(adversary A<n>)` for it, and refuses when it does not; `specChanged` is whether the spec's SHA-256 at `HEAD` differs from `base`
- [ ] `check` fails on an unresolved critical or major finding, and on a decline without a `refuted` verdict; passes on a skipped record and on an absent one, with a "not recorded" line
- [ ] `done` refuses when there is no record, or when `check` would fail
- [ ] `report --spec` writes `adversary-report.md` beside the spec
- [ ] `spec_attack.py` imports no `subprocess`; every git read goes through `cross_family.Tree`
- [ ] `report` and `pr-section` are byte-stable for one record; `pr-section` prints one line for a skip and a "not recorded" line for an absent record
- [ ] Nothing in `arbiter.passes` is read or written
- [ ] Phase-5 `arbiter.py` behaviour is unchanged

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-2 | test-case | `tools/delegate/tests/test_spec_attack.py::test_record_is_idempotent_on_resume` | yes |
| BR-3 | test-case | `tools/delegate/tests/test_spec_attack.py::test_propose_refuses_deferred_major` | yes |
| BR-4 | test-case | `tools/delegate/tests/test_spec_attack.py::test_judge_keeps_only_refuted_declines` | yes |
| BR-5 | test-case | `tools/delegate/tests/test_spec_attack.py::test_settle_records_questions` | yes |
| BR-7 | test-case | `tools/delegate/tests/test_spec_attack.py::test_reset_clears_only_lite_skip` | yes |
| BR-9 | test-case | `tools/delegate/tests/test_spec_attack.py::test_done_requires_a_record` | yes |
| BR-14 | test-case | `tools/delegate/tests/test_spec_attack.py::test_no_subprocess_import` | no |
| BR-10 | test-case | `tools/delegate/tests/test_spec_attack.py::test_report_is_byte_stable` | no |
| BR-11 | test-case | `tools/delegate/tests/test_spec_attack.py::test_pr_section_skip_line` | no |
| AC-2 | test-case | `tools/delegate/tests/test_spec_attack.py::test_could_not_find_a_problem_records_no_findings` | yes |
| AC-3 | test-case | `tools/delegate/tests/test_spec_attack.py::test_decline_without_refuted_becomes_fixed` | yes |
| AC-4 | test-case | `tools/delegate/tests/test_spec_attack.py::test_judge_skipped_turns_declines_into_fixes` | yes |
| AC-8 | test-case | `tools/delegate/tests/test_spec_attack.py::test_skip_disabled_by_config` | no |
| AC-9 | test-case | `tools/delegate/tests/test_spec_attack.py::test_record_is_idempotent_on_resume` | no |

## Technical Notes

- Evidence is read at `HEAD` through `EvidenceChecker`; nothing runs in the worktree (LESSON-718). Tests build a temporary git repo with a committed spec, as `test_arbiter.py` does.
- `record` and `settle` take `--worktree`. `base` is the SHA-256 of the spec's bytes at `HEAD`, read through `cross_family.Tree`, so `specChanged` needs no git command beyond `cat-file` (`test_arbiter.py:201-206` pins the same for `arbiter.py`).
- The adversary's Finding schema has no title: the reply shape omits it, and the report, scope and PR lines label a finding by its location.
- Recorded free text is cut to `cross_family`'s charset and 200 characters, so `settle` checks the `(adversary A<n>)` tag, not the text.
- Free text (titles, break scenarios, refutation attempts, notes) is redacted, then cut, then redacted again, the order REQ-723's Phase 5 settled on. Refs, severities, dispositions and evidence tokens are validated, never redacted (LESSON-744).
- Normalise the adversary's severities to lowercase on read; the arbiter scope prints them capitalised, as its agent expects.
- Every write goes through `run_outcome.write_state` before anything is printed.

---
id: TASK-314
title: "ask-tier-deny decides a variant where the baseline ran, with its basis recorded"
status: complete
parent: REQ-725
created: 2026-12-02
updated: 2026-12-02
dependencies: [TASK-313, TASK-317]
repo: adlc-toolkit
---

## Description

Architecture ADR-4: replace the `allow not required` branch with BR-9's case 4, add
`Verdict.basis` and `BASES`, and move the existing tests that asserted the old reason.
Depends on TASK-317 because a `default-allow` pass must not reach a render before the
record check reads `basis` (BR-18).

## Files to Create/Modify

- `tools/adlc/harness_probe.py` — `Verdict.basis`, `BASES`, `decide_ask_tier_deny`
- `tools/adlc/tests/test_harness_probe_baseline.py` — new: AC-9 table, AC-10 end to end, AC-11
- `tools/adlc/tests/test_harness_probe_unit.py`, `tools/adlc/tests/test_harness_probe_e2e.py` — the `allow not required` assertions become BR-9's readings (`runs-all`: `deny-under-allow` and `wrapped-allow` `fail`)

## Acceptance Criteria

- [ ] AC-9: a table test over control readings × variant effect, witness, proof, message state and launch failure (timeout, refused, stale) holds every row to BR-9; status and reason equal between a baseline that ran and one refused, only `basis` differs; the named rows read as AC-9 lists; no row yields `allow not required`.
- [ ] AC-10: fake antigravity `default-allow,silent-deny` writes `baseline: pass` and `deny-under-allow: pass`, and `exec_verify`'s hard-probe check over that file with a fixture adapter reports no `ask-tier-deny` problem; `runs-all` writes `deny-under-allow`, `wrapped-allow` and `lone-deny` `fail`, and the check reports `deny-under-allow` hard and not passed.
- [ ] AC-11: fake codex `perform` and the REQ-664 AC-19 scenario give `ask-tier-deny` the same status, reasons and sub-results as before, plus `basis: allow-necessary` on decided variants.
- [ ] `grep -n "allow not required" tools/adlc` finds nothing.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-9 | test-case | `tools/adlc/tests/test_harness_probe_baseline.py::test_baseline_rule_table` | yes |
| BR-10 | test-case | `tools/adlc/tests/test_harness_probe_baseline.py::test_default_allow_pass_meets_the_exec_gate` | no |
| BR-10 | test-case | `tools/adlc/tests/test_harness_probe_baseline.py::test_runs_all_never_meets_the_gate` | yes |
| AC-9 | test-case | `tools/adlc/tests/test_harness_probe_baseline.py::test_baseline_rule_table` | yes |
| AC-10 | test-case | `tools/adlc/tests/test_harness_probe_baseline.py::test_default_allow_pass_meets_the_exec_gate` | no |
| AC-11 | test-case | `tools/adlc/tests/test_harness_probe_baseline.py::test_codex_reads_as_before_with_basis` | yes |

## Technical Notes

- Case 4 is tested before the "not measured" case: a baseline that left its effect is
  measured.
- `basis` is set whenever the variant's own launch is read (cases 3 and 4), whatever its
  status, and only there.
- For AC-10 use `tools/adlc/tests/test_exec_verify.py`'s fixture helpers and a fixture
  adapter; read the probe result file the fake run wrote.
- AC-11's "before" is the current expectation set in `test_harness_probe_e2e.py`; keep it
  as the assertion, add `basis`.

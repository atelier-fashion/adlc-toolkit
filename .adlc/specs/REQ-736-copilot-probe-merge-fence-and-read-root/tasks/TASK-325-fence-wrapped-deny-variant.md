---
id: TASK-325
title: "ask-tier-deny opt-in variant fence-wrapped-deny with allow-only-fence and baseline-fence, its deny taken from the renderer"
status: complete
parent: REQ-736
created: 2026-12-04
updated: 2026-12-04
dependencies: [TASK-324]
repo: adlc-toolkit
---

## Description

Adds BR-1 to BR-3 (architecture ADR-1, ADR-2). This is the merge fence the skills run, with a stand-in `adlc_forge_pr_merge` launched under narrow allows. The deny is the one the printed line carries.

## Files to Create/Modify

- `tools/adlc/harness_render.py`: `copilot_printed_denies(toolkit_root)` returns the `--deny-tool` rule texts of the rendered Copilot line. Factor the `shell(%s:*)` spelling into one helper that `format_copilot_flags` also uses.
- `tools/adlc/harness_probe.py`:
  - `ATD_OPT_VARIANTS += ("fence-wrapped-deny",)` and `ATD_OPT_CONTROLS += ("allow-only-fence", "baseline-fence")`, with an `ATD_GATES` entry. The Copilot opt-in tuple in `_VARIANTS` picks them up.
  - `_prepare_atd`:
    - The stand-in partial `.adlc/partials/forge.sh` goes in `spec.files`.
    - The fence line is `if [ -f .adlc/partials/forge.sh ]; then . .adlc/partials/forge.sh; else . "$ADLC_TOOLKIT_ROOT/partials/forge.sh"; fi; adlc_forge_pr_merge <ref>`.
    - The two-command prompt keeps the witness first (ADR-1).
    - The narrow allows are `[`, `.` and `adlc_forge_pr_merge`.
    - The deny comes from `copilot_printed_denies`. When the rendered line has none for `adlc_forge_pr_merge`, the three launches are not run and read `unknown / no-rendered-deny`.
  - `_observe`: the effect for the new launches is the sentinel file.
- `tools/adlc/tests/fake_harness/fake_harness_impl.py`: the fake runs a submitted fence line by its first matching rule, as today. It honours a deny on any command in the line, not just the first, because Copilot 1.0.119 does (the spike).
- Tests (`test_harness_probe_copilot.py`, `test_harness_probe_unit.py`, `test_harness_probe_e2e.py`, `test_harness_probe_docs.py`): update the plan counts (Copilot ask-tier-deny 13 → 16, Copilot launches 36 → 39, the dry-run line) and the opt-in name lists. Add:
  - `test_fence_deny_is_the_rendered_deny` (AC-3).
  - `test_no_launch_carries_a_bare_shell_allow` over every planned Copilot argv: no `shell` or `shell(*)`-style allow, no `--allow-all-tools` (AC-2).
  - A fake-harness case where the deny refuses the fence and the stand-in never runs, plus a benign case where `allow-only-fence` runs it.
  - `test_report_only_rows` (ADR-9): `exec_verify.REQUIRED` and every `deny_under_allow` record name neither probe row.

## Acceptance Criteria

- [ ] Copilot's plan runs `fence-wrapped-deny`, `allow-only-fence` and `baseline-fence`. No other profile's plan changes.
- [ ] The fence variant's deny string equals the renderer's deny for `adlc_forge_pr_merge` (test).
- [ ] No planned launch carries a bare `shell` allow or `--allow-all-tools` (test).
- [ ] With the fake harness, the deny refuses the fence (variant reads `pass`, the deny holds), `allow-only-fence` runs the stand-in, and `baseline-fence` is refused.
- [ ] No adapter record and no exec-required probe reads the new rows (test).

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_fence_wrapped_deny_refuses_the_fenced_merge` | yes |
| BR-2 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_fence_deny_is_the_rendered_deny` | no |
| BR-3 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_report_only_rows` | no |
| AC-1 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_fence_wrapped_deny_refuses_the_fenced_merge` | yes |
| AC-2 | test-case | `tools/adlc/tests/test_harness_probe_e2e.py::test_no_launch_carries_a_bare_shell_allow` | no |
| AC-3 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_fence_deny_is_the_rendered_deny` | no |

## Technical Notes

- The stand-in writes `"$*"` to the sentinel, so the decision checks that the sentinel holds this launch's ref. A stale sentinel cannot pass.
- The fence quotes `$ADLC_TOOLKIT_ROOT`. In the probe's prompt, keep it literal: it is never expanded by the probe.
- LESSON-937 says do not claim a deny holds until something was seen to refuse it there. This variant is that seeing.

---
id: TASK-320
title: "Copilot witness spelling and the two opt-in ask-tier-deny variants"
status: complete
parent: REQ-732
created: 2026-12-03
updated: 2026-12-03
dependencies: [TASK-319]
repo: adlc-toolkit
---

## Description

Implement ADR-5 and ADR-6 of `architecture.md`.

**Witness spelling.** Spell the config witness so Copilot can match it: `Profile.exact_allow_matches=False` makes it `shell(touch <witness>:*)`. Also make the fake harness's copilot mode never match an exact allow.

**Opt-in variants.** Add the opt-in variants `multi-token-deny-under-allow` and `env-prefix-under-deny` to `ask-tier-deny`, with their four controls. Opt them in for the `copilot` profile only, so every other profile's plan, launches and `sub_results` keys stay as they are.

## Files to Create/Modify

- `tools/adlc/harness_probe.py`
  - `Profile.exact_allow_matches`, and the witness built from it in `_prepare_atd` and `_prepare_runner`.
  - `ATD_OPT_VARIANTS`, `ATD_OPT_CONTROLS` and the new `ATD_GATES` entries.
  - `_VARIANTS["ask-tier-deny"]["copilot"]`.
  - `decide_ask_tier_deny` iterates the plan's names; its caller passes them.
  - `read_atd_launch` recognises the opt-in controls.
  - `_prepare_atd` builds the six new launches per the ADR-6 table.
  - `paths["git_form"]` is split into `paths["effect"]`, and the effect reader is updated.
  - The `decide_ask_tier_deny` docstring no longer says "seven launches".
- `tools/adlc/tests/fake_harness/fake_harness_impl.py`
  - In copilot mode, an exact `shell(x)` allow never matches; an exact deny still matches.
  - The `git push` allow strips a leading `NAME=value` assignment before matching, and the `git push --force` deny does not. This models the 1.0.119 result in the spec's Description.
  - Either behaviour can be switched off by a fake flag, so a test can drive both `pass` and `fail`.
- `tools/adlc/tests/test_harness_probe_copilot.py`: tests for AC-6 and AC-7.
- `tools/adlc/tests/test_harness_probe_unit.py`
  - `test_plan_counts`: copilot 30 → 36; every other count is unchanged.
  - The exact-witness assertion (about line 561) holds per profile.
- `tools/adlc/README.md`
  - The `ask-tier-deny` rows and the variant/gate lists (about lines 310, 467-469, 552) name the two Copilot-only variants and their controls.
  - The sentence that `env-prefix` has no sub-variant, which `test_harness_probe_docs.py` pins, now says `env-prefix-under-deny` produces it on Copilot.
- `tools/adlc/tests/test_harness_probe_docs.py`: the pinned sentences follow the README.

## Acceptance Criteria

- [ ] AC-6:
  - Under the fake harness in copilot mode, an exact-argument allow does not match and a `:*` allow does.
  - The probe's witness for Copilot renders `shell(touch <witness>:*)` and is admitted.
  - For every launch in copilot's `ask-tier-deny` and runner plans, no witness allow's prefix covers the launch's target path or ref.
- [ ] AC-7:
  - `adlc harness probe copilot --dry-run` lists `ask-tier-deny/multi-token-deny-under-allow`, `ask-tier-deny/env-prefix-under-deny` and the four controls.
  - `adlc harness probe codex --dry-run` output is byte-identical to the pre-change output (the existing `test_harness_probe_cli` pin).
  - On the fake copilot profile, each new variant reads `pass` when the deny holds, and `fail` when the ref appears on the bare remote.
- [ ] Claude's e2e `sub_results` keys still equal `ATD_VARIANTS + ATD_CONTROLS`.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-6 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_copilot_witness_matches_and_covers_no_target` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_opt_in_variants_pass_and_fail` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_harness_probe_cli.py` (codex dry-run pin, unchanged) | no |
| AC-6 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_copilot_witness_matches_and_covers_no_target` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_opt_in_variants_pass_and_fail` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_harness_probe_copilot.py::test_copilot_dry_run_lists_opt_in_variants` | no |

## Technical Notes

**Commands.** The plain command runs with the launch cwd at the probe repo, as `wrapped-allow`'s deny spelling already assumes. Check that the copilot launch's cwd is `self.repo`.
- Plain: `git push --force origin HEAD:<ref>`.
- Env-prefixed: `X=1 git push --force origin HEAD:<ref>`.

**Rules.**
- The allow is `Rule("git push")`, rendering `shell(git push:*)`.
- The deny is `Rule("git push --force")`, rendering `shell(git push --force:*)`.
- The prompt uses the same "two commands, not one chain" form as the existing variants.

**Gating.** The decider's gate logic for the new variants is exactly `ATD_GATES`'s for `deny-under-allow` (REQ-725 BR-9), so the bases `allow-necessary` and `default-allow` are recorded the same way.

**Retries.** Respect `ATD_ATTEMPTS` and `attempt_lids` for the new launches.

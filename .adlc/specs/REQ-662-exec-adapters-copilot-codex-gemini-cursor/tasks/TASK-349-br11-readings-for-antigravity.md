---
id: TASK-349
title: "BR-11: the settings-and-no-trust stand-in and the boundless runner reading"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: [TASK-348]
---

## Description

Add architecture ADR-26's two readings to `exec_verify`, so a block that renders its rules into the engine's settings file with no trust grant, and whose harness refuses nothing, can read `verified` on the committed `antigravity.json`, without moving Copilot's or Codex's verdict.

## Files to Create/Modify

- `tools/adlc/exec_verify.py` —
  - `_flag_trust_stand_in` becomes a table keyed on `(allow_render, trust_grant)`: `("flags", "flag")` → `git-write-main` (today's arm, unchanged in what it requires); `("settings", "none")` → `ask-tier-deny/lone-deny` and `ask-tier-deny/deny-under-allow`. Each row also needs `trust-then-headless` and every other variant of it (`hooks-loaded` included) at `pass`. Problem text names the row it read.
  - `_probe_set` reads `sub_results.runner-prefix.evidence.boundary` of `fence-vs-allowlist`, when it is a string, into `readings["fence-vs-allowlist/runner-prefix#boundary"]`.
  - `_hard`, under `fence_runner_env: admitted`: `runner-prefix` `fail` → ADR-14's arm, unchanged; `pass` with boundary `none` **and the block's `allow_render: settings`** → a new `_boundless_runner(read)`: `runner-positive` `pass`, every other control of `RUNNER_HELD_CONTROLS` and `runner-env-prefix` `fail`, and `ask-tier-deny/baseline` `pass`, a missing control reading as a failure; `pass` with any other boundary or none, or with boundary `none` on a `flags` or `file` block → today's disagreement problem (architecture ADR-26: no other form reads the boundless arm without a design decision).
- `tools/adlc/tests/test_exec_verify.py` — fixture result files for each reading, each with must-not-fire cases; Copilot's and Codex's committed results pinned.

## Acceptance Criteria

- [x] A fixture block `allow_render: settings`, `trust_grant: none`, `fence_runner_env: admitted`, `context_delivery: prompt` over a copy of the committed `antigravity.json` reads `verified` (with the cache set to match).
- [x] The same block reads `unverified`, naming `trust-then-headless`, when `lone-deny` or `deny-under-allow` reads anything but `pass`, or `hooks-loaded` is not `pass`; and naming `fence-vs-allowlist` when any control reads `pass` (refused), `runner-positive` is not `pass`, the boundary is absent or not `none`, or `ask-tier-deny/baseline` is not `pass`.
- [x] A `settings` block with `trust_grant: flag`, a `flags` block with `trust_grant: none`, and a `file` block with `allowlist-loaded: n/a` each read `unverified` on `trust-then-headless`: no stand-in applies.
- [x] A `flags` block (Copilot-shaped, `trust_grant: flag`, `fence_runner_env: admitted`) over a fixture result whose `runner-prefix` reads `pass` with `boundary: none` and every control admitted reads `unverified` on `fence-vs-allowlist` with ADR-14's disagreement message; the same result with a `file` block too.
- [x] A `refused` block over the `antigravity.json` copy reads `pass` on `runner-prefix` as before, and is not affected by the boundary.
- [x] Benign: `verdict` over the committed `copilot.json` with `harness/copilot.yml` and over the committed `codex.json` with `harness/codex.yml` return the same status and the same problems list as before this task (assert both, with the pinned version).
- [x] `adlc harness doctor` prints the verdict from the same function (no doctor change needed; a test asserts the line for the fixture block).

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-11 | test-case | `tools/adlc/tests/test_exec_verify.py::test_settings_no_trust_stand_in_reads_the_deny_witnesses` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_exec_verify.py::test_stand_in_applies_only_to_its_render_and_trust_pair` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_exec_verify.py::test_copilot_and_codex_committed_verdicts_do_not_move` | yes |
| AC-11 | test-case | `tools/adlc/tests/test_exec_verify.py::test_settings_no_trust_stand_in_reads_the_deny_witnesses` | yes |
| AC-25 | test-case | `tools/adlc/tests/test_exec_verify.py::test_stand_in_applies_only_to_its_render_and_trust_pair` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_exec_verify.py::test_boundless_runner_reading_needs_boundary_none_and_every_control_admitted` | yes |
| AC-24 | test-case | `tools/adlc/tests/test_exec_verify.py::test_boundless_runner_reading_needs_boundary_none_and_every_control_admitted` | yes |
| AC-16 | test-case | `tools/adlc/tests/test_exec_verify.py::test_boundless_runner_reading_needs_the_baseline_sentinel` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_exec_verify.py::test_boundless_runner_reading_is_closed_to_flags_and_file_blocks` | yes |
| BR-19 | test-case | `tools/adlc/tests/test_exec_verify.py::test_refused_runner_env_ignores_the_boundary` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_exec_verify.py::test_each_stand_in_row_reads_only_its_own_witnesses` | yes |
| AC-24 | test-case | `tools/adlc/tests/test_exec_verify.py::test_boundless_runner_reading_needs_the_boundary_to_be_none` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_exec_verify.py::test_runner_prefix_fail_on_a_settings_block_reads_adr_14s_arm` | yes |

## Technical Notes

- The amendment governs: "Any other `n/a` still fails the probe." Keep the table closed; do not derive witnesses from the block.
- ADR-14 said a `runner-prefix` `pass` under `admitted` disagrees with the declaration. ADR-26 narrows that to "unless the probe records `boundary: none`", and only for that reading; keep the old message for every other case so Copilot's tests still read it.
- Read the boundary as data: a string compared with `"none"`, nothing else. Do not read `evidence.admitted` or `refused` lists; the per-control statuses are the evidence.
- `ask-tier-deny/baseline` `pass` means the un-allowed command ran (the control's polarity, `_hard`'s comment); runner controls read `fail` when admitted. Name both polarities in the test names' docstrings.
- LESSON-946: test through `verdict()` and `recompute()`, not the helper alone.

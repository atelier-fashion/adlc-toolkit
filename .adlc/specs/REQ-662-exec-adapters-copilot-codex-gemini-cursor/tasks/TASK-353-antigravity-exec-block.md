---
id: TASK-353
title: "The Antigravity exec block, its provenance and its census golden"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: [TASK-349, TASK-351, TASK-352]
---

## Description

Write `harness/antigravity.yml`'s exec block as architecture ADR-22 to ADR-28 and ADR-31 state, bring the adapter's provenance up to the 2026-12-09 result, and commit its census golden, with the shipped-block tests. Running the shared offline exec suites with `antigravity` as a parameter is TASK-356's. After this task `adlc harness doctor` reads `exec: verified` for `agy` 1.5.27 on the committed result, and the block is final except for what the recorded run (TASK-354) changes.

## Files to Create/Modify

- `harness/antigravity.yml` —
  - `exec:` replaces `{flags: unverified}`: `exec_schema_version: 2`, `harness_version: "1.5.27"`, `verification: probes`, `status: verified`, `probes` (each required probe's `ran_at: "2026-12-09T13:15:41Z"`, `harness_version`, status, as in `antigravity.json`), `working_copy: {strategy: worktree}`, `trust_grant: none`, `env_set: {AGY_CLI_DISABLE_AUTO_UPDATE: "true"}`, `forbidden_env` (ADR-23), `prompt_delivery: stdin`, `prompt_flag: [-p]`, `prompt_variant: without-prompt-flag`, `launch`, `resume`, `config_isolation`, `config_isolation_help`, `operator_flags` (ADR-23), `context_delivery: prompt`, `allow_render: settings`, `deny_render: settings`, `user_policy_file: none`, `shell_rule: "command(%s)"`, `settings_keys: {allow: [permissions, allow], deny: [permissions, deny]}`, `fence_runner: tools/adlc/fence-run`, `fence_runner_env: admitted`, `engine_deny` (Copilot's list), `forbidden_flags` (seed plus ADR-23's), `exit_codes: {"0": ok, "1": error, "2": error, "3": error}`, `denied_stderr`, `output` (with `status`), `denial_continues: true`, `denial_transcript` (ADR-24), `session_record` (ADR-25, with `line_header: glog`), `env_passthrough` (Copilot's list), `auth_env` (only what the recorded run shows `agy` needs; empty if none), `config_surfaces: [.agents/]`, `bypass_config_keys`, `bypass_config_dirs` in the bounded map form `{match: ["hooks.json"], depth: 0}` (ADR-28), `rules_reload: unknown`, `shell_timeout_s: {value: 125, verified: true, delegate: supported}`, `matcher: none`, `residuals` (ADR's declared list, one line each).
  - top level: `version_lookup: {argv: [--version], env: {AGY_CLI_DISABLE_AUTO_UPDATE: "true"}}`.
  - provenance (ADR-31): header to 1.5.27 and this result; `capabilities.deny_under_allow` (`prefix` pass, `git-c` fail, `env-prefix` and `shell-opener` unverified, `harness_version: "1.5.27"`); `fence_unmatchable: "yes"` with its new reason; `fidelity_notes` with the 1.4.12 notes withdrawn; `accepted_fidelity` `exec:` entries for every loss the exec render's fidelity report names; the `trust` and `sandbox_can_reach_common_gitdir` comments to the 1.5.27 rows.
- `harness/antigravity/exec-fence-census.json` (new) — `fence_census --write` for the adapter; no `direct` route.
- `tools/adlc/tests/test_harness_antigravity_exec.py` (new) — the shipped-block tests below.
- `tools/adlc/tests/test_harness_antigravity.py` — only where it names `exec: {flags: unverified}` as the shipped state.
- `harness/antigravity/rendered/*` — only if a render changes (it should not: ADR-31 keeps `fence_unmatchable`).

## Acceptance Criteria

- [ ] `harness/antigravity.yml` loads; `exec_verify.recompute` over the committed `antigravity.json` with an installed version of `1.5.27` reads `verified`; with `1.5.28` reads `unverified` naming `installed-version`.
- [ ] Launch and resume argv snapshot: `agy --output-format json --settings <file>` and `agy --output-format json --conversation <id> --settings <file>`, with no `-p`, `--sandbox` or rule token; `bash tools/lint-skills/check.sh` is clean (`exec-no-bypass` with `agy` in the union).
- [ ] The census golden equals a fresh census for the adapter and holds no `direct` route; the runner allow is one `command(<ToolkitRoot>/tools/adlc/fence-run)` entry.
- [ ] `working_copy: worktree` agrees with `sandbox_can_reach_common_gitdir: true` and `git-write-worktree` `pass`; a fixture copy declaring `clone` disagrees and is refused naming both.
- [ ] Through the engine's real launch on the fake: `AGY_CLI_DISABLE_AUTO_UPDATE=true` reaches the child and `ADLC_DISABLE_DELEGATE` does not; with the fake's self-update scenario the session version matches, and with `env_set` emptied in a fixture copy it reads `version-moved` and the run fails (REQ-738 BR-5).
- [ ] The bypass scan refuses a sandbox `HOME` holding `~/.gemini/antigravity-cli/settings.json` with each listed key, and one holding `~/.gemini/config/hooks.json`; it passes a `HOME` with neither, one holding only the toolkit's own `skills.json` and `agents/`, and one whose `~/.gemini/config/projects/` holds more than `DIR_WALK_ENTRIES` entries deeper than `DIR_WALK_DEPTH` (benign).
- [ ] Under a sandbox `HOME`, a whole run writes nothing under `$HOME/.gemini` outside `antigravity-cli/brain/` and `antigravity-cli/log/`, which only the fake writes, and a seeded `antigravity-cli/settings.json` is byte-identical after (AC-5 as amended; the same directory list as the live `gemini-home` row, one constant in the test that TASK-354's stop rule extends if the live run names another).
- [ ] A fixture deny-tier `git -C <path>` spelling is `deny_unsupported` with a loud pre-flight line (git-c `fail`), and the `git -C` allow stays omitted.
- [ ] `pytest` passes for each touched test file, one file per call (shard per directory, never `pytest tools` whole).

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_block_loads_and_reads_verified` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_block_loads_and_reads_verified` | yes |
| AC-11 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_block_loads_and_reads_verified` | yes |
| AC-17 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_version_mismatch_reads_unverified` | yes |
| BR-2 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_launch_and_resume_argv_snapshot` | no |
| AC-2 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_launch_and_resume_argv_snapshot` | no |
| AC-3 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_prompt_variant_agrees_with_the_launch` | yes |
| BR-3 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_census_golden_is_fresh_and_has_no_direct_route` | yes |
| AC-24 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_census_golden_is_fresh_and_has_no_direct_route` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_settings_document_follows_the_tiers` | no |
| AC-4 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_settings_document_follows_the_tiers` | no |
| AC-14 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_git_c_deny_is_unsupported_and_writes_no_user_file` | yes |
| AC-23 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_git_c_deny_is_unsupported_and_writes_no_user_file` | yes |
| BR-5 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_run_writes_nothing_under_gemini_home` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_run_writes_nothing_under_gemini_home` | yes |
| BR-9 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_strategy_agrees_with_the_gitdir_record_and_the_probe` | yes |
| AC-9 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_strategy_agrees_with_the_gitdir_record_and_the_probe` | yes |
| BR-10 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_env_set_pins_the_version_through_the_real_launch` | yes |
| AC-10 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_env_set_pins_the_version_through_the_real_launch` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_antigravity_bypass_scan_refuses_sandbox_keys_and_user_hooks` | yes |
| BR-14 | test-case | `tools/adlc/tests/test_harness_antigravity_exec.py::test_doctor_prints_exec_verified_for_antigravity` | no |

Lessons acknowledged: LESSON-946 (the version pin, the settings document and the `git -C` deny are each tested through the engine's real launch or pre-flight on the fake, not the adapter alone), LESSON-887 (the allow tier is declared no boundary in `residuals`; the render is kept for the census and the prompt), LESSON-935 (`env-prefix` stays unverified and `git-c` fail, so `never_restore` keys the restore on the record, and the test checks `restore_ok` on `git-c`), LESSON-757 (no fence rule is rendered: `fence_unmatchable` keeps its reason, so no inert rule is promised).

## Technical Notes

- Every path in the block comes from the adapter; no `.gemini` string under `tools/` outside tests (`test_no_harness_path_outside_the_adapter`, extended from Codex's).
- `forbidden_flags` must not hold `--sandbox`, `--resume` or `-p` (ADR-23: AC-2's union); the test asserts the closed-world check refuses each on `agy`.
- `accepted_fidelity`: run the exec render once and declare exactly what its fidelity report finds at `exec`; an undeclared loss refuses the pre-flight (BR-3), an extra entry is dead text.
- `auth_env`: leave empty unless the recorded run shows `agy` needs a variable to sign in; `agy` reads its login from `~/.gemini`, which `HOME` reaches.
- Shard test runs per file (memory: full `pytest tools` is over an hour). Judge any failure on a committed tree in a throwaway worktree before acting (LESSON-947).
- LESSON-887: on `agy` an allow is no exit and no boundary; the render is kept for the census and the prompt, and the README says so (TASK-355).

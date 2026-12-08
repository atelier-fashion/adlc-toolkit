---
id: TASK-345
title: "The Copilot exec block, its provenance, its census golden, and Copilot in the offline suites"
status: draft
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-343, TASK-344]
---

## Description

Write `harness/copilot.yml`'s exec block as architecture ADR-12 to ADR-18 state it, bring the file's header and probe citations up to the 2026-12-08 result, add the census golden, and add `copilot` to the adapters the offline suites run. This is the task that makes Copilot exec-capable.

## Files to Create/Modify

- `harness/copilot.yml` — the exec block (`exec_schema_version: 2`, `harness_version: "GitHub Copilot CLI 1.0.119."`, `launch`, `resume`, `prompt_*`, `allow_render: flags`, `deny_render: flags`, `allow_flag`, `deny_flag`, `shell_rule`, `shell_rule_exact`, `settings_keys: {}`, `allow_tools: [write]`, `config_isolation: [--disable-builtin-mcps, --no-custom-instructions]`, `trust_grant: flag`, `trust_watch: {path: $HOME/.copilot/config.json, format: json-comments, key: trustedFolders}`, `env_set: {COPILOT_AUTO_UPDATE: "false", COPILOT_DISABLE_RESUME_AUTO_CD: "1"}`, `forbidden_env` (ADR-12's six), `session_record` (ADR-12), `forbidden_flags`, `fence_runner`, `fence_runner_env: admitted`, `output` with the `denials` collector, `denial_continues: true`, `exit_codes`, `working_copy: {strategy: worktree}`, `shell_timeout_s: {value: 125, verified: true, delegate: supported}`, `matcher: none`, `context_delivery: prompt`, `config_surfaces`, `bypass_config_keys`, `user_policy_file` empty, `verification`, `status`, `probes`); top-level `sandbox_can_reach_common_gitdir: true` and `version_lookup: {argv: [--no-auto-update, --version], env: {COPILOT_AUTO_UPDATE: "false"}}`; the header's provenance lines.
- `harness/copilot/exec-fence-census.json` (new) — written by `fence_census --write`.
- `harness/copilot/rendered/*` — regenerated only if a render changes; say so in the commit.
- `tools/lint-skills/check.py` — Copilot's bypass spellings in `exec-no-bypass`'s knowledge, and the `LOSS_TABLE_HARNESSES` / `RESIDUAL_STATEMENTS` rows the lint forces.
- `README.md` — only the `harness-loss: copilot` rows the lint forces (the exec section is TASK-347).
- `tools/adlc/tests/exec_helpers.py` — `EXEC_ADAPTERS` gains `copilot`.
- `tools/adlc/tests/test_harness_copilot_exec.py` (new) — the shipped-block tests below.
- `tools/adlc/tests/test_exec_adapter.py`, `tools/adlc/tests/test_exec_reach.py`, `tools/adlc/tests/test_fence_census.py` — the assertions that name Copilot as unstaged (`test_exec_adapter.py:49-56`, `:1599-1605`, `SHIPPED_2`, the `["claude","codex"]` parametrizations) now name Antigravity alone.
- `tools/lint-skills/tests/test_exec_lints.py` and `tools/lint-skills/tests/fixtures/exec-lints/` — a Copilot clean fixture and a bypass fixture (`--allow-all-tools`).

## Acceptance Criteria

- [ ] `harness/copilot.yml` loads at exec schema 2 and `exec_verify.verdict` over the committed `copilot.json` reads `verified` with 1.0.119 installed (or the fake reporting it).
- [ ] The same block with `fence_runner_env: refused` reads `unverified` naming `fence-vs-allowlist`; with `context_delivery: hooks` the pre-flight refuses it as today.
- [ ] The launch argv snapshot is `copilot --output-format json --no-ask-user --trust-folder --no-auto-update --disable-builtin-mcps --no-custom-instructions` followed by the renderer's `--allow-tool`/`--deny-tool` pairs; it holds no `-p`, `-s` or `-C` and no forbidden flag. The resume snapshot adds `--resume <id>`.
- [ ] One `--allow-tool` per routine entry BR-3 keeps, the fence runner's `shell(<abs>/tools/adlc/fence-run:*)` allow, and one `--deny-tool` per deny-tier and `engine_deny` entry; no `git push`, `git branch` or `git -C` allow, and no env-prefix or opener allow.
- [ ] Every `exec`-scope fidelity finding is declared in `accepted_fidelity`, so the pre-flight passes.
- [ ] A deny-tier entry Copilot cannot spell that is not a local destructive move, with branch protection present, logs its `deny_unsupported` line and does not refuse the run; a local destructive one refuses.
- [ ] The bypass scan refuses a saved approval in `permissions-config.json` covering the working copy, `sandbox.enabled: true` in the user or repository settings, and inline `hooks` in them; the same files without those keys pass.
- [ ] The declared strategy agrees with `sandbox_can_reach_common_gitdir: true` and `git-write-worktree: pass`; a fixture where they disagree refuses naming both.
- [ ] The committed census golden equals a fresh census, with no `direct` and no `unrouted` route.
- [ ] No user-level file is written for Copilot (empty `user_policy_file`), and no allow-tier entry appears anywhere outside the argv.
- [ ] The approval-protocol suite and the stage-1 suites parametrized over `EXEC_ADAPTERS` pass with `copilot`: approve and reject paths, resume with the parsed session id, the PR-diff gate, launch authority, config surfaces, closed-world argv, `--allow-unverified` scope.
- [ ] `bash tools/lint-skills/check.sh` is clean; `exec-no-bypass` fires on the Copilot bypass fixture.
- [ ] `harness/antigravity.yml` is unchanged and still refused by name.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_block_loads_and_reads_verified` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_block_loads_and_reads_verified` | yes |
| BR-2 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_launch_and_resume_argv_snapshot` | no |
| AC-2 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_launch_and_resume_argv_snapshot` | no |
| BR-4 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_allow_and_deny_pairs_follow_the_tiers` | no |
| BR-4 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_unspellable_safe_deny_does_not_refuse` | yes |
| BR-15 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_bypass_scan_refuses_saved_approvals_and_the_sandbox` | yes |
| AC-4 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_allow_and_deny_pairs_follow_the_tiers` | no |
| AC-23 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_allow_and_deny_pairs_follow_the_tiers` | no |
| AC-14 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_writes_no_user_level_file` | yes |
| BR-9 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_strategy_agrees_with_the_gitdir_record_and_the_probe` | yes |
| AC-9 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_strategy_agrees_with_the_gitdir_record_and_the_probe` | yes |
| BR-10 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_shell_timeout_supports_delegation` | no |
| BR-3 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_census_golden_is_fresh_and_has_no_direct_route` | yes |
| AC-24 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_census_golden_is_fresh_and_has_no_direct_route` | yes |
| BR-16 | test-case | `tools/adlc/tests/test_harness_copilot_exec.py::test_copilot_forbidden_flags_cover_the_installed_bypasses` | yes |
| AC-19 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_closed_world_argv` | yes |
| BR-15 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_copilot_surfaces_render_absent_and_repair` | yes |
| AC-18 | test-case | `tools/adlc/tests/test_exec_surfaces.py::test_copilot_surfaces_render_absent_and_repair` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_exec_approve.py::test_approval_protocol_per_adapter` | yes |
| AC-8 | test-case | `tools/adlc/tests/test_exec_approve.py::test_approval_protocol_per_adapter` | yes |
| AC-12 | test-case | `tools/adlc/tests/test_exec_approve.py::test_approval_protocol_per_adapter` | yes |
| BR-17 | test-case | `tools/adlc/tests/test_exec_approve.py::test_exec_path_touched_refuses_approve` | yes |
| AC-20 | test-case | `tools/adlc/tests/test_exec_approve.py::test_exec_path_touched_refuses_approve` | yes |
| BR-18 | test-case | `tools/adlc/tests/test_exec_launch.py::test_nested_launch_is_refused` | yes |
| AC-21 | test-case | `tools/adlc/tests/test_exec_launch.py::test_nested_launch_is_refused` | yes |
| AC-15 | test-case | `tools/adlc/tests/test_exec_launch.py::test_allow_unverified_is_cli_only` | yes |

## Technical Notes

- Copy every probe citation from `copilot.json`, never hand-set (REQ-732 BR-9). `status` and `probes` are caches of the verdict (ADR-2).
- `config_surfaces`: ADR-18's list (hooks, repository settings, workspace MCP, skills and commands, agents); TASK-346 confirms each and may add to it. Rendered absent.
- `bypass_config_keys`: ADR-18's files and keys (`$HOME/.copilot/settings.json`, the repository settings, and `$HOME/.copilot/permissions-config.json` in the path-keyed map form with `covers: ancestor`), read with the `json-comments` reader; never `config.json`. The matcher is TASK-342's.
- `forbidden_flags`: ADR-13's list. Not `-p` or `--resume` (AC-2: a launch or resume template holds each).
- `test_exec_launch.py::test_nested_launch_is_refused` and `test_exec_approve.py::test_approval_protocol_per_adapter` already parametrize over `EXEC_ADAPTERS`; `test_closed_world_argv`, `test_allow_unverified_is_cli_only` and `test_exec_path_touched_refuses_approve` gain a Copilot case.
- Where a test named in Verification does not exist yet with a per-adapter parameter, parametrize the existing stage-1 test over `EXEC_ADAPTERS` rather than writing a Copilot copy.
- The header must say the facts come from the 2026-12-08 run under the pin, and drop "re-run 2026-12-03" as current.

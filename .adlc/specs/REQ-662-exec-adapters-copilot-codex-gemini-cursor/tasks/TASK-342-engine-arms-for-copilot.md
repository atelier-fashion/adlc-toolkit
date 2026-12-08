---
id: TASK-342
title: "Engine arms: env_set, the version argv, the flag trust arm, and denials that outrank a claim"
status: draft
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-341]
---

## Description

Make the engine act on the keys TASK-341 added: set `env_set` in the child, read the installed version with `version_argv` under that environment, accept `trust_grant: flag` with the `trust_watch` comparison, and collect denials from every tool record so that on a `denial_continues` block a denial makes the run `denied` (architecture ADR-12, ADR-15, ADR-16).

## Files to Create/Modify

- `tools/adlc/harness.py` — `_version(binary, environ, argv=None)`; the REQ-654 callers outside exec keep `--version`.
- `tools/adlc/exec_adapter.py` — `child_env` applies `env_set` after the passthrough copy and before `ADLC_EXEC_RUN`/`ADLC_DISABLE_DELEGATE`; a `version_env(environ)` helper the version reads share; the `denials` collector over every event of `output.denials.event` with `match`; `exit_class` returns `denied` on a `denial_continues` block whenever the collector found one, claim or not.
- `tools/adlc/sprint_exec.py` — pre-flight accepts `trust_grant: flag` (`sprint_exec.py:813`); `_gate` reads the version with `version_argv` under `env_set`; the `trust_watch` sha256 before launch and before resume, compared after the harness exits, logging `trust_file_changed`; denied commands go to `blockers`.
- `tools/adlc/tests/test_exec_launch.py`, `tools/adlc/tests/test_exec_adapter.py`, `tools/adlc/tests/test_exec_trust.py` — cases below, on fixture adapters (the Copilot block lands in TASK-345).

## Acceptance Criteria

- [ ] A fixture adapter with `env_set: {FOO_PIN: "false"}` launches its fake with `FOO_PIN=false` and nothing else beyond `env_passthrough`, `auth_env` and the engine's variables; a block without `env_set` launches exactly as before.
- [ ] The installed-version read runs `<binary> <version_argv>` with `env_set` applied; with `version_argv` absent it runs `<binary> --version`.
- [ ] Pre-flight accepts `trust_grant: flag`; grant and revoke write nothing; a `trust_watch` file the fake changes during the run logs `trust_file_changed` naming the file and does not block; an unchanged one logs nothing.
- [ ] On a `denial_continues` fixture, a stream with one denial record and a `Terminal state: completed` claim reads `denied`, the REQ is `status: blocked` with the denied command in `blockers`, and never `completed` or `merged`; a stream with a failed tool record whose message matches no `match` entry is not a denial.
- [ ] On a block without `denial_continues`, a claim still outranks a denial, as today (Claude and Codex unchanged).
- [ ] `pytest` passes for each touched test file, one file per call.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-13 | test-case | `tools/adlc/tests/test_exec_launch.py::test_env_set_reaches_the_child_and_nothing_else_does` | yes |
| AC-10 | test-case | `tools/adlc/tests/test_exec_launch.py::test_env_set_reaches_the_child_and_nothing_else_does` | yes |
| BR-5 | test-case | `tools/adlc/tests/test_exec_trust.py::test_flag_trust_writes_nothing_and_watches_the_user_config` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_exec_trust.py::test_flag_trust_writes_nothing_and_watches_the_user_config` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_exec_adapter.py::test_denials_are_collected_from_every_tool_record` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_exec_launch.py::test_a_denial_outranks_the_claim_when_the_harness_carries_on` | yes |
| AC-7 | test-case | `tools/adlc/tests/test_exec_launch.py::test_a_denial_outranks_the_claim_when_the_harness_carries_on` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_exec_launch.py::test_the_gate_reads_the_version_with_the_declared_argv_and_env` | no |

## Technical Notes

- The match strings are `harness_probe.COPILOT_REFUSALS`'s texts; the engine must not import `harness_probe` (stdlib-pinned, ADR-5). The strings live in the adapter data.
- `exit_class` today ignores `denials` when a claim exists (`exec_adapter.py:823`); keep that branch for blocks without `denial_continues`.
- The `trust_watch` compare is a log line, not a refusal (ADR-15). `$HOME` in its path is the run's `HOME`.
- Test env: throwaway `HOME`, `ADLC_HOME`; never mix test directories in one pytest call.

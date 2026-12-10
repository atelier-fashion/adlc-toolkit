---
id: TASK-355
title: "Docs: the Antigravity exec section, its declared residuals, and the stage's records"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-09
updated: 2026-12-09
dependencies: [TASK-354]
---

## Description

Write the README's Antigravity exec section and the stage's other docs (BR-14, BR-19), from the block as TASK-353 and TASK-354 leave it, so the section states what the yml declares and every declared residual of architecture stage 3.

## Files to Create/Modify

- `README.md` — the exec engine section's adapter list; an "Antigravity CLI under /sprint --exec" section beside Codex's and Copilot's: the launch line and that the prompt arrives on stdin with no `-p`; that both tiers travel only in the engine's run-dir settings file; that the allow tier is no boundary on `agy` and the deny tier holds for its own spelling only; trust `none`, nothing written; working copy `worktree`; the resume command; the exit map and that exit `0` is success only with `status: SUCCESS`; that denials are read from the session transcript and block the run, and that an unreadable transcript blocks it too; the version pin and the CLI-log version check; delegation supported; the bypass scan (sandbox keys, `agentMode`, user hooks) and how to clear a hit; `--sandbox` refused by the closed-world check; the probe status and `ran_at` (`2026-12-09T13:15:41Z`); and the declared-residuals block, BR-19 items a to f plus the stage's list (architecture, "Declared residuals"). The Antigravity rows of the "What is lost" table to the 1.5.27 result.
- `harness/antigravity/README.md` — the exec section.
- `tools/adlc/README.md` — the `settings` form, `denial_transcript`, `output.status`, the `log-lines` session record, `denial_record.py`.
- `.adlc/context/architecture.md` — `agy` in the exec adapter list; ADR-26's readings.
- `.adlc/research/antigravity-compatibility.md` — the 1.5.27 facts the stage measured (the CLI log, the exec rows).
- `CHANGELOG.md` — the stage-3 entry.
- `sprint/references/exec-engine.md` — Antigravity as a shipped adapter.
- `tools/adlc/tests/test_exec_docs.py` — Antigravity twins of the Copilot section tests.

## Acceptance Criteria

- [x] A grep of `README.md` for the Antigravity exec section heading returns exactly one match, and the section names its probe status and `ran_at`.
- [x] The declared-residuals block appears once in the Antigravity section and lists BR-19 items a to f, the allow tier as no boundary, the `git -C` bypass of every deny-tier move, the writable transcript and CLI log, the unread subagent denial, and `AGENTS.md` loading.
- [x] `test_exec_docs.py` holds the section to what `harness/antigravity.yml` declares (launch, resume, settings render, deny, trust, strategy, version pin, exit map).
- [x] `bash tools/lint-skills/check.sh` is clean, `harness-loss-table` included.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-14 | test-case | `tools/adlc/tests/test_exec_docs.py::test_antigravity_exec_section_states_what_the_yml_declares` | no |
| AC-13 | test-case | `tools/adlc/tests/test_exec_docs.py::test_antigravity_exec_section_states_what_the_yml_declares` | no |
| BR-19 | test-case | `tools/adlc/tests/test_exec_docs.py::test_antigravity_section_declares_residuals_a_to_f_and_the_stage_list` | no |
| AC-23 | test-case | `tools/adlc/tests/test_exec_docs.py::test_antigravity_section_declares_residuals_a_to_f_and_the_stage_list` | no |
| BR-14 | test-case | `tools/adlc/tests/test_exec_docs.py::test_copilot_exec_section_states_what_the_yml_declares` | yes |
| BR-14 | test-case | `tools/adlc/tests/test_exec_docs.py::test_antigravity_stage_docs_carry_the_new_surface` | no |

Evidence (2026-12-09, one file per process under a throwaway `HOME`, no real harness launched, on the tree at `37662f2` plus this change): `test_exec_docs.py` 30 passed (the three Antigravity tests new), `test_harness_antigravity_exec.py` 22, `test_harness_adapters.py` 87, `test_harness_probe_docs.py` 9, `tools/lint-skills/tests/test_harness_lints.py` 15, `tools/lint-skills/tests/test_exec_lints.py` 106. `test_harness_antigravity.py` 59 passed and 1 failed, `test_no_harness_name_in_code`, on `session_record.py:504`, a comment naming `agy` that `37662f2` (TASK-354) added; this task does not touch that file. `sh tools/lint-skills/check.sh` exits 0, `harness-loss-table` and `newcomer-docs` included; `adlc harness render --check` reads 14 in parity and `fence_census.py --check` exits 0, so no golden is regenerated. The two section tests were checked against mutations: a README missing one of `agy`'s state paths, or a residual lead, fails them, and so does a yml residual the README does not state. The yml gains one residual, `ANTIGRAVITY_CSRF_TOKEN` among the variables `agy` hands every command (the recorded run's `command-env`); `fidelity_notes`, which feeds the printed-permissions golden, still advises the user settings file for interactive use, which the README now limits to interactive use.

Lessons acknowledged: LESSON-887 (the section and the residuals state that on `agy` an allow is no boundary, and that the engine pins only the one key that must turn the sandbox off, which the bypass scan refuses at user level), LESSON-777 (the sandbox switch is documented as the key `agy`'s log applied, `toolPermission`, with `enableTerminalSandbox` named as ignored, and the test holds the pinned key to the user file's bypass list), LESSON-847 (the Denials row and the test state a denial as the transcript's `ERROR` record after a `run_command` call, its `CommandLine` the command, never the model's text), LESSON-767 (the 1.4.12 readings that rested on a refused tool ending a headless run, the skill-companion and headless-exit rows, are withdrawn for 1.5.27 rather than carried), LESSON-779 (the test reads the engine's own render, 63 allows and 30 denies with `git worktree` rendered, and the omitted `git push`, `git branch` and `git -C` allows with the push through the runner).

## Technical Notes

- Enumerations in prose stay to what the yml declares; the yml is the source (BR-14, LESSON-019).
- Write the sections after TASK-354's rows: a row that changed the block changes the text.
- The REQ stays `in-progress` until `/wrapup`; the amendment entry recording stage 3's delivery is `/wrapup`'s, not this task's.

---
id: TASK-347
title: "Docs: the Copilot exec section, its declared residuals, and the stage's records"
status: complete
parent: REQ-662
repo: adlc-toolkit
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-346]
---

## Description

Write the README's Copilot exec section with every item BR-14 lists and the BR-19 residuals block, and update the engine, architecture and change records for stage 2.

## Files to Create/Modify

- `README.md` — the exec engine section's adapter list (line 411 says Copilot has no block); a "Copilot CLI under /sprint --exec" section beside Codex's: the launch line and that the prompt arrives on stdin; which tier is allowlisted and what granularity is lost; deny expressibility; trust by `--trust-folder`, nothing written, the `trust_watch` check; working copy `worktree`; the version pin; denials blocking the run (ADR-16) and what the operator does about it; delegate support; the probe status and `ran_at`; and the declared-residuals block, items a to f, including (f) the env-prefixed runner call and what it skips, and that the reading holds only unsandboxed (ADR-14), the operator's own user-level MCP servers (ADR-13), and no sandbox, so the allows and denies are defense in depth. Also: the bypass scan refuses the operator's own Copilot `hooks`, `allowedUrls`, an enabled sandbox and saved approvals covering the run (stricter than Codex's section, and why), with how to clear a saved approval and what to do about a settings file that does not parse.
- `harness/copilot/README.md` — the exec section.
- `tools/adlc/README.md` — the new keys and the engine arms.
- `.adlc/context/architecture.md` — Copilot in the exec adapter list; the BR-11 readings of ADR-14.
- `CHANGELOG.md` — the stage-2 entry.
- `sprint/references/exec-engine.md` — Copilot as a shipped adapter.
- `tools/adlc/tests/test_exec_docs.py` — Copilot twins of the Codex section tests.

## Acceptance Criteria

- [ ] A grep of `README.md` for the Copilot exec section heading returns exactly one match, and the section names its probe status and `ran_at` (`2026-12-08T18:54:37Z`).
- [ ] The declared-residuals block appears once in the Copilot section and lists BR-19 items a to f.
- [ ] `test_exec_docs.py` holds the section to what `harness/copilot.yml` declares (launch, deny, trust, strategy, version pin), as it does for Codex.
- [ ] `bash tools/lint-skills/check.sh` is clean.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-14 | test-case | `tools/adlc/tests/test_exec_docs.py::test_copilot_exec_section_states_what_the_yml_declares` | no |
| AC-13 | test-case | `tools/adlc/tests/test_exec_docs.py::test_copilot_exec_section_states_what_the_yml_declares` | no |
| BR-19 | test-case | `tools/adlc/tests/test_exec_docs.py::test_copilot_section_declares_residuals_a_to_f` | no |
| BR-14 | test-case | `tools/adlc/tests/test_exec_docs.py::test_codex_exec_section_states_what_the_yml_declares` | yes |
| BR-19 | test-case | `tools/adlc/tests/test_exec_docs.py::test_codex_section_names_the_exits_and_roots` | yes |
| AC-23 | test-case | `tools/adlc/tests/test_exec_docs.py::test_copilot_section_declares_residuals_a_to_f` | no |

## Technical Notes

- Plain-prose README style; the Codex section is the shape to follow.
- The CHANGELOG entry names the corrected env-prefix reading (the amendment first read `X=1` as an argument).

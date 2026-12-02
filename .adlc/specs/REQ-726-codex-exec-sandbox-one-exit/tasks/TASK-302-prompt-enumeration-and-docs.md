---
id: TASK-302
title: "The exec prompt says what is true per adapter, BR-10's commands are enumerated, and the docs say what changed"
status: complete
parent: REQ-726
created: 2026-12-01
updated: 2026-12-02
dependencies: [TASK-299, TASK-300, TASK-301]
---

## Description

Architecture ADR-8 and ADR-9, and BR-25. The prompt build leaves `SANDBOXED_GIT_NOTE` out where
the run has the commit roots and says, in one measured sentence, what the non-fatal lock line
means. A test enumerates every command the exec file set asks a session to run outside a fence and
holds each to a disposition. The README's Codex exec section, the engine reference, the tools
README, the context architecture, the changelog and REQ-662/REQ-719 say what changed, each Codex
claim marked real, fake or unverified.

## Files to Create/Modify

- `tools/adlc/exec_prompt.py` — `_EXEC_NOTES` and the close-out head take the run's `sandboxCommit.mode`; with `roots`, `SANDBOXED_GIT_NOTE` is replaced by `SANDBOX_COMMIT_NOTE` (a `git commit` in the sandbox can print `error: Unable to create '…packed-refs.lock'` or `'…AUTO_MERGE.lock'` and exit 0; the commit landed, `git log -1` shows it; not a blocker); with `exits` or on Claude, the text is byte-identical to `main`
- `tools/adlc/tests/test_req726_outside_fence_commands.py` — new (ADR-9)
- `tools/adlc/tests/test_req726_prompt.py` — new
- `tools/adlc/tests/test_bug291_exec_launch_11_gaps.py`, `tools/adlc/tests/test_exec_prompt.py` — pins take the mode
- `README.md` — "Codex CLI under `/sprint --exec`": the routine-tier row (runner + exits, the `sandboxed` verdict), the working-copy row (the commit roots, the fallback), the residuals (object store, the run's own branch ref and `HEAD`, the npm exits running project scripts, the runner's record check), each Codex claim with its mark
- `tools/lint-skills/check.py` — `RESIDUAL_STATEMENTS` / `LOSS_EXTRA_ROWS` for codex if the residual words change
- `tools/adlc/tests/test_exec_docs.py` — the README rows it pins
- `sprint/references/exec-engine.md`, `tools/adlc/README.md`, `.adlc/context/architecture.md` (the proposed paragraph), `CHANGELOG.md`
- `.adlc/specs/REQ-662-exec-adapters-copilot-codex-gemini-cursor/requirement.md`, `.adlc/specs/REQ-719-exec-engine-open-findings/requirement.md` — dated notes

## Acceptance Criteria

- [ ] With the roots, neither Codex prompt holds `SANDBOXED_GIT_NOTE`, both hold `SANDBOX_COMMIT_NOTE`, the refused-line note and the chained-fence sentence once each, and both pass the two prompt scans (AC-9)
- [ ] With the fallback, both Codex prompts are byte-identical to the same run's on `main` except the four sentences that asked for a `git fetch`, which say what the engine fetched (amended 2026-12-02: BR-22 binds Claude, not the Codex fallback, where a fetch is as broken as with the roots); Claude's pipeline and close-out prompts, rule files and census golden are byte-identical to `main` (AC-9, BR-22, benign path)
- [ ] The enumeration test lists every outside-fence command in the exec view with a disposition, includes the close-out forge read (`engine`, BUG-300) and `skill-flag.sh mark` (`sandbox`, fact 18), and fails on an unlisted command (AC-7)
- [ ] Each new Codex sentence in the README section and in `harness/codex.yml` names its mark; `test_exec_docs.py` holds the section equal to the block; `lint-skills` passes; REQ-662 and REQ-719 carry the notes (AC-18)

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-10 | test-case | `tools/adlc/tests/test_req726_outside_fence_commands.py::test_every_outside_fence_command_has_a_disposition` | yes |
| BR-12 | test-case | `tools/adlc/tests/test_req726_prompt.py::test_the_prompt_says_what_is_true_for_the_run` | yes |
| BR-22 | test-case | `tools/adlc/tests/test_req726_prompt.py::test_claude_and_fallback_prompts_are_unchanged` | yes |
| BR-25 | test-case | `tools/adlc/tests/test_exec_docs.py::test_codex_section_names_the_exits_and_roots` | no |
| AC-7 | test-case | `tools/adlc/tests/test_req726_outside_fence_commands.py::test_every_outside_fence_command_has_a_disposition` | yes |
| AC-9 | test-case | `tools/adlc/tests/test_req726_prompt.py::test_the_prompt_says_what_is_true_for_the_run` | yes |
| AC-18 | structural-check | `tools/lint-skills`: harness-loss-table, residuals; `tools/adlc/tests/test_exec_docs.py` | no |

## Technical Notes

- `exec_prompt.py`: `REFUSED_LINE_NOTE` (313), `SANDBOXED_GIT_NOTE` (334–341), `_EXEC_NOTES` (343–350), close-out head (712–713). The prompt builder knows the adapter; pass the run's mode the same way the adapter is passed.
- `fence_census.EXEC_FILES` (`fence_census.py:94–98`), the pipeline sources (`exec_prompt.py:20–23`) and the close-out sources (`:674–686`) are the exec view; read them through the same view functions the prompt build uses, so excisions apply.
- The integration report of 2026-12-02 lists the commands found by hand (git reads, `git cat-file -e`, `rm <path>`, `date`, `skill-flag.sh`, the prose `adlc_forge_*` forms); the test is the authority, not that list.
- `README.md:727–728` name allows that are gone and `writable-roots-repo` reads; update them.
- Lessons: LESSON-899, LESSON-892, LESSON-903, LESSON-019 (enumerations rot: the test, not prose, holds the list).

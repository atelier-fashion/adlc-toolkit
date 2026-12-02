---
id: TASK-298
title: "The exec block's `sandbox_write` and `exits` keys, validated, and the worktree gate that stands on the sandboxed commit"
status: complete
parent: REQ-726
created: 2026-12-01
updated: 2026-12-01
dependencies: [TASK-297]
---

## Description

Declare the arrangement and the exit list as adapter data (architecture ADR-3), validate them in
the loader, and move `working_copy: worktree` onto the `sandboxed-commit` row when the commit
commands are not exits (ADR-2, BR-7). Codex's block gains both keys; Claude's gains neither.

## Files to Create/Modify

- `tools/adlc/harness_adapter.py` — `_EXEC_KEYS` gains `sandbox_write` and `exits`; validation per ADR-3: `sandbox_write` only where `capabilities.unmatched_default` is `sandbox`; `mechanism` is `writable-roots`; each root starts `{admin}/` or `{common}/`, uses only `{admin}`, `{common}`, `{branch}`, holds no `..`, and names none of BR-5's never-writable paths; `probe` is `git-write-worktree/sandboxed-commit`; `exits` entries are `{command: [argv…], reason: network|write-outside}`, each command a routine-tier command of `templates/permissions.yml`, no duplicates
- `tools/adlc/exec_verify.py` — the declaration's cited row is recomputed from the result file like every probe row; a missing, failing or other-version row makes the adapter `unverified`; when `exits` does not hold both `git add` and `git commit`, `working_copy: worktree` needs `sandboxed-commit` `pass` (and `root-is-worktree` alone no longer admits it)
- `harness/codex.yml` — `exec.sandbox_write` with ADR-1's roots and the probe citation (as TASK-297's real result reads), `exec.exits` with `npm ci` and `npm install` (OQ-2), comments marking each claim real, fake or unverified (BR-24); `probes` gains the row
- `tools/adlc/tests/test_req726_adapter_keys.py` — new
- `tools/adlc/tests/test_harness_codex.py` — the `git-write-worktree` pins (around 1162–1186) read the new sub-variant

## Acceptance Criteria

- [ ] The loader refuses: `sandbox_write` on an adapter whose `unmatched_default` is not `sandbox`; an unknown `mechanism`; a root with `..`, an unknown placeholder, a prefix other than `{admin}/`/`{common}/`, or naming `config`, `hooks`, `info`, `commondir`, `gitdir`, `config.worktree`, `packed-refs` or another worktree; an `exits` entry with no reason, an unknown reason, a command not in the routine tier, or a duplicate. Each refusal names the key
- [ ] The shipped Codex block loads, and the shipped Claude block loads byte-identical in effect (no new key on it)
- [ ] With the cited row missing, failing, or from another `harness_version`, the Codex adapter reads `unverified` naming the row (AC-5)
- [ ] With the commit allows gone and no passing `sandboxed-commit` row, `worktree` is refused at the pre-flight; with the row passing it is admitted; with `git add` and `git commit` on `exits`, `root-is-worktree` admits it as today

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `tools/adlc/tests/test_req726_adapter_keys.py::test_the_declaration_stands_on_its_probe_row` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_req726_adapter_keys.py::test_every_exit_carries_a_closed_reason` | yes |
| AC-5 | test-case | `tools/adlc/tests/test_req726_adapter_keys.py::test_worktree_is_refused_without_the_sandboxed_commit_row` | yes |
| AC-6 | test-case | `tools/adlc/tests/test_req726_adapter_keys.py::test_an_exit_with_no_or_unknown_reason_refuses_the_adapter` | no |

## Technical Notes

- Precedents: `_enum` for a closed value (`harness_adapter.py:1220–1223`), `sandbox_refuse` for a sandbox-only key (`:843–845`), `FIDELITY_VERDICTS` (`:74`), `_exec_working_copy` (`:522–537`), and `exec_verify.py:291–310`.
- Keep `sandbox_can_reach_common_gitdir` as REQ-655 defines it: it is a top-level record many readers use. Only the exec-time admission of `worktree` changes.
- `verification: recorded` blocks are exempt from the fidelity refusal (REQ-662); do not widen that exemption to the new keys.
- Lessons: LESSON-887, LESSON-888.

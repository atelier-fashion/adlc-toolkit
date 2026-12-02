---
id: TASK-299
title: "Render the exec rule file as runner + exits + deny, write the working copy's commit roots, and fall back per repository"
status: complete
parent: REQ-726
created: 2026-12-01
updated: 2026-12-01
dependencies: [TASK-298]
---

## Description

Make the render match the declaration (architecture ADR-1, ADR-4). On a sandboxing adapter the
exec rule file allows only the runner and the exits; every other routine command is reported
`sandboxed` and accepted by one rule. The engine writes ADR-1's roots, resolved for each working
copy, into that working copy's `.codex/config.toml` before every launch, relaunch, resume and
close-out launch, and the bypass scan accepts exactly that value. A pre-flight decides per run
whether the arrangement can be set up (BR-3, OQ-9); when it cannot, `git add` and `git commit`
join that run's exits with reason `write-outside` and one pre-flight line says why. The gitdir
checksum gains the pointer files.

## Files to Create/Modify

- `tools/adlc/harness_render.py` — `render_exec_files`: on an adapter with `unmatched_default: sandbox`, allows only for the runner, `exits` and a run's fallback exits; a new fidelity verdict `sandboxed` for every other routine command; `exec_undeclared` reads `sandboxed` as declared on such an adapter; `inexpressible` losses keep needing an `accepted_fidelity` entry
- `tools/adlc/exec_adapter.py` — `rule_files` takes the run's fallback exits; `exec_report` lists `sandboxed` findings
- `tools/adlc/exec_surfaces.py` — `working_copy_render` takes the resolved roots and writes `[sandbox_workspace_write] writable_roots` into `.codex/config.toml`; `bypass_scan` accepts exactly those roots in the working copy's config and still refuses any other value there and any value in the user config
- `tools/adlc/exec_safety.py` — `gitdir_digest` adds `worktrees/<n>/commondir` and `worktrees/<n>/gitdir`
- `tools/adlc/sprint_exec.py` — at prepare and before each relaunch, resume and close-out launch: resolve the working copy's admin dir, common dir and branch (real paths) and the roots via TASK-297's `sandbox_commit_roots`; the fallback pre-flight (no declaration; branch ref not a loose file; `commit.gpgsign` true in the working copy's effective config; an executable non-sample `pre-commit`, `prepare-commit-msg`, `commit-msg` or `post-commit` hook in the effective hooks path) prints one line naming the reason and records `exec.sandboxCommit: {mode: roots|exits, reason}`
- `tools/adlc/tests/test_req726_render.py` — new
- `tools/adlc/tests/test_harness_codex.py`, `tools/adlc/tests/test_exec_docs.py` (301–309), `tools/adlc/tests/test_exec_surfaces.py` — updated pins

## Acceptance Criteria

- [ ] The Codex exec rule file holds an allow for the runner and for `npm ci` and `npm install` and no other `allow`; every `forbidden` line it held before is still there (AC-6, AC-16)
- [ ] No allow appears that the file did not hold before this change
- [ ] With the fallback, the same file adds `git add` and `git commit`, and the pre-flight line names the reason; the four reasons are each tested, and a repository with none of them gets the roots (benign path)
- [ ] The pre-flight passes with the omissions declared by rule, and refuses when one further routine entry is dropped from the render without a declaration (AC-8)
- [ ] The working copy's `.codex/config.toml` holds exactly ADR-1's thirteen paths for that working copy, in the pipeline and the close-out working copy, after a launch, a relaunch and a resume; the surface checksum holds it (AC-3, fake)
- [ ] The bypass scan passes the engine's own roots, and refuses a fourteenth root in the working copy's config and any root in the user config, in the words of a bypass hit (AC-5)
- [ ] A rewritten `commondir` or `gitdir` in any worktree's admin dir makes the engine's next git call a gitdir checksum mismatch (AC-4, fake)
- [ ] `harness/claude.yml`'s exec render, rule files and census golden are byte-identical to `main` (BR-22)

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-3 | test-case | `tools/adlc/tests/test_req726_render.py::test_a_repo_that_cannot_take_the_roots_keeps_the_commit_exits` | yes |
| BR-4 | test-case | `tools/adlc/tests/test_req726_render.py::test_the_working_copy_config_names_the_commit_roots` | no |
| BR-5 | test-case | `tools/adlc/tests/test_req726_render.py::test_no_never_writable_path_is_a_root` | no |
| BR-6 | test-case | `tools/adlc/tests/test_req726_render.py::test_a_rewritten_pointer_stops_the_engine` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_req726_render.py::test_the_rule_file_allows_the_runner_and_the_exits_only` | no |
| BR-9 | test-case | `tools/adlc/tests/test_req726_render.py::test_commit_commands_leave_the_list_only_with_the_roots` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_req726_render.py::test_sandboxed_omissions_are_declared_by_rule` | yes |
| BR-22 | test-case | `tools/adlc/tests/test_req726_render.py::test_claude_renders_as_before` | yes |
| BR-23 | test-case | `tools/adlc/tests/test_req726_render.py::test_every_forbidden_rule_survives` | no |
| AC-2 | test-case | `tools/adlc/tests/test_req726_render.py::test_no_declaration_keeps_the_commit_exits` | no |
| AC-3 | test-case | `tools/adlc/tests/test_req726_render.py::test_roots_follow_every_launch_and_working_copy` | no |
| AC-6 | test-case | `tools/adlc/tests/test_req726_render.py::test_the_rule_file_allows_the_runner_and_the_exits_only` | no |
| AC-8 | test-case | `tools/adlc/tests/test_req726_render.py::test_an_undeclared_drop_still_refuses` | yes |
| AC-16 | test-case | `tools/adlc/tests/test_req726_render.py::test_every_forbidden_rule_survives` | no |

## Technical Notes

- `render_exec_files` (`harness_render.py:1431–1495`), routine loop (`:381–400`), `exec_undeclared` (`:1510–1515`), `_judge_render` (`sprint_exec.py:842–873`), `_owned_values` and `bypass_scan` (`exec_surfaces.py:935–942`, `1122–1154`), `gitdir_digest` (`exec_safety.py:253–294`).
- The roots are absolute real paths. Resolve them with `git rev-parse --git-dir --git-common-dir` under the toolbox's pinned environment, then `os.path.realpath`; refuse a path holding a newline or a `"`.
- No committed golden exists for the exec rule file; AC-6's "golden" is the test's expected allow set.
- `test_exec_docs.py:301–309` asserts allows for `npx`, `npm run`, `find`, `awk`, `git rebase`, `git fetch`, `gh api`; those pins become "has no allow, runs in the sandbox".
- REQ-721's reader is the one the bypass scan uses; read the roots with it, not a second parser.
- Lessons: LESSON-887, LESSON-845, LESSON-910 (a guard resolves like the action).

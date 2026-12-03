---
id: TASK-321
title: "Adapter schema and render: fail records, env-prefix producer, Copilot never_restore, printed ToolkitRoot read allow"
status: complete
parent: REQ-732
created: 2026-12-03
updated: 2026-12-03
dependencies: []
repo: adlc-toolkit
---

## Description

Implement ADR-7, ADR-8 and ADR-9 of `architecture.md`.

**Records.** A `deny_under_allow` record may now read `fail`, and the fidelity check compares both `pass` and `fail` records against the result file. `env-prefix` maps to the `env-prefix-under-deny` sub-result.

**Restore entries.** Copilot's `never_restore` gains `[git, push]`, `[git, branch]` and `[git, -C]`.

**Read allow.** A new optional `capabilities.printed_read_roots: [toolkit]` puts exactly one `read(<ToolkitRoot>/**)` allow on the printed Copilot line. The live print uses the resolved path, and the golden uses `<toolkit root>`.

This task does **not** change any record's `result`; TASK-323 fills them from the committed probe result.

## Files to Create/Modify

- `tools/adlc/harness_adapter.py`
  - The `result` enum gains `fail`.
  - `_CAP_KEYS` gains `printed_read_roots`, validated as follows:
    - it is a list of enum `toolkit`;
    - it needs `schema_version >= 2` and `paths.permissions.mode: printed`;
    - anything else is a loud `AdapterError`.
- `tools/adlc/harness_render.py`
  - `_PROBE_VARIANT` gains `env-prefix`.
  - `fidelity()` checks `pass` and `fail` probe records.
  - `render_permissions` passes `extras["read_roots"]`.
  - `printed_text(..., read_root=None)`.
  - `format_copilot_flags` emits the read allow(s) first.
  - `extra_goldens` passes `read_root="<toolkit root>"`.
  - No branch on a harness name; `restore_ok`, `restores` and `_never_restore_argv` are unchanged.
- `tools/adlc/harness_cli.py`: the printed path passes the resolved ToolkitRoot. This is the default when `read_root` is None, so it may need no change; confirm.
- `harness/copilot.yml`
  - `never_restore` gains the three argv entries.
  - Add `printed_read_roots: [toolkit]`.
  - Leave the records and header for TASK-323.
- `harness/copilot/rendered/printed-permissions.txt`: regenerated with `adlc harness render --write-goldens`. Only the one read flag is added.
- `tools/adlc/tests/test_harness_adapters.py`
  - The `flags()`/`inner()` helpers learn the read entry.
  - `test_goldens_read_the_result_a_real_render_reads` asserts that `git push`, `git branch` and every `git -C` stay omitted after a `prefix` pass (AC-10).
  - New tests for AC-11 and the `fail`-record check (AC-9's test half).
- `tools/adlc/tests/test_harness_framework.py` or a new `tools/adlc/tests/test_harness_copilot_render.py`:
  - loader tests for `printed_read_roots`: accepted on copilot, refused on a non-printed adapter, refused for an unknown root;
  - loader acceptance of `fail`.

## Acceptance Criteria

- [ ] AC-9 (test half):
  - A synthetic adapter whose record says `fail` with no matching `ask-tier-deny` sub-result makes `fidelity()` report a failure.
  - The same holds for `pass`.
  - `unverified` is still skipped.
- [ ] AC-10:
  - With Copilot's records set to `prefix: pass` (a synthetic result file whose `deny-under-allow` reads `pass` with basis `allow-necessary`), the Copilot render still omits `git push`, `git branch` and every `git -C` entry, and `allowlist-fidelity` still reports them.
  - The Claude, Codex, Cursor and Antigravity goldens are byte-unchanged (`git diff --stat harness/` names only copilot files).
- [ ] AC-11:
  - `adlc harness render --harness copilot` prints exactly one `--allow-tool 'read(<path>/**)'`, where `<path>` is `ha.toolkit_dir()`.
  - The committed golden carries `read(<toolkit root>/**)` and no home path.
  - The line has no `write`, no `--add-dir` and no unscoped `read`.
  - Its `shell(` flags equal the pre-change golden's.
  - `adlc harness render --check`, `render-parity` and `allowlist-fidelity` pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-10 | test-case | `tools/adlc/tests/test_harness_adapters.py::test_goldens_read_the_result_a_real_render_reads` | no |
| BR-11 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_printed_line_has_one_toolkit_read_allow` | no |
| BR-12 | test-case | `tools/lint-skills/check.sh` (`render-parity`, `allowlist-fidelity`) | yes |
| AC-9 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_fail_and_pass_records_need_a_matching_sub_result` | yes |
| AC-10 | test-case | `tools/adlc/tests/test_harness_adapters.py::test_goldens_read_the_result_a_real_render_reads` | no |
| AC-11 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_printed_line_has_one_toolkit_read_allow` | no |

## Technical Notes

**Read-flag spelling.** The flag is `--allow-tool 'read(<root>/**)'`, quoted with `shlex.quote` like the others. `copilot help permissions` (1.0.119) documents `read(path?)` with `**` globs, and "Paths match the same way as write(path?)".

**Placeholder.** `<toolkit root>` follows `<skills root>`'s precedent in `extra_goldens`.

**Fidelity scope.** `fidelity()` keeps calling `probe_record_problem` without a scope. Equality only is the existing contract there; the basis gate stays on `restore_ok`.

**Other adapters.** Check that no other adapter carries a `fail` or `pass` `env-prefix` record, so their goldens and lints do not move. Codex and antigravity keep `env-prefix: unverified`.

**`exec_verify.py`.** Read it to confirm nothing there treats a `fail` record or the new key as an error for copilot. Copilot declares `exec: flags: unverified`.

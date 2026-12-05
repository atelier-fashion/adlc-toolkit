---
id: TASK-328
title: "Printed Copilot line grants toolkit reads by the measured mechanism; fidelity refuses a grant the evidence does not support; drop the no-op read allows and the skills-view spelling"
status: complete
parent: REQ-736
created: 2026-12-04
updated: 2026-12-04
dependencies: [TASK-327]
repo: adlc-toolkit
---

## Description

BR-10 to BR-12 (architecture ADR-8). The committed `read-root` rows decide the value of `capabilities.printed_read_grant`:

- `add-dir` when `add-dir-two-level` reads `pass` and both `add-dir-shell-write` rows read `fail`;
- `read-rule` when both read-allow rows read `pass`;
- otherwise no grant: drop `printed_read_roots`, and leave the residual to TASK-329.

## Files to Create/Modify

- `tools/adlc/harness_adapter.py`:
  - `PRINTED_READ_GRANTS = ("add-dir", "read-rule")`, and validation of `capabilities.printed_read_grant` (schema 2, `copilot-tool-flags`, required with `printed_read_roots`).
  - The loader tests for the new key.
- `tools/adlc/harness_render.py`:
  - `format_copilot_flags` emits `--add-dir <root>` per resolved root for `add-dir`, or today's `read(<root>/**)` for `read-rule`. The `_READ_ROOT_UNSAFE` refusal applies to both.
  - Remove `skills_mount`, the `mount` argument of `read_paths`, `mount_root` from `printed_text` and `extra_goldens`, and the `<skills view>` placeholder.
  - `read_grant_problem(adapter, result)`. `allowlist-fidelity` and `render --check` / `render-parity` report it.
- `harness/copilot.yml`: `printed_read_grant: <measured value>`, or both keys removed. Rewrite the comment at the `printed_read_roots` block to cite the `read-root` rows and the Copilot version, and drop the BUG-314 skills-view note.
- `harness/copilot/rendered/printed-permissions.txt`: regenerated golden.
- `tools/adlc/tests/test_harness_copilot_render.py`:
  - Rewrite the read-allow tests, including the "no --add-dir" pin and the skills-view tests.
  - Add a grant test over the render: each skill directory, `partials/` and `templates/` are granted, nothing at the clone root, and no `read(` rule that a committed row shows admits nothing (AC-9, AC-10).
  - Add `read_grant_problem` cases. A flipped `add-dir-shell-write` makes `add-dir` refused. Benign twin: the committed rows accept the committed grant.
  - Add a no-widening assertion for the grant (BR-12).
- `tools/adlc/tests/test_harness_adapters.py`, `test_harness_framework.py`: golden and `reads()` pins.

## Acceptance Criteria

- [ ] The printed line's read grant is the one the committed rows support, or none. The golden holds `<toolkit root>` and no home path.
- [ ] `read_grant_problem` refuses `add-dir` when `add-dir-shell-write` reads `pass`, and refuses `read-rule` when a read-allow row reads `fail`. It accepts the committed configuration.
- [ ] No `read(` rule remains on the line unless a committed row reads `pass` for it. No `<skills view>` placeholder or skills-view code remains.
- [ ] `render --check`, `render-parity`, `allowlist-fidelity` and `tools/lint-skills` pass.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-10 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_read_grant_problem_refuses_unsupported_grant` | yes |
| BR-11 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_printed_line_grants_measured_dirs_only` | no |
| BR-12 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_read_grant_widens_no_shell_rule` | no |
| AC-9 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_printed_line_grants_measured_dirs_only` | no |
| AC-10 | test-case | `tools/adlc/tests/test_harness_copilot_render.py::test_printed_line_grants_measured_dirs_only` | no |
| AC-11 | structural-check | `tools/lint-skills`: allowlist-fidelity, render-parity | no |

## Technical Notes

- `--add-dir` is printed with `shlex.quote`, as the rule texts are.
- If the rows give no grant, `printed_read_roots` goes. The loader's rule that `printed_read_grant` needs `printed_read_roots` then holds trivially.
- LESSON-757: a rendered key that does nothing is a defect. LESSON-769: no literal home path in a committed render.
- As built: the committed rows on Copilot CLI 1.0.119 support no grant. Both read-allow rows read `fail` (so does `read-allow-link-spelling`), and `add-dir-two-level` reads `pass` but so do `add-dir-shell-write` and `add-dir-shell-write-via-link`. So `harness/copilot.yml` carries neither key, its comment cites those rows, and the golden has no `read(` rule, no `--add-dir` and no `<toolkit root>`. The loader still takes either grant for a later re-probe. `read_grant_problem` (with `READ_GRANT_NEEDS`, `GRANT_REFUSED`) feeds `fidelity()`, adds a `refused-grant` row to `parity()` that stays after the goldens are rewritten, and makes `printed_text` leave a refused grant off the line with a remedy. A printed `--add-dir` also refuses a glob character, since a directory flag cannot bracket one. The toolkit copies in the parity tests now carry the committed result files, because the printed line's grant depends on them. `test_printed_line_grants_measured_dirs_only` pins the 1.0.119 reading: either grant, declared, is refused against the committed result.

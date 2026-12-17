---
id: TASK-400
title: "task_lint.py lint: the mechanical task checks, the frontmatter reader and the Shared Contracts parser"
status: complete
parent: REQ-746
created: 2026-12-16
updated: 2026-12-16
repo: adlc-toolkit
dependencies: []
contracts: [lint-verdict, finding-line-kind, lint-cli, contract-kind, contracts-key, contracts-heading]
tier: 0
---

## Description

Create `tools/adlc/task_lint.py` with the `lint` verb, exactly as architecture.md
"`tools/adlc/task_lint.py`" describes: inputs from `--spec`, frontmatter read with
`lessons.read_frontmatter` and then refused line by line where that reader would skip or
misread a line, every check in the severity table, the Shared Contracts parser, and the
output and exit-code contract (0, 1, 2).

## Files to Create/Modify

- `tools/adlc/task_lint.py` — new module: `main(argv)`, the `lint` verb, the Shared Contracts parser (shared with TASK-401's `tier-check`)
- `tools/adlc/tests/test_task_lint.py` — fixture REQs built in `tmp_path`

## Acceptance Criteria

- [ ] A task set with a cycle, an unknown dependency, an uncovered BR and (cross-repo) a task with no `repo:` exits 1 and names all four, the BR as a WARNING.
- [ ] A clean task set exits 0 with `task-lint: pass`; the template-style comment lines in frontmatter do not block.
- [ ] A block-style `dependencies:` list, a repeated key and a non-key line each block, naming file and line.
- [ ] A missing tasks directory or a spec path that does not exist exits 2 with `task-lint: error — …`.
- [ ] A legacy set (no Shared Contracts section, no `contracts:` keys) warns and exits 0; a task citing a contract with no section blocks.
- [ ] A fixture with a shared severity scale, cited by both tasks, has no contract warning; an uncited producer warns.
- [ ] Tests pass under targeted mode.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_task_lint.py::test_clean_set_passes` | yes |
| BR-1 | test-case | `tools/adlc/tests/test_task_lint.py::test_ac1_four_defects_named` | no |
| BR-4 | test-case | `tools/adlc/tests/test_task_lint.py::test_unparseable_lines_block` | no |
| BR-4 | test-case | `tools/adlc/tests/test_task_lint.py::test_template_comment_lines_do_not_block` | yes |
| BR-5 | test-case | `tools/adlc/tests/test_task_lint.py::test_legacy_set_warns_only` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_task_lint.py::test_unknown_contract_blocks` | no |
| BR-6 | test-case | `tools/adlc/tests/test_task_lint.py::test_absent_contracts_list_is_none` | yes |
| AC-1 | test-case | `tools/adlc/tests/test_task_lint.py::test_ac1_four_defects_named` | no |
| AC-2 | test-case | `tools/adlc/tests/test_task_lint.py::test_clean_set_passes` | yes |
| AC-4 | test-case | `tools/adlc/tests/test_task_lint.py::test_shared_severity_scale_cited` | yes |
| AC-6 | test-case | `tools/adlc/tests/test_task_lint.py::test_fixed_mechanical_defects_pass` | no |
| AC-8 | test-case | `tools/adlc/tests/test_task_lint.py::test_error_and_legacy_exits` | yes |

## Technical Notes

- Stdlib only. Import `lessons` and `harness_yaml` from the module's own directory
  (`sys.path.insert(0, HERE)`), as `test_baseline.py` does.
- Build fixture frontmatter the way `/architect` writes it, and read it through
  `lessons.read_frontmatter` in the test too (LESSON-963).
- Anchor every section and table match at line start (LESSON-404): a `## Shared Contracts`
  inside a code fence or a prose mention is not the section.
- Keep the Shared Contracts parser a plain function (`parse_contracts(text)` →
  `(contracts, problems, none_line)`), which TASK-401 imports.

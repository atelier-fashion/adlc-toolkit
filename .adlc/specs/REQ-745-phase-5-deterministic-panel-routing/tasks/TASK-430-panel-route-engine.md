---
id: TASK-430
title: "panel_route.py: the router, its rules, the verify.panel record, check and replay"
status: complete
parent: REQ-745
created: 2026-12-17
updated: 2026-12-17
dependencies: []
repo: adlc-toolkit
---

## Description

Write the standard-library engine that classifies the diff and decides the Phase-5 dispatch
set, writes `verify.panel`, re-routes after a fix, checks the final diff, renders the PR
section and replays recorded panel runs (architecture.md "The engine").

## Files to Create/Modify

- `tools/adlc/panel_route.py` — new: verbs `route`, `reroute`, `record-all`, `check`, `pr-section`, `replay`
- `tools/adlc/tests/test_panel_route.py` — new: fixture git repos per rule, benign and must-fire cases
- `tools/delegate/run_outcome.py` — `record-verify` keeps an existing `verify.panel`

## Acceptance Criteria

- [ ] Each rule skips on its benign fixture and dispatches on each must-fire neighbour
- [ ] An unclassified extension, a `.adlc/config.yml` edit or a `.gitattributes` edit dispatches all six
- [ ] reflector and correctness-reviewer are dispatched on every route
- [ ] A branch that edits `tools/adlc/panel_route.py` to skip everything still gets the base revision's route; a base with no router dispatches everyone
- [ ] Config `proceed.panel.dispatch` narrows; any other key is refused with a line naming it
- [ ] `verify.panel` holds one entry per member per repo; `record-verify` does not drop it
- [ ] `reroute` turns a skip into a dispatch when the diff now routes to it, never the reverse; `check` exits 1 naming the entry
- [ ] `replay` lists a fixture's upheld finding raised only by a skipped reviewer and exits 1; prints per-rule fire counts and unexercised rules

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-1 | test-case | `tools/adlc/tests/test_panel_route.py::test_route_is_code_only` | no |
| BR-2 | test-case | `tools/adlc/tests/test_panel_route.py::test_reflector_and_correctness_always` | no |
| BR-3 | test-case | `tools/adlc/tests/test_panel_route.py::test_unclassified_dispatches_all` | no |
| BR-4 | test-case | `tools/adlc/tests/test_panel_route.py::test_security_prose_only` | yes |
| BR-5 | test-case | `tools/adlc/tests/test_panel_route.py::test_tests_no_testable_source` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_panel_route.py::test_architecture_single_component` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_panel_route.py::test_quality_generated_only` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_panel_route.py::test_record_entries_per_repo` | no |
| BR-9 | test-case | `tools/adlc/tests/test_panel_route.py::test_branch_router_edit_ignored` | yes |
| BR-12 | test-case | `tools/adlc/tests/test_panel_route.py::test_config_only_narrows` | yes |
| BR-13 | test-case | `tools/adlc/tests/test_panel_route.py::test_replay_lists_lost_finding` | yes |
| BR-14 | test-case | `tools/adlc/tests/test_panel_route.py::test_candidate_dispatches` | no |
| AC-1 | test-case | `tools/adlc/tests/test_panel_route.py::test_docs_only_benign_path` | yes |
| AC-2 | test-case | `tools/adlc/tests/test_panel_route.py::test_skill_fence_edit_dispatches_security` | no |
| AC-3 | test-case | `tools/adlc/tests/test_panel_route.py::test_py_and_test_dispatch_test_auditor` | no |
| AC-4 | test-case | `tools/adlc/tests/test_panel_route.py::test_unclassified_dispatches_all` | no |
| AC-5 | test-case | `tools/adlc/tests/test_panel_route.py::test_branch_router_edit_ignored` | no |
| AC-8 | test-case | `tools/adlc/tests/test_panel_route.py::test_reflector_and_correctness_always` | no |
| AC-9 | test-case | `tools/adlc/tests/test_panel_route.py::test_architecture_single_component` | yes |
| AC-10 | test-case | `tools/adlc/tests/test_panel_route.py::test_quality_generated_only` | yes |
| AC-12 | test-case | `tools/adlc/tests/test_panel_route.py::test_config_only_narrows` | yes |
| AC-15 | test-case | `tools/adlc/tests/test_panel_route.py::test_harness_markdown_dispatches_security` | no |
| AC-16 | test-case | `tools/adlc/tests/test_panel_route.py::test_markdown_named_by_test` | no |
| AC-17 | test-case | `tools/adlc/tests/test_panel_route.py::test_project_inputs_read_at_base` | no |
| AC-18 | test-case | `tools/adlc/tests/test_panel_route.py::test_reroute_and_check` | yes |
| AC-19 | test-case | `tools/adlc/tests/test_panel_route.py::test_record_entries_per_repo` | no |
| AC-20 | test-case | `tools/adlc/tests/test_panel_route.py::test_candidate_dispatches` | no |

## Technical Notes

Standard library only; run as `python3 -E`. Load `harness_yaml` and `lane_check` by path from
the installed copy's directory (never `sys.path`). Every git call uses `-C <root>` with a
list argv, never a shell. Fail toward dispatch (ADR-4). The base-ref hop is one level.

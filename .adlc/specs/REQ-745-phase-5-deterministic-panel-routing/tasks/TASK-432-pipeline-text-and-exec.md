---
id: TASK-432
title: "The route in /proceed Phase 5 and 6, subagent mode, and exec delivery"
status: complete
parent: REQ-745
created: 2026-12-17
updated: 2026-12-17
dependencies: [TASK-430]
repo: adlc-toolkit
---

## Description

Add the read-and-follow companion `proceed/phases-panel-route.md` with the route, reroute,
subagent and Phase-6 fences, point Phase 5 and Phase 6 at it, document `verify.panel`, and
deliver the companion to exec runs.

## Files to Create/Modify

- `proceed/phases-panel-route.md` — new companion
- `proceed/SKILL.md` — Phase 5 pointer; Step A, Step D and subagent mode dispatch the routed reviewers (Phase 5 lines only)
- `proceed/phases-6-8-ship.md` — Phase 6 runs `check` with the binding checks; Verify section carries `pr-section`
- `proceed/phases-state.md` — `verify.panel` documented
- `agents/pipeline-runner.md` — subagent mode routes with `--inline`
- `tools/adlc/exec_prompt.py` — `PIPELINE_SOURCES` gains the companion
- `tools/adlc/fence_census.py` — placeholders and the engine's reach
- `harness/*/exec-fence-census.json` — regenerated goldens
- `tools/adlc/tests/test_req745_panel_route_text.py` — new: text and delivery pins

## Acceptance Criteria

- [ ] `tools/lint-skills` passes, `proceed/SKILL.md` stays within its line budget
- [ ] `python3 tools/adlc/fence_census.py --check` passes with the new fences routed
- [ ] The lite lane, cross-family and arbiter text are unchanged (BR-11)
- [ ] Phase 6 names the route check beside the other binding checks and the Verify section carries the rendered skips

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-8 | test-case | `tools/adlc/tests/test_req745_panel_route_text.py::test_pr_section_in_phase6` | no |
| BR-10 | test-case | `tools/adlc/tests/test_req745_panel_route_text.py::test_reroute_after_every_fix_pass` | no |
| BR-11 | test-case | `tools/adlc/tests/test_req745_panel_route_text.py::test_lite_cross_family_arbiter_untouched` | yes |
| AC-6 | test-case | `tools/adlc/tests/test_req745_panel_route_text.py::test_reroute_after_every_fix_pass` | no |
| AC-11 | test-case | `tools/adlc/tests/test_req745_panel_route_text.py::test_pr_section_in_phase6` | no |
| AC-14 | test-case | `tools/adlc/tests/test_req745_panel_route_text.py::test_lite_cross_family_arbiter_untouched` | yes |

## Technical Notes

Keep edits in Phase 5/6 text only (REQ-746 edits Phases 2 and 4 of the same file). Every fence
uses the canonical root line and runs the engine as `command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/panel_route.py"`.

---
id: TASK-422
title: "Exec engine: deliver the companion, --no-fetch on a sandboxing harness, fence census"
status: complete
parent: REQ-747
created: 2026-12-16
updated: 2026-12-16
dependencies: [TASK-421]
repo: adlc-toolkit
tier: 2
---

## Description

An exec run reads the pipeline text `exec_prompt.py` delivers. Add the companion to it,
rewrite the check fence to `--no-fetch` with `ENGINE_FETCH_NOTE` on a sandboxing harness
(BR-11), and register the engine with the fence census.

## Files to Create/Modify

- `tools/adlc/exec_prompt.py` — `PIPELINE_SOURCES` gains `proceed/phases-base-check.md`; `SANDBOX_PAIRS` gains its pair
- `tools/adlc/fence_census.py` — the engine as a toolkit executable, as `test_baseline.py` is
- `harness/claude/exec-fence-census.json` — regenerated with `--write`
- `harness/codex/exec-fence-census.json` — regenerated with `--write`
- `harness/copilot/exec-fence-census.json` — regenerated with `--write`
- `harness/antigravity/exec-fence-census.json` — regenerated with `--write`
- `tools/adlc/tests/test_req747_base_check_exec.py` — new: the companion is delivered; the sandbox rewrite applies once and adds `--no-fetch`; it is absent on a non-sandboxing harness

## Acceptance Criteria

- [ ] `python3 tools/adlc/fence_census.py --check` passes
- [ ] The new test passes, and the existing `test_exec_*` and `test_req726_*` tests still pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-11 | test-case | `tools/adlc/tests/test_req747_base_check_exec.py::test_sandbox_rewrite_adds_no_fetch` | no |
| BR-11 | test-case | `tools/adlc/tests/test_req747_base_check_exec.py::test_plain_harness_keeps_fetch` | yes |
| AC-6 | test-case | `tools/adlc/tests/test_req747_base_check_exec.py::test_companion_delivered` | no |

## Technical Notes

- `SANDBOX_PAIRS` `old` strings must occur exactly once in the delivered text.
- Lesson: LESSON-718 (gates run from ToolkitRoot).

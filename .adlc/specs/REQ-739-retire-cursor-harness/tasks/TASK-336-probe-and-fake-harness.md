---
id: TASK-336
title: "Probe tool and fake harness drop Cursor; probe refuses it through Deps"
status: complete
parent: REQ-739
created: 2026-12-08
updated: 2026-12-08
dependencies: [TASK-335]
repo: adlc-toolkit
---

## Description

Remove the `cursor` HarnessProfile and every probe branch only it used (the hook-reported
transcript path, the payload recorder, its render and hook-config branches). Remove the
fake harness's Cursor behaviour. `adlc harness probe cursor` refuses with the RETIRED text,
handed in through `Deps` (ADR-2).

## Files to Create/Modify

- `tools/adlc/harness_probe.py` — `NAMES`, the cursor `Profile`, `CONFIG_ROOTS`, the cursor branches of `render_rule`, `hook_context_output`, `hook_config`, the payload recorder and `_collect_payloads`, the `hook-reported` discovery branch; `Deps.retired`; refusal in `main()` before `PROFILES`
- `tools/adlc/harness.py` — `probe_deps()` passes `RETIRED` as name → message
- `tools/adlc/tests/fake_harness/fake_harness_impl.py` — drop the cursor entries and branches; keep the shared `--trust` and transcript behaviour for copilot/claude
- `tools/adlc/tests/probe_helpers.py` — drop cursor from `BINARY`
- `tools/adlc/tests/test_harness_probe_e2e.py`, `test_harness_probe_fake.py`, `test_harness_probe_sandbox.py`, `test_harness_probe_unit.py`, `test_harness_probe_records.py` — drop Cursor cases; rewrite shared ones (redaction, flag-mechanism implicit launch) onto a remaining harness
- `tools/adlc/tests/test_harness_retired.py` — add the probe case to the same-text assertion

## Acceptance Criteria

- [x] `adlc harness probe cursor` exits non-zero with the RETIRED text, identical to the four CLI verbs'
- [x] `adlc harness probe nosuch` keeps its unknown-harness message; `--list` and a remaining harness's dry run are unchanged
- [x] No probe or fake-harness test that covered shared behaviour was deleted without a replacement
- [x] The probe and fake-harness tests pass

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-3 | test-case | `tools/adlc/tests/test_harness_retired.py::test_every_cli_verb_refuses_with_the_one_entry` (probe arm) | no |
| BR-6 | test-case | `tools/adlc/tests/test_harness_probe_unit.py`, `test_harness_probe_e2e.py` | yes |
| AC-2 | test-case | `tools/adlc/tests/test_harness_retired.py::test_every_cli_verb_refuses_with_the_one_entry` | no |

## Technical Notes

`harness_probe.py` imports nothing from the toolkit (REQ-664 AC-14); keep it that way.
Default `Deps.retired` to an empty mapping so existing `Deps(...)` constructions still work.
After `else: # cursor` goes, `elif h == "antigravity"` becomes the final branch; check no
other harness falls through to it.

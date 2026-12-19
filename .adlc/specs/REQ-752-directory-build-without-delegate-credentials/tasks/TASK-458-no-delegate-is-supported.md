---
id: TASK-458
title: "Make an install without the delegate files a supported state on main"
status: complete
parent: REQ-752
created: 2026-12-18
updated: 2026-12-18
dependencies: []
contracts: [delegate-only-files, delegation-absent-line]
---

## Description

On main, make every shipped consumer of the delegate-only files treat their absence as "delegation is not part of this install" (ADR-2), and confirm every delegate-reaching skill and workflow completes through its fallback.

## Files to Create/Modify

- `tools/adlc/checks.py` — doctor's delegate check: missing `_common.py` or `requirements.txt` → one info line, no failure
- `tools/adlc/exec_safety.py` — `INSTALL_FILES`: delegate entries optional when absent
- `tools/adlc/tests/test_checks.py` — case: delegate files removed → info, exit unaffected
- `tools/adlc/tests/test_exec_safety.py` — case: install manifest without delegate files
- `partials/tests/cross-family-review.test.sh` — case: no adlc-read → recorded `skipped`
- `analyze/SKILL.md` — add a fallback to any delegated step that lacks one (audit result)
- `wrapup/SKILL.md` — same
- `harness/claude/exec-fence-census.json` — regenerate if a skill fence changes

## Acceptance Criteria

- [x] `adlc doctor` on a tree without the delegate files exits as it does today and prints one info line about delegation
- [x] The exec engine launches with the delegate files absent
- [x] With `delegate.enabled: true` and no `adlc-read`, `/spec`, `/analyze`, `/proceed` Phase 5, `/wrapup` and the `/sprint` workflow's delegated steps take their fallback; telemetry records `unavailable`; nothing reads a key
- [x] With the delegate files present and delegation enabled (symlink route), behavior and the delegate test suites are unchanged

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-2 | test-case | `partials/tests/cross-family-review.test.sh` | yes |
| BR-3 | test-case | `partials/tests/delegate-gate.test.sh` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_checks.py::test_doctor_without_delegate_files` | yes |
| AC-2 | test-case | `tools/adlc/tests/test_exec_safety.py::test_install_manifest_without_delegate` | yes |
| AC-3 | test-case | `tools/delegate/tests` | yes |

## Technical Notes

The gate already returns 2 (`no-binary`) without the CLI, and the gate may veto but never grant (LESSON-008), so no gate change is expected. Write the audit of every delegated step (file, step, fallback present or added) into the commit message or the REQ's notes.

## Implementation Notes

- `tools/adlc/checks.py`: `check_delegate_gate` SKIPs with `DELEGATION_ABSENT` ("delegation is not part of this install", the `delegation-absent-line` contract) when `tools/delegate/{adlc-read,_common.py,requirements.txt}` are missing and the gate returns 1 or 2, whatever the config says; it never reads the config there. A reachable gate (a doubled install) still PASSes. `check_pyyaml`'s venv fix names the requirement instead of `-r` of a missing requirements file.
- `tools/adlc/exec_safety.py`: `DELEGATE_INSTALL_FILES` names the two delegate-only entries of `INSTALL_FILES`. The manifest already covered only files present; the test now pins it, and a delegate file planted mid-run is a new install file.
- `tools/adlc/fence_census.py` (named by TASK-457's technical note): the real launch blocker. Without `adlc-read`, the census read `tools/delegate/adlc-read` and `_common.py` as unreadable, so `proceed/SKILL.md#2`, `proceed/phases-cross-family.md#1` and `#2`, and `wrapup/SKILL.md#4` were unrouted and `exec_prompt` refused to build the pipeline prompt. `OPTIONAL_EXECUTABLES` marks `$ADLC_READ_BIN` as one an install may leave out: an absent entry point reaches nothing; a present entry point with a missing module is still unreadable (fail closed). The goldens on main are unchanged by this (the files are present there).
- Audit of every delegated step (BR-2), all with a fallback already, so no skill text changed and no census golden was regenerated:

  | skill | step | delegate | fallback |
  |---|---|---|---|
  | /spec | Step 1.5 intake source read (`spec/references/intake-source-read.md`) | adlc-read | Fallback source-read |
  | /spec | Step 1.6 body read (`spec/references/retrieval-body-read.md`) | adlc-read | Fallback body-read |
  | /analyze | Step 1.5 shape summary | adlc-read | Fallback path (gate fails) |
  | /analyze | candidate pre-pass | adlc-read | Fallback path (gate fails) |
  | /proceed | Phase 5 pre-pass (`proceed/SKILL.md`) | adlc-read | Fallback (gate failed) |
  | /proceed | Phase 5 cross-family review (`partials/cross-family-review.sh`) | adlc-read | records `skipped no-binary` |
  | /wrapup | Step 4 lesson drafting | extract-chat, adlc-read | Fallback drafting |
  | /sprint workflow | `agents/delegate-pre-pass.md`, `cross-family-reviewer` | adlc-read | degraded empty-candidates object; `skipped no-binary` |

  No skill calls `adlc-write`. `extract-chat` runs only inside /wrapup's gate-pass branch, which a failed extraction leaves for Fallback drafting.
- Telemetry on an install without the delegate files records `gate=fail`, `mode=fallback`, `reason=no-binary`: the gate's unavailable code, neither a failure nor a ghost skip (`partials/tests/delegate-gate.test.sh` case (o)).

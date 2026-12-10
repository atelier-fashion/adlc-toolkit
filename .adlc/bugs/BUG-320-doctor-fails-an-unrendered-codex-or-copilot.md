---
id: BUG-320
title: "adlc doctor FAILs render-currency for Codex or Copilot on a machine that never rendered them"
status: resolved
severity: medium
created: 2026-12-10
updated: 2026-12-10
component: "adlc/doctor"
domain: "adlc"
stack: ["python"]
concerns: ["developer-experience", "correctness"]
tags: [doctor, render-currency, nothing-rendered, codex, copilot, plugin-install, schema-version, release-gate]
introduced_by: [REQ-658]
attribution: derived
---

## Description

On a machine where the `codex` or `copilot` CLI is on `PATH` but the toolkit has never rendered anything for that harness, `adlc doctor` reports `render-currency:codex` and `render-currency:copilot` as FAIL: `agents: 21 copies stale or missing`. A fresh plugin install by anyone who also has Codex or Copilot installed fails the doctor out of the box, though nothing is wrong: they never asked for those adapters.

The 6.0.0 release gate `tools/adlc/tests/e2e/plugin-sandbox.sh` found it. Its `doctor_plugin_route`, `doctor_in_project` and `doctor_symlink_route` checks each require a doctor run with no FAIL in a fresh sandbox `HOME`, and the operator's machine has both CLIs on `PATH`.

## Reproduction Steps

1. A machine with `codex` and `copilot` on `PATH`.
2. A fresh `HOME` with the plugin installed, or `install.sh` on the symlink route, and no `adlc harness install --harness codex|copilot`.
3. `adlc doctor`.

## Expected Behavior

`render-currency:codex` and `render-currency:copilot` SKIP with `nothing rendered for <name> (adlc harness install --harness <name>)`, as `render-currency:antigravity` does for an unrendered `agy`.

## Actual Behavior

Both FAIL, each naming 21 agent copies stale or missing, and the doctor's verdict is FAILED.

## Environment

- Platform: macOS (darwin arm64)
- Version: toolkit at `c304f23` (main, 5.4.0 plus unreleased); Codex CLI and Copilot CLI on `PATH`

## Root Cause

Prior lessons consulted:
- LESSON-889 — A script that restores a file when it exits hides what the tool under test wrote to it: compare before you restore
- LESSON-737 — `git status` and `git diff` refresh the index, so a check that promises to write nothing must run git with --no-optional-locks
- LESSON-944 — Before reading a negative result as precedence or shadowing, prove the layer under test loaded
- LESSON-756 — A framework proven on one adapter has only proven that adapter's branches — audit what the second one reaches first, because those paths have never run
- LESSON-938 — Measure both sides of a permission grant before shipping it

LESSON-756 describes this failure from the other side: ADR-10's SKIP was proven on the one adapter it was written for, and the adapters it fenced out were never run through it on a machine that had not rendered them.

`harness_doctor.skip_reason` SKIPs an adapter whose binary is absent, or whose `nothing_rendered` answers yes. `nothing_rendered` (`tools/adlc/harness_doctor.py:49-64`) answers yes only at `schema_version` 4 and later: "Earlier adapters never answer yes." That is REQ-658 ADR-10, written for `agy`, which is installed on machines that never asked for the adapter. It kept older adapters' behaviour, which REQ-655 and REQ-656 tests pinned.

Codex is at schema 3 and Copilot at schema 2, so an unrendered Codex or Copilot never SKIPs. With the binary present, `render_currency` goes on to `agents_currency`, which finds every rendered agent copy missing and FAILs. ADR-10's reason, that an installed harness nobody rendered for is not a defect, holds for Codex and Copilot as much as for `agy`. The schema gate kept the old answer for adapters it applies to equally.

The fix keeps ADR-10's other half: one user-level file left counts as rendered, so a deleted file among rendered ones still FAILs.

## Resolution

`nothing_rendered` no longer reads `schema_version`: an adapter with its binary present and none of its user-level files on disk SKIPs `render-currency` and its `doctor_rows` at every schema, with the existing `nothing rendered for <name> (adlc harness install --harness <name>)` reason. One file left still counts as rendered, so a deleted copy among rendered ones FAILs as before.

One guard is new. An adapter whose render writes no user-level file at all would have answered "nothing rendered" forever, and its checks would never run. Claude Code is that adapter: its agents and skills are mounts. `nothing_rendered` now answers yes only when the adapter has at least one user-level path to look for. Claude Code (and the `viafix` fixture) keep being checked exactly as before.

ADR-10 in REQ-658's architecture carries an amendment note, the tools README states the rule at every schema, and the CHANGELOG has a Fixed entry.

## Regression Test

Regression tests are off for this project (no `.adlc/config.yml`). A test was still written first and run against the unfixed tree:

- Test: `tools/adlc/tests/test_harness_antigravity.py::test_bug320_an_installed_harness_nobody_rendered_for_skips`, for `codex` and `copilot`
- Without the fix: fails — `AssertionError: assert False is True` (`nothing_rendered` on the schema 3 and schema 2 adapters)
- With the fix: passes, and goes on to show the doctor SKIP, then a FAIL once a render happened and one copy is deleted

## Files Changed

- `tools/adlc/harness_doctor.py` — `nothing_rendered` drops the schema 4 gate and answers yes only for an adapter with user-level paths
- `tools/adlc/tests/test_harness_antigravity.py` — the schema-pinning test is replaced by the BUG-320 regression test
- `tools/adlc/tests/test_harness_adapters.py` — the schema-4 assertion is dropped; the Copilot deny-under-allow test renders first, so it still reaches a FAIL
- `tools/adlc/tests/test_harness_codex.py`, `tools/adlc/tests/test_harness_framework.py` — an installed, unrendered adapter now reads SKIP on every row; the FAIL cases render first
- `tools/adlc/README.md`, `.adlc/specs/REQ-658-gemini-cli-adapter/architecture.md`, `CHANGELOG.md` — the rule at every schema

## Deployment

Merged in #425 as `d70a235` on 2026-12-10. The toolkit has no deploy target: it ships in the 6.0.0 release, whose `plugin-sandbox.sh` gate re-runs the doctor checks that found it.


---
id: LESSON-946
title: "A guard argument with an empty default guards nothing until a caller passes it: test the refusal through the real call site"
component: "adlc/exec-engine"
domain: "adlc"
stack: ["python"]
concerns: ["security", "testing", "correctness"]
tags: ["guard", "default-argument", "call-site", "engine-test", "temp-dir", "launcher", "hardening", "review"]
req: REQ-662
created: 2026-12-08
updated: 2026-12-08
kind: domain
evidence: "REQ-662 stage 2 Phase-5 re-verify, upheld by arbiter pass 2 (F7): exec_adapter.temp_dir(child_env, avoid=()) refused a temp directory nested with any path in avoid, and its unit tests passed, but sprint_exec.py's new_launcher and write_launcher calls passed no avoid, so a TMPDIR over the primary repository or inside a working copy was never refused. Fixed in 0ba6fb4 (launcher_avoid in tools/adlc/sprint_exec.py, passed at both call sites); test_a_temp_directory_over_the_repository_refuses_the_run_before_any_launch and test_a_temp_directory_inside_a_working_copy_is_refused_at_the_write in tools/adlc/tests/test_harness_copilot_exec.py drive the engine, not the helper."
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

The first Phase-5 fix pass of REQ-662's Copilot stage hardened the temp-directory check that places the per-run fence launcher. It added an `avoid=()` parameter: any path in it that the temp directory is, holds or sits inside refuses the run. The helper's unit tests passed every arm. Neither engine call site passed the argument, so the default, an empty tuple, applied everywhere and the new refusal never ran. Three re-verify reviewers found it independently, and the arbiter upheld it as the stage's one remaining must-fix.

## Lesson

A keyword argument that turns a check on, defaulting to "check nothing", is a check that is off until a caller opts in. Unit tests of the helper prove only that the check works when it is given input. Pin the guard where it matters with a test that drives the real entry point, here the engine's launch and write, under the condition the guard exists for, and asserts the refusal. Prefer no default at all for a hardening argument: a required parameter makes every unwired caller a `TypeError` instead of a silent pass. Where a default must stay for old callers, grep every call site in the same change and wire each one.

## Why It Matters

The fix looks complete in review of the helper, the tests are green, and the commit message says the guard exists. The gap is visible only from the call site, and a reviewer reading the diff hunk by hunk sees the helper change, not the calls it left untouched.

## Applies When

Adding a parameter that widens what a validator, guard, sanitizer or refusal checks (an allow or deny list, paths to avoid, extra names to refuse), especially as a fix-pass change with an empty or permissive default. Also when reviewing such a change: look for the callers, not only the callee.

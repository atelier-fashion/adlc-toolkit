---
id: LESSON-972
title: "A fence the exec runner routes can vary only through whole-quoted placeholders: give a new CLI its run-mode options as quoted values, not bare flags"
component: "adlc/tools/adlc"
domain: "adlc"
stack: ["python", "shell", "markdown"]
concerns: ["orchestration", "portability"]
tags: ["fence-census", "fence-run", "exec-engine", "placeholder", "cli-design", "companion"]
req: REQ-747
created: 2026-12-16
updated: 2026-12-16
kind: process
evidence: "c59dd92: REQ-747's base-check fence first took bare `--unattended`, `--no-fetch` and an optional `--tier`, and `fence_census.py --check` reported each new fence of proceed/phases-base-check.md unroutable; redesigned as `--context '<context>'`, `--tier '<tier>'` (empty allowed) and a multi `--ahead-path '<ahead-path>'`, the census routed them (tools/adlc/fence_census.py:1282 returns no route for an unquoted placeholder after an interpreter)."
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-747 added `tools/adlc/base_check.py` and a companion whose fences run it. The
first design passed run-mode switches as bare flags the prose told the model to add
(`--unattended` in subagent mode, `--no-fetch` on a sandboxing harness) and told it to
leave `--tier` out at Phase 5 and 7. Under `/sprint --exec` a session cannot edit a
fence: the fence runner runs the fence's own text, binding only the closed
placeholders in it. `fence_census.py --check` reported the new fences unroutable:
their placeholders were not in the closed table, and the census cannot route an
unquoted placeholder that follows an interpreter such as `python3`. The fix was to
make every varying part a whole-quoted placeholder with a closed pattern: one
`--context '<context>'` value (`solo`, `unattended`, `exec-sandboxed`) that the engine
maps to its flags, `--tier '<tier>'` with the empty value meaning none, and repeated
values through a `multi` placeholder, which emits no flag when it has none. The solo
text and the exec text then run the same fence, and the sandbox rewrite only changes
the prose that says which `<context>` to bind.

## Lesson

When a skill fence will run a new toolkit CLI, design every option that varies by
caller as a **value** bound through a whole-quoted placeholder, never as a bare flag
the prose adds or removes: a run mode becomes one enum-valued option, an option some
calls omit takes an empty value the CLI reads as absent, and a repeatable option is a
`multi` placeholder. Add each placeholder to `fence_census.PLACEHOLDERS` with its
closed pattern, a sample to `test_fence_run.SAMPLES` (the reach and hostile-value
tests run every routed fence with one), and run `fence_census.py --check` before the
first commit that adds the fence, not after the text is written. LESSON-754 is the
substitution side of the same contract.

## Why It Matters

A fence written for the solo reader ("add `--unattended` in subagent mode") reads
fine and passes lint, then cannot run at all under `--exec`, or runs in the wrong
mode. The census catches it only when someone runs it; here the redesign touched the
engine, its tests, the companion, the census, four goldens and two fence-run sample
tables in a second pass.

## Applies When

A REQ adds or changes a fence in a file the exec engine delivers
(`exec_prompt.PIPELINE_SOURCES`, or a section `SECTION_VIEWS` shows), especially one
that calls a new `tools/adlc/*.py` or `tools/delegate/*.py` CLI with options that
differ between a solo run, a `/sprint` runner and a sandboxed exec run.

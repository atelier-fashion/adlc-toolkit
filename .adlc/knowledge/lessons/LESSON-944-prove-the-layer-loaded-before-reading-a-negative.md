---
id: LESSON-944
title: "Before reading a negative result as precedence or shadowing, prove the layer under test loaded: a `-c` trust override does not load a Codex project's `.codex/`"
component: "adlc/harness"
domain: "adlc"
stack: ["toml", "starlark"]
concerns: ["correctness", "security"]
tags: ["codex", "trust", "rules", "config-layers", "probe", "positive-control", "assumption"]
req: REQ-655
created: 2026-12-07
updated: 2026-12-07
kind: process
evidence: "REQ-655 close-out, 2026-12-07: two codex exec runs trusted only by -c 'projects.\"<path>\".trust_level=\"trusted\"' left the project's touch allow unapplied and its model_reasoning_effort absent from turn_context; the third run, with the trust entry in ~/.codex/config.toml, applied both the project and the user adlc.rules (ASSUME-017 validated)"
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

To test ASSUME-017 (does Codex load a project's `.codex/rules/adlc.rules` alongside the user's
`~/.codex/rules/adlc.rules`?), the first live run trusted the throwaway project with
`-c 'projects."<path>".trust_level="trusted"'`, to avoid touching the user config. The user
rule applied and the project rule did not. That reads exactly like "the user file shadows the
project file of the same name", which would have meant moving the delegation rules. A rename
of the project file changed nothing. A project `.codex/config.toml` key, added as a marker,
was missing from the rollout's `turn_context` too. So the project layer had never loaded: a
`-c` trust entry does not trust the project for layer loading. REQ-655's hook record had
already found this for hooks (its case 3). With the entry in the user config file itself, the
next run applied both rule files and the marker. The assumption held.

## Lesson

When a test's negative result could mean either "the rule lost to another layer" or "its layer
never loaded", run a positive control for the layer itself in the same session first. Put an
inert, observable key in that layer (here a project `model_reasoning_effort` that the rollout's
`turn_context` reports) and confirm it took effect before reading anything else from the run.
Give the test a negative control as well, aimed at a target outside every writable root.
Under `workspace-write`, Codex can write to `/tmp` and `$TMPDIR`. A later TUI run put its
target under `/tmp`, the un-allowed `cp` control succeeded as well, and the run proved
nothing until the target moved under `$HOME`. On Codex, trust a project only through the user
config's `[projects."<path>"]` table, never through `-c`. Add the entry for the run and
restore the file byte for byte (`cmp`) afterwards.

## Why It Matters

A missing layer looks the same as a layer that lost on precedence. Reading it as shadowing
would have moved rules into the wrong file and changed a doctor row, on a false finding that
came from the test setup.

## Applies When

Any probe or by-hand run of configuration precedence, shadowing or merging on a harness with
layered config (user, project, command-line overrides, profiles), especially where a layer is
gated on trust, and any run that uses a command-line override to avoid writing a user file.

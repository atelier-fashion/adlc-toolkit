---
id: ASSUME-017
title: "Codex loads `~/.codex/rules/adlc.rules` alongside a project's `.codex/rules/adlc.rules`"
status: validated
req: REQ-655
created: 2026-10-31
resolved: 2026-12-07
---

## Assumption

REQ-655 renders the three delegation `allow` rules into the user-level rules file and the
routine and deny tiers into the project's, under the same file name, and assumes that a
trusted project loads both, with neither shadowing the other.

## Context

`adlc harness install --harness codex` writes the user-level file only with delegation
installed, and the doctor's `codex-rules` row compares it with a fresh render. Every live
run in REQ-655 loaded project rules only, and `codex execpolicy check` takes the files it is
given, so it says nothing about which layers a session loads. If the two files shadow each
other, the delegation rules move to the project file and the doctor row follows.

## Resolution

Validated on 2026-12-07, `codex-cli` 0.166.0, by one live `codex exec --sandbox read-only`
session in a throwaway git repo. The repo was trusted by a `[projects."<path>"]` entry added
to `~/.codex/config.toml` for the run, then restored and `cmp`-verified. The user file was the
real `~/.codex/rules/adlc.rules`, a current render with the three delegate allows. The
project's `.codex/rules/adlc.rules` held one `allow` for `touch`. In the one session, `touch`
wrote outside the sandbox (project rule), `extract-chat -o` wrote outside it (user rule), and
an un-allowed `cp` control was contained. Both layers loaded, and the shared file name
shadowed neither. The delegation rules stay in the user file, and the doctor row is unchanged.

The same held the same day in the interactive TUI (`originator: codex-tui`, `cli_version`
0.174.0), under the project's own `workspace-write` and `on-request` config. Both rules took
their commands outside the sandbox to a directory under `$HOME`, the `cp` control was refused,
and no approval prompt appeared.

A trust given only by `-c 'projects."<path>".trust_level="trusted"'` loaded neither the
project's rules nor its config, so a run trusted that way cannot test this (LESSON-944).
The record is in REQ-655's `## Deferred`.

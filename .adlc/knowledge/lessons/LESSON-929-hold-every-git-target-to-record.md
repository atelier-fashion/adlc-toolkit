---
id: LESSON-929
title: "A runner that checks where it was called from must also check every path it will run git in: a repository the sandboxed session built inside its working copy carries its own config"
component: "adlc/tools/adlc/fence-run"
domain: "adlc"
stack: ["python", "git", "codex"]
concerns: ["security", "sandbox", "unattended"]
tags: ["fence-run", "launch-record", "sandbox-escape", "nested-repository", "git-config", "exec-engine", "path-argument"]
req: REQ-726
created: 2026-12-02
updated: 2026-12-02
kind: domain
evidence: "REQ-726 Phase 5 finding F1, reproduced by the security reviewer with plain git: the runner's record check read only its own call directory, while a runner-routed fetch fence ran `git -C \"$ADLC_ARG_worktree\"`, and a repository planted at `<wc>/x` with `remote.origin.uploadpack` set ran that program outside the sandbox. Fixed in 552dab7 (held_paths in tools/adlc/fence_run.py checks every path the census confines to the working copy, before and after the PR tie); tools/adlc/tests/test_req726_runner.py::test_a_nested_repository_passed_as_worktree_runs_nothing and ::test_every_confined_path_argument_is_held; Step D re-verify confirmed the reproduction is refused."
confidence: high
enforcement: test:tools/adlc/tests/test_req726_runner.py
generalizes: [LESSON-845]
supersedes: []
---

## What Happened

REQ-726 made the fence runner the one way out of Codex's sandbox and held each fence to a launch record of the working copy's git directories and its remote- and program-shaping config. The check took the runner's own call directory. A fence's `worktree` argument only had to lie inside that directory, and the sandboxed session can write anywhere inside it, so it could build a second repository there and pass that as `worktree`. Every check passed, and the fence's ordinary `git fetch` ran the planted `uploadpack` program outside the sandbox. A related race: the working copy's `.git` file could be rewritten between the record check and the fence, during the PR tie's network call.

## Lesson

When a check decides that code may run outside a sandbox, apply it to every place that code will act on, not to where it was called from. For git that means each path argument a fence uses as a git target. Find them from the fence metadata, not a hand list of three names. Each must resolve to a recorded working copy, and the admin and common directories must match the record. A nested `.git` below a recorded root is refused as well. Then run the check again as the last step before execution when anything slow (a network call) sits between the first check and the run.

## Why It Matters

Git runs programs named in repository config (`uploadpack`, `sshCommand`, `ext::` URLs, filters, hooks). Any repository a sandboxed session can create is therefore code it controls. The reviewer turned a single unchecked argument into code execution outside the sandbox.

## Applies When

A wrapper, runner or engine step runs git (or any config-driven tool) outside a sandbox on a session's behalf with path arguments the session can supply; adding a fence argument that names a repository or worktree; reviewing a "held to the record" check that keys on the current directory.

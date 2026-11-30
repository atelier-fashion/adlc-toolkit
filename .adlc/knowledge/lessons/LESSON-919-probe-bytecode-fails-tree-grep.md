---
id: LESSON-919
title: "A probe script run from the worktree leaves bytecode that a test which greps the tree then reads: run probes without bytecode, and clear ignored files before a gates run"
component: "adlc/tools/adlc/tests"
domain: "adlc"
stack: ["python"]
concerns: ["testing", "false-failure", "unattended"]
tags: ["phase-5", "review-agents", "pycache", "bytecode", "gates", "probe", "gitignore", "grep"]
req: REQ-721
created: 2026-11-30
updated: 2026-11-30
kind: process
evidence: "REQ-721 Phase 5 and its gates, merged as cd81fbb. A reviewer's probe script imported the engine's modules from the worktree under Python 3.11 and left seven cpython-311 .pyc files in tools/adlc/__pycache__, which git ignores. Two full gates runs on unchanged code then failed one test, tools/adlc/tests/test_harness_antigravity.py::test_a_dangerous_flag_appears_only_where_it_is_refused, on 'Binary file .../harness_adapter.cpython-311.pyc matches'. With the seven files deleted and nothing else changed the same shard passed, and the two later full runs passed. The pytest runs themselves wrote no such files."
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-721's review agents were told to keep the worktree read-only and to write probe scripts
outside it. They did, but a probe that imports a module from the worktree makes Python write
that module's bytecode beside it, inside the worktree, in a directory git ignores. `git
status` stayed clean, so neither the agents nor the orchestrator saw a change. One existing
test greps `tools/adlc` for a forbidden flag and expects matches only in the loader and the
tests; a compiled copy of the loader is a third place. The gates failed twice on a commit
whose code was fine, and the first failure was taken for load from a sibling run.

## Lesson

"Read-only" for a review agent has to include what the interpreter writes on its behalf. Give
every agent that may import project code a brief that sets `PYTHONDONTWRITEBYTECODE=1` (or
`python -B`), and set it in the gates script too. Before a gates run that has to be believed,
list the ignored files (`git status --short --ignored`) and clear caches under the directories
the suite scans. When a test fails in two runs on the same shard, read its assertion before
blaming load: a binary-file match from `grep` names the cause in one line.

## Applies When

Dispatching review or probe agents into a checkout that a full test run will follow, in any
language whose runtime caches compiled files beside the source. Also when writing a test that
searches the tree: search what git tracks, not what happens to be on disk.

## Related

- LESSON-758: a suite sandboxed by convention leaks through the one test that forgot. Here
  the leak ran the other way: a file the sandbox did not own changed a test's answer.

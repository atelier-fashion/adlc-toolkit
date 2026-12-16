---
id: LESSON-964
title: "A clean-worktree check must exclude the files the tool itself keeps in that worktree"
component: "tools/delegate"
domain: "adlc"
stack: ["python", "git"]
concerns: ["correctness", "false-positive"]
tags: ["git-status", "untracked", "worktree", "state-file", "innovate", "benign-path"]
req: REQ-741
created: 2026-12-16
updated: 2026-12-16
kind: domain
evidence: "05a742d (the REQ-741 squash merge; fix commit 6c46082): REQ-741 Step D found that the untracked-files check added to tools/delegate/innovate_gate.py refused every entry, because each team worktree holds the pipeline-state.json the toolkit seeds there; _unclean_paths now takes the entry's own state path as an :(exclude,literal) pathspec, pinned by test_entry_own_state_file_is_not_an_unclean_path in tools/delegate/tests/test_innovate_gate.py, which fails with the exclusion reverted."
confidence: high
enforcement: "test:tools/delegate/tests/test_innovate_gate.py"
generalizes: [LESSON-440]
supersedes: []
---

## What Happened

A review fix widened the gate's clean-worktree check from tracked changes to untracked
files too, so a team could not hide a file from the judged commit. The tests built
their worktrees without the toolkit's own state file, so they passed. In a real run
every team worktree holds the `pipeline-state.json` the toolkit seeds there, and the
check would have refused every entry.

## Lesson

A check that refuses on "anything unexpected in this tree" must name the files the
tool itself writes there and exclude exactly those (a literal pathspec, not a
pattern), and its benign-path test must build the tree the way a real run does,
seeded state included.

## Why It Matters

The detector's adversarial tests pass while the legitimate run is refused. That is
LESSON-440's failure, here caused by test trees that differ from production trees.

## Applies When

Adding or widening a cleanliness, drift or tamper check over a directory the tool or
pipeline also writes into: worktrees, build directories, state directories.

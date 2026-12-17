---
id: LESSON-976
title: "The full-suite gate's branch side sees stale __pycache__ files the baseline never has"
component: "adlc/test-baseline"
domain: "testing"
stack: ["python", "pytest"]
concerns: ["false-failure", "test-isolation"]
tags: ["full-suite-gate", "pycache", "bytecode", "tree-walk", "test_baseline"]
req: REQ-749
created: 2026-12-17
updated: 2026-12-17
kind: process
evidence: "tools/adlc/tests/test_harness_framework.py::test_template_deleted_and_unreferenced reported NEW by the REQ-749 gate at f15d087 and passing once the worktree's __pycache__ directories were removed; tools/adlc/test_baseline.py:417 runs pytest with PYTHONDONTWRITEBYTECODE=1"
confidence: high
enforcement: none
generalizes: []
supersedes: []
---

## What Happened

REQ-749's full-suite gate (`test_baseline.py gate`, base 059a04d) reported one new
failure in `tools/adlc`: `test_template_deleted_and_unreferenced`. That test walks every
file under `agents/`, `partials/`, `tools/` and `templates/` looking for the deleted
template's name. The test spells the name as two parts joined with `+`. Python's
compiler folds that into one constant, so a compiled `.pyc` file holds the whole name
even though no source file does. The only hits were three gitignored files:
`tools/lint-skills/__pycache__/check.cpython-313.pyc` and two pytest
assertion-rewrite `.pyc` files under `tools/adlc/tests/__pycache__/`.

The gate runs pytest with `PYTHONDONTWRITEBYTECODE=1`, so the merge-base baseline,
built in a fresh tree, had no bytecode and passed. The branch side ran in the live
worktree, where targeted runs during Phases 4 and 5 had left `__pycache__/`
directories behind. After `find . -name __pycache__ -exec rm -rf {} +` the test passed.
The diff never touched the test or the template name.

## Lesson

A test that greps the tree must skip what git ignores: at least `__pycache__/` and
`*.pyc`, or better, only the files `git ls-files` lists. The full-suite gate should
compare like with like: either clear `__pycache__/` from the branch tree before its run,
or run the branch side in a clean checkout as it does the base. Until one of those
lands, a NEW gate failure in a tree-walking test is first checked by re-running it
after removing the worktree's `__pycache__/`; only a failure that survives that belongs
to the PR.

## Why It Matters

The gate returned `back to Step C` on a failure no code change could fix, and its third
failure halts the pipeline. A runner that trusts the verdict either burns its fix loops
or reports `blocked` on a merged-clean diff. A runner that waves it through by hand
loses the gate's guarantee for that run.

## Applies When

A full-suite gate, or any before/after test comparison, reports a NEW failure in a test
that reads files by walking directories (name searches, census or parity checks), on a
branch tree where tests had run before the gate. It also applies when writing such a
test.

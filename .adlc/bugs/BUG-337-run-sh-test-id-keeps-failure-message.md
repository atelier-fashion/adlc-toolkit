---
id: BUG-337
title: "test_baseline.py's run-sh parser keeps a check's whole FAIL text as its test ID, so a check whose message carries a random path reads NEW on every run"
status: open
severity: medium
created: 2026-12-16
updated: 2026-12-16
component: "tools/adlc"
domain: "adlc"
stack: ["python", "shell"]
concerns: ["correctness", "verification", "test-gate"]
tags: [test-baseline, run-sh, test-id, full-suite-gate, targeted-mode, false-failure, req-743]
introduced_by: [REQ-743]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

REQ-743's test baseline judges a branch by comparing failing test IDs with the
integration branch's: a failure is `NEW` only when its ID is absent from the baseline.
That works only if a test's ID is the same on every run.

For `run-sh` suites (`partials/tests/run.sh` and its `*.test.sh` harnesses),
`parse_run_sh` in `tools/adlc/test_baseline.py` (line 244 at `4cf9e47`) builds the ID
from the whole text after `FAIL: `:

```python
tid = f"{cur[0]}:{cur[1]}:{m.group(2).strip()}"
```

Harnesses print a check's name and its diagnostics on the same line, for example:

```
FAIL: recheck collision renumber command (got: WARNING: merged-artifact scan could not run for REQ in '/tmp/idalloc.J4m2QP/repos/proj' ...
```

The `got:` part contains a `mktemp` directory, so the ID differs on every run. A check
that fails identically on the base and on the branch therefore has two different IDs,
and the diff reports it as `NEW`. The full-suite gate then sends the run back to
Phase 5 Step C for a failure the branch did not cause, and after two returns hands it to
the operator.

`parse_pytest` does not have this problem: it keeps only the node ID before ` - `.

## Reproduction Steps

1. In an environment where `partials/tests/id-alloc.test.sh` fails (see BUG-338: a git
   whose `init.defaultBranch` is unset or `master`), run `adlc tests gate` (or `diff`)
   on any branch that touches nothing under `partials/`.
2. Read the verdict lines.

## Expected Behavior

Checks that fail the same way at the base read `still`, and the gate passes on them.

## Actual Behavior

Each such check reads `NEW`: REQ-747's first full-suite gate reported 33 `NEW` id-alloc
and id-recheck failures that also failed on `main`. REQ-747 passed only by re-running
the gate with `init.defaultBranch=main` set for the test command, which hides this bug
rather than fixing it.

## Environment

- Platform: every engine that runs REQ-743's targeted mode or full-suite gate
- Version: adlc-toolkit `main` at `4cf9e47`

## Evidence

- REQ-747's run (session report, PR #465 body): gate attempt 1 had 33 id-alloc/
  id-recheck `NEW` lines whose IDs embed `/tmp/idalloc.*` paths; the same checks fail
  on a clean `origin/main`.
- Reproduced here: `bash partials/tests/id-alloc.test.sh` with git's default branch
  unset prints 21 `FAIL:` lines, 16 of them containing a `/tmp/` path.
- `git log -S'_RUNSH_LINE' -- tools/adlc/test_baseline.py` attributes the parser to
  `0714516` (REQ-743).

## Root Cause

(filled during investigation; the likely fix is an ID that ends at the check's name,
for example the text before ` (got` / ` (expected`, or a stable separator the harnesses
adopt, with the full line kept as the failure's message)

## Resolution

(filled after fix)

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

(filled after fix)

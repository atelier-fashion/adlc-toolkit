# partials/tests-diff — contract (REQ-743)

`partials/tests-diff.sh` defines `adlc_tests <select|diff|gate> [args...]`, which runs
the installed toolkit's `tools/adlc/test_baseline.py` (ToolkitRoot, never the tree under
check: BR-1, LESSON-718) and passes its verdict and exit code through.

## Arguments

| argument | meaning |
|---|---|
| `--root DIR` | the work tree under check (default: the current directory) |
| `--base REF` | required: a full ref, `refs/remotes/origin/<integrationBranch>` in the pipeline. The base commit is `git merge-base HEAD REF` |
| `--integration-branch NAME` | in place of `--base`: the ref is `refs/remotes/origin/NAME` (the pipeline's fences pass the name whole) |
| `--full` | `select` and `diff`: every suite, whole |
| `--state FILE` | `gate` only, required: the primary-path `pipeline-state.json`; the gate appends to `testsGate.attempts` |

## Verdicts

| verb | first line | rc | meaning |
|---|---|---|---|
| `select` | `tests-select: targeted` / `tests-select: whole` | 0 | what would run; nothing runs |
| `diff` | `tests-diff: pass` | 0 | no new failure, no vacuous suite |
| `diff` | `tests-diff: fail` | 1 | a `NEW` failure (exact ID not failing at base), or a `VACUOUS` suite that ran zero tests |
| `diff` | `tests-diff: unjudged` | 3 | no baseline (base unfetched, or a suite broken at base) and a test failed: every such failure is `UNJUDGED`, neither new nor old |
| `gate` | `tests-gate: pass` | 0 | the full suite has no new failure: go to Phase 6 |
| `gate` | `tests-gate: back to Step C (failure N of 2)` | 1 | fix the `NEW` failures in Phase 5 Step C, commit, run the gate again |
| `gate` | `tests-gate: test failures — …` | 3 | the third failure, or an unjudged run: the "test failures" error handling (a question to the operator solo, `blocked` under `/sprint`) |
| any | `tests-<verb>: error`, then one reason line | 2 | usage, not a work tree, a dirty tree at the gate, an unreadable state file, the engine inside the tree. Never a pass |

Below the first line, `diff` and `gate` print `base …`, one `suite <name>: ran=N new=N
fixed=N still=N` line per suite, then `NEW`, `UNJUDGED`, `FIXED` and `VACUOUS` lines
(at most 200, then a `(+N more)` line).

## Where the baseline lives

`<ADLC_HOME>/cache/test-baselines/<baseSha>-<toolSha16>.json`, outside every working copy.
It is built lazily, per selector, in a detached worktree at the base commit, and a
selection the cached entry does not cover builds only the rest (BR-10).

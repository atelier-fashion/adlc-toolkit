---
parent: proceed
section: "Test runs: targeted mode and the full-suite gate (REQ-743)"
---

# /proceed — Test runs: targeted mode and the full-suite gate (REQ-743)

Companion to `proceed/SKILL.md`. Phase 4 (`proceed/phase-4-implementation.md` step 4), the
`task-implementer` agent, and Phase 5 Step C send you here for **targeted mode**; Phase 5's
**Full-suite gate** sends you here before Phase 6. Read this file whole, run the fence the
calling step names, then return to that step.

The engine, `tools/adlc/test_baseline.py`, decides every test question: which suites the
repo has, which tests the branch's changes can affect, which tests already fail at the
base, and which failures are new. It compares exact test IDs with a baseline built at the
branch's merge-base with `origin/<integrationBranch>` and cached outside the worktree, so
"is this failure pre-existing?" is a set difference, never a model re-reading logs
(LESSON-616). Both fences run the installed toolkit's engine directly, from ToolkitRoot,
as the spec-attack and arbiter fences run theirs: never a copy in the tree under check
or a partial vendored in `.adlc/partials/`, because a gate loads nothing the change
under check can edit (BR-1, LESSON-718). The engine also refuses a `--root` that
contains it. Its verdicts and exit codes are the contract in `partials/tests-diff.md`;
`partials/tests-diff.sh` (`adlc_tests`) is the same call for a project's own scripts.

**No fence here runs on reading this file.** Each waits for the step that names it.

## Targeted mode (Phase 4, `task-implementer`, Step C)

Run it in the worktree the change was made in, after the change and before its commit. It
runs only the tests the changed paths map to (a changed path no rule maps runs every
suite), and builds the baseline for exactly those tests the first time they are asked for
at this base. `<worktree>` is `repos[<id>].worktree`; `<integrationBranch>` that repo's
`repos[<id>].integrationBranch`.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/test_baseline.py" diff --root "<worktree>" --integration-branch "<integrationBranch>"
```

The first line is the verdict. Gate the commit on it (BR-5):

- **`tests-diff: pass`** (rc 0): no new failure. Commit.
- **`tests-diff: fail`** (rc 1): each `NEW <suite> <id>` line is a test that fails here
  and not at the base, and each `VACUOUS <suite>` line a suite that ran zero tests. Fix
  them and run the fence again; do not commit past them. `still=N` failures failed at the
  base too: they are not this change's, and are filed separately (ETHOS #6), never fixed
  in passing.
- **`tests-diff: unjudged`** (rc 3): no baseline could be built (the base is not fetched,
  or a suite is broken at the base), so the `UNJUDGED` failures are neither new nor old.
  Fetch `origin/<integrationBranch>` in the worktree and run the fence once more. If it
  is still `unjudged`, report it with the reason line and treat it as a test failure
  (`proceed/SKILL.md` Error Handling), never as a pass.
- **`tests-diff: error`** (rc 2): the reason line says what to correct. Never a pass.

A task-level test failure that two attempts do not fix is the existing "test failures"
error handling, as before.

## The full-suite gate (after Step C and Step D, before Phase 6)

Every suite runs once, whole, on the committed tree, after every writer has committed
(LESSON-947), compared with the full baseline at the base. The gate refuses a dirty tree,
and records each attempt in the state file's `testsGate` (`proceed/phases-state.md`), so the
count of returns to Step C survives a resume (LESSON-719). `<state>` is the primary-path
`pipeline-state.json`. In cross-repo mode run it once per touched repo, in that repo's
worktree.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/test_baseline.py" gate --root "<worktree>" --integration-branch "<integrationBranch>" --state "<state>"
```

- **`tests-gate: pass`** (rc 0): continue to Phase 5's end-of-phase log, then Phase 6.
- **`tests-gate: back to Step C (failure N of 2)`** (rc 1): go back to Phase 5 Step C with
  the `NEW` lines as must-fix findings, fix them, commit, and run this gate again. It is
  not a halt point, and Step D does not re-run for these fixes.
- **`tests-gate: test failures — …`** (rc 3): the third failing gate, or a run with no
  baseline to judge it (BR-9, BR-11). This is the existing "test failures" error handling
  (`proceed/SKILL.md` Error Handling), not a new halt point: in a solo run, ask the
  operator, naming the `NEW` or `UNJUDGED` lines; in subagent mode (a `/sprint` runner),
  end `blocked` with them. Either way, emit the run-outcome line first (**Run-outcome
  telemetry** R5 in `proceed/phases-telemetry.md`, `blocked`, `other`).
- A `NEW <suite NAME timed out after Ns>` line means that suite used up its time budget
  (`tests.timeout` in `.adlc/config.yml`). Treat it as a failure like any other: find the
  stuck test, or, if the suite is only slow, raise its budget in a separate change to main.
- **`tests-gate: error`** (rc 2): a dirty tree (commit it), an unreadable state file, or a
  usage error. Correct it and run the gate again. Never a pass.

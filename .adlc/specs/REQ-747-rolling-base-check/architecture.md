# REQ-747 — Architecture: the rolling base check

## Approach

One stdlib engine, `tools/adlc/base_check.py`, does every step of a base check that can
be decided mechanically: it fetches the integration branch, runs `adlc_trial_merge`
(`partials/trial-merge.sh`), computes the overlap, classifies a conflict, merges a clean
overlapping base, verifies a resolution, and appends the `baseChecks` entry (and, for a
resolution, the `conflictsResolved` entry) to the primary-path `pipeline-state.json`.
The model never writes either record (BR-10, LESSON-626 item 4). The model's part is
narrow: it resolves the conflicted files when the engine says `conflict`, and it runs the
targeted tests after a base merge (BR-7).

The skill text that calls it lives in one new read-and-follow companion,
`proceed/phases-base-check.md`, named from the four points that run it: Step 0 (the
advisory footprint, BR-9), after each Phase-4 tier, at Phase-5 entry and at Phase-7
entry (BR-1). `proceed/SKILL.md` gains only pointers and the halt #3 wording (BR-4), so
it stays under the 500-line budget and leaves the text REQ-746 edits in the same phase
alone.

The workflow engine calls the same CLI from its own leaves at the same points (BR-11).
The exec engine delivers the companion to its sessions with the rest of the pipeline
text; on a sandboxing harness the fence is rewritten to `--no-fetch` (BR-11).

## Components

### `tools/adlc/base_check.py` (new, stdlib only)

Run from ToolkitRoot like `test_baseline.py`. It calls the toolkit's own
`partials/trial-merge.sh` (resolved beside the engine, never from the tree under check)
through `sh -c`.

Verbs and exit codes:

| verb | does | exit |
|---|---|---|
| `check --root WT --integration-branch IB --state ST --phase {4,5,7} [--tier N] [--no-fetch] [--ahead-path P]…` | fetch (unless `--no-fetch`), trial merge, then act by the table below | 0 `none` / `merged-base`; 1 `conflict` (a merge left in progress for the model to resolve); 4 `blocked`; 3 `setup-error`; 2 usage / unreadable state |
| `resolved --root WT --integration-branch IB --state ST --phase P [--tier N] --file F… --resolved-by {runner,user} --strategy S` | verifies the resolution, records both entries | 0 recorded; 1 not resolved (nothing recorded) |
| `abort --root WT --integration-branch IB --state ST --phase P [--tier N] --file F…` | `git merge --abort`, records `blocked` | 0 |
| `footprint --root WT --integration-branch IB --spec SPEC [--tasks-dir D]` | Step 0 advisory | always 0 |

`check`, by trial-merge result:

- **fetch failed, or rc 2 / 3** → entry `setup-error`, exit 3, one `base-check: setup-error — <why>` line. The run continues (BR-8).
- **rc 0** → overlap = `diff --name-only <mb> origin/IB` ∩ `diff --name-only <mb> HEAD`, `<mb>` = `git merge-base HEAD origin/IB` (BR-2). Empty → `none`. Non-empty → `git merge --no-ff --no-edit origin/IB`, entry `merged-base`, one `OVERLAP <path>` line per path (BR-2, BR-6: Phase 7 merges a clean overlap too).
- **rc 1** → conflicting paths. Any path in `--ahead-path` (the in-flight footprint of REQs ranked ahead, from `/manifest`'s verdict) → `blocked`, `reason: in-flight` (BR-5). Else at phase 7 → `blocked`, `reason: phase-7-conflict` (BR-6). Else → `git merge --no-ff --no-commit origin/IB`, leaving the conflicts in the worktree, one `CONFLICT <path>` line each, exit 1, and **no entry yet**: the entry is written by `resolved` or `abort`, at the moment of the event (BUG-212).

`resolved` checks, against evidence the resolution did not produce (LESSON-626 item 2): no merge in progress, `HEAD` is a merge commit whose second parent is `origin/IB`'s SHA, and no line of any `--file` at `HEAD` starts with `<<<<<<<`, `=======` or `>>>>>>>` (BR-4). Pass → `conflictsResolved` entry `{phase, files, resolvedBy, strategy, verified: true, verifiedHow, resolvedAt}` and a `baseChecks` entry `merged-base` with `conflicts: N`.

`footprint`: the REQ's paths are the first backticked token of each `## Files to Create/Modify` bullet in the task files when `--tasks-dir` holds any, else every backticked token of the spec that names a path present at `origin/IB` (`git cat-file -e origin/IB:<path>`). It lists `git log --since=<spec created> origin/IB -- <paths>` as `BASE-MOVED <sha> <subject>` lines, or `base footprint: no base commit since <date> touches this REQ's paths`. It never fails (BR-9).

State writes: read-modify-write of the JSON with `os.replace` from a temp file in the same directory, so a crash never leaves half a file. `baseChecks` entry: `{at, phase, tier, baseSha, rc, overlapPaths, action, fetched}`, plus `reason` on `blocked` / `setup-error` and `conflicts` on a resolved merge.

### `proceed/phases-base-check.md` (new read-and-follow companion)

Four sections, each with one fence: **Step 0 footprint** (advisory), **The check**
(one fence for every point, `<phase>` and `<tier>` substituted), **A conflict**
(the solo rule: resolve, at most two attempts, then `resolved`; the `/sprint` rule:
`partials/conflict-bound.sh`, keep-both, else `abort`), and **After a base merge**
(targeted mode from `proceed/phases-tests.md`, whose baseline re-keys itself because the
merge-base moved, BR-7).

### Pipeline text

- `proceed/SKILL.md`: halt #3 reworded (BR-4); one pointer paragraph after the Phase-4
  overlap gate; one at Phase-5 entry; one line in the Phase-7 summary.
- `proceed/phase-0-setup.md`: item 4 gains the footprint advisory after the manifest
  advisory.
- `proceed/phase-4-implementation.md`: after each tier (subagent mode: after each task).
- `proceed/phases-6-8-ship.md`: Phase 7 step 0, before the PR diff and the CI wait.
- `proceed/phases-state.md`: the additive `baseChecks` key.
- `partials/trial-merge.md`: the new caller.
- `agents/pipeline-runner.md`: the bounded resolution rule covers base checks, and
  `conflictsResolved.phase` may be 4, 5 or 7.

### Workflow engine (`workflows/adlc-sprint.workflow.js`)

A pure `baseCheckNext(report)` maps a leaf's `{exit, verdict}` to `continue`,
`resolve`, `blocked` or `setup-error` (a verdict line and an exit code that disagree are
`blocked`, LESSON-581). `baseCheck(id, P, worktree, repos, phase, tier)` runs one IO leaf
with the `check` fence; on `resolve` it runs one leaf that applies the bounded rule and
then `resolved` or `abort`, and re-reads the verdict. `implement()` calls it when the
next task's tier differs from the last one's; `runReq` calls it before the Phase-5
lessons and before `cleanupAndWatchCI`. A `blocked` result returns
`blocked(id, 'merge-conflict', …)`. A `setup-error` logs and continues.

### Exec engine (`tools/adlc/exec_prompt.py`, `tools/adlc/fence_census.py`)

`PIPELINE_SOURCES` gains the companion. `SANDBOX_PAIRS` gains one pair for it that
rewrites the check fence's `check ` to `check --no-fetch ` and adds
`ENGINE_FETCH_NOTE`. The census treats `$ADLC_TOOLKIT_ROOT/tools/adlc/base_check.py` as a
toolkit executable, as REQ-743 did for `test_baseline.py`; goldens are rewritten.

## Key decisions

- **ADR-1: one engine, the record written by code.** Every decision that a test can pin
  (overlap, classification, marker check) is in Python with fixtures; the text only says
  when to call it. A model's account of a check is never the record (BR-10).
- **ADR-2: merge, not rebase** (spec assumption): the branch is pushed with a draft PR.
- **ADR-3: `conflict` writes no entry.** The entry records the outcome (`merged-base` or
  `blocked`), written by `resolved` or `abort` at that moment, so an interrupted
  resolution leaves a merge in progress, which the next `check` reports as rc 2
  (`setup-error`) rather than as a second conflict.
- **ADR-4: classification by footprint** (BR-5): the caller passes the in-flight
  footprint; the engine reads no PR, so a test needs no forge.
- **ADR-5: a new companion** rather than inline text: `proceed/SKILL.md` is at 487 of
  500 lines, and REQ-746 edits the same phases.

Lessons applied: LESSON-960 (the reason), LESSON-626 (bounded machine resolution, record
at the event), LESSON-947 (merge only when no writer runs), LESSON-906 (no unreviewed
resolution at Phase 7), LESSON-718 (the engine runs from ToolkitRoot), LESSON-581 (a
report is never a pass by default).

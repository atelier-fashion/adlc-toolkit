---
parent: proceed
section: "The rolling base check (REQ-747)"
---

# /proceed — The rolling base check (REQ-747)

Companion to `proceed/SKILL.md`. Step 0 (`proceed/phase-0-setup.md` item 4), Phase 4
after each tier (`proceed/phase-4-implementation.md`), Phase 5 entry and Phase 7 entry
(`proceed/phases-6-8-ship.md`) send you here. Read this file whole, run the section the
calling step names, then return to that step.

A long run fetched its integration branch at Step 0 and, before this, not again until
Phase 8. Work that merged in between reached the panel only as conflicts reviewers had
to rediscover (LESSON-960). The check re-fetches `origin/<integrationBranch>`, trial-merges
it with `adlc_trial_merge` (`partials/trial-merge.sh`), and merges in base work that
touches this REQ's own paths before review, so the panel reviews the code that will
ship. Phase 8's pre-merge trial merge stays the authoritative gate, unchanged.

The engine, `tools/adlc/base_check.py`, decides everything a test can pin: the overlap,
the conflict's class, whether a resolution checks out, and it writes the `baseChecks`
entry and any `conflictsResolved` entry (`proceed/phases-state.md`). You never write
either record. Your part is to resolve a conflict when it says `conflict`, and to run the
targeted tests after a base merge. The fences run the installed toolkit's engine from
ToolkitRoot, never a copy in the tree under check (LESSON-718).

**No fence here runs on reading this file.** Each waits for the step that names it.

Values, each written as one single-quoted literal with every `'` in it written `'\''`:
`<worktree>` is `repos[<id>].worktree`, `<integrationBranch>` that repo's
`repos[<id>].integrationBranch`, `<state>` the primary-path `pipeline-state.json`,
`<phase>` `4`, `5` or `7`, and `<tier>` the tier just finished (Phase 4 only; in subagent
mode, which has no tiers, the task's 0-based position). In cross-repo mode run each
section once per touched repo, in that repo's worktree.

## Step 0 — the base footprint (advisory, BR-9)

Lists base commits since the spec's `created` date that touch this REQ's paths: its task
files' `## Files to Create/Modify` entries when they exist, else the paths the spec names
that are present on the base. It never halts and never fails: relay what it prints and
continue. `<spec>` is the primary worktree's `requirement.md`, `<tasks>` its `tasks/`
directory.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/base_check.py" footprint --root '<worktree>' --integration-branch '<integrationBranch>' --spec '<spec>' --tasks-dir '<tasks>'
```

## The check (Phase 4 after each tier, Phase 5 entry, Phase 7 entry, BR-1)

Run it only when no `task-implementer` is running in the worktree (BR-6, LESSON-947):
after a tier's agents have all returned, never during one. At Phase-5 entry it runs before
the diffs are gathered, the delegate pre-pass and the LessonSet; at Phase-7 entry, before
the PR diff and the CI wait. A dirty worktree is a setup error, so commit first.

`<ahead-path>` takes one value per footprint line of each in-flight REQ ranked ahead of
this one in the Step-0 `/manifest` verdict, for this repo, with its `<repo-id>:` prefix
removed (REQ-483); repeat the flag for each. With no verdict in context, or none ahead,
leave the flag out. `<tier>` is the tier at Phase 4 and empty at Phase 5 and 7.
`<context>` is `solo` in a solo run, and `unattended` in subagent mode or an exec run.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/base_check.py" check --root '<worktree>' --integration-branch '<integrationBranch>' --state '<state>' --phase '<phase>' --tier '<tier>' --context '<context>' --ahead-path '<ahead-path>'
```

The first line is the verdict:

- **`base-check: none`** (exit 0): the base did not move under this REQ's paths. Continue.
- **`base-check: merged-base`** (exit 0): base work touched a path this REQ changed, and the
  engine merged it (a merge commit, no conflict); each `OVERLAP` line names a path. Go to
  **After a base merge**.
- **`base-check: conflict`** (exit 1): a conflict with work already on the base. The merge is
  left in progress with each `CONFLICT` path conflicted. Go to **A conflict**.
- **`base-check: blocked`** (exit 4): nothing is merged and the worktree is clean.
  `in-flight` means a conflicting path belongs to a REQ ranked ahead: return the `blocked`
  terminal, as REQ-483's Phase-4 gate does (BR-5). `phase-7-conflict` means a conflict at
  Phase 7 in a solo run, whose resolution would be code no reviewer saw (BR-6,
  LESSON-906): stop at legitimate halt #3, naming the `CONFLICT` paths, after the
  run-outcome line (**Run-outcome telemetry** R5 in `proceed/phases-telemetry.md`,
  `blocked`, `merge-conflict`).
- **`base-check: setup-error`** (exit 3): the fetch failed, the worktree is dirty or the
  trial merge could not start (BR-8). It is recorded; relay the line and continue. It is
  never a conflict and never a halt: Phase 8's trial merge stays authoritative.
- **`base-check: error`** (exit 2): a usage error or an unreadable `<state>`. Correct the
  value and run it again. Never a pass.

## A conflict

**A solo run** (an operator is present) resolves it itself, in at most two attempts
(BR-3, BR-4). Edit each `CONFLICT` file so both sides' changes hold, keeping what the base
merged unless this REQ's spec replaces it. Then commit the merge in the worktree with
git's own merge message, and record it, one `--file` per `CONFLICT` path:

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/base_check.py" resolved --root '<worktree>' --integration-branch '<integrationBranch>' --state '<state>' --phase '<phase>' --file '<path>' --resolved-by '<runner|user>' --strategy '<strategy>'
```

`--resolved-by` is `runner` when you resolved it and `user` when the operator did;
`<strategy>` is `manual`, or `both-sides-append` for a keep-both (`agents/pipeline-runner.md`
"Conflict resolution record"). Its `--file '<path>'` takes one value per `CONFLICT` path; repeat the flag for each.
`base-check: merged-base` (exit 0) means it checked out (no
merge in progress, `HEAD` merges the base, no conflict marker left) and both records are
written: go to **After a base merge**. `base-check: not resolved` (exit 1) names each
`PROBLEM`; fix it and run it again, as your second attempt. The conflict **cannot be
resolved** when, after the second attempt, a marker is still there or the targeted tests
still report a `NEW` failure: stop at legitimate halt #3, naming the files and the
failures, after the run-outcome line (R5, `blocked`, `merge-conflict`). With the merge
still uncommitted, run the abort fence below first.

**A `/sprint` runner** (subagent mode, `<context>` `unattended`) has no operator, and may resolve
only an append-point collision, by `partials/conflict-bound.sh` (BUG-207, LESSON-626). The
merge is already in progress, so classify it in place:

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
if [ -f .adlc/partials/conflict-bound.sh ]; then . .adlc/partials/conflict-bound.sh; else . "$ADLC_TOOLKIT_ROOT/partials/conflict-bound.sh"; fi
wt='<worktree>'
if adlc_conflict_append_only "$wt" && adlc_conflict_keep_both "$wt" >/dev/null && adlc_conflict_verify_kept "$wt"; then
  git -C "$wt" commit -q --no-edit && echo 'bounded=kept-both'
else
  echo 'bounded=refused'
fi
```

`bounded=kept-both`: run the `resolved` fence with `--resolved-by 'runner'` and
`--strategy 'both-sides-append'`, then **After a base merge**. `bounded=refused`: run the
abort fence and end the run `blocked`, reason `merge-conflict`, with the `CONFLICT` paths
and the classifier's reasons, after the run-outcome line (R5, `blocked`, `merge-conflict`).
At Phase 7, `resolved` accepts only `both-sides-append` (BR-6).

The abort fence aborts the merge and records the check `blocked`, one `--file` per
`CONFLICT` path:

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/base_check.py" abort --root '<worktree>' --integration-branch '<integrationBranch>' --state '<state>' --phase '<phase>' --file '<path>'
```

## After a base merge (BR-7)

Run targeted mode (`proceed/phases-tests.md` "Targeted mode") in the worktree. The merge
moved the merge-base, so its baseline is re-keyed to the new base SHA by itself: base work
that already failed there is `still`, never `NEW`. `tests-diff: pass` continues. A `NEW`
line after a resolved conflict counts toward that conflict's two attempts; after a clean
`merged-base`, fix it as any task-level test failure (`proceed/SKILL.md` Error Handling).
At Phase 7, push the branch after the merge, before the CI wait, so CI runs on the code
that will ship.

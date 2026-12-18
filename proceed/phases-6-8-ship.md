---
parent: proceed
phases: "6-8"
---

# /proceed — Phases 6–8: Ship

Companion to `proceed/SKILL.md`. These three phases package verified work
into PRs (one per touched repo), sanity-check each PR, then merge in
configured order, deploy, and capture knowledge via `/wrapup`. SKILL.md
keeps a one-paragraph summary of each; the per-step PR body templates,
merge sequencing, and terminal-state contract live here.

**Lite lane (REQ-652):** these phases run on a lite REQ too, with three
differences, all detailed in `proceed/phases-lite.md`: Phase 6 uses the lite PR
body (a `## Lane` section, no Tasks, Architecture or Reflection sections); Phase
7 re-runs the lane check if it added commits; Phase 8 re-runs the lane check
immediately before the trial-merge gate. A failed check escalates (or, for a
forced-lite REQ in a solo run, is legitimate halt #4).

---

### Phase 6: Create Pull Request(s)

**Gate**: `currentPhase` must be `6`. After completion: append `6`, set `currentPhase=7`.

**Goal**: Package the work into reviewable PRs — one PR per touched repo.

**Precondition (full lane, REQ-722 BR-8):** before step 1, run the disposition check in
`proceed/phases-cross-family.md` "Phase 6". `cross_family.py check-dispositions` must exit 0
before any PR is readied. Exit 1 sends you back to Phase 5 Step C for the `cross-family`
findings it lists, then to this check again; it is not a halt point (ADR-5).
The arbiter's binding check in `proceed/phases-arbiter.md` "Phase 6" (REQ-723 BR-7) must
exit 0 beside it, before any PR is readied; its exit 1 sends you back to Phase 5 Step C
the same way, and is not a halt point either. So must the spec attack's binding check in
`proceed/phases-adversary.md` "Phase 6" (REQ-740): its exit 1 sends you back to the step
that file's resume table names, and is not a halt point of its own.
So must the panel route's check in `proceed/phases-panel-route.md` "Phase 6" (REQ-745
BR-10), once per touched repo: its exit 1 sends you back to Phase 5 to dispatch the reviewer
whose skip no longer holds, and is not a halt point either.

1. For each touched repo:
   - Inside that repo's worktree, ensure all changes are committed and push the feature branch: `git -C <worktree> push -u origin feat/REQ-xxx-short-description`
2. Set the requirement status to `complete` in its frontmatter (primary repo only).

   <!-- retrieval-status: lifecycle-write -->
   - `complete` — the terminal REQ status written by this step
   <!-- /retrieval-status -->

   Declared for `tools/lint-skills`'s `retrieval-status-parity` check: any status
   this phase writes must remain retrievable by `/spec` Step 1.6 (BUG-194).

3. **Flip each touched repo's draft PR (opened at Step 0, step 8a) to ready** with `adlc_forge_pr_ready <prNumber>` (read `prNumber`/`prUrl` from `pipeline-state.json`) — do **NOT** create a new PR (REQ-483 BR-2). **Fallback (LESSON-004):** if `prNumber` is absent (a pipeline started before draft-PR-early), `adlc_forge_pr_create --base <integrationBranch>` instead (never default base to `main`). Then set the full body **preserving the `adlc-footprint` block** `/architect` published — read the current body, extract the fenced footprint block, and re-append it to the new body, and drop the Step-0 `[WIP]` title prefix:
   ```sh
   ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
   if [ -f .adlc/partials/forge.sh ]; then . .adlc/partials/forge.sh; else . "$ADLC_TOOLKIT_ROOT/partials/forge.sh"; fi
   tick=$(printf '\140\140\140')
   tmp=$(mktemp "${TMPDIR:-/tmp}/prbody.XXXXXX"); trap 'rm -f "$tmp"' EXIT
   fp=$(adlc_forge_pr_view "$prNumber" --json body -q .body 2>/dev/null | sed -n "/^${tick}adlc-footprint/,/^${tick}/{ /^${tick}/d; p; }")
   { printf '%s\n' "$NEW_BODY"; [ -n "$fp" ] && printf '\n%sadlc-footprint\n%s\n%s\n' "$tick" "$fp" "$tick"; } > "$tmp"
   adlc_forge_pr_edit "$prNumber" --body-file "$tmp" --title "$FINAL_TITLE" && adlc_forge_pr_ready "$prNumber"
   ```
   `$NEW_BODY` is the template below; `$FINAL_TITLE` drops the `[WIP]` prefix. The fence's last line flips the PR to ready once the edit has succeeded (`&&`, so a failed edit is still the fence's status), which is a no-op on a PR that already is ready: under `/sprint --exec` the fence runner runs this fence and nothing else can call the forge, so without that line the PR reached the merge gate as a draft, which a forge refuses to merge (BUG-287). In cross-repo mode, ready the primary repo's PR **last** so its body can link to all sibling PRs.
   - **Title (per repo)**: Short description referencing the REQ, tagged with the repo id when cross-repo (e.g., `feat(api): new endpoint [REQ-023]`).
   - **Body (per repo)**:
     ```
     ## Summary
     [2-3 bullet points describing what was built in THIS repo]

     ## Requirement
     REQ-xxx: [requirement title]
     Primary repo: <primary-repo-id>
     [Only on a REQ that escalated from the lite lane:
      Lane: full, escalated from lite — <lane_escalated>]

     ## Related PRs (cross-repo)
     [Populated for siblings and also in the primary once its PR is created last.
      Omit entirely in single-repo mode.]
     - api: <url>
     - web: <url>

     ## Tasks Completed (this repo)
     - [x] TASK-001: [title]
     - [x] TASK-002: [title]

     ## Architecture Decisions
     [Key ADRs or "No architectural changes needed"]

     ## Test Coverage
     [Summary of tests added/modified in THIS repo]

     ## Adversary
     [On the full lane, replace this heading and line with what the spec attack's
      PR-section fence prints, verbatim; it starts with this heading (fence:
      `proceed/phases-adversary.md` "Phase 6"). Never written by hand: it gives the
      verdict, the counts by severity and by disposition, each finding not fixed, and
      the skip reason in one line when the attack did not run.]

     ## Cross-family review
     [On the full lane, replace this heading and line with what `cross_family.py pr-section
      --state <state>` prints, verbatim; it starts with this heading (fence:
      `proceed/phases-cross-family.md` "Phase 6"). Never written by hand: it says per
      repo whether the review ran or why it was skipped, and lists declined findings.]

     ## Arbiter
     [On the full lane, replace this heading and line with what the arbiter's PR-section
      fence prints, verbatim; it starts with this heading (fence: `proceed/phases-arbiter.md`
      "Phase 6"). Never written by hand: it gives the verdict counts per pass, every
      refuted finding with its evidence, rejected verdicts, unresolved findings and the
      skip reason when the arbiter did not run.]

     ## Verify
     [Per-repo findings, how many were fixed and any deferred. On the full lane, then
      what the panel route's PR-section fence prints, verbatim; it starts with
      `### Panel route` (fence: `proceed/phases-panel-route.md` "Phase 6"). Never
      written by hand: it lists each skipped reviewer with its repo, rule and reason,
      or says the whole panel was dispatched.]

     ## Reflection Notes
     [Key observations from the reflect phase — risks, assumptions, follow-ups]

     ## Merge Order
     [Only when cross-repo. List the mergeOrder from pipeline-state.json so
      reviewers know which PR merges first.]
     ```
4. The PR URL was recorded at Step 0 (step 8a); confirm `repos[<id>].prUrl` is set (record it now only if absent — old-format state).
5. After the last PR is **readied**, go back and edit sibling PRs' bodies (`adlc_forge_pr_edit`) to add the cross-repo "Related PRs" section now that every URL is known (preserve each PR's `adlc-footprint` block as in step 3).
6. Report all PR URLs to the user, grouped by repo and in `mergeOrder` sequence.

---

### Phase 7: PR Cleanup & CI

**Gate**: `currentPhase` must be `7`. After completion: append `7`, set `currentPhase=8`.

**Goal**: Lightweight sanity check on each PR — the full code review already happened in Phase 5. Do NOT re-run `/review` (`/adlc:review` on the plugin install).

Do all the steps below **for every touched repo's PR**:

0. **Base check (REQ-747).** Before anything else, read `proceed/phases-base-check.md` and run its check with `--phase 7`. `none` continues; `merged-base` merges a clean overlap, which you push before step 1 so CI runs on the code that will ship; a conflict is not resolved here in a solo run (legitimate halt #3, R5 `merge-conflict`), and a `/sprint` runner applies only the bounded keep-both rule, else `blocked`; `setup-error` is recorded and continues.

1. Review the full PR diff, read from the local repository: the PR merges the pushed branch into the integration branch, so its diff is the three-dot, rename-aware diff from `origin/<integrationBranch>` to `HEAD`, once both refs are fetched and `HEAD` is the pushed head. Run this fence from that repo's worktree, with the literal values from state (`<worktree>` is `repos[<id>].worktree`, `<branch>` its branch). They sit inside single quotes, so write any `'` in a value as `'\''`:
   ```sh
   wt='<worktree>'; ib='<integrationBranch>'; br='<branch>'
   if ! git -C "$wt" fetch origin "+refs/heads/${ib}:refs/remotes/origin/${ib}" "+refs/heads/${br}:refs/remotes/origin/${br}"; then
     printf 'pr_diff=error\ndetail=fetch of origin/%s or origin/%s failed\n' "$ib" "$br"; rc=2
   elif [ "$(git -C "$wt" rev-parse HEAD)" != "$(git -C "$wt" rev-parse "origin/$br")" ]; then
     printf 'pr_diff=error\ndetail=HEAD is not origin/%s, push first: the PR shows the remote head\n' "$br"; rc=2
   else
     git -C "$wt" -c core.pager=cat diff -M --no-ext-diff --no-textconv "origin/$ib...HEAD"; rc=$?
   fi
   echo "pr_diff_rc=$rc"
   ```
   The fetch names each ref's destination, as the lane check's does, so it works in a `--single-branch` clone too. A `pr_diff=error` line comes with no diff: push the branch, or fix the fetch, and run the fence again.
2. Check for:
   - Stray debug logs, TODOs, or commented-out code
   - Files that shouldn't have been included (secrets, generated files, unrelated changes)
   - Commit message consistency and cleanliness
   - That the PR description accurately reflects the changes
   - Cross-repo consistency: if a sibling PR changes an API contract, verify this PR's corresponding consumer/producer code matches
3. If issues are found:
   - Fix inside the owning repo's worktree, commit with message: `fix(scope): PR cleanup [REQ-xxx]`
   - Push that worktree's branch: `git -C <worktree> push`
4. Read each PR's CI through the forge adapter, from that repo's worktree. `<prNumber>` is `repos[<id>].prNumber`, and `<ciWait>` is the seconds the fence waits before its one read:
   ```sh
   ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
   if [ -f .adlc/partials/forge.sh ]; then . .adlc/partials/forge.sh; else . "$ADLC_TOOLKIT_ROOT/partials/forge.sh"; fi
   sleep '<ciWait>'
   adlc_forge_pr_checks '<prNumber>'
   ```
   The wait between reads is yours; the fence reads no config. Before the first read, read two keys of `.adlc/config.yml` with your file tool: `proceed.ci.max_reads` (default 20), the most reads you make in all, and `proceed.ci.interval_s` (default 30), the seconds between two reads. An interval above 60 is read as 60. Pass `0` as `<ciWait>` on the first read and the interval on every later one, so one call lasts at most the interval, the fence runner's own read of the PR (at most 20 seconds, under `/sprint --exec`) and one forge read. The first line printed is the verdict, `checks=<pass|fail|pending|none>`, and each `check=<state>` line after it names one check. Act on the verdict:
   - `pass`: CI is green, and the end-of-phase line says so.
   - `none`: a first `none` is not final, since the forge may not have registered the checks for the push yet: read once more after one interval. A second `none` in a row means no CI checks are reported. The end-of-phase line says so, and the phase continues. Any other answer on that read is handled as that verdict.
   - `fail`: name the failing checks (the `check=fail` lines) and handle them as a Phase 7 issue: fix, commit and push as in step 3, then read again as for `pending`. With no read left, push the fix all the same: the `ci-failed` entry then names the checks as read before that push.
   - `pending`: read again with `<ciWait>` set to `proceed.ci.interval_s`, at most `proceed.ci.max_reads` reads in all.

   A forge error (an `error_class=` line and a non-zero status) is no verdict and never green: read once more after one interval. The one exception is `error_class=api-refused` (BUG-332): the forge refused the read by policy, no later read gets past it, so it ends the wait at once, on that read, as `ci-unread`, by the rule below. Past `proceed.ci.max_reads`, one such read is made in all, after a forge error or a first `none`: unless it is `pass` or a second `none` in a row, it ends the wait as its own answer does (`pending` as `ci-pending`, `fail` as `ci-failed`, a forge error as `ci-unread`). **One rule ends the wait without green:** when the reads run out, or a forge error answers twice in a row (or `api-refused` once), with no `pass` and no second `none`, the phase never reports green and the run does not leave Phase 7. A solo run asks the operator whether to keep waiting, naming the checks: the pending ones, the failing ones, or the error class. With no operator present (subagent mode: a `/sprint` runner, legacy or `--exec`) the run stops and reports `blocked`, with one `blockers` entry whose `reason` names the ending:
   - checks still pending on the last read: `{"reason": "ci-pending", "pendingChecks": [<the name on each check=pending line>], "reads": <reads made>, "detail": "CI checks still pending after <reads made> reads: <names>"}`
   - checks still failing on the last read: `{"reason": "ci-failed", "failingChecks": [<the name on each check=fail line>], "reads": <reads made>, "detail": "CI checks still failing after <reads made> reads: <names>"}`
   - a forge error on two reads in a row, `api-refused` on one, or a forge error on the one read past the last: `{"reason": "ci-unread", "reads": <reads made>, "detail": "<the error_class read>"}`
5. **Lite lane:** if steps 3–4 added any commit, re-run the lane check (`proceed/phases-lite.md` "The lane check") before leaving this phase (REQ-652 AC-16).

**End-of-phase log**: Emit one line per PR — "<repo-id>: clean, CI green" on `pass`, or "<repo-id>: clean, no CI checks reported" on `none` — followed by an aggregate "All N PRs ready for merge". A CI wait that ended without either never reaches this line (step 4). Continue to Phase 8 immediately.

---

### Phase 8: Wrapup

**Gate**: `currentPhase` must be `8` and `7` must be in `completedPhases`. After completion: append `8`, set `"completed": true`.

**Goal**: Merge, deploy, capture knowledge, and close out the feature.

**Completion claim** (terminal state contract): the run's final report MUST lead with **exactly one** tag from `{merged, pr-ready, blocked, failed}`. Its first line is the tag alone, in bold (`**merged**`, `**pr-ready**`, `**blocked**` or `**failed**`), and the explanation starts on the next line. A tag named only inside a sentence is no tag (BUG-341):

| Tag | Required preconditions |
|---|---|
| `merged` | All touched-repo PRs are `MERGED` (verifiable via `adlc_forge_pr_view <prUrl> --fields state,mergedAt`, or `gh pr view --json state,mergedAt` on GitHub). `repos[<id>].merged == true` for every touched repo. |
| `pr-ready` | All touched-repo PRs are `OPEN`, `MERGEABLE`, all required CI green. Used in cross-repo mode when the orchestrator owns merge sequencing, or in single-repo mode when the run is explicitly told not to merge. |
| `blocked` | Blocker requires human input. `pipeline-state.json.blockers` populated. |
| `failed` | Pipeline failed past automatic recovery. Failure details in `pipeline-state.json.notes`. |

A vague "Pipeline complete" claim without one of these tags is a protocol violation. When dispatched by `/sprint`, the orchestrator will reject untagged claims and treat them as `blocked`.

**Lite lane — lane check first (REQ-652 BR-6).** On a REQ still on the lite lane, run the lane check (`proceed/phases-lite.md` "The lane check") immediately before the trial-merge gate below. A failure escalates, or is legitimate halt #4 for a forced-lite REQ in a solo run; either way do not merge.

**Pre-merge trial-merge gate (REQ-483, BR-9/BR-16 — authoritative).** Before merging, first **`git -C <repos[<id>].worktree> fetch origin <integrationBranch>`** — the gate MUST test the *current* tip; a stale local ref gives a false pass (LESSON-036). Then source `partials/trial-merge.sh` (the guarded spelling from conventions.md "Bash in skills") and run `adlc_trial_merge "<repos[<id>].worktree>" origin/<integrationBranch>`, branching on the return code: **rc=1** (real conflict, files on stdout) → **solo:** do NOT merge: return the `blocked` terminal, populate `pipeline-state.json.blockers` with `{blockedBy, conflictFiles, unblockCondition}` ("resume after <blocker> merges, then rebase"), and emit the run-outcome line (R5, `blocked`, `merge-conflict`) — legitimate halt #3. **Under `/sprint`:** first run the bounded keep-both path (`agents/pipeline-runner.md` "Bounded resolution (BUG-207)", `partials/conflict-bound.sh`): if every conflicted file is an append-point collision, resolve keep-both, verify, append the `conflictsResolved` entry, push, and **re-run this gate** — it must return rc=0 before you merge, and on a lite REQ re-run the lane check too, since the resolution commit changed the diff; otherwise abort and halt `blocked` as in solo. **rc=0** → proceed to the merge below. **rc=2/3** (uncommitted worktree / unfetched-or-bad ref) → surface as `failed`, NOT `blocked` (it is a setup error, not a conflict). A footprint overlap alone never blocks — only rc=1 does (resolution is rebase, never a "merge anyway" — ethos #6).

**`blockers` entry shape (REQ-485 additions).** The entry written on rc=1 carries, beyond `{blockedBy, conflictFiles, unblockCondition}`, three fields the `/sprint` orchestrator's auto-rebase/resume pass reads and updates: `holdState` (`held` \| `rebasing` \| `resumed` \| `re-halted` \| `needs-manual-rebase`), `rebaseAttempts` (capped at the retry bound — default 1, config `auto_rebase_max_attempts`), and `resolvedBlocker` (the now-merged blocker id after a post-merge materialized conflict). On a rc=1 halt set `holdState: "held"` and `rebaseAttempts: 0`. See `agents/pipeline-runner.md` "Blocker Handling" for the full table.

**Clear-on-resolve (REQ-485 BR-11).** When this merge is the resume of a previously-held REQ (the orchestrator auto-rebased it cleanly after its blocker merged), the same write that sets `repos[<id>].merged = true` MUST also **clear this REQ's `blockers` entry** (transition `holdState` to `resumed`, then remove the entry). Setting `merged = true` and clearing `blockers` are distinct writes; historically only the former was done. The clear is the idempotency anchor for the unblock pass (it considers ONLY REQs whose `blockers` entry is still present), so a later blocker-merged event does not re-process an already-merged REQ. **If the rebase that brought this REQ here required a resolution** — the entry's `holdState` was `re-halted` or `needs-manual-rebase` and someone resolved the materialized conflict before resuming — the same write also appends a `conflictsResolved` entry (`resolvedBy: "user"` unless you resolved it yourself; schema in `agents/pipeline-runner.md`, BUG-212). A clean auto-rebase appends nothing. And if **you** resolve a conflict in your own Phase 7/8 rather than halting, append the entry *at that moment*, before the merge — not here.

**Step 8a — Merge. Topology decides only *who merges*, never whether the
close-out runs.** Both branches below converge on Step 8b, which is not
optional for either.

- **Single-repo REQ** (one touched repo): the pipeline owns the merge in this phase. Run `adlc_forge_pr_merge <prUrl> --squash --delete-branch` (sourcing `partials/forge.sh` in the same fence) from the parent repo path (`repos[<id>].path`), NOT from the worktree. If the harness refuses the merge, hand it to the operator as `partials/forge.md` "A refused merge" says (BUG-313). The adapter deletes only the remote branch and never hands `--delete-branch` to gh, whose local cleanup removes the worktree holding the branch, and the gitignored state file with it (BUG-252). The worktree is Step 8b's to remove. Set `repos[<id>].merged = true` in state immediately. Terminal claim is `merged`. **Then continue to Step 8b** — the merge is not the end of the phase.
- **Cross-repo REQ** (multiple touched repos): walk `mergeOrder` from `pipeline-state.json`. For each repo id in order:
  - Skip if `repos[<id>].merged == true` (already merged — recovering from an interrupted run).
  - Merge that repo's PR (`adlc_forge_pr_merge <prUrl> --squash` or the project's configured merge strategy). If the harness refuses the merge, hand it to the operator as `partials/forge.md` "A refused merge" says (BUG-313).
  - Wait for the merge to land, then set `repos[<id>].merged = true` in state.
  - If the next repo's PR was opened against `main` and depends on the just-merged changes being present, trigger a rebase/retarget before merging it. When siblings were developed in parallel worktrees against the same pre-REQ main, this is usually a no-op — but surface any auto-merge failure to the user as a conflict halt (legitimate halt #3).

  Terminal claim is `merged` after all repos land, or `pr-ready` if dispatched by an orchestrator that owns merge sequencing (see Step 8c).

**Step 8b — Close out (runs in BOTH topologies).** Do not skip any of these
because the REQ touched only one repo.

**First, carry the run's state to the primary-path copy (REQ-648)** — before
`/wrapup` writes anything there, so no partial write can shadow a key:
`proceed/phases-telemetry.md` **Run-outcome telemetry** R4. It copies every key of the
worktree copy that the primary-path copy lacks (`startedAt`, `repos`,
`phaseHistory`, …) and keeps the primary-path copy's own (`lessons`, `harness`,
`validateAttempts`, `verify`), so the record the run-outcome line is built from
survives step 3's teardown.

1. Run `/wrapup` with the REQ ID from the primary repo. In cross-repo mode, also pass the list of touched repos so `/wrapup` can:
   - Update ADLC artifacts (spec, decisions, knowledge) in the primary
   - Trigger deploys for each deployable touched repo
   - Emit a ship summary spanning all repos
2. **Write the terminal state record — before any worktree is torn down.**
   `/wrapup` writes it (see `wrapup/SKILL.md` Step 3.5); verify it landed, and
   write what is missing, with Phase 8's boundary call, `adlc phase end 8`
   (REQ-748, `proceed/phases-state.md` "The boundary call"). It targets the
   **primary repo's** copy at
   `<repos[<primary>].path>/.adlc/specs/REQ-xxx-*/pipeline-state.json` — never
   the worktree's, which step 3 is about to delete. It writes each field below
   only where it is missing, and when `/wrapup` wrote all five it changes nothing.
   `<run-state>` is the worktree's state file and `<state>` the primary repo's copy.
   All five must hold:
   - `"completed": true`
   - `"currentPhase": 8`
   - `8` appended to `completedPhases`
   - a `phaseHistory` entry for phase 8 naming the merge commit
   - `repos[<id>].merged == true` for every touched repo

   A run that merged its PR but left `completed:false` has produced a state
   file that contradicts the repo. The call prints the record's `currentPhase=` and
   `completedPhases=` once written; confirm them rather than assuming the write
   landed. This fence does not run on reading this file: it waits for `/wrapup`
   to return, and runs before step 3. `<merge-sha>` is the squash-merge commit on
   the integration branch.

   ```sh
   ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
   command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" phase end 8 --state "<run-state>" --outcome-state "<state>" --merge-commit "<merge-sha>"
   ```
3. Remove the worktree in each touched repo using the absolute path from state: `git -C <repo-path> worktree remove <repos[<id>].worktree>`. Do NOT use the relative `.worktrees/REQ-xxx` form here. Then delete the local feature branch the squash-merge left behind (`git -C <repo-path> branch -D <branch>`): the merge deleted only the remote one (BUG-252).
4. Emit the run-outcome line (REQ-648 BR-2): `proceed/phases-telemetry.md`
   **Run-outcome telemetry** R5 with `--terminal merged`, engine `solo` (or
   `legacy` in subagent mode). It reads the primary-path copy, so the teardown
   in step 3 cannot change its counts. The pipeline is now complete.

**Step 8c — When the terminal is `pr-ready`, name the reconciler.** A
`pr-ready` claim means someone else merges: the `/sprint` orchestrator, or a
human on a user-reserved merge. `completed:false` is correct at that moment and
becomes wrong the instant the PR lands, so the run MUST record who closes it —
append to `pipeline-state.json.notes`: `terminal pr-ready; <orchestrator |
user> owns the merge and the Step 8b close-out`. Then emit the run-outcome
line (R5, `--terminal pr-ready`); the actor that later merges emits `merged`,
and readers keep the latest line per REQ. Whoever performs that merge
owns Step 8b in full, and runs it as `/wrapup REQ-xxx --close-out` (BUG-249):
the close-out-only mode, in a dedicated `.worktrees/REQ-xxx-close-out`
worktree, because that actor did not implement the REQ and must not re-merge or
deploy. Without this the state file is stranded permanently: nothing else in the
pipeline revisits a REQ once the run has exited.

**End-of-phase log**: Emit the ship summary from wrapup including per-repo merge confirmations and deployment status. Pipeline complete.

---
id: BUG-318
title: "A full-lane cross-repo REQ leaves a pushed feat/REQ-xxx branch on the origin of every sibling no task touches"
status: resolved
severity: medium
created: 2026-12-06
updated: 2026-12-06
component: "proceed/phase-0-setup"
domain: "adlc"
stack: ["git", "markdown", "sh"]
concerns: ["correctness", "hygiene"]
tags: [proceed, cross-repo, sibling, draft-pr, remote-branch, push, prune, phase-0, phase-2, sprint-exec]
introduced_by: []
attribution: none
regression_tests: ["tools/adlc/tests/test_bug318_sibling_push_deferred.py"]
---

## Description

In a cross-repo project, `/proceed` Step 0 item 3 (`proceed/phase-0-setup.md`) treats every configured repo as touched on a fresh full-lane run, because no task exists yet. Item 8a then pushed the `feat/REQ-xxx-<slug>` branch of every touched repo and opened a draft PR for it, siblings included.

Phase 2's reconcile step (`proceed/phases-1-3-validation.md` Phase 2 item 3) later finds that a sibling has no task and prunes it. The prune removes the worktree and, since BUG-317, the local branch. It touches no remote, and Phase 8 deletes branches only in touched repos, so the branch item 8a pushed stays on the sibling's `origin`. Where the forge accepted the draft PR, that stays open too. GitHub usually refuses a draft PR for a branch with no commits (LESSON-390), so the usual leftover is a stray remote branch.

`/sprint --exec` has the same gap. Its sessions run item 8a as written, and `sprint_exec.cleanup` deletes only each repo's local branch (`branch -D`) and prunes remote-tracking refs: it deletes no remote branch.

The BUG-312 hand-over note flagged this as a follow-up: "defer sibling worktrees and draft PRs until Phase 2 knows which repos are touched". BUG-317 handled the worktrees and local branches.

## Reproduction Steps

1. A primary repo whose `.adlc/config.yml` lists at least one sibling.
2. A full-lane spec whose work lives only in the primary. Run `/proceed REQ-xxx`.
3. Step 0 item 8a pushes `feat/REQ-xxx-<slug>` to the sibling's origin.
4. Phase 2 writes tasks for the primary alone, and the reconcile step prunes the sibling.
5. `git -C <sibling> ls-remote --heads origin 'feat/REQ-xxx-*'` still prints the branch after the pipeline ends.

## Expected Behavior

A sibling no task touches gets nothing on its remote: no branch and no draft PR.

## Actual Behavior

The sibling's origin keeps a `feat/REQ-xxx-<slug>` branch with no commit of its own, plus a draft PR when the forge accepted one.

## Environment

- Platform: any harness running `/proceed` or `/sprint` (solo, pipeline-runner, or `--exec`)
- Version: toolkit at f871c5f (BUG-317 merged)

## Root Cause

Prior lessons consulted:
- LESSON-934 — In mirrored multi-repo configs, a value inferred from a repo's config signals may be another repo's echo: confirm it against that repo's own remote before acting on it (score 4)
- LESSON-390 — Draft-PR-early cannot open on a zero-commit branch — defer to the first commit, by design (score 4)
- LESSON-903 — A second attempt inherits what the first left behind: time it from its own start, and make a create ask the system of record, not a note the agent was to write (score 3)
- LESSON-891 — A test double written from the system's side supplies what the real actor cannot: run the whole flow once with the real actor, against a double no kinder than the real service (score 3)
- LESSON-604 — A spec's Retrieved Context is frozen at spec time — re-run retrieval at implementation time or you will rediscover a lesson captured in the gap (score 3)

Item 8a acted on a touched set that item 3 itself calls "best-effort … confirmed after Phase 2". It turned an assumption into a remote footprint, and Phase 2's prune can undo only local state. LESSON-934 describes the same shape: an inferred value (here "this sibling is touched") must be confirmed before anything acts on it outside the machine. LESSON-390 explains why the stray is usually a bare branch rather than a PR.

`introduced_by` is empty: `adlc_attr_blame_reqs` returned no candidate for item 8a's line, because the commits that last rewrote it (REQ-661's progressive-disclosure split, e51b457, and later edits) carry no REQ trailer for this behavior. The behavior dates from REQ-483's draft-PR-early (12185bc), which predates the trailer convention.

## Resolution

The fix defers a sibling's push and draft PR until Phase 2 confirms the sibling is touched. Nothing is pushed for a sibling that may be pruned, so the prune never needs to touch a remote. Deleting the pushed branch during the prune would have put a one-way remote delete into an automatic step.

- **Step 0 item 3** now says a sibling with no task yet is only assumed touched, and that item 8a pushes nothing for it until Phase 2.
- **Step 0 item 8a** pushes and opens a draft PR for the primary, and for a sibling only when item 3 read its `touched: true` from task files (a resume, or tasks written before `/proceed`). It skips a sibling item 3 only assumed touched, and says why (BUG-318).
- **Phase 2 item 3**: a touched sibling with no `repos[<id>].prNumber` now gets its branch pushed and its draft PR opened with item 8a's two fences, and the PR is recorded as item 8a records it. `/architect` Step 5 ran before that PR existed and skipped the repo, so its footprint fence runs again for that repo. A zero-commit refusal defers the PR to Phase 6's fallback (LESSON-390), which already creates a PR for a touched repo with no `prNumber`.
- **Phase 2's prune** says it touches no remote. A sibling pushed by a run whose Step 0 predates this fix keeps its branch and PR: the prune names both in the end-of-phase log for the operator to delete.
- **`tools/adlc/exec_prompt.py`**: the `_VALIDATION_PAIRS` anchor for the prune bullet now includes the new sentences. The exec view still replaces the whole bullet with the orchestrator-cleanup text. `_PHASE0_PAIRS` anchors are unchanged and still match once.

`/sprint --exec` is covered by the same text. Exec sessions read item 8a and Phase 2 item 3 from these companions, and the exec rewrites leave the deferral in place (`test_the_exec_view_carries_the_deferral`). The engine never pushes a REQ branch at launch, and its plan reads PRs only for touched repos (`_touched`), so a sibling with no PR changes nothing there. `fence_census.py --check` passes unchanged because no fence body moved.

## Regression Test

- Test path(s): `tools/adlc/tests/test_bug318_sibling_push_deferred.py` (cites BUG-318)
- Command run: `python3 -m pytest -q tests/test_bug318_sibling_push_deferred.py` (from `tools/adlc`)
- Without the fix: fails, 5 of 8. First failing assertion: `assert "BUG-318" in item8a` in `test_item8a_pushes_no_sibling_step0_only_assumed_touched`. `test_the_exec_view_carries_the_deferral` fails on `assert "only assumed touched" in phase0`.
- With the fix: passes, 8 of 8.

The project's `bugfix.regression_test` mode is `off` (no `.adlc/config.yml`), so this record is voluntary.

## Files Changed

- `proceed/phase-0-setup.md`: item 3 marks a task-less sibling as only assumed touched, and item 8a skips it.
- `proceed/phases-1-3-validation.md`: Phase 2 item 3 pushes a confirmed sibling, opens its draft PR and republishes its footprint. The prune names a branch a pre-fix run pushed.
- `tools/adlc/exec_prompt.py`: the `_VALIDATION_PAIRS` prune anchor follows the new text.
- `tools/adlc/tests/test_bug318_sibling_push_deferred.py`: the regression test, covering the skill text, the exec view, and the deferral run against throwaway repos.

## Deployment

No deploy target: the toolkit ships from `main`. Merged 2026-12-06 as `4173fc2` (PR #404, squash of `140b1e6`, merge pinned to that head). Consumers pick it up by re-syncing vendored copies (`/template-drift`).

Regression gate: off for this project (no `.adlc/config.yml` on `main`), so Step 0 ran nothing.

## Lessons

- `.adlc/knowledge/lessons/LESSON-941-no-remote-footprint-on-assumed-scope.md`: create no remote footprint for a unit whose scope is still assumed, because an automatic prune undoes only local state.

---
id: BUG-317
title: "A lite REQ in a cross-repo project leaves an empty feat/REQ-xxx branch in every sibling repo"
status: resolved
severity: medium
created: 2026-12-05
updated: 2026-12-06
component: "proceed/phase-0-setup"
domain: "adlc"
stack: ["git", "markdown", "sh"]
concerns: ["correctness", "hygiene"]
tags: [proceed, lite-lane, cross-repo, sibling, worktree, branch, prune, phase-0, phase-2]
introduced_by: [REQ-652]
attribution: derived
---

## Description

In a cross-repo project (one whose `.adlc/config.yml` lists sibling repos), `/proceed` Step 0 creates a `.worktrees/REQ-xxx` worktree and a local `feat/REQ-xxx-<slug>` branch in every configured repo, because no tasks exist yet. A lite REQ is single-repo by definition, so the lite setup (`proceed/phases-lite.md` Step 0 additions item 6) removes each sibling worktree with `git worktree remove`. It never deletes the sibling branch, and Phase 8's cleanup deletes branches only in touched repos, so the branch stays.

Seen 2026-12-05 in atelier-fashion's REQ-737: `infrastructure`, `admin-api` and `atelier-web` each kept a `feat/REQ-737-document-snake-case-converter` branch with no commit of its own. The REQ-655 Codex dogfood (finding 4) and the REQ-656 Copilot dogfood saw the same sibling worktrees opened across four repos.

The full lane has the same gap at Phase 2's reconcile step (`proceed/phases-1-3-validation.md` Phase 2 item 3), which prunes an untouched sibling's worktree and not its branch.

## Reproduction Steps

1. A primary repo whose `.adlc/config.yml` lists one or more siblings.
2. A spec with `lane: "lite"`; run `/proceed REQ-xxx`.
3. Step 0 item 5 runs `git -C <sibling> worktree add -b feat/REQ-xxx-<slug> <sibling>/.worktrees/REQ-xxx origin/<integration-branch>` for every sibling.
4. The lite setup runs `git -C <sibling> worktree remove <sibling>/.worktrees/REQ-xxx`.
5. `git -C <sibling> branch --list 'feat/REQ-xxx-*'` still lists the branch after the run ends.

## Expected Behavior

A lite REQ creates nothing in a sibling repo. Wherever a sibling is pruned, its worktree and its branch both go, unless the branch holds a commit that no origin branch has.

## Actual Behavior

Every sibling keeps an empty local `feat/REQ-xxx-<slug>` branch per lite REQ, and per full-lane REQ that turns out not to touch it.

## Environment

- Platform: any harness that runs `/proceed` from the skill text (seen on Claude Code, Codex and Copilot)
- Version: toolkit `ad6733c`

## Root Cause

Prior lessons consulted:
- LESSON-934 — In mirrored multi-repo configs, a value inferred from a repo's config signals may be another repo's echo: confirm it against that repo's own remote before acting on it (score 8)
- LESSON-716 — A validator for a format another reader consumes must parse the way that reader does (score 6)
- LESSON-719 — Decide resume from the progress record, not from whether a setup object exists (score 6)
- LESSON-465 — A partially-synced repo looks healthy — vendored-surface drift must be verified per-file against canonical (score 6)
- LESSON-391 — Review and cleanup must diff against origin/<integration>, not local main (score 6)

LESSON-719 shaped the fix's fresh-or-resume test (the progress record decides), and LESSON-391 its "no commit outside origin" test (remote refs, after Step 0's fetch, never local `main`). None describes this failure.

Two instructions, one gap each:

1. `proceed/phase-0-setup.md` item 3 assumes every configured repo is touched when no tasks exist, and items 4 to 5 create a worktree and a `feat/REQ-xxx-<slug>` branch in each. Step 0 has the spec in hand (item 1's preflight reads it) and the lite lane says the REQ is single-repo, but the lane is read only at item 8, after the worktrees exist.
2. Every prune of an untouched sibling removes only the worktree: the lite setup (`proceed/phases-lite.md` Step 0 additions item 6, from REQ-652) and Phase 2's reconcile (`proceed/phases-1-3-validation.md` Phase 2 item 3). `git worktree remove` never deletes a branch, and Phase 8's cleanup (`proceed/phases-6-8-ship.md` item 3, BUG-252) runs `branch -D` only in touched repos.

The `/sprint --exec` engine is not affected: it creates every working copy before launch and its `cleanup` removes each one and runs `branch -D` on the REQ branch in every repo (`tools/adlc/sprint_exec.py` `cleanup`). Its prompt already rewrites both prunes to "leave it, the orchestrator removes it".

Validated: in a throwaway sibling, `git worktree add -b feat/REQ-900-x .worktrees/REQ-900 origin/main` then `git worktree remove .worktrees/REQ-900` leaves `feat/REQ-900-x` listed by `git branch`.

## Resolution

- **Step 0 creates nothing in a sibling on a lite REQ.** `proceed/phase-0-setup.md` item 3 gains a bullet: on a fresh run (no worktree of the REQ holds a `pipeline-state.json`), a spec with `lane: "lite"` and no `--full` makes the touched set the primary alone, so items 4 to 8a give a sibling no fetch, worktree, branch or draft PR. A resume keeps the `touched` flags in state.
- **Phase 2's prune deletes the branch.** Phase 2 item 3 prunes an untouched sibling with a new `sh` fence: `git worktree remove`, then, gated on it with `&&`, `git branch -D` when `git rev-list -n 1 <branch> --not --remotes=origin` is empty, else a `kept <branch> in <repo>` line. A dirty worktree is refused by the remove and the branch is left whole; a missing branch is a no-op.
- **Phase 2 creates a worktree for a repo that gains a task late** (an escalated lite REQ): Step 0 items 4, 4b and 5, and its draft PR as item 8a opens it.
- **The lite setup** (`proceed/phases-lite.md` item 6) says Step 0 created no sibling, and prunes any sibling worktree that exists anyway (a run begun before this fix) with Phase 2's fence.
- `agents/pipeline-runner.md` says Step 0 creates no sibling worktree or branch for a lite REQ.
- `tools/adlc/exec_prompt.py`: the three rewrite anchors follow the new text. Under `--exec` the session is still told to leave sibling working copies to the orchestrator, and the new fence is cut from the exec view, so both census goldens are unchanged.

## Regression Test

Regression tests are off for this project (no `.adlc/config.yml`). The tests are in `tools/adlc/tests/test_bug317_sibling_branch_prune.py` and cite BUG-317.

- Command run: `cd tools/adlc && python3 -m pytest -q tests/test_bug317_sibling_branch_prune.py`
- Without the fix: 13 failed. The ten fence cases fail at `AssertionError: Phase 2 holds exactly one shell fence, the prune (BUG-317)` (Phase 2 had none), and the three text cases at `assert 'BUG-317' in ...` for Step 0 item 3, lite item 6 and Phase 2 item 3.
- With the fix: 13 passed. The fence runs for real under `sh` and `zsh` against a bare origin and a sibling clone: an empty branch is deleted, a branch whose commits origin has is deleted, a branch with a commit origin lacks is kept and named, a dirty worktree is left whole, and a missing branch is not an error.

## Files Changed

- `proceed/phase-0-setup.md` — item 3: a lite REQ touches the primary alone; the full-lane bullet says Phase 2's prune removes worktree and branch
- `proceed/phases-1-3-validation.md` — Phase 2 item 3: the prune fence, and a late worktree for a newly touched repo
- `proceed/phases-lite.md` — Step 0 additions item 6
- `agents/pipeline-runner.md` — the Step 0 lite line
- `tools/adlc/exec_prompt.py` — `_PHASE0_PAIRS`, `_VALIDATION_PAIRS`, `_LITE_PAIRS` anchors
- `tools/adlc/tests/test_bug317_sibling_branch_prune.py` — new
- `tools/adlc/tests/test_exec_prompt.py` — the changed-anchor case uses the new Phase 2 wording

## Deployment

No deploy target: the toolkit ships from `main`. Merged 2026-12-06 as `f871c5f` (PR #400, squash of `c6ddf54`). The repo runs no CI checks on PRs; the local suites listed in the PR passed. Consumers pick the fix up by re-syncing vendored copies (`/template-drift`).

Regression gate: off for this project (no `.adlc/config.yml` on `main`), so Step 0 ran nothing.

Not covered here: on a full-lane REQ, Step 0 item 8a still pushes each sibling's branch before Phase 2 knows which repos are used, so a pruned sibling's branch stays on origin. That is being fixed separately.

## Lessons

- `.adlc/knowledge/lessons/LESSON-940-teardown-must-undo-every-setup-artifact.md` — every early teardown site must undo the whole worktree-and-branch pair; read scope before creating per-repo resources

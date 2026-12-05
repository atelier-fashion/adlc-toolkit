---
id: BUG-315
title: "Three skill fences fetch with an unbraced `$ib:refs` refspec, which zsh reads as a modifier"
status: resolved
severity: high
created: 2026-12-04
updated: 2026-12-05
component: "partials/lane-check"
domain: "adlc"
stack: ["zsh", "sh", "git", "python"]
concerns: ["portability", "correctness"]
tags: [zsh, zsh-modifier, refspec, fence, lane-check, phase-7, lint-skills, lesson-335-class]
introduced_by: [REQ-719]
attribution: derived
---

## Description

REQ-719 made the lite lane check and Phase 7's PR-diff read fetch each ref with its destination named, so a `--single-branch` clone still gets `refs/remotes/origin/<branch>`. Three fences spell the refspecs with the variable unbraced before the colon:

- `proceed/phases-6-8-ship.md` line 124, the Phase 7 PR-diff fence
- `proceed/phases-lite.md` line 224, the lane check fence
- `partials/lane-check.md` line 34, the caller's documented fetch (and the same line in `partials/lane-check.sh`'s header comment)

Each reads `"+refs/heads/$ib:refs/remotes/origin/$ib" "+refs/heads/$br:refs/remotes/origin/$br"`. The Bash tool runs zsh on macOS, and zsh reads `$ib:r` as the `:r` modifier on the expansion, not as a literal colon.

Seen 2026-12-04 in the REQ-736 `/proceed` run (PR #395): copying the Phase 7 fence verbatim failed with `fatal: couldn't find remote ref refs/heads/mainefs/remotes/origin/main`.

## Reproduction Steps

1. `zsh -c 'ib=main; print -r -- "+refs/heads/$ib:refs/remotes/origin/$ib"'`
2. It prints `+refs/heads/mainefs/remotes/origin/main`. `sh` and `bash` print `+refs/heads/main:refs/remotes/origin/main`.

## Expected Behavior

The fetch fetches `refs/heads/<ib>` into `refs/remotes/origin/<ib>` (and the same for the branch) on every shell.

## Actual Behavior

Under zsh the fetch asks for a remote ref that does not exist and fails. Both fences fail closed: Phase 7 prints `pr_diff=error`, and the lite lane check ends in `check-error` on every zsh shell, so it can never pass.

## Environment

- Platform: macOS, Claude Code Bash tool (zsh)
- Version: toolkit `cbec320`

## Root Cause

Prior lessons consulted:
- LESSON-750 — A scan root can hold other checkouts that the CI and runner worktrees never have — skip them in the walk, never by filtering a test's output (score 3)
- LESSON-021 — str(OSError) embeds the absolute path — use exc.strerror for log/CI-visible output (score 3)
- LESSON-742 — A skill-text edit is input to the harnesses that parse skill text — a clean lint is not the gate; run partials/tests/run.sh on the final tree (score 2)
- LESSON-335 — Four zsh-executor/templating hazards in SKILL.md scripts: bare $<digit>, [0] arrays, unmatched globs, status= assignments (score 2)
- LESSON-910 — A guard that reads a path as text and a deletion that follows the filesystem can name two directories: resolve the path and the root it is checked against, then delete what was resolved (score 1)

LESSON-436 (not retrieved by the scorer, found by grep) describes this exact failure, from REQ-546's reservation push: in zsh, `$var:` followed by a modifier letter is an operator on the expansion, so a refspec must be written `"${var}:..."`. Its enforcement was `none`, and REQ-719 wrote the unbraced spelling again into three files. The tests that cover these fences (`tools/adlc/tests/test_lane_fence_single_branch.py`) run them through `fence-run`, under `sh`, which reads the colon literally, so they passed.

Validated: a grep of every `.md`, `.sh`, `.py` and `.yml` outside `.adlc/` for `$name:<letter>` finds only these four lines plus two comments that quote the bad spelling to warn against it (`partials/id-alloc.sh:416` and its fixture copy). The remaining hits are under `.adlc/specs` and `.adlc/knowledge`, history that no harness runs.

## Resolution

- The four lines are braced: `"+refs/heads/${ib}:refs/remotes/origin/${ib}" "+refs/heads/${br}:refs/remotes/origin/${br}"`.
- A new lint check, `zsh-modifier` (`check_zsh_modifier` in `tools/lint-skills/check.py`), flags an unbraced `$name:` followed by a letter in every shell fence, `bash` included, in skill units, `agents/*.md` and `partials/*.md`, and in `partials/*.sh` read whole file. Comment lines, single-quoted text, `\$` and `$$` are skipped: none of them is expanded. This gives LESSON-436 a structural enforcement (LESSON-012).
- `tools/adlc/tests/test_lane_fence_single_branch.py`'s `EXPLICIT_FETCH` carries the braced line.
- The two fences' census ids changed (`proceed/phases-6-8-ship.md#2`, `proceed/phases-lite.md#2`); both goldens are regenerated. Routes are unchanged.

Regression contrast: run against the pre-fix text (`git show cbec320:<file>`), `check_zsh_modifier` reports six findings, `$ib:r` and `$br:r` at `partials/lane-check.md:34`, `proceed/phases-lite.md:224` and `proceed/phases-6-8-ship.md:124`. On the fixed tree it reports none, and `sh tools/lint-skills/check.sh` exits 0.

## Regression Test

Regression tests are off for this project (no `.adlc/config.yml`). The check's tests are in `tools/lint-skills/tests/test_zsh_modifier.py`; they cite BUG-315.

## Files Changed

- `partials/lane-check.md`, `partials/lane-check.sh`, `proceed/phases-lite.md`, `proceed/phases-6-8-ship.md` — the refspecs braced
- `tools/lint-skills/check.py` — `ZSH_MODIFIER_RE`, `_zsh_modifier_hits`, `check_zsh_modifier`, wired into the unit, agents, partial-doc and partial-script walks; module docstring item 16
- `tools/lint-skills/tests/test_zsh_modifier.py`, `fixtures/zsh-modifier.md`, `fixtures/zsh-modifier-braced.md` — the flagged case in each fence label, the benign twin, the walks, the fixed files, and zsh's own expansion of both spellings
- `tools/adlc/tests/test_lane_fence_single_branch.py` — `EXPLICIT_FETCH` braced
- `harness/claude/exec-fence-census.json`, `harness/codex/exec-fence-census.json` — regenerated

## Deployment

No deploy target: the toolkit ships from `main`. Merged 2026-12-05 as `e661532` (PR #397, squash of `7fc1dc7`). Consumers pick it up by re-syncing vendored copies (`/template-drift`).

Regression gate: off for this project (no `.adlc/config.yml` on `main`), so Step 0 ran nothing.

## Lessons

NO_ENTRY: LESSON-436 already states the rule; this PR adds its enforcement, the remedy LESSON-012 prescribes.

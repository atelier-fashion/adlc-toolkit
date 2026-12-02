---
id: BUG-304
title: "An exec session on Claude cannot delete a scratch file, so a lite run fails its lane check and escalates"
status: resolved
severity: medium
created: 2026-12-01
updated: 2026-12-01
component: "adlc/tools/adlc/sprint-exec"
domain: "adlc"
stack: ["python", "claude-code"]
concerns: ["reliability", "unattended"]
tags: ["sprint-exec", "exec-prompt", "scratch-file", "arg-file", "lane-check", "deny-tier", "claude", "gitignore"]
introduced_by: [REQ-659]
attribution: derived
regression_tests: ["tools/adlc/tests/test_bug304_exec_scratch_folder.py"]
---

## Description

The exec prompt tells a session to keep scratch files inside its working copy and to "remove each with a plain `rm <path>` on a line of its own". On Claude that cannot be followed. The exec tier admits no `rm`, and `rm -f`, `-r`, `-fr` and `-rf` are denies.

The first real `/sprint --exec` run on Claude found this. It is recorded in `.adlc/research/harness-probes/claude-exec-manual.md`, section "One `/sprint --exec` run on Claude, answered and approved", fact 2 (PR #362). Launch 3 wrote its PR body to `.req900-pr-body.md` and passed it to a fence with `--arg-file`. It then could not delete the file: the `rm` was refused, and so was an `mv` into a gitignored folder. The lite lane check's clean-tree guard then answered `check-error: the worktree has uncommitted changes`. By the unattended rule the session escalated REQ-900 to the full lane and wrote an architecture and a task it did not need. The close-out could not delete its own body file either.

## Reproduction Steps

1. Run a forced-lite REQ with `adlc sprint-exec run` on the `claude` harness.
2. In Phase 6 the session writes a PR body into its working copy and passes it to the fence with `--arg-file`, as the exec notes say.
3. It runs `rm <path>`, as the refused-line note says. Claude denies it under `-p`: no allow matches it.
4. Phase 7's lane check (`partials/lane-check.sh`, `lane_check.resolve_base`) runs `git status --porcelain --untracked-files=normal`, sees the file, and returns `lane_check=error`, `trigger=check-error`.
5. The unattended rule treats the error as an escalation: the REQ goes to the full lane.

## Expected Behavior

A scratch file an exec session writes leaves the tree clean, on every harness, without the session deleting it. A lite REQ stays lite. The deny tier keeps every `rm` deny it has.

## Actual Behavior

The scratch file stays in the tree as an untracked file. The lane check refuses the dirty tree and the run escalates. On Codex the same sentence works: an `rm` with no allow runs in the sandbox, which can write the working copy, so Codex launch 13 removed its file and passed the check.

## Environment

- Platform: macOS, `adlc sprint-exec`, `claude` 2.1.316, mock forge, local bare origin
- Version: the run was on toolkit `913cae3`; the sentence is unchanged on `main` at `649216b`

## Root Cause

Prior lessons consulted:
- LESSON-920: an exec prompt cut from a skill keeps the skill's prose commands; give each one a route, or have the engine do it in the session's place
- LESSON-902: an agent's account of why it stopped is a guess when the harness refused its line

BUG-290 added the sentence for Codex (`exec_prompt.REFUSED_LINE_NOTE`). Codex launch 9 had chained `rm -f /tmp/…` with its commit and lost the line. The sentence asked for a plain `rm` with no flags, on its own line, inside the working copy. On Codex that runs: a command with no allow falls to the sandbox, and the working copy is a writable root. On Claude it does not. A command with no allow is denied under `-p` (ASSUME-021b). `harness/claude.yml` has no `rm` allow, and its `engine_deny` holds `rm -r` and `rm -fr` beside the template's `rm -f` and `rm -rf`. The sentence's fallback, "leave it and name it in your report", leaves the tree dirty. The lane check's clean-tree guard then refuses it, and it is right to: a check of the diff cannot vouch for a tree it does not see whole.

This is LESSON-920's shape: the prompt asked for a command that one adapter has no route for. Here the fix is to remove the need for the command, not to give it a route.

Attribution: `git blame` of the sentence returns BUG-290's fix (`79ff3a7`), which is no REQ. The sentence lives in REQ-659's exec prompt, and the tier that refuses it is REQ-659's Claude exec block. BUG-290 was itself attributed to REQ-659 and REQ-662, and REQ-662 (the adapter schema and the Codex block) owns no part of this. So the derived candidate is REQ-659.

**The options weighed.**
- *An exact `rm` allow scoped to a scratch folder.* Claude matches a `Bash(...)` rule against the command text, so an allow for `rm .adlc-scratch/<name>` would be a prefix rule (`Bash(rm .adlc-scratch/:*)`). It would also admit `rm .adlc-scratch/../src/app.js` and `rm .adlc-scratch/x src/app.js`. The only exact form needs the file name known when the tier is rendered, and it is not. Either way it weakens the deny tier.
- *A lane-check guard that ignores the folder.* The guard is shared with the interactive pipeline, and a gap in it is a gap for every caller. It also leaves the close-out and any other clean-tree reader to fix one by one.
- *A folder git ignores.* The engine makes `.adlc-scratch/` in each working copy with a `.gitignore` of `*`. That file ignores everything in the folder, itself included. No reader of `git status` sees the folder, so the session never needs to delete anything. Cleanup's `git worktree remove --force` already takes ignored files with the working copy, as it took launch 3's. No allow is added, and no repository config is written: no shared `info/exclude` and no `core.excludesFile`.

The third needs no new permission, so it is the fix. It is the same on every harness, Codex included, so the prompt can say one thing.

## Resolution

- `exec_surfaces.SCRATCH_DIR` (`.adlc-scratch`) and `SCRATCH_IGNORE`; `exec_surfaces.make_scratch(root)` writes `<root>/.adlc-scratch/.gitignore` whole through `guarded_write`. A symlink in the folder's place, a file there, or a hardlinked ignore file is refused, never followed. An ignore file the session edited is rewritten at the next launch.
- `SprintExec._scratch` runs for every working copy at the start of `prepare_surfaces`, after the bypass scan. So it runs before the first launch, every relaunch after an `answer`, and the close-out, on every adapter. It then asks git `ls-files --cached --others --exclude-standard -- .adlc-scratch`. Anything listed refuses the launch (`setup-error`, nothing started): a path the branch tracks in the folder would make a session's write there a change after all.
- `exec_prompt.REFUSED_LINE_NOTE`'s last sentence now sends every scratch file, a `--arg-file` body included, to `.adlc-scratch/`, never `/tmp` and never elsewhere in the tree. It says git ignores the folder and the engine removes it, so the session deletes nothing and commits nothing there. The `--arg-file` sentence of the exec notes names the folder in place of "delete it afterwards".
- The deny tier, `harness/claude.yml`, `templates/permissions.yml`, the lane check and the census goldens are unchanged.

Left as before:
- The fence runner's own route text still says "a file inside your working copy". The folder is inside it, and changing that text would regenerate both census goldens for no change in what is admitted.
- Phase 5's delegation step still names a `mktemp -t` file under `$TMPDIR`. It is not part of this finding.

## Regression Test

- Test path: `tools/adlc/tests/test_bug304_exec_scratch_folder.py`; every case cites this bug's id. `test_bug290_refused_chained_line.py` pins the note's new sentence.
- Command run: `python3 -m pytest -q tools/adlc/tests/test_bug304_exec_scratch_folder.py tools/adlc/tests/test_bug290_refused_chained_line.py`
- What it pins:
  - the prompt on every exec adapter names the folder and no `rm`;
  - Claude's tier still holds the `rm` denies and gains no `rm` allow;
  - `lane_check.resolve_base` refuses launch 3's body file at the root and passes the same file in the folder;
  - an edited ignore file is rewritten, and a symlink or a file in the folder's place is refused;
  - on both adapters, a fake session writes its PR body and its close-out body into the folder and runs `git add -A`, and neither the feature branch nor `main` after both merges carries the folder;
  - a tracked path in the folder refuses the launch.
- With the engine's `_scratch` call disabled, the engine case fails on both adapters with `.adlc-scratch/pr-body.md` committed on the branch, and the tracked-path case launches (`awaiting_approval`). With the fix, 7 of 7 pass, and the BUG-290 file passes.
- `test_exec_launch.py::test_a_flags_adapter_writes_no_surface` (REQ-662 BR-1) now allows the one ignored file the engine writes on every adapter, and checks git shows it as ignored.
- The exec test files (`test_exec_*`, `test_fence_*`, `test_bug288` to `test_bug304`, `test_req719_*`, `test_req720_*`), each run as its own process, 7 at a time: all pass but `test_exec_approve.py::test_queue`. That test ranks two REQs by a 1.5 s publish delay. It failed once under that load and passed 3 of 3 when run alone.

No live harness was launched. The fake writes where the prompt says, so this shows the engine's side, not that a real model follows the sentence. The next Claude run is where that shows.

## Files Changed

- `tools/adlc/exec_surfaces.py`: `SCRATCH_DIR`, `SCRATCH_IGNORE`, `make_scratch`
- `tools/adlc/sprint_exec.py`: `_scratch`, called from `prepare_surfaces`; that method's docstring
- `tools/adlc/exec_prompt.py`: the scratch sentence of `REFUSED_LINE_NOTE`, the `--arg-file` sentence of the exec notes
- `tools/adlc/tests/test_bug304_exec_scratch_folder.py`: new
- `tools/adlc/tests/test_bug290_refused_chained_line.py`: the note's new sentence
- `tools/adlc/tests/test_exec_launch.py`: BR-1's test allows the ignored scratch file
- `tools/adlc/README.md`: what BUG-304 changes

---
id: BUG-300
title: "An exec close-out is asked to read the forge with no way to do it, so a Codex close-out stops at its precondition before it changes anything"
status: resolved
severity: medium
created: 2026-12-01
updated: 2026-12-01
component: "adlc/tools/adlc/sprint-exec"
domain: "adlc"
stack: ["python", "markdown", "codex"]
concerns: ["reliability", "unattended"]
tags: ["sprint-exec", "exec-prompt", "close-out", "wrapup", "forge", "fence-run", "pr-tie", "codex", "precondition"]
introduced_by: [REQ-659]
attribution: derived
---

## Description

On 2026-12-01 one real `adlc sprint-exec run --harness codex REQ-900` (launch 13 in `.adlc/research/harness-probes/codex-exec-manual.md`, engine `main` at `1e87c74`, codex-cli 0.166.0) was the first launch whose close-out ran until the session itself ended. The pipeline reached the gate, the operator approved, and the engine merged PR 101 pinned to the gate's oid and read it back `MERGED`. One second later it resumed the session for `/wrapup --close-out`.

The session ran the wrapup context fence, read the state file and the spec, ran `fence-run show wrapup/SKILL.md` twice and `fence-run --help`, and searched `wrapup/`, `proceed/`, `partials/`, `.adlc/` and `tools/adlc` three times for a way to make the precondition's forge read. It found none and ended `Terminal state: blocked`. It said the state file records the merge, but that this is not the forge check its instructions require. It changed nothing.

The engine printed `REQ-900 close-out: failed — the resumed session ended blocked, rc 0`, then `REQ-900 merged`. The merge stands, but the spec, the state's terminal record and the knowledge capture were never finalized (fact 17).

## Reproduction Steps

1. Run any exec REQ to the merge gate and approve it (`adlc sprint-exec approve`), on any exec adapter.
2. Read the run's `close-out-prompt.txt`.
3. It tells the session, in close-out rule 1, to confirm the PR `MERGED` with `adlc_forge_pr_view <prUrl> --fields state,mergedAt`, "sourcing `partials/forge.sh` in the same fence". Step 3 item 5 says to set `repos[<id>].merged` only after the same read: "verify against the forge (`adlc_forge_pr_view …`) rather than assuming".
4. No fence the runner holds makes either read, and the exec notes say "Never source a partial yourself: no allow admits `.` or `source`".

The fake harness does not follow a prompt, so it cannot block on rule 1 the way launch 13's session did. `tools/adlc/tests/test_bug300_closeout_precondition_read.py` reproduces the cause instead: it reads the prompt the engine writes after a real pinned merge against the mock forge.

## Expected Behavior

The close-out's precondition can be met by a session under exec. The PR is shown `MERGED` by a read that actually happened, and a close-out is never launched for a PR that read did not find `MERGED`.

## Actual Behavior

The close-out prompt asks for a forge read no exec session can make. A session that refuses to improvise, as launch 13's did, stops at rule 1 with nothing changed. A session that improvises would run `gh` or source a partial outside the runner. On Codex that runs in the sandbox, which has no network.

## Environment

- Platform: macOS, `adlc sprint-exec` with the Codex adapter (codex-cli 0.166.0), mock forge, local bare origin
- Version: toolkit `main` at `1e87c74`

## Root Cause

Prior lessons consulted:
- LESSON-893 — Codex runs a chained line outside the sandbox only when every command on it has an allow: a tool that needs to leave the sandbox must check that it has (score 2)
- LESSON-887 — On a sandboxed harness an allow rule is an exit from the sandbox, not a pre-approval: render only what has to leave (score 2)
- LESSON-888 — A probe passes on the command it ran, not the one the product prints: measure the shipped spelling, character for character (score 2)
- LESSON-899 — A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning of its failure line beside the fence (score 1)
- LESSON-900 — A runner fence loses a bound value silently: `name=` or `for name` in a string unbinds it, and `${NAME:-default}` loses its default (score 1)

The close-out prompt (`exec_prompt.closeout_prompt`) is cut from `wrapup/SKILL.md`'s close-out sections (`closeout_view`), and its rewrites (`_CLOSEOUT_PAIRS`) change only rule 5's merge. Two forge reads written for an interactive or `/sprint` close-out came through unchanged:

- **Rule 1's precondition** (`wrapup/SKILL.md:50`): `adlc_forge_pr_view <prUrl> --fields state,mergedAt`, "sourcing `partials/forge.sh` in the same fence".
- **Step 3 item 5's `merged` item** (`wrapup/SKILL.md:127`): "verify against the forge (`adlc_forge_pr_view …`) rather than assuming".

Both are prose: neither is in a fence, so the census (`fence_census`) never sees them and the runner has no id for them. The exec notes forbid sourcing a partial. LESSON-887 and LESSON-893 apply here. Under Codex a forge call that is not the runner runs in the sandbox, so even an improvised read would fail on the network. Under Claude the exec policy admits no `.` or `source` (ASSUME-022, `claude-exec-manual.md`). So no exec adapter's session can make either read as written.

The read is also redundant under exec. The close-out runs only after the engine itself merged: `_merge_pinned` reads the PR back with `adlc_forge_pr_view <url> --fields state,mergeCommit`. Or the engine's `verify_pr` found the PR already `MERGED` (`_merge_one`). Launch 13's engine read `MERGED` one second before the launch. The evidence the prompt carried said only `Merged PRs: - <url>, merge commit <sha>`. That told the session the orchestrator's conclusion. It did not tell the session that a read had happened or what it returned, and the session rightly judged it no substitute for the check its rule required.

**Why not a runner fence (option a).** REQ-719's PR tie (`fence_census.pr_tie_text`, `fence_run` around line 659) requires every `adlc_forge_pr_*` call in a fence to take its PR as a marked argument. The runner reads that argument back and refuses (exit 65) any PR that is not `OPEN` with `headRefName` equal to the branch checked out. The feature PR is `MERGED`, and the close-out's branch is `chore/REQ-xxx-close-out`, so a tied fence for this read would refuse every real call. BUG-288 holds that no table exempts a fence from the tie. A fence would also add a fence to `wrapup/SKILL.md` and renumber every later wrapup id in both census goldens.

**How REQ-726 bears on it.** REQ-726 BR-10 (AC-7) requires every command the exec file set asks a session to run outside a fence to run in the sandbox, be on the exit list, or move into a runner fence. Its OQ-2 drops every `gh` entry from the exit list, because forge calls go through fences. This read cannot run in the sandbox, which has no network, and cannot be a tied runner fence, as above. Putting it on the exit list would reverse OQ-2. The fix takes the fourth way: the exec file set stops asking for it. That shrinks what AC-7's list must cover. It does not implement REQ-726.

Attribution: `git blame` of the root-cause ranges returns two candidates, REQ-659 (the close-out prompt, `_CLOSEOUT_PAIRS`, `closeout_view`, `_evidence`) and REQ-682 (the fence routing of `closeout_prompt`). Rule 1's sentence carries no REQ trailer (BUG-249). The owner chose REQ-659 on 2026-12-01: its close-out prompt delivered rule 1's forge read to an exec session with no route for it.

## Resolution

Option (b): the exec close-out prompt states the engine's own verified read, and close-out mode under exec accepts that read in place of a second one. No skill file changes.

- `sprint_exec._merge_pinned` keeps the state its post-merge read returned as the PR's `mergedRead`. `_merge_one` sets `MERGED` for a PR its `verify_pr` read found already merged (BR-11's path).
- `sprint_exec._evidence` gives each PR as ``- <url>: state `<mergedRead>` as the orchestrator read it, merge commit <sha>``.
- `sprint_exec.close_out` refuses, before any working copy, trust grant or launch, when the plan holds no PR or a PR whose `mergedRead` is missing or not `MERGED`. It records `closeOut` `failed` with rule 1's own refusal line, `close-out refused: <repo> PR <url> is <state>, not MERGED`, where `<state>` is `unread` if the read returned none. The merge stands, as for every close-out failure. Under exec the engine, not the session, now enforces the precondition, and it fails closed.
- `exec_prompt.CLOSEOUT_READ_PAIRS` (two pairs, at the head of `_CLOSEOUT_PAIRS`) rewrites rule 1's read to point at the RUN EVIDENCE: "That read is this precondition, so run no forge read of your own for it. If the RUN EVIDENCE lists no PR, or a PR whose state is not `MERGED`, **stop**". It also rewrites Step 3's `merged` item to take the state from the same read. Each anchor must match exactly once, so a change to either sentence in `wrapup/SKILL.md` stops the build rather than leaving the read in place. The Step 3 line no longer names `/wrapup`, so its `CLOSEOUT_ALLOW` entry is removed (`test_allowlists_have_no_stale_entry`).

Claude's close-out prompt changes too. It is the same prompt, and a Claude exec session cannot make the read either. The census goldens are byte-identical (`fence_census.py --check` exit 0): only prose changed, and every fence id holds. Claude's pipeline prompt is unchanged.

**Left open.** Rule 5 still has the session open the chore PR through `adlc_forge_pr_create`, which is prose with no fence: a sandboxed session meets the same wall there. The `_ready` docstring already records it. The new test pins it as the one prose forge call left (`KNOWN_PROSE_FORGE_CALLS`), so a new one fails the test. It belongs to REQ-726 BR-10's enumeration, or to a fix of its own.

## Regression Test

Regression tests are off for this project (no `.adlc/config.yml`). A test was still written first and run against the unfixed tree:

- Test path: `tools/adlc/tests/test_bug300_closeout_precondition_read.py`. Each case cites this bug's id.
- Command run: `python3 -m pytest -q tools/adlc/tests/test_bug300_closeout_precondition_read.py`, with a throwaway `HOME` and `ADLC_HOME`
- Without the fix, 5 of the 5 cases then written fail:
  - `assert 'adlc_forge_pr_view' not in 'WORKTREE PA...IDENCE ---\n'` (claude and codex)
  - `assert 'merged' == 'merged' and 2 == 1`: the close-out launched and its chore PR merged with no read of the feature PR (claude and codex)
  - the view test on the same `adlc_forge_pr_view`
- With the fix: 6 of 6 pass, the sixth being the merged-behind-the-orchestrator case added with the fix.

## Files Changed

- `tools/adlc/exec_prompt.py`: `CLOSEOUT_READ_PAIRS` (rule 1 and Step 3's `merged` item), joined to `_CLOSEOUT_PAIRS`; the stale `CLOSEOUT_ALLOW` entry removed
- `tools/adlc/sprint_exec.py`: `mergedRead` recorded on both merged paths, `_unread_merge` and its refusal at the top of `close_out`, the evidence line
- `tools/adlc/tests/test_bug300_closeout_precondition_read.py`: new; the fake harness and the mock forge, per exec adapter
- `tools/adlc/README.md`: "What BUG-300 changes"

## Deployment

Merged as `4737eb2` (PR #354, squash, pinned to the tested head `43214a0`) on 2026-12-01. The
toolkit has no deploy target. No real exec launch has run against the fix yet.

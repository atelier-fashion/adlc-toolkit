---
id: BUG-301
title: "An exec close-out is told to push and open its chore PR with no route for either, so no close-out can finish"
status: resolved
severity: medium
created: 2026-12-01
updated: 2026-12-01
component: "adlc/tools/adlc/sprint-exec"
domain: "adlc"
stack: ["python", "markdown", "codex"]
concerns: ["reliability", "unattended"]
tags: ["sprint-exec", "exec-prompt", "close-out", "wrapup", "forge", "fence-run", "chore-pr", "codex", "push"]
introduced_by: [REQ-659]
attribution: derived
---

## Description

After BUG-300 the exec close-out's precondition is met by the engine's own `MERGED` read, so the next step a real close-out reaches is `/wrapup --close-out` rule 5, as `exec_prompt._CLOSEOUT_PAIRS` rewrites it: `git add` and commit, then "push; open the chore PR via `adlc_forge_pr_create`, titled the same, then stop, reporting line 1 `Terminal state: closed-out` and line 2 `Chore PR: <url>`".

Neither the push nor the PR create is a fence. No real close-out has yet opened a chore PR.

## Reproduction Steps

1. Run any exec REQ to the merge gate and approve it (`adlc sprint-exec approve`), on either exec adapter.
2. Read the run's `close-out-prompt.txt`.
3. Rule 5 tells the session to push and to open the chore PR through `adlc_forge_pr_create`, in prose.
4. The close-out view holds no push fence and no fence that calls `adlc_forge_pr_create` (`harness/*/exec-fence-census.json`, ids `wrapup/SKILL.md#1` to `#12`), and the exec notes say never to source a partial.

The fake harness does not follow a prompt: its close-out pushes and opens the PR itself (`tests/fake_harness/exec_harness.py`, `close_out`), so every fake close-out passes where a real one has no way through.

## Expected Behavior

A close-out session under exec is asked only for what it can do: edit, commit and report. The chore PR exists, is gated and is merged.

## Actual Behavior

The prompt asks for a push and a forge call no exec session can make:

- **Codex**: a plain `git push` is refused (`RUNNER_PUSH_NOTE`; `git push` has no exec allow), and an improvised `adlc_forge_pr_create` or `gh pr create` runs in the sandbox, which has no network.
- **Claude**: the exec block admits `git push origin <branch>`, but no `.` or `source`, so `adlc_forge_pr_create` cannot be called, and `gh` has no exec allow.

A session that follows the rules ends without `Chore PR: <url>`, and the engine records `closeOut` `failed` with the spec, the terminal record and any lesson committed only on a local branch that cleanup then deletes.

## Environment

- Platform: macOS, `adlc sprint-exec`, both exec adapters, mock forge, local bare origin
- Version: toolkit `main` at `dd60cb3`

## Root Cause

Prior lessons consulted:
- LESSON-920 — An exec prompt cut from a skill keeps the skill's prose commands, and the fence census never sees them: give each one a route, or state what the engine already read in its place (score 14)
- LESSON-902 — An agent's account of why it stopped is a guess when the harness refused its line: show the harness's own record beside the account, whatever the agent claims (score 13)
- LESSON-903 — A second attempt inherits what the first left behind: time it from its own start, and make a create ask the system of record, not a note the agent was to write (score 12)
- LESSON-899 — A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning of its failure line beside the fence (score 10)
- LESSON-891 — A test double written from the system's side supplies what the real actor cannot: run the whole flow once with the real actor, against a double no kinder than the real service (score 9)

This is LESSON-920's case a second time, in the sentence BUG-300 left open. `closeout_view` cuts `wrapup/SKILL.md`'s close-out sections, and `_CLOSEOUT_PAIRS` rewrote rule 5 (`wrapup/SKILL.md:56`) to drop the session's merge but kept "push; open the chore PR via `adlc_forge_pr_create`". Both are prose:

- **The push.** The close-out view's fences (`wrapup/SKILL.md#1` to `#12` in both census goldens) include no branch push; only the pipeline's `proceed/phase-0-setup.md#6` is one, and it is not in the close-out prompt. On Codex `git push` is `inexpressible` at exec (`harness/codex.yml`), so the runner is the only way out, and a plain push is refused (`RUNNER_PUSH_NOTE`). On Claude the exec block admits `git push origin {branch}`, so the push alone would work there.
- **The PR create.** No fence in the view calls `adlc_forge_pr_create`, `fence.partial-source` is `inexpressible` at exec on both adapters, and `gh` has no exec allow. On Codex an improvised call would run in the sandbox, which has no network.

So no exec session can finish rule 5 as written, on either adapter. The engine already does every other step around it: it cuts the close-out branch, reads the session's final message for the PR URL, gates the PR field by field and path by path (`_chore_gate`), and merges it. The `_ready` docstring and BUG-300's `KNOWN_PROSE_FORGE_CALLS` already named the gap.

LESSON-891 explains why no test caught it: the fake harness's `close_out` pushed and opened the PR itself, so every fake close-out passed.

**Why the engine, not a runner fence (option a).** A fence that pushes and opens the chore PR would pass REQ-719's tie, since `adlc_forge_pr_create` takes no PR (`fence_census.NOT_PR_OPERATIONS`), as BUG-291's draft-PR fence in `proceed/phase-0-setup.md` item 8a does. But it would add a fence to `wrapup/SKILL.md`, which the interactive and `/sprint` close-outs also run. It would renumber every later wrapup id in both census goldens and change Claude's golden. And it would keep a network call on the session's side of REQ-726's list. The engine already owns the chore PR's gate and merge, so pushing and opening it there adds two calls to code that already reads that PR. It also means a session pushes nothing it did not report: the engine pushes the one oid it checked.

**How REQ-726 bears on it.** BR-10 (AC-7) requires every command the exec file set asks a session to run outside a fence to run in the sandbox, be on the exit list, or move into a runner fence. OQ-2 drops every `gh` entry from the exit list, and BR-8 adds no allow. A forge call cannot run in the sandbox, so under REQ-726 it would have to be a fence. With this fix the exec file set asks for no forge call and no push in the close-out, so AC-7's enumeration has nothing to list there. The session's remaining commit is the `git add`/`git commit` case that BR-1 to BR-4 already cover. BR-16 binds "the engine's own git calls" too: the engine pushes an oid it checked, from the primary repo, and does not run in the session's working copy, so neither the close-out working copy's `.git` file nor its `config.worktree` decides where the push goes. The common config stays under REQ-659 BR-23's checksum. This does not implement REQ-726.

Attribution: `git blame` of the root-cause ranges (`tools/adlc/exec_prompt.py:616-632`, `wrapup/SKILL.md:56`, `tools/adlc/tests/fake_harness/exec_harness.py:450-456`) returns two candidates, REQ-659 (the close-out prompt and its rule-5 rewrite) and REQ-662 (the fake's close-out). The owner chose REQ-659 on 2026-12-01: its rule-5 rewrite told an exec session to push and open the chore PR with no route for either.

## Resolution

Option (b): the engine pushes the close-out's commit and opens the chore PR.

- `exec_prompt.CLOSEOUT_COMMIT_PAIR` (in `_CLOSEOUT_PAIRS`) rewrites rule 5's tail. The session commits, then stops and reports line 1 `Terminal state: closed-out` and line 2 `Chore commit: <sha>`. It is told "Push nothing and open no PR: no fence here makes either, and the orchestrator does both". The anchor must match once, so a change to rule 5 stops the build.
- `sprint_exec.close_out` records the integration tip it cuts the branch from and reads line 2 as `Chore commit: <40 hex>`.
- `sprint_exec._open_chore_pr` fails the close-out, with nothing pushed or opened, when the reported commit is not `refs/heads/chore/REQ-xxx-close-out`'s tip, or when the tip is the base or does not descend from it. Otherwise it pushes that oid from the primary repo (`git push origin <oid>:refs/heads/<branch>`, logged `chore_pushed`). It then opens the PR with `adlc_forge_pr_create --base <ib> --head <branch> --title … --body …` (logged `chore_pr_opened`) and hands the URL to `_chore_gate`, which is unchanged. The title is the commit's subject when it starts `chore(REQ-xxx): close-out` and is at most 200 characters, else that prefix.
- The `_ready` docstring now says the engine opens the chore PR.
- The fake harness's close-out only commits, as a real session can. `no_commit` and `report_commit` script the two refusals.
- `KNOWN_PROSE_FORGE_CALLS` in the BUG-300 test is empty.

Claude's close-out prompt changes too: it is the same prompt, and a Claude exec session cannot open the PR either. The skill files and both census goldens are unchanged (`fence_census.py --check` exit 0), and so is Claude's pipeline prompt.

Left as before: a chore PR whose paths are out of bounds is still pushed and opened, then left open as `needs-review` by `_chore_gate`. The engine now does that push where the session did it before.

## Regression Test

Regression tests are off for this project (no `.adlc/config.yml`). A test was still written first and run against the unfixed tree:

- Test path: `tools/adlc/tests/test_bug301_closeout_chore_pr_by_engine.py`. Each case cites this bug's id.
- Command run: `python3 -m pytest -q tools/adlc/tests/test_bug301_closeout_chore_pr_by_engine.py`, under `env -i` with a throwaway `HOME` and `ADLC_HOME`, `USER` and `LOGNAME`
- Without the fix, all 7 cases fail:
  - `assert ['adlc_forge_pr_create'] == []` on the delivered prompt (claude and codex) and on the view
  - `AssertionError: the engine opened it, not the session` / `assert '' == '<primary repo>'`: the chore PR's create came from the fake session (claude and codex)
  - `AssertionError: {'at': 'now', 'status': 'ok'}`: a reported commit that is not the tip, and a branch with no commit, both closed out `ok`
- With the fix: 7 of 7 pass.

## Files Changed

- `tools/adlc/exec_prompt.py`: `CLOSEOUT_COMMIT_PAIR`, rule 5's rewrite, joined to `_CLOSEOUT_PAIRS`
- `tools/adlc/sprint_exec.py`: the base oid in `close_out`, the `Chore commit:` line, `_open_chore_pr`, the `_ready` docstring
- `tools/adlc/tests/fake_harness/exec_harness.py`: the close-out commits only; `no_commit` and `report_commit`
- `tools/adlc/tests/test_bug301_closeout_chore_pr_by_engine.py`: new; the fake harness and the mock forge, per exec adapter
- `tools/adlc/tests/test_bug300_closeout_precondition_read.py`: `KNOWN_PROSE_FORGE_CALLS` emptied
- `tools/adlc/tests/test_exec_prompt.py`, `tools/adlc/tests/test_exec_approve.py`: the `Chore commit:` line
- `tools/adlc/README.md`: "What BUG-301 changes"; `README.md`: the engine's sequence

## Deployment

Merged as `dcb9e6d` (PR #357, squash, pinned to the tested head `00d37fd`) on 2026-12-01. The
toolkit has no deploy target. The regression gate read `off` (no `.adlc/config.yml` on
`origin/main`). No real exec launch has run against the fix: the next real close-out is the
first whose chore PR the engine pushes and opens.

## Lessons

- LESSON-921: a guard that lists a prompt's unroutable commands by name sees only that family;
  list them by the route the session lacks.

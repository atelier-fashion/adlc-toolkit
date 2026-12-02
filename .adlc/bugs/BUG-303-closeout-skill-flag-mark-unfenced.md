---
id: BUG-303
title: "An exec close-out is told to mark a skill flag it was never given, so it runs skill-flag.sh outside a fence"
status: resolved
severity: low
created: 2026-12-01
updated: 2026-12-01
component: "adlc/tools/adlc/exec-prompt"
domain: "adlc"
stack: ["python", "markdown", "codex"]
concerns: ["reliability", "unattended"]
tags: ["sprint-exec", "exec-prompt", "close-out", "wrapup", "skill-flag", "fence-run", "codex", "telemetry"]
introduced_by: [REQ-659]
attribution: derived
---

## Description

`/wrapup --close-out`, as `exec_prompt.closeout_view` delivers it, keeps the close-out rule of Step 4's delegated-drafting step 1: "Mark the flag file's `jsonl` empty (`"$DELEGATE_TOOLS"/skill-flag.sh mark "$flag" jsonl ""`, in a fence that re-sources `partials/delegate-tools-path.sh`)". No fence in the close-out view does that mark, the prompt gives the session no flag path, and the exec notes forbid sourcing a partial, so `$DELEGATE_TOOLS` cannot be set either.

Codex launch 14 (`.adlc/research/harness-probes/codex-exec-manual.md`, fact 18) did the following:

- tried `fence-run show partials/skill-flag.sh` and got exit 3 (`opaque_entry_refused`);
- created `adlc-skill-flag.CLOSE01` in its working copy and passed it to `wrapup/SKILL.md#4` with `--arg flag=`;
- ran `tools/delegate/skill-flag.sh mark <flag> jsonl ''` directly, outside any fence;
- removed the file.

The close-out finished. The direct call, though, is a command the exec file set asks a session to run outside a fence, which REQ-726 BR-10 covers.

## Reproduction Steps

1. Run any exec REQ to the merge gate and approve it (`adlc sprint-exec approve`), on either exec adapter.
2. Read the run's `close-out-prompt.txt`.
3. Step 4's close-out rule tells the session to run `"$DELEGATE_TOOLS"/skill-flag.sh mark "$flag" jsonl ""`, written as prose.

## Expected Behavior

The close-out prompt asks only for what a session can do: run the fences it is given, and edit and commit its working copy. No toolkit script is named as a command to run outside a fence.

## Actual Behavior

The prompt names a toolkit command that needs `$DELEGATE_TOOLS`, which only a partial sets, and a `$flag` that no fence hands the session. A session that follows the rule improvises: it creates a flag file and calls the script directly.

## Environment

- Platform: macOS, `adlc sprint-exec`, Codex exec adapter (both adapters get the same prompt), mock forge
- Version: toolkit `main` at `2bc810c` (launch 14), reproduced on `649216b`

## Root Cause

Prior lessons consulted:
- LESSON-920 — An exec prompt cut from a skill keeps the skill's prose commands, and the fence census never sees them: give each one a route, or state what the engine already read in its place (score 16)
- LESSON-921 — A guard that lists a prompt's unroutable commands by name sees only the family it was written for: list them by the route the session lacks (score 16)
- LESSON-899 — A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning of its failure line beside the fence (score 11)
- LESSON-902 — An agent's account of why it stopped is a guess when the harness refused its line: show the harness's own record beside the account, whatever the agent claims (score 10)
- LESSON-903 — A second attempt inherits what the first left behind: time it from its own start, and make a create ask the system of record, not a note the agent was to write (score 9)

This is LESSON-920's case a third time, after BUG-300 (rule 1's forge read) and BUG-301 (rule 5's push and chore PR). `closeout_view` cuts `wrapup/SKILL.md`'s close-out sections, and `_CLOSEOUT_PAIRS` rewrote rules 1 and 5. It left Step 4's close-out sentence (`wrapup/SKILL.md:198`) as written: "Mark the flag file's `jsonl` empty (`"$DELEGATE_TOOLS"/skill-flag.sh mark "$flag" jsonl ""`, in a fence that re-sources `partials/delegate-tools-path.sh`)". That command is prose. The session has no route to it:

- **`$DELEGATE_TOOLS`** is exported only by `partials/delegate-tools-path.sh`, and no exec allow admits `.` or `source`. `fence-run show partials/skill-flag.sh` is refused (exit 3): the script is not in the exec file set.
- **`$flag`.** No fence hands the session a flag path. `wrapup/SKILL.md#3` creates one but prints nothing, and its `EXIT` trap clears it when the fence's shell ends.

**Under exec the mark has no reader.** `jsonl` is read back only by Step 4's step-2 fence (`wrapup/SKILL.md#7`, `skill-flag.sh read "$flag" jsonl`). Both census goldens excise that fence for the close-out, together with discovery (#5, #6), as "close-out rule 4". The telemetry resolver (`partials/emit-step-telemetry.sh`, fence #11) reads `start_s`, `invoked`, `exit` and `reason`, never `jsonl`. Under exec, then, the sentence asks the session to write a value nothing reads, with a command it cannot run.

Attribution: `git blame` of the root-cause ranges (`wrapup/SKILL.md:198`, `tools/adlc/exec_prompt.py` `closeout_view`) returns three candidates:

- REQ-660, which last rewrote the skill's sentence. The sentence itself came from BUG-249, with no REQ trailer.
- REQ-659: the close-out prompt and `_CLOSEOUT_PAIRS`.
- REQ-682: the fence routing that excised #5 to #7.

The owner chose REQ-659 on 2026-12-01: its close-out prompt delivered Step 4's flag mark to an exec session with no route for it.

**Why drop the step, not hand the session a flag (option a).** A flag path in the RUN EVIDENCE would not give the mark a route. The session still could not set `$DELEGATE_TOOLS` or run `skill-flag.sh` except as launch 14 did. Making it routable would take a new runner fence in `wrapup/SKILL.md`, which the interactive and `/sprint` close-outs also run. That would renumber every later wrapup id in both census goldens, and the engine would have to create and clean up a temp file. All of it would serve a value no exec fence reads. Dropping the step removes the command, and close-out mode skips discovery anyway.

**How REQ-726 bears on it.** BR-10 (AC-7) requires every command the exec file set asks a session to run outside a fence to run in the sandbox, be on the exit list, or move into a runner fence. With this fix the close-out asks for no `skill-flag.sh` call, so AC-7's enumeration loses this entry rather than gaining one. The session's remaining work in Step 4 is fenced (#8 to #12) or is file writes in its own working copy. This does not implement REQ-726.

**Left as it was.** Fence #4 (`wrapup/SKILL.md#4`, the gate check) still takes `--arg flag='<flag>'`, and no fence hands any exec session a flag: #3 prints none. That covers the pipeline's `proceed/SKILL.md#2` too. In launch 14 the session made a working-copy file to pass there. That is a write in its own working copy, inside what BR-10 allows, so it is out of this bug's scope. It is listed as a follow-up.

## Resolution

Option (b): the exec close-out rewrite drops the mark.

- `exec_prompt.CLOSEOUT_FLAG_PAIR` (in `_CLOSEOUT_PAIRS`) rewrites the sentence to: "Run nothing for it and mark nothing in a flag file: step 2's fence does not run here either, so nothing would read the mark. Go straight to **Fallback drafting**, and draft there from the evidence the caller supplied (Close-out mode rule 4)." The anchor must match once, so a change to the skill's sentence stops the build.
- `wrapup/SKILL.md` keeps the mark for an interactive or `/sprint` close-out, whose session can source the partial.

The close-out prompt changes by that one sentence on both exec adapters. The pipeline prompt is byte-identical, and so are the skill and both census goldens (`fence_census.py --check` exit 0).

## Regression Test

Regression tests are off for this project (no `.adlc/config.yml`). A test was still written first and run against the unfixed tree:

- Test path: `tools/adlc/tests/test_bug303_closeout_skill_flag_step.py`. Each case cites this bug's id.
- Command run: `python3 -m pytest -q -rA tools/adlc/tests/test_bug303_closeout_skill_flag_step.py`, under `env -i` with a throwaway `HOME` and `ADLC_HOME`, plus `TMPDIR`, `USER`, `LOGNAME` and `ADLC_DISABLE_DELEGATE=1`
- Without the fix, 3 of 4 cases fail on `assert '"$DELEGATE_...ag" jsonl ""' not in …`:
  - the delivered close-out prompt (fake harness and mock forge, claude and codex);
  - the close-out view.
- The fourth case is the premise, and it passes on both trees: every close-out fence that reads `jsonl` is excised on every exec adapter, and the resolver reads no `jsonl`.
- With the fix: 4 of 4 pass.

The guard follows LESSON-921: it lists prose code spans by the route the session lacks, not by name. A span outside a fence that expands a variable some `partials/*.sh` exports is a command the session cannot run.

## Files Changed

- `tools/adlc/exec_prompt.py`: `CLOSEOUT_FLAG_PAIR`, joined to `_CLOSEOUT_PAIRS`
- `tools/adlc/tests/test_bug303_closeout_skill_flag_step.py`: new; the fake harness and the mock forge, per exec adapter, plus the census premise
- `tools/adlc/README.md`: "What BUG-303 changes"

## Deployment

Merged as `5202631` (PR #367, squash, pinned to the tested head `e52725f`) on 2026-12-01. Before
the merge the branch was rebased onto `14e7bb5`, after BUG-304 and BUG-305 landed. The only
conflict was `tools/adlc/README.md`, where both sections were kept. On the rebased tree, 379
tests in the affected files passed, and `fence_census.py --check` exited 0. The toolkit has no
deploy target. The regression gate read `off` (no `.adlc/config.yml` on `origin/main`). No real
exec launch has run against the fix.

## Lessons

- LESSON-925: before giving an unroutable prose step a route, find what reads its result in
  that mode; when the reader is excised, drop the step and pin that premise in a test.

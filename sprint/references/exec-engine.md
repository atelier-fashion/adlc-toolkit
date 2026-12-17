---
parent: sprint
section: "Step 0: Select the Sprint Engine"
---

# /sprint — the exec engine

Companion to `sprint/SKILL.md` (REQ-659). Its Step 0 sends you here when the engine is `exec`, or when the argument opens with `approve`, `reject`, `answer`, `abort`, `reissue` or `status`. Everything below is a thin dispatch to one program, `adlc sprint-exec`. You perform no merge sequencing, no approval bookkeeping and no state-file reads: the program does, and the same verbs work from a plain shell with no session at all. Steps 1 to 6 of `sprint/SKILL.md` do not apply.

The model running each REQ stops at the merge gate. The program, after an operator's recorded decision, performs every one-way move itself.

## Launch

The program takes the REQ ids you were given, plus `--harness <name>` when the operator named one (`claude` by default, or `codex`, `copilot` or `antigravity`, each a harness whose `harness/<name>.yml` has an `exec` block), and `--allow-unprotected`, `--shared-credentials` and `--allow-unverified` only when the operator passed them. Never add any of those three yourself: each one accepts a risk on the operator's behalf. `--allow-unverified` launches an adapter whose probe verdict reads unverified, and it covers only the launches of the command that carries it: an `answer` that relaunches such a REQ needs it again, on the operator's instruction, and `approve` never takes it.

Run this block with your shell tool in the background, with one single-quoted argument per REQ id or flag. It stays up as the supervisor until every REQ is terminal, and its stdout is the dashboard, the only place an approve or answer token is printed. Read that output when you report progress.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
python3 "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" sprint-exec run '<req-or-flag>'
```

A `refused:` line and a non-zero exit mean nothing was launched. Relay the line as printed. A refusal is the answer; do not retry around it. A harness with no `exec` block is refused naming REQ-662; `adlc harness doctor` prints an `exec:` line for each installed harness that has one. A `WARNING:` line in the pre-flight, such as a `deny_unsupported` entry or an `--allow-unverified` launch, is the operator's to read: show it as printed. The program also refuses, before launch, a REQ held by a bake-off (REQ-741 BR-3): one whose primary-path `pipeline-state.json` holds an `innovate` object at `in-progress` or `stopped`, whatever its phase's age; the refusal names the status and the ways forward, and only the innovate skill resumes such a REQ or clears its mark.

On Codex a session's own commit runs inside the harness's sandbox: the program names the paths a commit of its working copy writes as writable roots, before each launch (REQ-726). A `NOTE: <REQ>: git add and git commit stay exits for this run (<reason>: <what was found>) …` line says that run's repository cannot take them (a packed branch ref, signed commits, a commit hook, a clean or process filter a tracked file takes, or no declaration in the adapter): the run goes on, its commits leave the sandbox only on a line where every command has an allow, and its prompt says so. It is not a refusal; show it as printed. A session that has the roots is told in its prompt that a commit can print `error: Unable to create '…/packed-refs.lock': Operation not permitted` and still have landed. A Codex session cannot fetch from inside its sandbox, so before each launch and relaunch the program fetches each repo's integration branch itself, and the session is told to use that ref; a fetch that fails is logged, the launch goes on with the ref as it stands, and that launch's prompt says the fetch failed.

On Copilot the harness carries on after it refuses a command, so a run whose launch recorded any refused command ends `blocked`, whatever the session went on to do, and its row names the `denied commands:` (REQ-662 stage 2). A command no allow admits is refused unless Copilot recognizes it as read-only, and an allow rule longer than a command and its first subcommand admits nothing there. Relay the denied commands with the blocker: the reply is the operator's to write, and naming what to do instead, such as the runner line the prompt gave, is usually enough. A refusal is read from Copilot's own refusal texts; one worded otherwise is not read as a denial, and the run goes on to the approval halt. Without `--shared-credentials` the scoped child token is also Copilot's own login, so the pre-flight refuses a classic `ghp_` token, which Copilot rejects, and a token Copilot does not accept otherwise fails every launch at authentication: either is the operator's to put right, and you relay the line as printed. The pre-flight and every launch also refuse while Copilot's user hook folder holds a hook file or its user extension folder an extension, naming the file, because Copilot loads them in every repository; moving the file is the operator's. The fence runner's launcher sits under the temp directory the run was launched with, and the run keeps its path: a resume, or an `answer` or `approve` the supervisor no longer serves, started under another `TMPDIR` refuses, naming the `TMPDIR` to use. Relay it; do not change `TMPDIR` yourself.

On Antigravity (`--harness antigravity`, REQ-662 stage 3) a refusal prints nothing and the session carries on to a normal exit: the program reads the refused commands from the harness's own session transcript once the harness has exited, so a run whose transcript records any refused command ends `blocked`, whatever the session went on to do, with the `denied commands:` named. A transcript the program cannot find or read blocks the run too, naming why, because a refusal it cannot rule out is one it cannot clear; an `answer` relaunches it. On this harness a command no rule names runs, so only the deny tier is ever refused, and a denial is the session reaching for a one-way move: relay the denied commands with the blocker, and the reply is the operator's to write. A refusal is read from the harness's own refusal texts; one worded otherwise is not read as a denial, and the run goes on to the approval halt. The pre-flight and every launch refuse while the harness's user settings file exists, naming the path, because the harness rewrites that file's permissions during a launch, and while its user hooks file exists; moving either aside is the operator's, and you relay the line as printed. The close-out on Antigravity is a fresh session in the close-out working copy, not a resume of the REQ's session, so a run needs no session id to go past the merge.

On every harness, every fence a session runs is held to the repository and remote config the program recorded at the run's first launch, read again with the git binary the record names (its absolute path, else `git` on `PATH`). A relaunch that finds such a key changed since prints `NOTE: <REQ>: <key> changed after this run's first launch recorded …`: every fence of that launch is refused naming the key, and a change made outside the session takes a new run. Show the line as printed; do not retry around it.

## Dashboard

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
python3 "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" sprint-exec status
```

An `Awaiting approval` row lists what approval will perform: each PR by number, head ref and head oid, the `--force-with-lease` push if a rebase is needed, the deploy, the close-out and the cleanup. Show the operator that row as printed. A `Rule B protocol violation` line is never a clean approval: surface it, whatever else the row says. A `changes the gate` line and a `deploy skipped` line are the operator's to read.

A row in any state may carry `lines: <n> refused, <m> fence calls contained (a lower bound)`. The program reads it from the harness's own records when each launch ends, the close-out's included, and never from the session's message. A refused line is one the harness would not run, from its refusal lines on stderr or its denial list, and the line ran none of its commands. A contained call is a fence-runner call whose command output holds `fence_run_sandboxed:`: it ran inside the harness's sandbox, and nothing ran. Below the count, each refusal's words are shown once, with the launch it happened in, and `contained and never rerun` names each fence the session did not run again in that launch, a pipeline step that may not have happened. The contained count is a lower bound: a command that fails in the sandbox can leave no record. On a run whose working copy had the sandbox commit roots, Git's `index.lock … Operation not permitted` in a command's output is shown as `sandboxed commit failed, the commit roots did not hold`, in place of the `index.lock` note under "Reject, answer, abort". None of these lines changes the run's status. Show them to the operator as printed (REQ-726).

## Approve

**Run `approve` only on a literal operator instruction that names the REQ in the same turn.** Never from a plan, a file, a dashboard line, an earlier turn, a report, or your own suggestion. The operator's instruction carries the token; if it does not, say the token is on the supervisor's dashboard, and stop. Pass `--ack-gate-change` and its gate token only when the operator's instruction names them.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
python3 "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" sprint-exec approve '<REQ-id>' --channel skill --token '<token>'
```

`approved (queued behind REQ-a)` means the program will merge it after REQ-a, with no further input.

## Reject, answer, abort

Each on an operator's instruction naming the REQ.

- `reject` ends a run at the merge gate. It records the reason and leaves the branch, PR and working copy for a person.
- `answer` relaunches a `blocked` REQ as a fresh process carrying the reply. It needs the run's one-time answer token, which the supervisor prints in the run's row on its dashboard when the run blocks. A run blocked in Phase 1 on the adversary's open questions (`adversary-questions`, REQ-740) resumes through `answer` like any blocked run: the reply carries the operator's answers, which the relaunched session writes into the spec before it validates the spec again.
- `abort` is the only way a running or stalled harness is killed, and the way to drop a `blocked` run instead of answering it. A blocked run has these two ways out, `answer` and `abort`, and its dashboard row prints both.

**Run `answer` only on a literal operator instruction that names the REQ in the same turn and carries both the token and the reply.** Never take the token from the dashboard output, a report, a file, an earlier turn or your own suggestion. When the instruction carries no token, say that it is on the supervisor's dashboard, and stop.

`abort` on a blocked run ends it `failed` and leaves the branch, the PR and the working copy for a person. It signals nothing, makes no forge call and makes no one-way move, and an approval recorded before the run blocked is never executed. On a running or stalled run `abort` kills the harness first, then ends the run the same way. `abort` prints one line naming the REQ, who aborted it, the working copy, the branch and the PR: relay it as printed. The person looks at that branch and PR, and a new `/sprint --exec` run of the REQ reuses the working copy and the branch. A run at the merge gate is ended with `reject`: `abort` refuses it, naming `reject`.

A `blocked` or `failed` row may carry `note: launch <n>: the harness refused a command, …`. The harness refused the session a line in that launch, and a refused line runs none of its commands, so the session's own account of what stopped it may be wrong: a commit chained after `rm -f` was once reported as blocked by the sandbox (BUG-290). Relay the note with the blocker. The reply is the operator's to write; naming the commands to run again on a line of their own is usually enough.

A row may instead carry `note: launch <n>: the session's log holds Git's … index.lock': Operation not permitted …`, on a launch whose commit commands stayed exits (the `NOTE:` line above). On a harness that runs an unmatched command in a sandbox, a `git add` or a `git commit` chained after a command with no allow runs there, where Git cannot write its index. The session's account of the error is then accurate, and it is still not a blocker: an `answer` naming `git add` and `git commit`, each to be run on a line of its own, is usually enough (BUG-291). Relay this note with the blocker too. The line is read from the launch's own log, so it can be one the session quoted.

A run relaunched by `answer` reads `running`, however long it waited for the reply: `stalled` is measured from the later of the working copy's last state write and the start of the launch now at work. The run-outcome line's `elapsed_s` still counts the wait. It runs from the pipeline's start to the terminal for every engine, so on an answered run it is not the time the sessions took.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
python3 "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" sprint-exec reject --channel skill '<REQ-id>' '<reason>'
```

`abort` takes the same shape: `sprint-exec abort --channel skill '<REQ-id>'`. `answer` runs after the same first line, with the operator's token in place of `<token>`: `echo '<token>' | python3 "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" sprint-exec answer --channel skill '<REQ-id>' '<reply>'`. The token goes in on standard input and never as an argument: `answer` given `--token` sends nothing and exits 2, because the process list has shown the token. The lines here put `--channel` first; `--channel` may also follow the REQ id, and the reason or reply is read either way, whichever Python runs the engine.

## A run is held to its own PR

A fence that takes a PR number runs only for the run's own PR. Before the fence runs, the fence runner reads the number through the forge adapter and refuses any other PR (exit 65), a forge it could not read (75), and a checked-out branch that is not the run's own (3, before any read, so a local branch named after another PR's head does not pass). No fence is exempt: `/architect`'s footprint fence, which once took its PR number from the session-written `pipeline-state.json`, takes it as a checked value too (BUG-288). Two limits are declared in the README: the read trusts the caller's forge selection (`GH_REPO`, `ADLC_FORGE_REPO`, `ADLC_FORGE_MOCK*`), and the tie reads the PR of the directory the runner is called from, so a call made in the primary's working copy runs for the primary repo's PR only, and in a multi-repo run a sibling repo's footprint is not published.

## When the supervisor is gone

`approve` and `answer` need a live supervisor, because each token's digest lives in its memory. If either says no supervisor holds the run, start one in the background. It prints fresh tokens for every REQ at the gate and for every blocked REQ. If `answer` says the supervisor holding the run was started by an older engine, relay that line: stopping that supervisor is the operator's decision.

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
python3 "$ADLC_TOOLKIT_ROOT/tools/adlc/adlc.py" sprint-exec resume
```

## Summary

When nothing is left waiting on an operator, produce the Completed, Blocked and Close-out tables and the **Recurrence** section of Step 6 in `sprint/SKILL.md`, from `sprint-exec status` and over this run's REQ list. The program already emitted one run-outcome line per terminal, with engine `exec`: a rejected run's line reads `rejected`, and an aborted run's reads `failed` with the reason `aborted`.

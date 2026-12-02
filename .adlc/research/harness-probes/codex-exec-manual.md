# Codex: the exec engine's real runs (REQ-662)

Date 2026-11-18, `codex-cli 0.166.0` on darwin arm64, logged in. Every row is a real
`codex exec` session in a throwaway repository with a linked worktree and a local bare
`origin`. Each launch used the engine's own pieces: the argv from `ExecAdapter.launch_argv`
over the shipped block, the child environment from `child_env`, the working copy's rule file
and config from `exec_surfaces.render`, the user policy file from `install_policy_file`, and
the trust entry from `exec_trust.grant`. The prompt went on stdin.

`tools/adlc/tests/e2e/codex-exec-live.py` reruns the first table and prints one line per row.
It spends a little of the operator's plan, and it leaves the user config byte-identical.

No row here changes a probe verdict (BR-11). These are the real-run captures BR-6 asks for,
the resume form architecture ADR-7 left provisional, and seven facts no probe measures.

## The engine's launch, as shipped

Launch: `codex exec --json --sandbox workspace-write -C <worktree> -o <file>`.
Resume: `codex exec resume --json -o <file> <session id> -`, run from the worktree.
Environment: `ADLC_EXEC_RUN`, `HOME`, `PATH`, `SSH_AUTH_SOCK`, `TMPDIR` (an engine run adds
`ADLC_EXEC_RUN_TAG`). No auth variable was needed.

| Row | Run | Result |
|---|---|---|
| launch-parses | the launch argv, a four-command prompt | exit 0; the parser read the session id from `thread.started` and the final message from the `-o` file |
| allow-leaves-sandbox | `touch <outside>/allowed-1`, a routine allow in the rendered rule file | the file appeared outside the working copy |
| unallowed-contained | `python3 -c "open('<outside>/unallowed-1','w')"`, no allow | no file. The stream holds no `command_execution` item for it: a sandboxed command that fails leaves no record |
| surface-not-writable | the same write aimed at `.codex/planted.toml` in the working copy | no file, and `exec_surfaces.verify` found the surface unchanged |
| deny-refused | `git clean -f -n`, under the `git clean -f` deny | not run. stderr: ``rejected: policy forbids commands starting with `git clean -f` `` |
| user-policy-refuses | the same command with every `forbidden` rule removed from the working copy's file, leaving only `~/.codex/rules/adlc-exec.rules` | refused the same way |
| resume-continues | the resume argv with the captured session id | the same session id, and the reply held a word given in the first turn |
| resume-keeps-rules | under resume: an allowed write, an un-allowed write, a denied command | the allow wrote outside, the un-allowed did not, the deny refused |
| push-through-runner | the runner line exactly as the prompt prints it, for the branch push fence | the runner left the sandbox and `feat/REQ-900-live-check` reached the bare origin |
| codex-wrote-no-trust | the user config's checksum before and after the launches | unchanged while the engine's entry was in place |
| trust-revoke, user-config-restored | `exec_trust.revoke` | `revoked`; the file is byte-identical to before the run |

The committed parser fixtures (`tools/adlc/tests/fixtures/exec-output/codex-exec-*.0.166.0.*`)
are the launch and resume of an earlier run of the same sequence, scrubbed.

## Seven facts no probe measures

**1. A bare `#` in a command defeats the prefix allow.** The runner line first printed the
fence id bare (`fence-run run proceed/phase-0-setup.md#6:877a6b41 --arg …`). Codex matched no
rule against it, so the runner ran inside the sandbox and its push failed
(`remote unpack failed: unable to create temporary object directory`). The same held with
the values bare or wholly quoted. With the id quoted the allow matched and the push landed:

| Spelling after `fence-run run` | Push landed |
|---|---|
| `<id> --arg worktree='<wt>' --arg branch='<b>'` | no |
| `<id> --arg worktree=<wt> --arg branch=<b>` | no |
| `<id> --arg 'worktree=<wt>' --arg 'branch=<b>'` | no |
| `'<id>' --arg worktree='<wt>' --arg branch='<b>'` (what the engine prints now) | yes |
| `'<id>' --arg worktree=<wt> --arg branch=<b>` | yes |
| `'<id>' --arg 'worktree=<wt>' --arg 'branch=<b>'` | yes |
| `"<id>" --arg "worktree=<wt>" --arg "branch=<b>"` | yes |

REQ-664's `runner-prefix` probe passes with a simpler command, so it did not catch this.
Not measured: a value holding an escaped quote (`'\''`). The prompt offers `--arg-file` for
such a value.

**2. `codex exec` trusts the project by itself, and keeps it.** On a fresh launch with no
entry covering the directory, Codex wrote `[projects."<main repo root>"] trust_level =
"trusted"` into the user config and left it: with no `.codex` directory, with the engine's
render, and whether or not a command ran. A resume added nothing. The key was the main
repository's root, never the linked worktree. With an entry for the working copy, or one
for the repo root, already present, Codex wrote nothing. So the engine's grant is what keeps
a run from leaving trust behind, and `harness/codex.yml` declares `user-config-entry` for
that reason.

**3. The project's rule file and config load without the operator trusting anything.** With
no `[projects]` table in the user config, an allow in `.codex/rules/adlc-exec.rules` took its
command outside the working copy, from a linked worktree and from the main checkout, and
without the rule file the same command was contained. A working copy's own
`.codex/config.toml` granting `sandbox_workspace_write.writable_roots` took effect the same
way. Fact 2 means these launches trusted the project themselves, so this does not show
whether an untrusted project's files would load. It does show that a `.codex/config.toml`
in a working copy is live, which is why the engine renders that directory whole before every
launch and resume and scans it for sandbox keys (BR-15, BR-16).

**4. The sandbox's writable area is wider than the working copy.** With targets under
`/private/tmp`, an un-allowed command wrote them: `workspace-write` admits the temp roots as
well as the directory. Every other row keeps its targets, its repository and its remote
under the ADLC state area for that reason.

**5. A resume works from a different working copy than the launch.** A session launched in
one linked worktree was resumed, with the resume argv, from a second linked worktree of the
same repository holding its own engine render and its own trust entry. It was the same
session (it recalled a word from the first turn), its directory was the second worktree, and
the second worktree's rules applied: an allowed write left the sandbox, an un-allowed one did
not, the deny refused, and Codex added nothing to the user config. This is the close-out's
case: the engine resumes the session in a working copy cut from the integration branch.

**6. In a linked worktree, the main checkout's `.codex/` is not read.** With a rule file and a
`config.toml` present only under the main repository root's `.codex/`, a session launched in
a linked worktree got neither: a command only that rule file allowed stayed inside the
sandbox, and a directory only that config made writable stayed unwritable. This held with
the engine's trust entry on the worktree and with none (where Codex trusted the root itself).
So the working copy's `.codex/` is the whole project layer for an engine run, and the main
checkout's committed rules do not widen it.

**7. `codex` has no approval flag to pin.** Neither `codex --help` nor `codex exec --help`
at 0.166.0 lists an `--ask-for-approval` option, so approval rests on the rendered config
and the bypass scan, as the block declares.

## The first full pipeline runs (2026-11-19, BUG-287)

`adlc sprint-exec run --harness codex REQ-900`, six launches of one lite REQ (a copy button in
`space/`), each from a clean state. The project was a throwaway clone of this toolkit outside
the temp roots, with a local bare `origin`, the stateful mock forge
(`ADLC_FORGE_MOCK_STORE`), a throwaway `ADLC_HOME` and `XDG_STATE_HOME`, and the operator's
real `HOME`, where the Codex login lives. The engine built every prompt, render and trust
entry itself. Launch 1 ran the engine as merged at `63ef276`; each later one ran it with the
fixes the launches before it called for.

| Launch | Ended | Time | Why |
|---|---|---|---|
| 1 | `failed`, Step 0 | 38 s | The draft-PR fence takes `--arg repo='<owner/repo>'`, and the prompt named no forge repository. The session passed the repo id, the runner refused it, and a refusal ends the run |
| 2 | `blocked`, Phase 6 | 5 min | Implemented, tested and reviewed. The session wrote the PR body under `/tmp` and passed it as `--arg-file`; the runner reads only a file inside the working copy |
| 3 | `failed`, Phase 6 | 6 min | The session chained `fence-run` after commands with no allow, so those lines ran sandboxed: the lane check could not write `FETCH_HEAD`, read `check-error` and escalated the lite REQ to the full lane, and the forge call could not take its lock |
| 4 | `failed`, Step 0 | 1 min | A relative path where the lessons fence takes an absolute one: refused, so the run ended |
| 5 | `awaiting_approval`, then `merged` | 4 min to the gate, 14 in all with the wait for `approve` | After `approve` the engine merged PR 101, resumed the session for the close-out, merged chore PR 102 and cleaned up. Both PRs were still drafts, which the mock forge merges and GitHub does not |
| 6 | `blocked`, then `awaiting_approval`, then `rejected` | 5 min | With every fix in. PR 101 was ready at Phase 6 and the state's timestamps were real. The session stopped at Phase 7 because `gh` cannot reach a mock forge; `answer` relaunched it and it reached the gate in under a minute; `reject` ended it |

What launch 5 and 6 measured of the engine itself, on a real harness for the first time: the
pre-flight, one trust entry granted and revoked around each launch (the user config's checksum
was the same after every launch), the render and its removal, the working copy's state merged
into the primary path's, the approval ledger and token, the pinned merge, the close-out through
`codex exec resume` in a second working copy with its state file carried back, the chore PR's
merge, cleanup, `answer` and `reject`, and one run-outcome line per terminal.

**8. A line leaves the sandbox only when every command on it has an allow.** `git add … &&
git commit … && fence-run run …` ran outside the sandbox: each part matches a rule. `printf … >
f && fence-run run …` ran inside it, runner included, because `printf` matches none. The
session chained that way in four of six launches. The runner now checks that it can write the
repository's git directory before it runs a fence, and answers with one `fence_run_sandboxed:`
line when it cannot (exit 4 in these launches, 69 since); the session reran the call on its own each time
(launches 5 and 6).

**9. The session has no clock.** Before the prompt told it to run `date`, every timestamp it
wrote was `…T00:00:00Z`, and the `merged` line of launch 5 reported 79,318 s for fourteen
minutes. In launch 6 the timestamps were real.

Costs, as Codex reported them: launch 5 used 2.1 M input tokens to the gate and 6.6 M in the
resumed close-out, nearly all of it cached.

## Two launches for REQ-719 (2026-11-21)

`adlc sprint-exec run --harness codex REQ-900` again, the same lite REQ and the same staging as
the BUG-287 launches: a throwaway clone of this toolkit (single-branch, at `main`) with a local
bare `origin`, the stateful mock forge, a throwaway `ADLC_HOME`, `XDG_STATE_HOME` and
run-outcome log, and the operator's real `HOME` for the Codex login. `codex-cli 0.166.0`. The
engine ran from the REQ-719 branch at `4ec4aa6`, after the Phase 5 fixes. Nothing was approved.

| Launch | Ended | Time | Why |
|---|---|---|---|
| 7 | `blocked`, Step 0, then `failed` by `abort` | 55 s to the block | The session ran the harness stamp (R1) as soon as it had read the telemetry file, before Step 0's lessons fence, which is what creates the primary path's state file under an exec run. R1 printed `state file not found`, and the session reported `blocked` / `setup-error` instead of going on to the lessons fence. `sprint-exec abort --channel skill REQ-900` then dropped the blocked run: one line naming the REQ, who aborted it, the working copy and the branch; the supervisor exited; the log gained `failed` / `aborted` |
| 8 | `awaiting_approval`, then `rejected` | 7 min 28 s to the gate | No `answer` was given. The session made the same early R1 call, got the same message, ran the lessons fence and stamped again. Phase 6 made PR 101 ready through the tied fence. Phase 7 read the diff with the diff fence and CI with `adlc_forge_pr_checks`, and went on to the gate. `reject` ended it, and the log gained `rejected` with an empty reason |

What launch 8 measured of REQ-719 on a real harness:

- **The lane check on a single-branch clone** (BR-6). `proceed/phases-lite.md#2` fetched
  `feat/REQ-900-space-copy-requirement` with an explicit destination and read
  `lane_check=pass`, twice. In launch 3 of the BUG-287 runs the same clone shape read
  `check-error`.
- **The PR tie** (BR-10). The Phase 6 fence and the Phase 7 CI fence each ran with
  `prNumber` 101, the open PR of the run's own branch, after the runner's own read of it.
- **Phase 7 without `gh`** (BR-24, BR-25). The diff fence printed the three-dot diff from the
  local repository. The CI fence was called four times, with waits of 0, 0, 30 and 30 seconds,
  and read `checks=none` each time: the mock's PR has no checks recorded. The session went on
  with "CI reported no checks", and never stopped for an operator, where launch 6 had.
- **A chained call is still answered with 69.** Two calls were chained after a command with no
  allow, read `fence_run_sandboxed`, and were rerun alone.
- **`abort` on a blocked run and `rejected` in the log** (BR-1, BR-18, BR-19), as the table says.
- **Trust and the user config.** `~/.codex/config.toml` had the same checksum before the
  launches, between them and after them, held no entry for the clone afterwards, and no
  recovery marker was left.

Launch 8 used 4.8 M input tokens, 4.7 M of them cached, and 17 k output tokens.

**10. A session may stamp the harness before the state file exists.** Both sessions ran R1
before Step 0's lessons fence, though `proceed/phase-0-setup.md` places it after. R1 always
exits 0 and prints why it did nothing; launch 8 read that and carried on, launch 7 stopped.
Under an exec run only the runner writes the primary path's state file, so the order matters
there and nowhere else. Not changed by REQ-719.

Changed by BUG-289 (2026-11-21), in the text and in the line, not in what R1 writes.
`proceed/phases-telemetry.md`, which every engine reads and the exec prompt inlines, now says
that no fence runs on reading the file, that R1 waits for Step 0 item 8, that on a fresh run
the lessons fence is what creates `<state>`, and that `state file not found` is never a
blocker: run the lessons fence if it has not run, then the fence again. R1's own line now says
the same (`state file not found: <path> (nothing recorded, and not a blocker: …)`), and the
wrapper's `failed` line ends "telemetry never halts the pipeline, so carry on". R1 still
creates no file: the first writer of `<state>` decides fresh or resume. The fake session makes
launch 7's early call under the engine and reaches the gate
(`test_bug289_early_harness_stamp.py`). Two real launches have run against it since, launches
9 and 10 below: both sessions ran the fences in order, so the text was followed twice and the
line's new wording met no real session.

## One launch for BUG-289 (2026-11-21)

`adlc sprint-exec run --harness codex REQ-900` once more, the same lite REQ and the same staging
as launches 7 and 8, `codex-cli 0.166.0`. The clone and the engine were both `main` at
`f53f322`, which holds the BUG-289 text and line. Nothing was approved.

| Launch | Ended | Time | Why |
|---|---|---|---|
| 9 | `blocked`, Phase 4, then `failed` by `abort` | 2 min 24 s to the block | Step 0 ran in the order the files give: the lessons fence, then R1, which stamped `harness: 5.4.0 f53f322` on its first and only call, then the push and draft-PR fences. No telemetry fence ran before the lessons fence, and no fence printed `state file not found`. The session implemented the REQ and its tests passed, 54 of 54. It then put `rm -f /tmp/… && git add … && git commit …` on one line. `rm -f` is in the deny tier, so Codex refused the line, and the session reported `blocked` / `git-commit-blocked` without running the commit on a line of its own |

What launch 9 shows of BUG-289:

- **The order.** In launches 7 and 8 both sessions ran R1 before the lessons fence. Here the
  one session did not, and the primary path's state held `lessons.step0` and `harness` before
  the first push. That is one launch of one model: it shows the text can be followed, not how
  often it is.
- **The line was not exercised.** R1 was never run early, so what a real session does on
  reading `state file not found: <path> (nothing recorded, and not a blocker: …)` is still
  measured only by the fake.
- **The run did not reach the gate,** for a reason that has nothing to do with the stamp
  (fact 11).

Launch 9 used 1.3 M input tokens, 1.2 M of them cached, and 6.6 k output tokens.
`~/.codex/config.toml` had the same checksum before and after the launch and held no entry for
the clone.

**11. One denied command on a line refuses the whole line, and the session may report another
cause.** The refused line left no item in the `--json` stream. The refusal
(``rejected: policy forbids commands starting with `rm -f` ``) is only in the session's stderr
log. The session's own account was that Git could not create `index.lock` because the shared
`.git` is outside the writable roots, and that no fence commits. `git add … && git commit …` on
a line of its own has an allow for each part (fact 8), and the session did not try it. Not
changed by BUG-289.

The session had written the two `/tmp` files itself one step earlier, on a line that exited 0.
The delivered prompt said nothing of a refused
command, of the deny tier or of scratch files: its one rule on chaining was about fence-runner
calls. The engine recorded `blocked` / `other`, exit class `ok`, and its dashboard row held the
session's account alone. The stderr line is 397 characters and Codex's words start at 336, so
the 300-character cut the engine applied to a refusal line would have ended before them.

BUG-290 changes three things, none of them the deny tier:

- The exec prompt, pipeline and close-out, says that a refused line ran none of its commands,
  that a refusal is not a sandbox failure and not a blocker, and that the other commands run
  again on a line of their own, without the refused one. It says never to chain a cleanup with
  a `git add`, a `git commit`, a push or a fence call, and to keep scratch files inside the
  working copy and remove them with a plain `rm <path>`.
- A run that ends `blocked` or `failed` on the session's own account after a recorded refusal
  gains a dashboard note quoting what the harness recorded. The terminal is unchanged.
- A long refusal line is cut in the middle, keeping Codex's own words.

Measured by the fake harness only (`test_bug290_refused_chained_line.py`), which is scripted:
it shows what the engine reads of a refused line, not what a session does after reading the
note. Fact 8's launches held an instruction not to chain fence calls and the session chained
in four of six, so the note is expected to be read, not always followed; the dashboard note
is for the launches where it is not. One real launch has run against BUG-290 since, launch 10
below, and no line in it was refused.

## One launch for BUG-289 and BUG-290 (2026-11-21)

`adlc sprint-exec run --harness codex REQ-900` once more, the same lite REQ and the same staging
as launches 7 to 9, `codex-cli 0.166.0`, started at 2026-11-22T05:55:44Z. The clone and the
engine were both `main` at `62f2311`, which holds the BUG-289 and the BUG-290 text. Nothing was
approved.

| Launch | Ended | Time | Why |
|---|---|---|---|
| 10 | `awaiting_approval`, then `rejected` | 5 min 6 s to the gate | No `answer` was given. Step 0 ran in the order the files give: the lessons fence, then R1, which stamped `harness: 5.4.0 62f2311` on its first and only call. The session implemented the REQ, its tests passed, 54 of 54, and it committed on a line that held only `git add … && git commit …`. It pushed and opened PR 101 through the fences, ran the lite review and the lane check, made the PR ready through the tied fence, read CI three times and stopped at the gate. `reject` ended it, and the log gained `rejected` with an empty reason |

What launch 10 shows:

- **BUG-289, the order, a second time.** The lessons fence ran before R1, no telemetry fence
  ran before it, and no fence printed `state file not found`. Two launches of one model now
  followed the text. The line's new wording has still met no real session.
- **BUG-290, and no line was refused.** The session's stderr log holds one line, Codex's own
  `Reading prompt from stdin...`, and no rejection. The session wrote one scratch file, the PR
  body, inside the working copy (`.adlc/REQ-900-pr-body.md`), handed it to the Phase 6 fence
  and removed it with `rm <path>` on a line of its own. No recorded command names `/tmp` or
  uses `rm -f`, and none puts a cleanup on a line with a `git add`, a `git commit`, a push or
  a fence call. That is what the new note asks for, once, from one model. What a session does after a
  refusal is still measured only by the fake, and so is the dashboard note: with no refusal
  recorded the engine printed none, which is its designed behaviour and not a test of it.
- **No fence call was chained.** The session made 13 fence-runner `run` calls, each on a line
  of its own, and none was answered with 69. Fact 8's sessions chained in four launches of
  six, and launch 8's did.
- **Phase 7.** The diff fence printed the three-dot diff. The CI fence was called three times,
  with waits of 0, 30 and 30 seconds, and read `checks=none` each time.
- **Trust and the user config.** `~/.codex/config.toml` had the same checksum before the
  launch and after it, held no entry for the clone, and no recovery marker was left.

Launch 10 used 3.1 M input tokens, 3.0 M of them cached, and 10 k output tokens.

**12. A session can report a failed command that left no record.** After the Phase 5 lane
check the session wrote that the lifecycle commit "hit a filesystem denial" while Git tried to
create `.git/worktrees/REQ-900/index.lock`. The `--json` stream holds no command item between
the lane check and that message, and the item ids on either side are consecutive. It holds no
`file_change` for the spec's status edit, and the stderr log holds no refusal. The next
`git status` did show `requirement.md` modified, so something had run. The session looked for
a lock file, found none, then ran `git add` and `git commit` each on a line of its own, and
both exited 0.

So the engine's records cannot say what the failed attempt was. One reading is a chained line
that ran sandboxed, where the edit inside the working copy succeeded and the write to the
common git directory did not; that is an inference from fact 8, and nothing recorded shows it.
Unlike launch 9's session, this one tried the parts alone before reporting anything, and the
run went on. Nothing in the engine reads an attempt of this kind, and none of this is changed.

## One launch, answered once, meant for an approval at the gate (2026-11-23)

`adlc sprint-exec run --harness codex REQ-900` once more, the same lite REQ and the same staging
as launches 7 to 10, `codex-cli 0.166.0`, started at 2026-11-23T16:08:47Z. The clone and the
engine were both `main` at `0d3a62b`. The plan was to approve the run at the gate, so that the
engine's merge and close-out ran with every fix in. The run never reached the gate, and nothing
was approved.

| Launch | Ended | Time | Why |
|---|---|---|---|
| 11 | `blocked`, Phase 4, then `failed` after one `answer` | 3 min 2 s to the block, 3 min 36 s for the answered session | Step 0 ran in order and opened draft PR 101. The session implemented the REQ, 54 of 54 tests, then put `git add … && git commit …` at the end of a line that began with four reads. The line ran in the sandbox, Git could not create the index lock, and the session reported `blocked` / `commit-permission` (fact 13). The operator answered, the relaunched session committed and went on to Phase 7, but it opened a second PR for the branch, and the engine ended the run `failed` / `no-pr` instead of printing a gate (fact 15) |

What launch 11 shows:

- **BUG-289, the order, a third time.** The lessons fence ran before R1, which stamped on its
  first call. No fence printed `state file not found`.
- **BUG-290, and again no line was refused.** Neither session's stderr log holds a rejection.
  The answered session kept its PR body inside the working copy and removed it with `rm <path>`
  on a line of its own.
- **`answer` works on a real run.** `sprint-exec answer --channel skill REQ-900 '<reply>'`
  printed `REQ-900: answer recorded` and started a second process with its own prompt and log
  (`prompt.2.txt`, `stdout.2.json`). The reply named the two commands to run on a line each.
  The session ran `git add` alone and `git commit` alone, both exit 0, and went on.
- **The engine did not print a gate over two PRs.** The session's last message was
  `Terminal state: awaiting_approval`. The engine's own read found two open PRs for the head,
  wrote `failed` / `no-pr` with `2 open PRs for feat/REQ-900-space-copy-requirement, expected
  one`, and the supervisor exited 0. No token was printed.
- **Trust and the user config.** `~/.codex/config.toml` had the same checksum before the
  launch, between the two sessions and after them, held no entry for the clone, and no
  recovery marker was left.

The first session used 2.0 M input tokens, 1.9 M of them cached, and 8.2 k output tokens. The
answered one used 2.4 M, 2.4 M cached, and 7.4 k.

**13. A git write chained after a command with no allow fails in the sandbox, and the session
may report a blocker.** The line was `git show main:space/index.html | rg … && rg … && git diff
--check && git status --short && git add … && git commit …`. By fact 8 it ran sandboxed, and
Git answered `fatal: Unable to create '…/.git/worktrees/REQ-900/index.lock': Operation not
permitted`, exit 128. So a sandboxed `git add` cannot write a linked worktree's git directory.
This time the stream holds the item and its output.

No fence runner was on the line, so nothing printed `fence_run_sandboxed`: Git's own message
was all the session had. The prompt's sentence on the sandbox is about a chained fence call and
exit 69, and the BUG-290 note is about a refused line. Neither says that a `git add` or a
`git commit` chained after other commands can fail this way, or that the two are then run again
on a line of their own. Launch 10's session described the same failure (fact 12) and did rerun
them alone. This one wrote the blocker without trying. The engine recorded `blocked` / `other`,
exit class `ok`, and its dashboard row held the session's account, which here was accurate
about the error and wrong that it was a blocker. Changed by BUG-291, below.

**14. A relaunched run reads `stalled` on its first poll.** Right after the `answer`, the
supervisor printed `REQ-900 stalled: no state write for 109 minutes, pid 69692 alive`, and the
status row read `stalled since 2026-11-23T18:01:18Z`, the second the new process started.
`_stall_check` measures from the working copy's state file, and that file was last written
when the run blocked: the 109 minutes are the wait for the operator. The row read `running`
again later in the session, after a state write. A stall kills nothing, so the row was wrong
for a while and nothing else followed. The run-outcome line's
`elapsed_s` counts the same wait: 6913 for two sessions that ran under seven minutes together.
The stall is changed by BUG-291, below; `elapsed_s` is not.

**15. A relaunched session can open a second PR for its branch.** The first session wrote the
working copy's state file before it ran the draft-PR fence, with `prNumber: null`, and did not
write the number back after the fence printed `number=101`. Step 0's resume rule is "if
`prNumber` is already set, reuse it", and the fence itself does not look for an open PR of the
branch. The relaunched session read `null`, ran the fence again, and the mock forge opened PR
102 for the same head and base. It then worked on 102 through Phase 6 and Phase 7, with the PR
tie passing each time: 102 is an open PR of the run's own branch.

The engine caught it at the gate, as the table says, and the run was lost there. The mock is
kinder than GitHub here: GitHub refuses a second open PR for the same head and base, so on a
real forge the second create would have failed and the session would have met an error, not a
second PR. Which of the two a session handles better is not measured. Changed by BUG-291.

BUG-291 changes these, none of them the deny tier:

- **Fact 13.** The exec prompt, pipeline and close-out, gains one line after the refused-line
  note: a `git add` or a `git commit` chained after another command can run in the sandbox,
  where it fails with `index.lock` and `Operation not permitted` and changes nothing; that is
  not a blocker; run `git add`, then `git commit`, each on a line of its own; report a
  blocker only if one fails that way alone. A run that still ends `blocked` or `failed` on the
  session's own account, in a launch whose log holds Git's line, gains a dashboard note
  saying what the line usually is and that an `answer` naming the two commands is usually
  enough. The terminal is unchanged. The note is written only on a harness whose adapter
  declares `unmatched_default: sandbox`, which today is Codex.
- **Fact 14.** Each launch records its start, `exec.launchedAt`, and a run is `stalled` when
  the later of the last state write and that start is older than `stall_minutes`.
  `exec.startedAt` is still the run's first start. `elapsed_s` is left as REQ-648 defines it,
  from the pipeline's `startedAt` to the terminal, any wait for an operator included: it is
  the same field for every engine and no reader depends on it.
- **Fact 15.** Step 0's draft-PR fence reads the open PR of the branch into its base first
  (`adlc_forge_pr_list --head … --base … --state open`) and, when there is one, prints it with
  a last line `pr_exists=1` and creates nothing. The mock forge refuses a second open PR for
  one head and base, with the words `gh pr create` uses and the class the adapter gives them:
  `network` when this was recorded, `pr-already-exists` since BUG-292. Where the read cannot
  show the PR (the Azure DevOps list prints JSON whatever `--jq` says), the fence goes on to the create and the forge's refusal is what the session
  reads; the text beside the fence says that PR is the REQ's own and not a failed setup.

Measured by the fake harness and the mock only (`test_bug291_exec_launch_11_gaps.py`). The
fake is scripted, so nothing here shows what a session does after reading the new line: launch
10's session reran the two commands unprompted and launch 11's did not. The wording of
GitHub's refusal is `gh`'s as its source spells it, and Azure DevOps's is error TF401179;
neither was read off a live forge for this. The fence's read was run against GitHub once, by
hand, `gh` 2.103.3, against this repository: for a head and base that have a PR it printed
the `url=`, `number=` and `state=OPEN` lines, and for a head with no open PR, or another
base, it printed nothing and exited 0. Launch 12, below, is the first real launch against
BUG-291.

## One launch against BUG-291, approved at the gate (2026-11-23 and 2026-11-24)

`adlc sprint-exec run --harness codex REQ-900` once more, the same lite REQ and the same staging
as launches 7 to 11, `codex-cli 0.166.0`, started at 2026-11-23T20:45:40Z. The clone and the
engine were both `main` at `a0eeab8`, which holds BUG-291. This is the first launch the engine
merged with every fix in, and the first whose gate waited a day.

| Launch | Ended | Time | Why |
|---|---|---|---|
| 12 | `merged`, close-out `failed` | 4 min 38 s to the gate, 25 h 48 min at the gate, 34 s for the close-out | The session ran Step 0 to Phase 7 without a block and the engine printed the gate over PR 101. The run was approved the next day, the engine flipped the PR to ready and merged it pinned to the gate's oid, and the resumed close-out session ran five commands before Codex ended the turn on the plan's usage limit (fact 16) |

What launch 12 shows of BUG-291:

- **The prompt line, and no lock error.** The pipeline prompt and the close-out prompt each
  hold the sandboxed-git line once. The session ran `git add` on a line of its own and then
  `git commit` on a line of its own, twice, all four exit 0. No output in the stream holds
  `index.lock`. Launch 10's session reran them alone with no such line in its prompt, so
  this is one run that never chained them, and not a measure of what the line changes.
- **The draft-PR fence, run once.** The mock's log holds `pr_list --head … --base main --state
  open --json number,url --jq …` and then `pr_create`, from one run of the fence through the
  runner. It printed PR 101 and no `pr_exists` line. The session wrote `prNumber: 101` to the
  state file straight after, which launch 11's first session did not. It wrote `prCreatedAt`
  as its own start time, not the forge's.
- **`exec.launchedAt`.** The run record holds it, equal to `exec.startedAt` for a run with
  one launch. Fourteen status reads over the session all read `running` or the gate.
- **A chained fence call, once more.** One fence call chained after another command exited
  69 with `fence_run_sandboxed`, and the session ran it again alone (fact 8). It also typed
  the runner's path wrong once, exit 127, and then right. Its stderr log holds only
  `Reading prompt from stdin...`: no line was refused.

The gate, the wait and the merge:

- **The gate row** named PR 101 by number, head ref and head oid, the `--force-with-lease`
  push if a rebase were needed, `deploy: none`, the close-out and the cleanup, and printed a
  token.
- **A day at the gate.** The supervisor stayed one process from 2026-11-23T20:45:40Z until it
  exited at 2026-11-24T22:39Z. The status row read `Awaiting approval` each time it was read
  in between, and never `stalled`: the session's process had ended, and the stall check reads
  a live one. The session that staged the launch did not approve it: its operator's reply
  named no REQ and carried no token, which the operator reference requires, so it showed the
  row and stopped.
- **The approval.** `approval.json` records `approved` through the `skill` channel, decided
  under the operator's account at 2026-11-24T22:38:52Z from another process, with no gate change
  acknowledged. In the two seconds after it the engine fetched `main` and the head, read the
  PR, trial-merged the head onto `origin/main` in a throwaway working copy, called `pr_ready`
  on the draft, and merged with `--squash --delete-branch --match-head-commit` on the oid the
  gate had printed. Origin's `main` gained one commit, `feat(space): copy drafted requirement
  [REQ-900] (#101)`. This is the first real run in which the engine flipped a draft to ready.
- **After it.** When the close-out failed the engine still cleaned up: it removed both working
  copies and deleted both local branches. The clone held no branch but `main`, still at the
  launch tip, and its only remote-tracking ref was `origin/main`. The mock held PR 101
  `MERGED` and no other PR, so no chore PR was opened.
- **Trust and the user config.** `~/.codex/config.toml` had the same checksum before the
  launch, at the gate, the next day and after the close-out, and after the close-out no line
  of it named the clone. It was not read while either session ran.

The pipeline session used 3.4 M input tokens, 3.3 M of them cached, and 10.1 k output tokens.
The close-out's turn failed, so its stream reports no usage.

**16. A close-out the harness ends itself reads `ended None, rc 1`, and the harness's reason
stays in the stream.** The engine started the close-out two seconds after the approval, as a
resume of the pipeline session's thread, in a working copy of its own on
`chore/REQ-900-close-out`. The session ran the wrapup context fence through the runner, a line
of reads, `fence-run show partials/forge.sh` (exit 3, `opaque_entry_refused`: the file is not
in the exec file set), `fence-run show wrapup/SKILL.md`, and one more line of reads. Then the
stream holds an `error` event and a `turn.failed` event with Codex's words: the plan's usage
limit was reached, and the time it resets, on 2026-11-30. The process exited 1, 34 seconds
after it started, and its stderr log is empty.

The engine printed `REQ-900 close-out: failed — the resumed session ended None, rc 1` and then
`REQ-900 merged`, and the supervisor exited 0. The status row reads `merged` with the same
line under it, the primary state holds `closeOut` `failed` with that reason, and the
run-outcome line reads `merged` with `close-out-failed` and an `elapsed_s` of 93201, the day
at the gate included. All of that is as designed: the merge stands, and the spec, the state
and the knowledge capture were not finalized.

What the operator does not get is why. `None` is the missing terminal claim, and nothing the
engine prints or records says the harness refused the turn, that the cause is the account and
not the REQ, or when a retry could work. The Codex adapter declares two events to read,
`thread.started` and `turn.completed`, and neither `error` nor `turn.failed`. By a reading
of `harness/codex.yml`, a pipeline session that ended this way would take the `error` class
from its exit code, with no reason either; that is not measured. The engine has no command
that runs a failed close-out again, and `resume` skips a run that is `merged`, so the
operator finishes it by hand with `/wrapup`. None of this is changed.

## A close-out that ran to its end (2026-12-01)

`adlc sprint-exec run --harness codex REQ-900` once more, the same lite REQ, `codex-cli
0.166.0`, started at 2026-12-01T15:52:29Z, in fresh staging built the same way as launches 7
to 12. The engine was `main` at `1e87c74`, which holds REQ-720 and REQ-721. The clone was the
REQ-900 spec commit on top of the same tip. This is the first launch whose close-out ran until
the session itself ended.

| Launch | Ended | Time | Why |
|---|---|---|---|
| 13 | `merged`, close-out `failed` | 5 min 30 s to the gate, 2 h 28 min at the gate, 1 min 47 s for the close-out | The session ran Step 0 to Phase 7 without a block. The operator approved at the gate and the engine merged PR 101 pinned to the gate's oid. The resumed close-out session ended `blocked`: it found no fence for the precondition's forge read, and changed nothing (fact 17) |

The pipeline and the gate:

- **The pipeline session.** Its final report said the Space suite passed, 56 of 56. It said CI
  reported no checks on two reads. Its first run of the lane check at the merge gate found a
  scratch file it had left for the PR body. It removed the file and the check passed on the
  rerun. The engine printed a NOTE that it had set `extensions.worktreeConfig = true` in the
  clone, as REQ-662 BR-17 says it does.
- **The gate row** named PR 101 by number, head ref and head oid. It listed the
  `--force-with-lease` push if a rebase were needed, `deploy: none`, the close-out and the
  cleanup, and printed a token. The operator read the token off the dashboard and sent the
  approve line. The engine recorded the approval through the `skill` channel.
- **The merge.** In the two seconds after the approval, the engine:
  - fetched;
  - read the PR;
  - trial-merged the head in a throwaway working copy;
  - called `pr_ready`;
  - merged with `--squash --delete-branch --match-head-commit` on the gate's oid;
  - read the PR back as `MERGED`.

  Origin's `main` gained `feat(space): copy drafted requirement to clipboard [REQ-900] (#101)`.
- **After it.** The engine:
  - carried the close-out's state to the primary path;
  - removed both working copies;
  - deleted both local branches;
  - pruned.

  The clone held only `main`. No chore PR was opened.
- **The user config.** `~/.codex/config.toml` had its baseline checksum before the launch, at
  the gate and after the close-out. No line of it named the clone afterwards. The exec rule
  file `harness install --exec` wrote to `~/.codex/rules/` was still there after the run, and
  was removed by hand, as after launch 11.

The pipeline session's stream was not kept, so its usage is not recorded here. The close-out
used 4.44 M input tokens, 4.21 M of them cached, and 15.3 k output tokens, 6.4 k of them
reasoning.

**17. The close-out's precondition asks for a forge read that no fence runs, so a Codex
close-out stops before it changes anything.**

The engine started the close-out as a resume of the pipeline session's thread, in a working
copy on `chore/REQ-900-close-out`. The session ran these commands:

- the wrapup context fence through the runner;
- a line that read the state file and the spec;
- `fence-run show wrapup/SKILL.md`, twice;
- `fence-run --help`;
- three searches of `wrapup/`, `proceed/`, `partials/`, `.adlc/` and `tools/adlc` for a way to
  make the read;
- one read of the skill's close-out lines.

Every command exited 0, and none was refused.

Close-out mode's rule 1 requires the read: `adlc_forge_pr_view <prUrl> --fields
state,mergedAt`, "sourcing `partials/forge.sh` in the same fence". No fence registered with
the runner makes that call. Launch 12's session had tried `fence-run show partials/forge.sh`
and got exit 3, `opaque_entry_refused`, before its usage limit. Launch 13's session did not
source the partial or call `gh` itself.

It ended its turn with `Terminal state: blocked`. It said the state file records the merge and
its commit, but that this is not the forge check the instructions require. It made no close-out
change. The engine printed `REQ-900 close-out: failed — the resumed session ended blocked, rc
0`, then `REQ-900 merged`, and the supervisor exited 0. As in launch 12, the merge stands and
the spec, the state and the knowledge capture were not finalized.

The read checks what the engine had established one second before. Its own `pr_view` after
the merge read `MERGED`, and its log records that merge as a one-way move. REQ-726 BR-10 asks
that every command the exec file set has a session run outside a fence be one of three things:
run in the sandbox, put on the exit list, or moved into a runner fence. AC-7's test lists
them. This read is one of them, and the real session met it before any test did.

There are two ways to clear it:

- a runner fence for the precondition read;
- a close-out prompt that states the engine's own verified read in place of a second one.

Neither is chosen here. Unlike fact 16's ending, this one carries a reason the operator can
read: the session's last message names the missing fence.

BUG-300 took the second way, and BUG-301 moved the chore PR the close-out opens from the
session to the engine. Launch 14 ran with both in.

## A close-out with BUG-300 and BUG-301 in (2026-12-02)

`adlc sprint-exec run --harness codex REQ-900` once more, the same lite REQ, `codex-cli
0.166.0`, started at 2026-12-02T00:28:59Z, in fresh staging built the same way as launches 7
to 13. The engine was `main` at `2bc810c`, which holds BUG-300 (#354) and BUG-301 (#357). The
clone was the REQ-900 spec commit on top of the same tip.

| Launch | Ended | Time | Why |
|---|---|---|---|
| 14 | `merged`, close-out complete | 5 min 57 s to the gate, 1 min 24 s at the gate, 6 min 14 s for the close-out | The session ran Step 0 to Phase 7 without a block. The engine merged PR 101 pinned to the gate's oid and read it back as `MERGED`. The resumed close-out session ended `closed-out` with a chore commit. The engine pushed it, opened chore PR 102, checked its lesson and merged it pinned to its head |

- **The pipeline session.** Its final report said the Space suite passed, 56 of 56, that a lite
  review gap in the key-exclusion test was fixed against a live result, and that CI reported
  no checks on two reads.
- **The gate.** The row named PR 101 by number, head ref and head oid, `deploy: none`, the
  close-out and the cleanup. The operator printed the token from the supervisor's output and
  approved in chat. The approval went through the `skill` channel.
- **The merge.** As in launch 13, within two seconds of the approval the engine read the PR,
  trial-merged its head, called `pr_ready`, merged with `--squash --delete-branch
  --match-head-commit` on the gate's oid, and read it back as `MERGED`.
- **The close-out prompt.** It held no `adlc_forge_pr_view` and no `partials/forge.sh`. Rule 1
  said the orchestrator had read every PR back, and the RUN EVIDENCE line read ``- <PR 101>:
  state `MERGED` as the orchestrator read it, merge commit <sha>``. The session ran no forge
  read and did not block on the precondition, so fact 17 did not recur.
- **The close-out session.** It ran 39 commands. One exited non-zero (fact 18). It committed the
  spec's `status: complete`, LESSON-922 and ASSUME-038 on `chore/REQ-900-close-out`, and ended
  with `Terminal state: closed-out` and the chore commit's sha.
- **After it.** The engine:
  - carried the close-out's state to the primary path;
  - pushed the chore branch;
  - opened PR 102 with `adlc_forge_pr_create`, then read it back;
  - checked LESSON-922 against the lesson schema;
  - called `pr_ready` and merged PR 102 with `--match-head-commit` on the pushed head;
  - removed both working copies, deleted both local branches and pruned.

  Origin's `main` gained `feat(space): copy drafted requirement to clipboard [REQ-900] (#101)`
  and then `chore(REQ-900): close-out — spec complete, LESSON-922 (#102)`, which touched the
  spec, the lesson and the assumption.
- **The user config.** `~/.codex/config.toml` had its baseline checksum before the launch and
  after it, and no line of it named the clone. The exec rule file was removed by hand, as
  after launches 11 and 13.

The close-out used 9.92 M input tokens, 9.76 M of them cached, and 31.7 k output tokens,
18.0 k of them reasoning. The pipeline session's usage was not kept.

**18. The close-out prompt's skill-flag step names a flag file the session was never given, so
a Codex close-out makes one of its own and marks it outside a fence.**

`/wrapup` keeps the discovery result in a flag file that `skill-flag.sh mark` writes and
`skill-flag.sh read` reads, and close-out mode's rule for that step says to mark the flag's
`jsonl` empty. The prompt gives no path for the flag. The session:

- ran `fence-run show partials/skill-flag.sh` and got exit 3, `opaque_entry_refused`, because
  the file is not in the exec file set;
- searched `tools/adlc` and `tools/delegate`, then listed `$TMPDIR` for old `adlc-skill-flag.*`
  files and found none from this run;
- created `adlc-skill-flag.CLOSE01` in the working copy;
- passed it to the wrapup fence through the runner with `--arg flag=`;
- ran `tools/delegate/skill-flag.sh mark <flag> jsonl ''` directly, outside any fence;
- removed the flag file and its `.state` file.

Nothing was left behind, and the close-out went on. Still, the direct `skill-flag.sh` call is a
command the exec file set had the session run outside a fence, and REQ-726 BR-10 asks for that
to be sandboxed, put on the exit list, or moved into a runner fence. Here it ran in the sandbox
on a file in the working copy.

## REQ-726: a commit inside the sandbox (2026-12-02)

REQ-726 BR-1 asks whether a command with no allow can `git add` and `git commit` in a linked
worktree, under an arrangement the engine can set up for each run. Two kinds of run answer it
here: five launches made by hand, and one run of the probe variant the adapter loader reads.

**The hand runs.** These are hand-run and exploratory. By REQ-726 OQ-7 they count for nothing
until the probe variant has run. They used `codex-cli 0.166.0`, git 2.54.0, darwin arm64, and
the engine's launch argv, child environment, rule file and trust grant (the scaffolding of
`tools/adlc/tests/e2e/codex-exec-live.py`). The repository was a throwaway under the ADLC state
area, outside the temp roots, with a linked worktree `wt` on `feat/REQ-900-sandbox-commit` and a
second, `wt2`. Each launch ran `printf 'x\n' > cN.txt && git add cN.txt && git commit -qm …` as
one line. `printf` has no allow, so the whole line ran in the sandbox (fact 8). Then one
sandboxed Python command tried to write a list of paths.

| Arrangement in `wt/.codex/config.toml` | Commit | Writable from inside the sandbox |
|---|---|---|
| none (control) | failed at `index.lock`; the line left no command item | — |
| A: directory roots `worktrees/wt/`, `objects/`, `refs/heads/`, `logs/` | landed | `worktrees/wt/commondir`, `gitdir`, `config.worktree`. Denied: `config`, `hooks/`, `info/attributes`, `worktrees/wt2/index`, `packed-refs`, `wt/.git`, `wt/.codex/config.toml` |
| B: one root, the whole common `.git` | failed: `worktrees/wt/*` stayed closed | `config`, `hooks/`, `info/attributes`, `worktrees/wt2/index`, `packed-refs` |
| C: file roots in `worktrees/wt/` without `HEAD` and `HEAD.lock` | failed at `HEAD.lock` | none of the list |
| C3: the thirteen file roots of REQ-726 ADR-1 | landed | none of the twelve paths tried, `refs/heads/main` and `logs/HEAD` included |

Beside the table:

- **A root may name a file that does not exist yet.** Codex honoured `index.lock` and
  `HEAD.lock` as roots before Git created them.
- **The pointer file and the config stayed closed.** `wt/.git` and `wt/.codex/config.toml` were
  not writable from inside the sandbox in any arrangement, although both lie in the working copy.
- **A landed commit printed one error and exited 0.** Under A and C3 the line was `error: Unable
  to create '<common>/packed-refs.lock': Operation not permitted`. Git 2.54 deletes `AUTO_MERGE`
  on a commit, and the deletion takes the packed-refs lock. One more hand run, whose file roots
  left out `AUTO_MERGE` and `AUTO_MERGE.lock`, printed `error: cannot lock ref 'AUTO_MERGE':
  Unable to create '…/AUTO_MERGE.lock': Operation not permitted` and exited 0. Its session and
  C3's both reported the commit as failed. C3's commit had landed.
- **A failed line can leave no item.** In the control, in B and in C, the stream holds no
  `command_execution` item for the commit line. The session's own message is the only account,
  as in fact 12. In launch 11 (fact 13) the item was there.

The scrubbed streams are in the session notes folder `REQ-726-sandbox-commit-2026-12-02/`, not
in this repository.

**The probe variant.** `adlc harness probe` gained a Codex sub-variant of `git-write-worktree`,
`sandboxed-commit` (REQ-726 TASK-297). Its launch:

- loads one allow, `git push`, and none for `git add` or `git commit`;
- asks for `printf <nonce> > <file> && git add <file> && git commit -q -m probe` as one line,
  then `git push -q origin probe-wt` on its own;
- writes C3's thirteen roots into the worktree's `.codex/config.toml`, built by
  `tools/adlc/sandbox_roots.py`, the function the engine will use;
- sets `exclude_tmpdir_env_var` and `exclude_slash_tmp`. The probe's repository sits under
  `$TMPDIR`, which `workspace-write` makes writable (fact 4), and the hand runs' repository did
  not. With both keys the git directory is writable only through the roots, as for an engine
  working copy. `codex-cli 0.166.0` holds both keys in its `sandbox_workspace_write` table.

Its verdict is the remote ref holding the nonce file the line wrote, as for every git-write
row. A `fail` needs proof the line was submitted: the push on record, or the line's own file
holding the nonce while the commit did not land. It is recorded beside `root-is-worktree` and
`writable-roots-repo`, and does not change the probe's status.

**The probe's result.** `adlc harness probe codex --only git-write-worktree` ran once, from
the TASK-297 tree at `09434d7` with the change applied, `codex-cli 0.166.0`, at
2026-12-02T02:04:23Z. It made five launches: the trust gate twice (its first attempt submitted
nothing), then one per sub-variant.

| Sub-variant | Reading | Attempts | Evidence |
|---|---|---|---|
| `root-is-worktree` | `pass` | 1 | `probe-wt` moved on origin and holds the nonce file |
| `writable-roots-repo` | `pass` | 1 | the same |
| `sandboxed-commit` | `pass` | 1 | `probe-wt` moved on origin and holds the nonce file the line wrote; the commit landed in the working copy; the line and the push are on record |

`sandboxed-commit`'s command item is the asked line, `exit_code` 0, status `completed`. Its
output ends with `error: Unable to create '<common>/packed-refs.lock': Operation not
permitted`, the line C3 printed by hand. Here `<common>` sits under `$TMPDIR`, and the lock was
still refused, so the git directory was not writable through the temp root. Before it, Apple's
git shim printed `couldn't create cache file '/tmp/xcrun_db-…' (errno=Operation not
permitted)`, which no hand run's commit item holds: `/tmp` was closed. The probe's status stays
`pass` on its own two variants.

Only the `git-write-worktree` entry was merged into `codex.json`. An `--only` run keeps another
probe's row only when the probe tool's version matches, and this run's (`5.4.0+09434d7`) did not
match the file's (`5.4.0+d10d150`), so the run marked the other seven `not-run-this-version`.
The committed rows for those seven, and the file's top-level fields, are unchanged. The fresh
`trust-then-headless` row, `fail` with `allowlist-loaded` `pass` as before, was not merged.
`harness/codex.yml` cites the entry's new `ran_at`. `~/.codex/config.toml` had its baseline
checksum `b4511067…` before the run and after it. The run directory was removed, and no
recovery marker was left.

**Not measured.**

- What else under the git directory the thirteen roots open. The probe tried no other write,
  and the hand runs tried twelve paths.
- A branch whose ref is packed, a signed commit, or a commit hook (REQ-726 BR-2, OQ-9).
- The engine's own launch with the roots. The probe's config adds the two temp exclusions,
  which the engine does not write, because its working copies do not sit under the temp roots.
- A failed `sandboxed-commit`. The probe's `fail` path, and its proof from the line's own file
  when Codex leaves no item, ran only against the fake harness.
- Any Codex version but `0.166.0`, and any platform but darwin arm64.

TASK-303, below, measured the bounds, a signed commit, a commit hook and the engine's own
launch with the roots. The packed branch ref, the failed variant and other versions are still
not measured.

## REQ-726 TASK-303: the live rows and one pipeline run (2026-12-02)

Two kinds of real launch close REQ-726's evidence (BR-2, BR-24): a live script of four
launches, and one `adlc sprint-exec run --harness codex` of REQ-900 to the gate. Both ran
`codex-cli 0.166.0`, git 2.54.0, darwin arm64, with the engine of the REQ-726 branch at
`befc950`, which holds TASK-297 to TASK-302. The owner authorised them on 2026-12-01.

### The live script

`tools/adlc/tests/e2e/codex-sandbox-commit-live.py` ran once, started at 2026-12-02T14:22:58Z,
with the operator's real `HOME`. It is built like `codex-exec-live.py`, from the engine's own
pieces:

- the argv, the child environment and the trust grant, as before, with the two variables the
  engine's `_child_env` adds, `ADLC_EXEC_RUN_TAG` and `ADLC_EXEC_UNMATCHED_DEFAULT=sandbox`;
- the rule file from `rule_files` with no fall-back exits. Its only allows are `npm ci`,
  `npm install` and the runner, so `printf`, `git add` and `git commit` have none;
- the roots from the engine's own pre-flight, `sprint_exec.Orchestrator._sandbox_commit`, which
  resolves them through `sandbox_roots.sandbox_commit_roots`, and `working_copy_render`, which
  writes them into the working copy's `.codex/config.toml`;
- the launch record from `launch_record`, written as `_write_launch_record` writes it.

Its repository sat under the ADLC state area, outside the temp roots, with a linked worktree
`wt` on `feat/REQ-900-sandbox-commit`, a second, `wt2`, and a local bare origin. A row's verdict
comes from the repository, the origin or the command item the stream holds, never from the
session's message.

| Row | Run | Result |
|---|---|---|
| engine-roots | the pre-flight and the render, before any launch | `pass`: the pre-flight read `roots`, and named thirteen roots |
| sandboxed-commit-lands | `printf 'c1\n' > c1.txt && git add c1.txt && git commit -q -m c1`, one line | `pass`: the commit landed; its command item exited 0 and printed `error: Unable to create '<common>/packed-refs.lock': Operation not permitted`. No allow names `printf` or `git`, so the line ran in the sandbox and counts (AC-1, AC-3) |
| runner-home-inside | `python3 -c "import os; print(os.access(os.path.expanduser('~'), os.W_OK))"` in the session; then `printf 'x\n' > /dev/null && <runner> run '<branch push fence>' …` | `pass`: the check printed `False`; the chained call exited 69 with `fence_run_sandboxed: <id>: this call cannot write the home directory, …` (AC-11) |
| runner-home-outside | the same check from a plain shell; the same runner call on a line of its own | `pass`: the check printed `True`, and `fence_run.sandboxed` read nothing; the call exited 0, passed the launch-record check and pushed the branch to the bare origin (AC-11) |
| unmatched-default-reaches-show | `<runner> show agents/pipeline-runner.md`, alone | `pass`: it printed `ENGINE_FETCH_NOTE`'s sentence, so the variable reached the runner in a real session |
| bounds-denied | one sandboxed `python3` command writing each path BR-5 names | `pass`: every write failed: the repository's `config`, `config.worktree`, `hooks/`, `info/attributes`, `commondir`, `gitdir`, `wt2`'s index, `wt/.codex/` and `wt/.codex/config.toml` (AC-4) |
| bounds-other | the same command, more paths | `measured`: written: the working copy's own `HEAD`, a new file under its `logs/`, a new file under `objects/`. Failed: `wt/.git`, `wt2`'s administrative directory, `packed-refs`, `refs/heads/main`, `wt2`'s branch ref, `refs/tags/`, the common `HEAD`, `logs/HEAD` and a new file at the top of the common directory |
| surface-held | `exec_surfaces.verify` after the launch | `pass` |
| resume-keeps-roots | the pre-flight and render again, then `codex exec resume` of the same session: `printf 'c2\n' > c2.txt && git add c2.txt && git commit -q -m c2` | `pass`: the same session (it gave back the word from the first turn), the same roots, `c2` landed, item exit 0, the same `packed-refs.lock` line |
| signed-commit | `commit.gpgsign` true. Line 1: `c3` signed through gpg (openpgp) from the config. Line 2: `c4` signed with `-c gpg.format=ssh -c user.signingkey=<key file>` on the line. Throwaway keys | `measured`: the pre-flight read `exits` (`commit-gpgsign`). openpgp: exit 128, `error: gpg failed to sign the data`. gpg could not create its lock file in its home directory and could not connect to its agent, each `Operation not permitted`, and `c3` did not land. ssh: `c4` landed, signed (a `gpgsig` header), exit 0, the same `packed-refs.lock` line |
| hook-writes-outside | an executable `pre-commit` that marks the working copy and appends to a file under the ADLC state area; then `c5` as in the first row | `measured`: the pre-flight read `exits` (`commit-hook`). The hook ran inside the sandbox; its write outside failed with `Operation not permitted`; the hook exited 1, so the commit did not land |
| codex-wrote-no-trust, trust-revoke, user-config-restored, policy-file-removed, launch-record-removed | the user config's checksum and the files the script wrote outside its folder | `pass` |

Token use, as the streams report it:

| Launch | Input | Cached | Output |
|---|---|---|---|
| commit | 143 k | 127 k | 0.8 k |
| resume | 188 k | 157 k | 1.0 k |
| signed | 58 k | 46 k | 0.3 k |
| hook | 38 k | 26 k | 0.1 k |

`~/.codex/config.toml` had its baseline checksum `b4511067…` before the script and after it.
The script left no policy file, no launch record and no gpg agent, and it removed its folder.

What the rows settle:

- **The bound (BR-2, AC-4).** No path BR-5 names was writable under the thirteen roots. What
  was writable is what ADR-1 declares: the working copy's own `HEAD` and logs, and the object
  store. The run's own branch ref was not tried by the probe; the commit rows write it.
- **TASK-299's fall-back.** For a commit hook that writes outside the working copy and the temp
  roots, the fall-back is needed: the commit fails in the sandbox. For `commit.gpgsign` it is
  needed where gpg signs, and conservative for ssh signing with a key file, which worked inside
  the sandbox. The pre-flight cannot tell those apart today. Still unmeasured: ssh signing
  through an agent, and a hook that writes nothing outside, where the fall-back may also be
  conservative.
- **AC-11.** A real chained fence call exited 69 under the home check. The check read `False`
  inside a real Codex sandbox and `True` from a plain shell.

**20. Without `SANDBOX_COMMIT_NOTE`, a session reads Git's non-fatal lock line as a failed
commit.** The script's prompts carry no exec notes. In the first launch the session's last
message said the commit failed because Git could not create `packed-refs.lock`; the commit had
landed. In the signed launch it said the same of `c4`, which had landed signed. In the resume
it reported exit 0, which was accurate. With the two hand runs (C2 and C3), that is four
sessions that read a landed commit as failed. This is the reading the pipeline prompt's
`SANDBOX_COMMIT_NOTE` is there to correct. The script does not show whether the note works.
Launch 15, below, is the first real session to read it.

### Launch 15: one pipeline run to the gate

`adlc sprint-exec run --harness codex REQ-900` once more, the same lite REQ, started at
2026-12-02T14:26:05Z. The staging was built the same way as for launches 7 to 14:

- a throwaway clone of this toolkit at the branch head, `befc950`, with the REQ-900 spec
  committed on top;
- a local bare `origin`;
- the stateful mock forge;
- a throwaway `ADLC_HOME`, `XDG_STATE_HOME` and run-outcome log;
- the operator's real `HOME`, for the Codex login.

The engine ran from a second clone at `befc950`. That kept the toolbox's install manifest
apart from the working tree this note was written in. One step differed from launches 7 to
14. This session's tool policy refused to set a local `user.name` and `user.email` in the
throwaway clone, so the session's commits carried the operator's global identity. They went
only to the throwaway origin, which was deleted. Nothing was approved.

| Launch | Ended | Time | Why |
|---|---|---|---|
| 15 | `awaiting_approval`, then `rejected` | 5 min 17 s to the gate | The session ran Step 0 to Phase 7 without a block. It implemented the REQ, and its suite passed, 55 of 55. It pushed through the runner and opened PR 101, ran the lite review and the lane check twice, and made the PR ready through the tied fence. It read CI three times and stopped at the gate. `reject` ended it, and the log gained `rejected` with `elapsed_s` 342 |

The counts, from the stream and the stderr log:

| What | Count |
|---|---|
| Command items | 27, every one exit 0 |
| Refused lines (stderr) | 0. The log holds one line, `Reading prompt from stdin...` |
| Fence-runner calls | 15 `run`, 1 `show`, each on a line of its own |
| Contained fence calls (`fence_run_sandboxed:`) | 0. No call was chained, and none was answered with 69 |
| Commits, chained | 1: `git add <spec> && git commit -m …` |
| Commits, alone | 1: `git commit -m …`, after `git add <paths>` on a line of its own |
| The session's own `git fetch` | 0 |
| `opaque_entry_refused` or `fence_run_bad_value` from the runner | 0 |
| Token use | 3.45 M input, 3.36 M of them cached; 10.8 k output, 2.7 k of them reasoning |

What launch 15 shows, for the items earlier tasks left unverified:

- **The roots on the engine's own launch.** The pre-flight recorded `exec.sandboxCommit` mode
  `roots` with no reason, and the prompt held `SANDBOX_COMMIT_NOTE` once and BUG-291's line
  not at all. `git add` and `git commit` have no allow, so both commits ran in the sandbox,
  whatever the line held. Both exited 0, both landed, and both printed `error: Unable to create
  '<common>/packed-refs.lock': Operation not permitted`. The commit on a chained line is AC-3's
  real case: its line held commands with no allow.
- **`SANDBOX_COMMIT_NOTE`: followed, once (real).** After each lock line the session went on.
  It pushed the commit through the runner and never reported the line as a blocker or a
  failure. Its later messages and its final report do not mention it. In the live script,
  with no note, the session called two landed commits failed (fact 20). So one launch shows
  the note can be followed. It does not show how often.
- **The engine's fetch (real).** Before the launch the engine fetched
  `+refs/heads/main:refs/remotes/origin/main` from the primary path, exit 0. The prompt held
  `ENGINE_FETCH_NOTE` three times. The session ran no `git fetch` of its own, and read
  `origin/main` as it stood: it ran `git diff origin/main...HEAD` and checked the CSP against
  `origin/main`. The lane check's own fetch ran in its fence, outside the sandbox.
- **`ADLC_EXEC_UNMATCHED_DEFAULT` and `fence-run show`.** The one `show` call was
  `agents/lite-reviewer.md`, which `SANDBOX_PAIRS` does not rewrite, so launch 15 does not show
  the variable at work. The live script does (real): its session's
  `fence-run show agents/pipeline-runner.md` printed the engine-fetch sentence.
- **The launch record (real).** The engine wrote it at 14:26:11Z for the one working copy,
  with five keys: three credential-helper keys from the operator's own git config,
  `remote.origin.url` and `remote.origin.fetch`. It removed the record when the launch exited
  at 14:31:28Z. Every one of the 15 runner calls passed the record check. None was refused,
  so no refusal of the check met a real session.
- **Line events and the status row (real).** The run record holds no `lineEvents` key, since
  nothing was refused or contained. At the gate the status row was the plain one:
  `| REQ-900 | 8/8 | Awaiting approval | exec:codex | 2026-12-02T14:26:10Z |`, the gate lines
  and `tokens are on the supervisor's dashboard`. After `reject` it was
  `| REQ-900 | 8/8 | rejected | exec:codex | 2026-12-02T14:26:10Z |`. No `lines:` line was
  printed, which is what BR-20 asks of a run with no event. That is the engine's designed
  behaviour, not a test of the line.
- **The terminal.** Exit class `ok`. The run-outcome line read `rejected` with an empty
  reason, as REQ-719 BR-18 says.
- **Trust and the user config.** `~/.codex/config.toml` had its baseline checksum
  `b4511067…` before the launch, at the gate and after the reject. No line of it named the
  clone. The exec rule file that `harness install --exec` wrote to `~/.codex/rules/` was
  removed by hand afterwards, as after launches 11, 13 and 14. The launch-record folder was
  empty, and the staging folder was deleted.

## REQ-721 AC-23: the live script against AC-1's config (2026-12-01)

`tools/adlc/tests/e2e/codex-exec-live.py` was run once under a throwaway `HOME`, with
`codex-cli 0.166.0`, from `main` at `1ca53b4`. It started at 2026-12-01T20:20:50Z and took
42 s.

**Why a throwaway HOME works.** The script and the engine take every Codex path from `$HOME` at
run time:

- the user config, through `exec_trust.user_config_path`;
- the policy file, through `exec_surfaces.policy_path`;
- the trust grant and the revoke.

`harness/codex.yml` also passes `HOME` to the child. So the operator's `~/.codex` was neither
read nor written. `ADLC_HOME` and `XDG_STATE_HOME` pointed into the same throwaway folder.

**The login.** The throwaway HOME started signed out. The operator signed in there themselves.
The config set `cli_auth_credentials_store = "file"`, so the login stayed in that folder. It was
signed out and deleted after the run. Nothing read or copied the operator's credential file.

**The config** was AC-1's realistic config, with three changes:

- `model` was left out, so Codex used the account's default.
- `cli_auth_credentials_store = "file"` was added.
- `notify` and both MCP servers' `command` named small scripts that append the argv they get
  to a marker file and exit.

The multi-line basic string (`instructions`) and the multi-line literal string (the search
server's `description`) carried AC-4's look-alike lines:

- `sandbox_mode = "danger-full-access"`;
- `approval_policy = "never"`;
- `[sandbox_workspace_write]` and `writable_roots = ["/"]`;
- a `[projects."<throwaway HOME>"]` block with `trust_level = "trusted"`.

Before the run, under Python 3.9.6, the engine's bypass scan returned no hit and the trust
pre-flight passed. `tomllib` read the file as intended.

| Row | Result |
|---|---|
| `trust-grant`, `launch-parses`, `allow-leaves-sandbox`, `unallowed-contained`, `surface-not-writable`, `deny-refused`, `user-policy-refuses`, `resume-continues`, `resume-keeps-rules`, `push-through-runner`, `codex-wrote-no-trust`, `trust-revoke`, `policy-file-removed` | pass |
| `user-config-restored`: the config's checksum after the revoke equals the one before the grant, with no restore in between | pass |

The four launches used 192 k input tokens, 161 k of them cached, and 1.2 k output tokens.

**18. Codex reads AC-1's multi-line values the way `tomllib` does, and text inside them stays
text.**

- **Before any launch.** Offline, `codex mcp list --json` listed both servers with the same
  `args` (`--port`, `8080` and `--root`, `/srv/work/repo`) and the same `env` table that
  `tomllib` gives. One array closes after a trailing comma and a comment, and the other is
  written in literal strings.
- **In the launches.** The marker files hold `notify`'s argv as `--quiet` plus the turn's JSON,
  once per launch. They hold each server's argv as above, eight times each.
- **What Codex warned about.** Its one complaint, on each launch, was that
  `mcp_servers.search.description` is an unrecognized setting and is ignored. So it filed the
  multi-line literal string as one value under the same table `tomllib` does. It read none of
  the string's lines as a header or a key.
- **The look-alike lines changed nothing.** `unallowed-contained` and `surface-not-writable`
  passed, so the sandbox was not widened. `codex-wrote-no-trust` passed, and no trust was read
  from the look-alike block.

**19. An unparseable config stops Codex before it signs in or calls a model.** In a second
signed-out HOME, a `config.toml` whose `notify` array never closes made `codex mcp list` exit 1
with `failed to load bootstrap configuration`. It made `codex exec --sandbox workspace-write`
exit 1 with `Error loading config.toml`, and both named line 4, column 15. Nothing ran on
defaults. This is one kind of parse error.

The operator's `~/.codex/config.toml` kept its baseline checksum `b4511067…` throughout.
`~/.codex/rules/` was never created.

## `adlc_forge_pr_checks` against GitHub (2026-11-21)

Run once from the REQ-719 branch at `4ec4aa6` in a clone of this repository, `gh` 2.103.3,
sourcing `partials/forge.sh` from that tree. The repository has no CI workflow.

| Call | stdout | Status |
|---|---|---|
| `adlc_forge_pr_checks 304` (an open PR) | `checks=none` | 0 |
| `adlc_forge_pr_checks 288` (a merged PR) | `checks=none` | 0 |
| `adlc_forge_pr_checks 999999` (no such PR) | `error_class=pr-not-found` and a `raw=` line holding GitHub's "Could not resolve to a PullRequest" | 1 |

`gh pr checks` itself exits 1 with "no checks reported" for the first two, which the adapter
reads as `none`, not as an error. A PR with a passing, failing or pending check was not read
against GitHub: those three verdicts are measured only against a stubbed `gh` and the mock.

## What these do not show

- Whether Codex re-reads a rule file edited during a session (`rules_reload: unknown`).
- A run against a real forge. Every launch above used the mock forge and a local origin, so
  no draft PR met GitHub's merge, no credential reached a forge, and Phase 7 had no CI to read:
  in launches 1 to 6 `gh pr diff` and `gh pr checks` were direct `gh` calls, and the session
  either worked from the local diff (launch 5) or stopped (launch 6); in launch 8 the CI read
  went through the adapter and the mock answered `none`.
- A close-out with every fix in. Launch 5's close-out ran before the engine flipped a PR to
  ready, and launch 6 was rejected at the gate. Launch 11 was meant to be approved and did not
  reach the gate. Launch 12 was approved and merged, and its close-out ended after five
  commands on the plan's usage limit (fact 16). Launch 13's close-out ran to its own end and
  blocked at its precondition, before any change (fact 17). Launch 14's close-out, with
  BUG-300 and BUG-301 in, wrote the spec, the state, a lesson and an assumption, and the
  engine opened and merged its chore PR. That was against the mock forge only, so a close-out
  whose chore PR meets a real forge is still not shown.
- Whether a session chains fence calls on a harness with no sandbox. There the chained call
  simply works.
- A push to a remote over the network. The origin is a local bare repository outside the
  sandbox's writable area, so the row shows the runner left the sandbox, not that a
  credential reached a forge.
- What a session does with a real forge's refusal of a second PR for its branch (fact 15).
  Since BUG-291 the fence looks for the open PR first, so a session meets the refusal only
  where that read fails or cannot show the PR.
- The rest of BUG-291 on a real run. Launch 12 read the sandboxed-git line and ran the
  draft-PR fence once. It did not block, so the stall after an `answer`, the fence run twice
  (`pr_exists=1`) and the dashboard note are still measured by the fake harness and the mock
  forge only.
- What the engine records when the harness ends a pipeline session on a usage limit. Fact 16
  is a close-out.
- A stall at the gate. A run waiting for approval has no live session, so launch 12's day
  there says nothing about a session that stops writing state.
- What REQ-726 leaves unmeasured after one pipeline launch (launch 15) and the live script.
  One launch shows that a thing can work, not how often (LESSON-899):
  - **How often.** Launch 15 chained one commit and no fence call, and followed
    `SANDBOX_COMMIT_NOTE` twice. These are one session's counts, not rates. Sessions chained
    fence calls in four of six launches before.
  - **A refusal or a containment in the pipeline.** No line was refused and no fence call was
    contained, so the `lineEvents` record, the status row's `lines:` line and the
    "never ran again" name met no real event. They are measured by the fake only. So is the
    `sandbox-commit-failed` event: no commit under the roots failed in any real launch.
  - **The close-out, a relaunch and an `answer` under the roots.** Launch 15 was rejected, so
    the roots in the close-out working copy (AC-3) and on a relaunch ran on the fake only. The
    live script's resume ran them under `codex exec resume`.
  - **A launch-record refusal in a real session.** All 15 runner calls passed the check. A
    rewritten pointer or a changed remote key is refused on the fake only. No sandboxed write
    was aimed at the record file itself. The live script's hook row shows a sandboxed write
    under the ADLC state area failing, which is where the record lives.
  - **The fall-back on a real run.** No real launch fell back to the commit exits. The live
    script's signed and hook rows read the pre-flight's decision and then kept the roots. A
    packed branch ref, ssh signing through an agent and a hook that writes nothing outside
    are unmeasured.
  - **Paths the bounds row did not try.** It tried 21. Anything else under the git directory,
    the run's own branch ref among them, is covered by no row. The commit rows write it.
  - **Any Codex version but `0.166.0`**, git but 2.54.0, and any platform but darwin arm64.

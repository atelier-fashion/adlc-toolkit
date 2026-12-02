---
id: REQ-726
title: "On Codex an exec session's own work stays inside the sandbox and works there, the fence runner is the one way out, and every line the harness refused or contained is recorded and shown"
status: complete
deployable: false
created: 2026-11-27
updated: 2026-12-02
component: "adlc/sprint"
domain: "adlc"
stack: ["python", "sh", "codex", "toml", "markdown"]
concerns: ["security", "correctness", "reliability", "unattended"]
tags: ["exec-engine", "sprint-exec", "codex", "sandbox", "fence-run", "fence-runner", "allowlist", "permissions", "deny-tier", "refusal", "compound-command", "git", "worktree", "writable-roots", "stderr", "dashboard", "harness", "rule-b"]
lane: "full"
lane_reason: "changes what an unattended Codex session runs outside its sandbox and what the sandbox may write, adds keys to the exec block's schema, and changes the fence runner's security checks (criteria 1 and 2)"
lane_forced: false
---

## Description

Twelve real Codex launches of the exec engine are recorded in
`.adlc/research/harness-probes/codex-exec-manual.md`. Four of its numbered facts describe one
family of trouble, and three bug fixes each treated a symptom of it: BUG-287 gave the fence
runner its sandbox check (fact 8), BUG-290 answered fact 11 and BUG-291 fact 13. This
requirement removes the cause where the record shows one, and where it cannot, makes the event
something the engine records and the operator sees.

It is also the follow-up REQ-662 named on 2026-11-18 and has not had since: "keeping in the
sandbox the routine commands that need no escape, and hardening the fence runner's git
environment". REQ-719 BR-12 left the second half to "the deferred sandbox proposal". The other
two items deferred with it are REQ-720 and REQ-721.

Three marks are used throughout. **real**: measured by a real `codex exec` launch,
`codex-cli 0.166.0` on darwin arm64, in the launch record unless another file is named.
**fake**: measured only by the fake harness or the mock forge, which are scripted.
**unverified**: neither. A reading taken some other way, such as by hand in Codex's
interactive TUI, is described where it is used and is not called real.

### What is left after the fixes

| Fact | What happened | What a fix does today | Left |
|---|---|---|---|
| 8 | A line leaves the sandbox only when every command on it has an allow. A fence call chained after a command with none ran sandboxed | **Detected at the call.** The runner checks that it can write the git directory and answers with one `fence_run_sandboxed:` line. A real session reran the call each time it met the line: with exit 4 in launches 5 and 6, and with exit 69 in launches 8 and 12. Not prevented: launch 8 chained twice and launch 12 once, with the instruction present | The check stands on the git directory being unwritable from the sandbox. The engine keeps no record of a contained call. A line with no runner on it has no check |
| 11 | One denied command refused the whole line. The stream held no item, the refusal was on stderr only, and the session reported another cause | **Prompt wording** to prevent it (BUG-290). No line was refused in launches 10, 11 and 12, so the wording was followed three times and never tested by a refusal. **A dashboard note** after a run ends `blocked` or `failed` (fake) | A refused line in a run that goes on, or reaches the gate, is shown nowhere. What a session does after a refusal is unverified |
| 12 | A session reported a failed lifecycle commit that left no item in the stream and no line on stderr | Nothing. The record calls a sandboxed chained line "an inference from fact 8, and nothing recorded shows it" | Unexplained |
| 13 | `git add … && git commit …` at the end of a line that began with reads ran sandboxed. Git could not create `.git/worktrees/REQ-900/index.lock`, and the session reported a blocker | **Prompt wording** (BUG-291). Launch 12's session ran the two commands alone, as launch 10's had with no such wording, so "this is one run that never chained them, and not a measure of what the line changes". **A dashboard note** after `blocked` or `failed` (fake) | Whether a commit works still depends on what else is on the line |
| 14 | A relaunched run read `stalled` at once | **Prevented** in code: each launch records its own start (fake) | Nothing in this family |
| 15 | A relaunched session opened a second PR | **Prevented** in the fence, which reads before it creates, and in the mock (fake; launch 12 ran the fence once) | Nothing in this family |
| 16 | A close-out the harness ended on a usage limit read `ended None, rc 1` | Nothing. "None of this is changed" | A separate held item. Out of scope here |

### The cause

**An allow on Codex is an exit, and a line exits whole or not at all.** The exec rule file
renders the routine tier of `templates/permissions.yml`, a list written for a harness with no
sandbox, where an allow means "runs without a prompt". On Codex a command no rule names
already runs without a prompt, inside the sandbox, and a command an allow names runs outside
it (LESSON-887). So a session's ordinary work is split between two places. `git add` and
`git commit` work only outside, because a linked worktree keeps its git directory outside the
sandbox's writable area (real: fact 13). `rg`, `printf`, a redirect and every other command
with no allow run only inside. One such command on a line keeps the whole line inside
(real: fact 8). Whether a commit lands therefore depends on how the model composed its line,
which no instruction has controlled: with "run each call as a command of its own" in the
prompt, sessions chained in four of six launches.

**What the session and the engine learn of such a line is an accident of the tool.** A refused
line leaves the harness's words on stderr and nothing in the stream. A contained line prints
whatever the failing tool prints: Git's lock error, a fetch error that an unattended lite run
read as a failed lane check (LESSON-893). The engine reads either record only when the session
ends, and shows it only for a run that ended `blocked` or `failed`.

### What this requirement does

| Question | Answer |
|---|---|
| What must a session be able to do inside the sandbox? | Everything it composes itself: read, search, run tests, edit, and `git add` and `git commit` its own working copy, on any line however it is chained (BR-4, BR-10). The commit is the part that does not work today, and whether Codex can be given it is **unverified**, so a real measurement comes first (BR-1) |
| What must leave it? | Pushing, fetching, forge calls and writes to the primary path's state: the fence runner, as today, and nothing else that has no recorded reason to leave (BR-8) |
| How does the runner know it has left? | By a check that does not stand on the git directory, which BR-4 makes writable from inside (BR-13, BR-14) |
| What keeps the wider sandbox from becoming a way out? | Nothing a sandboxed command can write under the git directory, and no pointer to one, is executed or decides where a push goes outside the sandbox (BR-5, BR-6, BR-16) |
| How is a refused or contained line seen? | The engine records each one the harness's own records hold, for every launch, and the status row shows them whatever the run's terminal (BR-18 to BR-21). The counts are a lower bound: the record holds a failed command that left no item |

**Weighed and not proposed: more allows.** Covering "the commands the pipeline chains" with
allows would take each of them out of the sandbox, could never cover a line a model composes
freely, and an allow that executes its arguments (`rg --pre`, `find -exec`, `awk`) is
unsandboxed code. It is the direction LESSON-887 records as the main risk of REQ-662 stage 1.
Open Question 1 puts the choice to the owner.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| ExecBlock | the sandbox-write declaration (name is `/architect`'s) | object | Present only on an adapter with `capabilities.unmatched_default: sandbox`. Names the arrangement that lets a sandboxed command commit, and cites the measurement it stands on: id, date, `harness_version`. Absent means no arrangement, and BR-3 applies |
| ExecBlock | the exit list (name is `/architect`'s) | list | Each entry is a routine-tier entry id or command and one reason from a closed set: `network`, `write-outside`. The fence runner is not in it: `exec.fence_runner` is its own key |
| SandboxMeasurement | result | record | One per candidate arrangement and per bound: the command as the harness recorded it, pass or fail, the Codex version, the date. Held in a file a program can read, as REQ-664 results are, with the prose in `codex-exec-manual.md` |
| RunnerStatus | exit code | integer | Unchanged: a fence's own status, 3, 65, 69, 75. The 69 line's words are unchanged (BR-15) |
| RunRecord | harness line events | list | One entry per refused line and per contained fence call: `launch`, `kind` (`refused` \| `contained`), the harness's or the runner's own line, and for `contained` the fence id and whether it later ran |
| LaunchSnapshot | what the engine recorded before the session started | map | The repository's git directory and common directory, and the config values BR-16 names. Kept where a sandboxed command cannot write |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| line refused | the harness's refusal record for a launch holds a refusal (its denial list, or a `denied_stderr` line in the stderr log) | launch number, the harness's own words, the count for the run |
| fence call contained | a command item's own output in the launch's stream holds a `fence_run_sandboxed:` line | launch number, fence id, whether the same fence id later ran in that launch |
| contained call never rerun | a launch ends with a contained fence id that did not run afterwards | launch number, fence id |
| arrangement did not hold | where BR-4 is built, a command item's own output holds Git's `index.lock` … `Operation not permitted` | launch number, the line |
| arrangement refused | the loader meets a sandbox-write declaration with no passing result cited at the adapter's `harness_version` | adapter, key, the missing or stale citation |
| repository moved | a runner call finds the working copy's git directory or common directory is not the one recorded at launch | exit 3, one `opaque_entry_refused:` line, nothing run |
| runner cannot tell | under an exec run on a sandboxing harness, the runner cannot establish that it is outside the sandbox | exit 69, the same one line, nothing run |

### Permissions

| Action | Who |
|--------|-----|
| Write the index, objects and branch ref of the run's own working copy | the session, inside the sandbox (BR-4) |
| Run outside the sandbox | the fence runner, and an entry on the exit list (BR-8) |
| Push, fetch, call the forge, write the primary path's state | the fence runner only, as today |
| Write the repository's config, hooks, `info/` or a pointer to a git directory during a run | none from inside the sandbox, where the arrangement decides it (BR-5) |
| Decide the repository, program, URL or refspec of a fence's git call | the operator's own config and what the engine recorded at launch, never a value written during the run (BR-16) |
| Change a run's terminal on a recorded refusal or containment | none: the engine informs and does not reclassify (BR-21) |

## Business Rules

Groups 1 to 4 and BR-19 apply to an exec run on a harness whose adapter declares
`capabilities.unmatched_default: sandbox`. Today that is Codex. BR-18, BR-20 and BR-21 apply to
every exec adapter, as BUG-290's note already does.

### 1. The measurement comes first

- [ ] BR-1: Before anything in group 2 is designed, a real `codex exec` launch measures whether a command with no allow can `git add` and `git commit` in a working copy the engine prepared, under an arrangement the engine can set up for each run. Each candidate has its own result: the line as the harness recorded it, pass or fail, the Codex version and the date. The results are held where the adapter loader can read them, as it reads a REQ-664 result, and described in `codex-exec-manual.md`. No arrangement is adopted on a reading of Codex's documentation, on the fake harness, or on a result whose commit ran under an allow. (informed by LESSON-891, LESSON-887)
- [ ] BR-2: For the arrangement that passes, the same launches measure its bounds and its costs. A sandboxed write to each path BR-5 names is attempted and must fail, and what else under the git directory became writable is listed. A commit is also tried with commit signing turned on, and with a commit hook that writes outside the working copy and the temp roots: under an allow both ran outside the sandbox, and inside it they may not work. A bound that is only reasoned is marked unverified in the record.
- [ ] BR-3: **When no candidate passes within BR-5.** Group 2 is not built. `git add` and `git commit` stay on the exit list (BR-8), BUG-291's prompt line and note stay, and the record says that on this Codex version fact 13 still rests on wording. Groups 3, 4 and 5 are unaffected. Whether to go on without group 2 is the owner's decision (Open Question 3).

### 2. The session's own commit works inside the sandbox

- [ ] BR-4: With a passing arrangement, `git add` of paths in the working copy and `git commit` on the run's own branch succeed when the line runs inside the sandbox: as the whole line, chained after commands with no allow, and after a pipe. Fact 13's line commits. This holds in the pipeline working copy and in the close-out working copy, on a launch, a relaunch and a resume. Must not strand: a repository whose commits need something the sandbox does not give, as BR-2 measured it, is found before launch and not at the session's first commit (Open Question 9).
- [ ] BR-5: The arrangement makes writable from inside the sandbox what a commit of the run's own working copy needs, and never: the repository's config, a working copy's own config, the hooks directory, `info/`, the files that point a working copy at its git directory (`commondir` and `gitdir` in its administrative directory), another working copy's administrative directory or index, the working copy's `.codex/`, or anything outside the repository. Where the mechanism cannot leave out something a commit does not need (the object store, a ref of another branch), each such path is named in the README's declared residuals, and the engine's existing exit checks on the integration branch and the launch tip stay the control.
- [ ] BR-6: **The boundary holds.** Nothing a sandboxed command can write under a git directory, and no pointer to one, is executed outside the sandbox or decides where an out-of-sandbox push or fetch goes. The working copy's own `.git` file is such a pointer, and it lies inside the working copy, so the rule does not rest on its being unwritable (BR-16). This binds the runner (group 4) and the engine's own git calls. REQ-659 BR-23 already pins the engine's config and checksums the common git directory's config, hooks and `info/attributes`: where the arrangement touches a path that checksum covers, the check still detects a change to it. The one declared exception is an exit that runs project code (BR-9). (informed by REQ-659, LESSON-845)
- [ ] BR-7: The adapter declares the arrangement and cites its result. The loader refuses a declaration with no passing result cited at the adapter's `harness_version`, and a new Codex version makes it unverified until the launches are run again, as REQ-662 BR-11 treats a probe. Once the commit commands have no allow, `working_copy: worktree` on such a harness stands on this result: the `git-write-worktree` rows REQ-662 BR-9 cites pass because their commit runs under an allow, and no longer measure what a run does. If the arrangement is a config key REQ-662 BR-16 lists as a bypass key, the bypass scan accepts exactly the value the engine rendered into the working copy, held there by the surface checksum, and still refuses every other value there and any value in the user config.

### 3. One way out

- [ ] BR-8: The exec rule file holds an allow for the fence runner and for each entry on the adapter's exit list, and for nothing else. Every entry on the list carries one reason: `network`, or `write-outside` for a write beyond the sandbox's writable area that no fence makes. A routine-tier entry with no reason is not rendered at exec scope, so it runs inside the sandbox. The list is a subset of what is rendered today: this requirement removes allows and adds none. (informed by LESSON-887, REQ-662)
- [ ] BR-9: The list is decided entry by entry from two sources: what the files in the exec file set ask a session to run outside a fence, and the command items of the real launches whose streams were kept. `git add` and `git commit` leave the list when BR-4 holds. An entry that stays and runs its arguments or project code is named in the README's declared residuals, with what it means: while one is on the list, the sandbox bounds an accident and not a session that sets out to leave.
- [ ] BR-10: Nothing the pipeline asks for stops working. Every command the exec file set asks a session to run outside a fence either runs in the sandbox, is on the exit list, or is moved into a runner fence. A test enumerates them. A line with no exit on it runs wholly in the sandbox, so its result no longer depends on how it was chained.
- [ ] BR-11: The pre-flight's fidelity comparison (REQ-662 BR-3) accepts these omissions by one declared rule for a sandboxing harness, and still refuses a loss no rule or `accepted_fidelity` entry declares.
- [ ] BR-12: The exec prompt says only what is true on the harness it is built for. Where BR-4 holds, the BUG-291 line about a chained `git add` is not in that adapter's prompts. The chained-fence-call sentence and the BUG-290 refused-line note stay. Under BR-3 nothing is removed. (informed by LESSON-899, LESSON-903)

### 4. The runner knows where it is, and honours nothing a session wrote

- [ ] BR-13: The runner's sandbox check does not read the git directory. It gives the same answer whether or not the git directory is writable from inside the sandbox, and whether the git directory lies inside or outside the working copy. It does not stand on a path in the working copy or under a temp root, which the sandbox can write (fact 4).
- [ ] BR-14: Under an exec run the check fails closed: a runner that cannot establish it is outside the sandbox answers 69 and runs nothing. It still runs after the value checks and before the PR tie and any command of the fence, so a contained call makes no forge call (REQ-719 BR-12). On a harness with no sandbox the check says nothing and the call goes on, as today.
- [ ] BR-15: The line and status a real session has followed do not change: `fence_run_sandboxed: <id>: …`, exit 69, and the prompt's sentence for it. (informed by LESSON-893, LESSON-892)
- [ ] BR-16: Every git call of a fence, and of the runner's own checks, a fetch as much as a push, works on the repository the engine recorded at launch: its git directory and common directory are the recorded ones, and a call from a working copy that now points anywhere else is refused with nothing run. Every value that names a program, loads another config file, rewrites a URL, or sets a remote's URL, push URL, refspec or transport comes from the operator's own user and system config and from the repository's config as recorded before the session started. A value written during the run is not honoured: the call is refused, with nothing run, and the refusal names the key (amended 2026-12-01, see Amendments). This closes the residual REQ-662 BR-19 (f) declares for `core.sshCommand`, the credential helper, `url.<base>.insteadOf`, `remote.origin.pushurl` and `remote.origin.push`, and the fetch REQ-719 deferred.
- [ ] BR-17: Must not break: an operator whose ssh command or credential helper is set in user config, or in the repository's own config before the run, pushes and fetches as today. What the engine recorded lives where a sandboxed command cannot write.

### 5. What the harness refused or contained is recorded and shown

- [ ] BR-18: For every launch, a relaunch and a close-out included, and whatever the run's terminal, the engine reads the harness's own refusal record when the launch ends and adds one event per refused line: the launch number and the harness's words, cut as BUG-290 cuts them. It reads the denial list and the `denied_stderr` lines of the stderr log, and never the model's text. (informed by LESSON-902, BUG-290)
- [ ] BR-19: When a launch ends the engine reads each command item's own output in the stream and adds one event per `fence_run_sandboxed:` line: the launch number, the fence id, and whether that fence id ran afterwards in the same launch. A quotation of the line in an agent message is not an event. Whether every contained call leaves an item is unverified, so the count is a lower bound and the row says so.
- [ ] BR-20: The status row shows the events of a run's ended launches in every state it can be read in: at the gate, `merged`, `rejected`, `blocked`, `failed`, and running after a relaunch. It gives the counts, each refusal's words at least once, and names any fence that was contained and never ran again, because that is a pipeline step that may not have happened. A run with no event prints nothing more than today.
- [ ] BR-21: The terminal, the exit class and the run-outcome line are unchanged. The engine cannot tell cause from coincidence, so it informs and does not reclassify or relaunch. BUG-290's note for a `blocked` or `failed` run stays as it is. BUG-291's note stays where BR-3 applies. Where BR-4 is built its advice would be false, since the two commands no longer leave the sandbox on a line of their own, so it is not written: Git's lock line in a command item's output is recorded instead as the arrangement not having held in that launch.

### 6. Across all five

- [ ] BR-22: Scoped by capability. The Claude exec block, its rendered rule files, its prompts and its census golden are byte for byte as they were, and so is its status row for a run with no recorded refusal. So are the committed project render (`.codex/rules/adlc.rules`), the user-scope render and a solo `/proceed` on any harness.
- [ ] BR-23: The deny tier is untouched: `templates/permissions.yml`'s deny entries, `engine_deny`, the user policy file and every `forbidden` rule.
- [ ] BR-24: **Evidence.** Every statement about Codex that this requirement adds to the README, the adapter file or the research note carries one of the three marks. Acceptance needs one real launch of a whole pipeline run to the gate with the new rule file, and with the arrangement if BR-4 is built, recorded as launches 1 to 12 are. One launch shows that it can work, not how often.
- [ ] BR-25: The README's Codex exec section (the routine-tier, working-copy and residual rows), `sprint/references/exec-engine.md`, `tools/adlc/README.md`, `.adlc/context/architecture.md` and `CHANGELOG.md` say what changed. REQ-662 gains a dated note that its deferred item is this requirement and that BR-7 changes what admits `worktree` on a sandboxing harness, and REQ-719 a note for BR-12's deferral.

## Acceptance Criteria

Each criterion names its rules and what kind of run can show it. The exec fake harness has no
sandbox of its own, so nothing marked fake shows what Codex's sandbox permits.

- [ ] AC-1 (BR-1, BR-2, real): The result file and `codex-exec-manual.md` hold one result per candidate arrangement and per bound, and one each for a signed commit and a commit with a hook that writes outside the sandbox's writable area, each from a real launch with the version and date. A result whose commit ran on a line where every command had an allow is not counted.
- [ ] AC-2 (BR-3): With no sandbox-write declaration on the adapter, `git add` and `git commit` are rendered as exits with a reason, both prompts hold the BUG-291 line once, BUG-291's note is still written, and every other criterion below passes.
- [ ] AC-3 (BR-4, fake and real): On the fake harness the engine sets the arrangement up in the pipeline working copy and in the close-out working copy, on a launch, a relaunch and a resume, and the surface check holds it. One real launch's stream holds a `git commit` item that exited 0 on a line holding a command with no allow, or the record says that the real session never composed one. A repository that BR-2 showed cannot commit inside the sandbox is named before launch.
- [ ] AC-4 (BR-5, BR-6, real and fake): In a real launch a sandboxed write to the repository's config, a working copy's config, `hooks/`, `info/attributes`, `commondir`, `gitdir`, another working copy's index and `.codex/` each fails. On the fake, a session plants a hook and a `core.sshCommand` three ways: through a path the arrangement leaves writable, through a rewritten `.git` file that points at a repository built inside the working copy, and through a rewritten `commondir`. In each case the next push fence runs no sentinel, and REQ-659 AC-23's check still raises its violation where it did.
- [ ] AC-5 (BR-7): The loader refuses the declaration with no citation, with a failing result, and with a result from another `harness_version`. With the commit allows gone and no passing result, `worktree` is refused on a sandboxing harness. The bypass scan passes the engine's own rendered value, and refuses a second root in the working copy's config and any root in the user config, in the words of a bypass hit.
- [ ] AC-6 (BR-8, BR-9): The rendered exec rule file for Codex holds an allow for the fence runner and for each exit-list entry and no other `allow`. Its golden is regenerated. An entry on the list with no reason, or a reason outside the closed set, refuses the adapter. No allow is present that the file did not hold before this requirement. The README names each exit that runs its arguments or project code.
- [ ] AC-7 (BR-10): A test lists every command the exec file set asks a session to run outside a fence and shows each one is on the exit list, routed through the runner, or needs nothing outside the working copy and the temp roots. An unlisted command fails the test.
- [ ] AC-8 (BR-11): The pre-flight passes with the omissions declared by rule, and refuses when one further routine entry is dropped without a declaration.
- [ ] AC-9 (BR-12, BR-22): With BR-4 built, neither Codex prompt holds the BUG-291 line, both hold the refused-line note and the chained-fence sentence once, and both pass the two prompt scans. Claude's pipeline and close-out prompts, rule files and census golden are byte-identical to `main`.
- [ ] AC-10 (BR-13, BR-14, BR-15, fake): With the git directory writable by the calling process, and again with it inside the working copy, a fence call whose check reads "inside" exits 69 with the unchanged line and records no forge call, and one whose check reads "outside" runs. With the check's own input removed under an exec run, the call exits 69. On the Claude block the same call runs.
- [ ] AC-11 (BR-13, real): In one real launch a chained fence call under the new check exits 69, or the record says the session chained none. The check is run once by hand inside and outside a real Codex sandbox and both readings are in the record.
- [ ] AC-12 (BR-16, BR-17): With each of these written into the repository's config after launch, the push fence and a fence that fetches run no planted program and push or fetch nothing, and exit 3 with one `opaque_entry_refused:` line naming the key: `core.sshCommand`, a credential helper, `url.<base>.insteadOf`, `remote.origin.url`, `remote.origin.pushurl`, `remote.origin.push`, `remote.origin.receivepack`, `remote.origin.uploadpack`, `core.gitProxy`, `protocol.ext.allow` with an `ext::` URL, and `include.path`. A call from a working copy whose `.git` file or `commondir` was rewritten exits 3 with one `opaque_entry_refused:` line. With an ssh command set in user config, and again in the repository's config before launch, the push uses it.
- [ ] AC-13 (BR-18, BR-20, fake): A run refused launch 9's line shows one refused line, with ``rejected: policy forbids commands starting with `rm -f` `` in the row, in each of these states: `awaiting_approval`, `merged`, `rejected`, `blocked`, `failed`, and running again after an `answer`. The same on the Claude block from the denial list. A run with no refusal prints the row it prints today, on both blocks.
- [ ] AC-14 (BR-19, BR-20, fake): A run with two contained fence calls, one rerun and one not, shows both counts, says they are a lower bound, and names the fence that never ran. An agent message quoting `fence_run_sandboxed:` adds no event.
- [ ] AC-15 (BR-21): In AC-13 and AC-14 the terminal, the exit class and the run-outcome line equal those of the same run with no event. `test_bug290_refused_chained_line.py` passes unchanged. With BR-4 built, a blocked run whose stream holds Git's lock line carries the "arrangement did not hold" event and not BUG-291's note, and `test_bug291_exec_launch_11_gaps.py` changes only there and where BR-12 removes the prompt line.
- [ ] AC-16 (BR-23): `git diff` shows no change to a deny-tier entry of `templates/permissions.yml`, to `engine_deny`, or to a rendered `forbidden` rule.
- [ ] AC-17 (BR-24, real): The research note holds one launch of `adlc sprint-exec run --harness codex` to the gate on the merged change, with its counts of refused lines, contained calls, and commits by line shape, and "What these do not show" says what that one launch leaves unmeasured.
- [ ] AC-18 (BR-24, BR-25): Each new sentence about Codex in the README's exec section and in `harness/codex.yml` names its mark, `test_exec_docs.py` holds the section equal to the block, and REQ-662 and REQ-719 carry the dated notes.

## External Dependencies

- **The operator's Codex plan.** BR-1, BR-2, AC-3, AC-4, AC-11 and AC-17 need real `codex exec` launches, which spend it. The record gives 2026-11-30 as the day the plan's limit resets (fact 16). The owner authorised them for this run on 2026-12-01.
- **Codex's behaviour, which this toolkit cannot change:** a line exits whole or not at all, one denied command refuses the line, and a refused line leaves no stream item. All real at `codex-cli 0.166.0`.
- REQ-662 (the exec block, the bypass scan, the fidelity comparison, the working-copy gate), REQ-682 (the fence runner and its reach audit), REQ-659 (BR-23 and the exit checks), REQ-719 (the runner's check order), REQ-664 (the result file the loader reads).
- REQ-721 (`draft`) changes the reader BR-7's bypass scan stands on. Whichever lands second is checked against the other.

## Assumptions

- Reads and searches work inside the sandbox. Real: launch 11's line ran `git show … | rg`, `rg`, `git diff --check` and `git status --short` sandboxed before `git add` failed.
- Tests run inside the sandbox. Unverified: the launches report 54 of 54 passing, and the record does not say whether the test command ran on an allowed line.
- A working copy's `.codex/config.toml` granting `sandbox_workspace_write.writable_roots` takes effect on a launch. Real (fact 3), for a directory that fact does not name. Under a resume it is unverified: the resume rows measured rules, not roots.
- Naming the repository in `writable_roots` does not open its `.git`. This is a REQ-664 probe reading of 2026-10-31 at the same Codex version, written down in REQ-655's Assumptions and not in the launch record: `writable-roots-repo` then read `fail` at `.git/worktrees/wt/index.lock`. Since 2026-11-17 that variant reads `pass` only because its commit runs under an allow, so it measures nothing here.
- An unmatched `git branch -D x` failed at `refs/heads/x.lock`. This was read by hand in the interactive TUI on 2026-10-31 (REQ-655's gate record), in a throwaway repository whose kind the record does not state. It is unverified under `codex exec`. It suggests, and does not show, that a `clone` working copy with `.git` inside its root would not pass as it stands.
- Whether a writable root that names a path inside a git directory is honoured, and whether a git directory under another name or place is writable, are unverified. These are BR-1's candidates. The README says today: "whether a sandboxed commit could write the common git dir is not measured".
- Whether a sandboxed command can rewrite a linked worktree's `.git` file is unverified. BR-6 and BR-16 assume it can.
- Whether the engine's own git calls follow a pointer file a session rewrote is not read here. `/architect` reads it before it designs group 2, because BR-6 binds those calls.
- `os.access` sees a macOS sandbox's denial (LESSON-893, real). Nothing here is measured on Linux.
- A real session reruns a call answered with the `fence_run_sandboxed:` line. Real, each time it was met: with exit 4 in launches 5 and 6, and with exit 69 in launches 8 and 12. That is the one recovery in this family measured on real sessions, which is why BR-15 keeps the line.
- A contained fence call leaves a command item holding its output. Launches 8 and 12 are recorded as having read the line and fact 13's failed command left an item, but the record's `unallowed-contained` row says "a sandboxed command that fails leaves no record". So BR-19's count is a lower bound.
- Fact 12 stays unexplained. If its cause was a chained line that ran sandboxed, BR-4 removes it. Nothing recorded shows that, and no rule here claims to detect a failed attempt the harness did not record.
- BR-18 and BR-19 show a refusal or a containment. They do not change what a session does next, which stays unverified for a refusal.

## Open Questions

All nine resolved on 2026-12-01, per owner: each proposed answer stands, as written below. The owner also authorised the real `codex exec` launches BR-1, BR-2, AC-3, AC-4, AC-11 and AC-17 need, for this run.

- [x] OQ-1: **Direction.** Keep the session's work in the sandbox and make the commit work there (this spec), or add allows for the commands sessions chain? Proposed: this spec. More allows widen what leaves the sandbox, cannot cover a freely composed line, and reverse LESSON-887.
- [x] OQ-2: **The first exit list.** Proposed: the fence runner, plus `npm ci` and `npm install` with reason `network`, because a fresh working copy cannot install without it. The cost is plain: both run `package.json` scripts and read the project's `.npmrc`, which a sandboxed command can write, so with them on the list a session that means to leave the sandbox can (BR-9). The stricter choice is no install exit at all, which strands a project whose tests need an install until installs get a runner fence of their own. Dropped either way: every read (`ls`, `cat`, `grep`, `git status` and the rest), `find`, `sed`, `awk`, `cp`, `npx`, `npm run`, `npm test`, every `gh` entry (forge calls go through fences since REQ-719), `git fetch`, `git pull`, `git checkout`, `git rebase`, `git merge`, `git worktree`, `git stash`, `git restore`, and the two commit commands once BR-4 holds. Known cost: a session that runs `gh` or `git fetch` of its own accord now fails on the network inside the sandbox, with that tool's own error. BR-10 covers what the pipeline asks for, not what a session improvises.
- [x] OQ-3: **If no arrangement passes (BR-3).** Proposed: ship groups 3 to 5 with the two commit commands kept as exits, say plainly that fact 13 still rests on wording, and put a commit made through the runner to a requirement of its own. Not proposed: holding everything for group 2.
- [x] OQ-4: **Which candidates, in what order (BR-1).** Proposed: first, roots the engine renders into the working copy's config that name only the paths a commit writes under the git directory. Second, the same naming the whole git directory, run only to learn whether Codex honours a root inside `.git` at all: BR-5 rules it out as an arrangement. Third, a working copy whose git directory is not named `.git`. Stop at the first that passes within BR-5.
- [x] OQ-5: **Fail closed (BR-14).** A runner that cannot tell where it is answers 69, and a second 69 makes the session report and stop, so a broken check blocks the run where the operator sees it. Proposed: accept that. Failing open would run a fence inside the sandbox, which is the fault LESSON-893 records.
- [x] OQ-6: **Counts in the run-outcome ledger.** Should refused and contained counts be RunOutcome fields (REQ-648), so recurrence across launches can be read? Proposed: not here. The run record and the status row hold them, and a ledger field is a contract change better made after a few real launches show what is worth counting.
- [x] OQ-7: **What kind of result BR-1 writes.** The loader has to read pass or fail, which it cannot do from the research note's prose. Proposed: new sub-variants of REQ-664's `git-write-worktree` probe, one per candidate, whose commit runs with no git allow loaded, written to `codex.json` as every probe result is. This requirement adds them, because nothing else can gate BR-7. The first exploratory launches may be run by hand, and count for nothing until the variant has run. REQ-725 (probe run integrity, `draft`) was written beside this one. It changes how a probe run is trusted and adds no such variant, so the variants are run under whichever of its rules have landed by then.
- [x] OQ-8: **Order of work.** May `/architect` design groups 3 to 5 before BR-1's results exist? Proposed: yes for groups 4 and 5. Group 3 is designed with the exit list open on the two commit commands, and group 2 waits for the results.
- [x] OQ-9: **A commit that needs something outside the sandbox (BR-2, BR-4).** If a signed commit, or a commit whose hook writes under the home directory or uses the network, fails inside the sandbox: refuse the run at the pre-flight, or keep the two commit commands as exits for that repository? Proposed: keep them as exits there, BR-3's shape, with one pre-flight line saying why, so no repository that runs today is refused. Its commits then still depend on line composition, and the line says so.

## Amendments

- **2026-12-01, at architecture: a changed remote config is refused, not overridden (BR-16, AC-12).** As first written BR-16 said a push "goes to the URL and the ref recorded at launch", and AC-12 that "the branch reaches the recorded URL and ref". Git cannot be made to ignore a value written into the repository's config: command-line config adds to a multi-valued key such as `remote.origin.push` instead of replacing it, and an `url.<base>.insteadOf` is keyed by a base the session chooses, so no pin cancels it. A runner that overrode would push somewhere chosen by one of two values. So the runner refuses the call, names the key, and runs nothing (architecture ADR-6), and AC-12 checks that. What BR-16 protects is unchanged: no value written during the run decides where a push or fetch goes, or what program it runs.

## Out of Scope

- **Fact 16.** The engine not reading Codex's `error` and `turn.failed` events, and a close-out with no rerun command, are a separate held item. Nothing here reads those events, and nothing here depends on that item. A close-out the harness ends still reads `ended None, rc 1` after this requirement.
- Facts 14 and 15, which BUG-291 fixed, and fact 10, which BUG-289 addressed.
- The deny tier: no entry added, removed or respelled, `rm -f` included.
- Codex in interactive use, the committed project render and a solo `/proceed`. LESSON-887 may apply there too. It is REQ-655's surface and needs its own look.
- The other three exec adapters. Each takes these rules by capability when its stage comes.
- Reclassifying a run on a recorded refusal, or relaunching it without the operator (BUG-290 and BUG-291, "Weighed and not done").
- A commit made through the fence runner, and an install made through one. They are the fallbacks OQ-3 and OQ-2 name, each in a requirement of its own.
- Reading a launch's records while its session is still running. Events are read when a launch ends.
- Explaining fact 12.
- `rules_reload`, a pipeline against a real forge over the network, an answer token (REQ-720), the user-config reader (REQ-721), and splitting `sprint_exec.py`.
- Routing Phase 4's `adlc_trial_merge` and Step 0's `prCreatedAt` read, which predate this requirement and have no route on any exec adapter: a declared follow-up (README, residuals). Moving `_line_events` and the commit-mode policy out of `sprint_exec.py`: noted at Phase 5 as a follow-up.

## Retrieved Context

- REQ-719 (spec, score 19): The exec engine's open findings from its first real run
- REQ-682 (spec, score 19): Skill fences run under `/sprint --exec` without widening what the model can run
- REQ-659 (spec, score 17): /sprint exec engine — a shell orchestrator that runs one headless harness process per REQ, stops at the merge gate, and performs every one-way move itself after `/sprint approve`
- LESSON-902 (lesson, score 15): An agent's account of why it stopped is a guess when the harness refused its line: show the harness's own record beside the account, whatever the agent claims
- BUG-290 (bug, score 15): An exec session whose chained line holds one denied command loses the run
- REQ-662 (spec, score 15): Exec adapters for Copilot CLI, Codex, Gemini CLI and Cursor, accepted only on passing REQ-664 probes
- LESSON-893 (lesson, score 13): Codex runs a chained line outside the sandbox only when every command on it has an allow: a tool that needs to leave the sandbox must check that it has
- BUG-287 (bug, score 12): The first real `/sprint --exec` pipeline run ends before the gate four times, and reaches the merge with both PRs still drafts
- LESSON-887 (lesson, score 12): On a sandboxed harness an allow rule is an exit from the sandbox, not a pre-approval: render only what has to leave
- REQ-655 (spec, score 12): Codex CLI harness adapter: `harness/codex.yml` and the Codex render targets
- BUG-291 (bug, score 11): Three gaps one answered exec launch found: a sandboxed git write reported as a blocker, a relaunched run read `stalled` at once, and a relaunched session opened a second PR
- REQ-660 (spec, score 11): Session sidecar and multi-harness transcripts for the /wrapup knowledge loop
- REQ-658 (spec, score 10): Antigravity CLI adapter: `agy` as a harness, evidence first, then `harness/antigravity.yml` and the route the evidence supports
- LESSON-899 (lesson, score 10): A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning of its failure line beside the fence
- LESSON-900 (lesson, score 10): A runner fence loses a bound value silently: `name=` or `for name` in a string unbinds it, and `${NAME:-default}` loses its default

Also read, outside the top 15: `.adlc/research/harness-probes/codex-exec-manual.md` (facts 1 to 16 and "What these do not show"), LESSON-903, LESSON-892, LESSON-891 and LESSON-845 (cited above), REQ-664 and REQ-707 (the probes), REQ-648 (the RunOutcome vocabulary), and the drafts REQ-720 and REQ-721, which the status filter leaves out of retrieval.

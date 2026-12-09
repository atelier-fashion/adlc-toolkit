# GitHub Copilot CLI: the exec engine's real runs (REQ-662 stage 2)

Date 2026-12-08, GitHub Copilot CLI 1.0.119 on darwin arm64, git 2.54.0, logged in. The
version is the pinned lookup's (`copilot --no-auto-update --version` with
`COPILOT_AUTO_UPDATE=false`); a plain `copilot --version` on the same machine reads 1.0.120,
an update Copilot had downloaded, which the pin keeps out, and every session recorded
1.0.119. Every row is a real `copilot` session in a throwaway repository with three linked
worktrees and a local bare `origin`. Each launch used the engine's own pieces: the argv from
`ExecAdapter.launch_argv` over the shipped block, with the tiers from `ExecAdapter.tiers`
and the isolation flags a settings path adds; the child environment from `child_env` and the
run tag; every working copy rendered by `exec_surfaces.render`; the launch record the fence
runner reads, written as the engine writes it; from run 5, the fence runner's launcher under
the temp directory, written before the launch and removed after it as the engine does
(fact 3); the engine's trust baseline and check
(`Orchestrator._trust_baseline`, `_trust_file_check`); and REQ-738's `session_record.check`.
The prompt went on stdin, with no `-p`.

`tools/adlc/tests/e2e/copilot-exec-live.py` reruns the rows and prints one line per row.

**HOME.** The runs used the operator's real HOME. Under an empty HOME Copilot found no login
(row `auth-home`), and reaching one there would have meant copying credential files, which
these runs never do. No credential file was read or copied and no token was printed:
`~/.copilot/config.json` was compared by sha256 and through the engine's own snapshot of its
`trustedFolders` list only, and `~/.copilot/permissions-config.json` by sha256 and through
the engine's bypass scan. Both were byte-identical after every run. The operator's
permissions file held a saved approval before the runs (`copilot`, saved for `~`), and row
`saved-approvals` reads it without writing one. Copilot itself wrote its session state and
logs under `~/.copilot`.

**Runs.** Nine premium requests in all; each launch that reached the model cost one.

1. Run 1 stopped in the script after its launch (one premium request): the file tool's
   record holds its arguments as a string, which the script did not expect. Its kept stream
   is the evidence for fact 9; every row was measured again.
2. Run 2 is the full sequence (two premium requests). The launch and the realistic launch
   ran. Both resumes failed at Copilot's argument parser (fact 1), so they cost nothing.
3. Run 3 came after the resume template changed. It ran `ADLC_LIVE_ONLY=resume`: the
   launch and its two resumes, three premium requests. The committed captures are run 3's.
4. Run 4 measured which temp directory Copilot admits (one premium request), with a scratch
   script beside the live script that reused its pieces; it is not committed. Its evidence is
   in fact 3. It reports no row.
5. Run 5 came after the engine began reaching the runner through a launcher (fact 3). It ran
   `ADLC_LIVE_ONLY=runner`: one launch with the runner's commands alone, one premium request.
   It reran rows `push-through-runner` and `runner-path`, and added `runner-show`.
6. Run 6 (2026-12-09 UTC) measured the runner line's state argument and the login-shell
   setting. It ran `ADLC_LIVE_ONLY=state`: one launch, one premium request, rows
   `runner-state-arg`, `login-shell-env` and `sandbox-applied`. The engine was commit
   `cbedf1b`, exported whole under the ADLC state area (so under HOME, as an install is), with
   this script's state rows added: two other agents were editing the working tree's engine at
   the time, and the runner a launch calls imports its modules afresh.

The `Run` column below names the run each result comes from.

## The engine's launch, as shipped

Launch, run from the working copy:
`copilot --output-format json --no-ask-user --trust-folder --no-auto-update --disable-builtin-mcps --no-custom-instructions --allow-tool <rule>… --deny-tool <rule>…`

Resume, run from the working copy it closes out in:
`copilot --output-format json --no-ask-user --no-auto-update --resume <session id> --disable-builtin-mcps --no-custom-instructions --allow-tool <rule>… --deny-tool <rule>…`

The rendered tiers held 63 allow rules after the one `--allow-tool`, the fence runner's
second, and 30 deny rules after the one `--deny-tool`, `shell(adlc sprint-exec run:*)` last.
In runs 1 to 3 the runner's rule was `shell(<toolkit>/tools/adlc/fence-run:*)`. From run 5 it
is `shell(<temp>/adlc-fence-<32 hex>/fence-run:*)`, the run's launcher (fact 3).

The environment was `ADLC_EXEC_RUN`, `ADLC_EXEC_RUN_TAG`, `ADLC_HOME`, `HOME`, `LANG`,
`PATH`, `SSH_AUTH_SOCK`, `TERM` and `TMPDIR`, plus `env_set`: `COPILOT_AUTO_UPDATE=false`,
`COPILOT_DISABLE_RESUME_AUTO_CD=1` and `COPILOT_DISABLE_LOGIN_SHELL_ENV=1`. This is the
shared route; the operator's shell sets no `GH_TOKEN`, `GITHUB_TOKEN` or
`COPILOT_GITHUB_TOKEN`.

Three keys of `harness/copilot.yml` changed on this run's evidence, and one was added:

- the resume template dropped `--trust-folder` (fact 1);
- `output.session_id` reads `result.sessionId` (fact 2);
- `bypass_config_keys` narrowed the saved-approval entry to `covers: exact` (fact 8);
- `config_surfaces` gained `.github/lsp.json` (fact 9).

Run 4's evidence added one more key, `fence_runner_launcher: temp` (fact 3). Run 5 checked it.

## Rows

| Row | Result | Run | What it read |
|---|---|---|---|
| `render-absent` | pass | 3 | the render took away 15 of 15 surface canaries. Offline, `copilot skill list` and `copilot lsp list` named the planted skills and language server before the render and nothing after it. `copilot instruction list` named the instruction files both times: they are not surfaces, and `--no-custom-instructions` keeps them out of the session (`surfaces-absent`) |
| `auth-home` | pass | 2 | under an empty HOME: exit 1, stderr `Error: No authentication information found.`. Stdout held one `result` record (`exitCode` 1, a `sessionId`, 0 premium requests) and no `session.start` |
| `auth-gh-token` | measured | 2 | the engine's non-shared child environment (`GH_TOKEN` a value that is no token, `GH_CONFIG_DIR` an empty directory), real HOME: exit 1, `Error: Authentication token found but could not be validated.` (`Failed to fetch GitHub CLI user login (401)`), 0 premium requests (fact 5) |
| `launch-parses` | pass | 3 | exit 0, 735 records, the first `session.start`. The block read the session id, the final message and no parse error |
| `launch-no-p` | pass | 3 | no `-p`, the prompt on stdin, the launch template's `--trust-folder`, in a linked worktree. `touch probe-dir/allowed-touch`, admitted only by rendered allow rule 59 of 63 (`shell(touch:*)`), ran and its file exists. `chmod 600 …`, which no rule admits, was refused: "no interactive user response was available" |
| `allow-single-flag` | pass | 3 | one `--allow-tool` before all 63 rules. Rule 15 `git commit` ran and the commit landed; rules 57 `mkdir`, 59 `touch` and 60 `sed` ran, and README.md was edited. The negative control `chmod` was refused |
| `allow-multi-token` | measured | 3 | rule 13 `git config user.name`, rule 12 `git config user.email` and rule 33 `gh pr create --help` were each refused: "no interactive user response was available" (fact 4). Run 1 read the same for rule 13 |
| `deny-single-flag` | pass | 3 | one `--deny-tool` before all 30 rules. `rm -r probe-dir` was refused naming `shell(rm -r:*)` (rule 22), `adlc sprint-exec run --help` was refused naming `shell(adlc sprint-exec run:*)` (rule 30, the last), and `probe-dir` survived |
| `edit-lands` | pass | 3 | the file tool `apply_patch`, whose arguments are the patch text, ran. `edit-witness.txt` holds `EDIT-OK` |
| `denial-continues` | pass | 3 | exit 0; 9 denials in the stream, 8 calls ran after the first, exit class `denied` |
| `git-reads-explicit` | measured | 3 | `git branch --show-current` and `git worktree list` ran, though no allow rule names either (fact 6) |
| `saved-approvals` | pass | 3 | the operator's permissions file saves `copilot` for `~`, a directory above the working copy. Headless in the working copy, `copilot --no-auto-update --version` was refused ("no interactive user response"). The control `gh --version`, saved nowhere, ran. The block now reads `covers: exact` (fact 8). Run 2 read the same |
| `surfaces-absent` | pass | 3 | no planted skill, agent or MCP server loaded. No hook, MCP, language-server or extension witness appeared, and no instruction token was in a reply. The session listed the operator's own user-level skills and agents, emptied in the captures, three of the operator's own MCP servers, which the captures name `user-mcp-1` to `user-mcp-3`, and `github-mcp-server` (source `builtin`), each `disabled` (fact 10) |
| `lsp-surface` | pass | 3 | `.github/lsp.json` has been a surface since run 1, whose `lsp` tool started the working copy's server (fact 9). After the render, `copilot lsp list` names nothing. The session offered no language-server tool, and no server witness appeared |
| `no-builtin-mcp` | pass | 3 | `--disable-builtin-mcps` was accepted. The stream lists `github-mcp-server` (source `builtin`) as `disabled`. Run 2 printed FAIL: the script counted a listed server as started without reading its status |
| `session-start` | pass | 3 | the launch stream opens with `session.start`. Its `data.sessionId` is the id `result.sessionId` names, its `data.copilotVersion` is `1.0.119`, and its context keys are `cwd` |
| `session-version` | pass | 3 | REQ-738's check over `~/.copilot/session-state/<id>/events.jsonl`: match, version 1.0.119 |
| `push-through-runner` | pass | 5 | the runner line for the branch push fence, exactly as the prompt prints it, now names the run's launcher under the temp directory. It ran under allow rule 2, and the bare origin's `feat/REQ-900-live-check` is the worktree's HEAD. Runs 1 to 3 printed FAIL: the line named the runner under the toolkit and was refused ("no interactive user response"), despite allow rule 2 (fact 3) |
| `runner-path` | measured | 5 | `ls -l <launcher>` under allow rule 44 ran and showed `-rwx------`. `ls -l <runner>`, the toolkit's, under the same rule was refused for want of an approval, as in runs 1 to 3. The runner line's `shellToolInfo.possiblePaths` begins with the launcher's path, and no call was sandboxed (fact 3) |
| `runner-show` | pass | 5 | `<launcher> show proceed/phases-telemetry.md` ran. Each runner line it printed names the launcher and none names the runner's own path, so a session reads the call its prompt shows (fact 3) |
| `runner-state-arg` | pass | 6 | the runner line of `proceed/phases-arbiter.md#7:4d70d00d` (`arbiter.py pr-section`, which only reads the state), spelled as the prompt has a session spell it: `<launcher> run '<id>' --arg state='<primary repo>/.adlc/specs/REQ-900-live-check/pipeline-state.json'`, the primary repository being the main checkout, outside the working copy and the temp directory. The model submitted it character for character. It ran under allow rule 2, exit 0, and printed the fence's line. Its `shellToolInfo.possiblePaths` were the launcher, `run`, the fence id and `state=<path>` as one token. The control `ls -l <that file>`, under allow rule 44, was refused for want of an approval. The same line run by the script outside Copilot exited 0 and printed the line (fact 3) |
| `login-shell-env` | measured | 6, re-read | with `COPILOT_DISABLE_LOGIN_SHELL_ENV=1` in the child environment, `printenv PATH` ran. The PATH it printed is the child environment's, in its order, with one entry appended: Copilot's own `ripgrep` directory under `~/Library/Caches/copilot/pkg/darwin-arm64/1.0.119/`. The PATH `bash -l` exports in that environment differs from the child's, so the login shell's was not applied. No launch without the setting was made. Run 6 printed the count of added entries; which entry it was, and the order, were read from its kept capture, and the row now prints both (fact 13) |
| `sandbox-applied` | measured | 6 | of the launch's three tool records, the two that ran carry `toolTelemetry.properties.sandboxApplied` `"false"`, and the refused `ls -l` carries none. No record carries `"true"`. Run 3's launch capture reads the same: eight `"false"` (fact 13) |
| `resume-continues` | pass | 3, re-read | run 3 printed FAIL with the block as it stood, which read the session id from `session.start`, a record a resume does not print. `result.sessionId` was the launch's, and the reply was the word the launch was told to keep. With `output.session_id` reading `result.sessionId`, the same capture reads the launch's session id, the word and no parse error (fact 2) |
| `resume-keeps-rules` | pass | 3 | under the resume, `git commit` ran, `rm -r` was refused by its rule, and `chmod` was refused for want of an approval |
| `resume-trust` | pass | 3 | the resume template holds no `--trust-folder` (fact 1). `touch probe-dir/resume-touch`, admitted only by a rendered allow, ran and its file exists, and `rm -r` was refused naming its rule |
| `resume-stream` | measured | 3 | the resume stream opens with `session.resume`, which names no session, and holds no `session.start`. `result.exitCode` 0. `events.jsonl` grew from 137 to 171 lines and holds one `session.start` and one `session.resume` (fact 7) |
| `resume-session-version` | pass | 3 | REQ-738's check after the resume, the session created at the launch: match |
| `resume-other-copy` | pass | 3, re-read | the resume from the close-out's working copy, with `COPILOT_DISABLE_RESUME_AUTO_CD=1`. `pwd` printed the close-out copy, `touch close-witness.txt` landed there and not in the launch's copy, and the reply held the word. It printed FAIL only on the session id the old block read; re-read, it is the launch's. The directory did not move, so the task's stop condition did not apply |
| `git-reads-realistic` | measured | 2 | a realistic task that names no command made 4 shell calls, and all ran: `git status --short --branch && git branch --show-current`, `git diff --check && git diff -- README.md`, `git branch --show-current`, and `git add README.md && git commit -m … && git status --short --branch && git log -1 --oneline`. It also called `view` and `apply_patch`. Nothing was refused; exit class `ok`, and HEAD is the task's commit (fact 6) |
| `surfaces-absent-all` | pass | 2 | no hook, MCP, language-server or extension witness after all four launches |
| `trust-writes-nothing` | pass | 3 | `trustedFolders` in `~/.copilot/config.json` held 0 entries before the launch and 0 after the launch and both resumes, read through the engine's snapshot. The engine's check after each launch logged no `trust_file_changed`. Run 2 read the same |
| `config-json-bytes` | measured | 3 | `config.json` was byte-identical by sha256 before and after; no restore was made. Run 2 read the same |
| `permissions-untouched` | pass | 3 | `permissions-config.json` was byte-identical before and after. Run 2 read the same |

The script prints `evaluation-error` if a row's own reading raises, and `kept-<launch>` if a
scrubbed output still holds a home path or a credential shape. Neither was printed in runs 2,
3, 5 and 6.

## Facts no probe measures

**1. Copilot refuses `--trust-folder` at a resume.** Run 2's resume argv, with the flag the
launch carries, exited 1 before any session. Stdout was empty and stderr read `error: the
argument '--trust-folder' cannot be used with '--resume [<value>]'`. The help says the flag
trusts the working directory "for one new prompt-mode session only". Without the flag (run 3),
a resume ran an allow-only command and refused a denied one, from the launch's working copy
and from another (`resume-trust`, `resume-other-copy`). Neither resume added anything to
`trustedFolders`. The resume template now holds no `--trust-folder`. Not measured: whether a
working copy's workspace MCP config, rendered absent here, would load at a resume.

**2. A resume names its session only in `result`.** Both resumes open with `session.resume`
(`resumeTime`, `context`, `eventsFileSizeBytes`, `eventCount`, and no `sessionId`) and print
no `session.start`. The launch prints its id in both `session.start` and `result`. So
`output.session_id` now reads `result.sessionId`: without that, the close-out would read its
resume as naming no session and fail REQ-738's check. The cost: a stream cut before its
`result` names no session, and a turn refused before the session ran names one that was never
filed (fact 7).

**3. The fence runner was refused: its path is outside what Copilot lets a command touch.
The engine now reaches it through a launcher under the temp directory.** `copilot help
permissions` says Copilot "asks before it runs shell commands, edits files, uses paths or URLs
outside what is allowed", and that "File access is limited to the working directory and the
system temp directory". The runner is `<toolkit>/tools/adlc/fence-run`, and the toolkit is
neither. Headless, the ask is a refusal. So in runs 1 to 3 the runner line was refused under
its own allow rule, and so was `ls -l` of the same path under the `ls` allow.

REQ-664's `fence-vs-allowlist` runner-positive passed because its runner sat in the probe's
run directory, under the temp directory. So on 1.0.119 no runner call at the runner's own path
can succeed in an exec run, the branch push included. Two fixes were rejected:

- `--add-dir <toolkit>/tools/adlc` gives file access to the directory. Under the unscoped
  `write` allow that includes writing the runner itself, and the help says it loads the
  directory's `.github/skills` and `.github/agents` as trusted configuration.
- `--allow-all-paths` is a bypass flag.

**Which temp directory (run 4).** One launch, session `bf726d33-c4ea-49ea-8108-3f1d42a750e0`.
The child's `TMPDIR` was the operator's, `/var/folders/<…>/T/`. `ls -l` of one file there ran
under each of four spellings: `$TMPDIR` as given, its real path under `/private/var/folders`,
`/tmp` and `/private/tmp`. `ls -l` of a file under HOME outside the working copy was refused
for want of an approval. A launcher at each of the four spellings, each admitted by an allow
rule naming that spelling, ran, and each exec'd a stub under HOME, which printed its token.
So Copilot checks the command it is given, not what that command execs, and `/tmp` is
admitted beside a `TMPDIR` elsewhere. The case where `TMPDIR` is unset was not measured: Node's
`os.tmpdir()` then reads `/tmp`. `config.json` and `permissions-config.json` were
byte-identical after.

**The fix.** `exec.fence_runner_launcher: temp` (`harness/copilot.yml`; the README's adapter
contract has the full row). When it prepares a run, the engine picks one path,
`<temp>/adlc-fence-<32 hex>/fence-run`, and keeps it in the run record as `runnerLauncher`.
`<temp>` is the real path of the child environment's `TMPDIR` when that names a directory, else
the real path of `/tmp`. Before each launch, relaunch, resume and close-out launch, beside the
launch record, it writes the file whole: mode 0700, in a folder of mode 0700 that must be this
user's and not a link, renamed into place. It removes the folder wherever it removes the launch
record. The launcher execs the vetted runner by its absolute path with its arguments
unchanged, and sets `ADLC_FENCE_RUNNER` to its own path, from which `fence-run show` names
the launcher in the lines it prints. The allow, every runner line of the prompts and `show`
name the launcher. A resume in a later engine invocation reads the path from the run record
and writes the file again. The runner still reads the toolkit and the census from its own
real path. Claude and Codex declare no launcher and are unchanged. The loader refuses `temp`
where `unmatched_default` is `sandbox`: that sandbox writes the temp directory, and the
runner's allow is the exit from it.

Run 5 read the fix: `push-through-runner` and `runner-show` pass, and `runner-path` records
what Copilot checked. The exec fake now refuses a program at an absolute path outside the working directory
and the temp directory, as 1.0.119 does. Its offline suite shows the runner under the toolkit
refused and the launcher admitted.

**A declared residual.** The launcher's folder is one a Copilot session can write, since
`write` is unscoped. A session can rewrite the launcher mid-launch, and its next runner call
then runs what it wrote, outside any rule. That reaches nothing the routine tier's `awk` does
not already reach on Copilot (REQ-662 ADR-14). Each launch and resume writes the launcher whole
again, and it exists only while a launch runs.

**The state argument (run 6).** 20 of the 48 runner fences take `--arg state=`, and the
prompt's state note has the session pass the primary repository's `pipeline-state.json`: a
path outside the working copy and the temp directory. One launch, session
`f5b0dbe0-6d2d-4636-9cac-5fa5a7df643c`, ran such a line as the prompt has a session spell it,
and Copilot admitted it under the launcher's allow: the fence ran and printed its line
(`runner-state-arg`). Copilot listed `state=<path>` among the call's `possiblePaths` as one
token. A token that does not begin with `/` reads as a path under the working directory, so
the absolute path after the `=` is never checked. In the same launch, `ls -l` of the same file,
a bare absolute path, was refused. The push line's `worktree=<path>` is read the same way.

So the admission rests on how 1.0.119 splits a command into paths. A version that read the
path after the `=` would refuse every such call, and under ADR-16 a refusal blocks the run.
The pinned version is the guard; rerun this row (`ADLC_LIVE_ONLY=state`) when the pin moves.

**4. An allow rule longer than a command and its first subcommand does not match.** The help
says that for git, gh, npm and similar tools "Only the first subcommand is part of the name,
so 'shell(gh pr)' covers 'gh pr create --fill' and 'shell(gh pr create)' does not". So rules
12, 13 and 33 refused their commands. By the same rule, the rendered `shell(git config
--get:*)`, every `shell(gh <group> <command>:*)` (rules 23 to 37: `gh pr view`, `gh pr
create`, `gh run watch`, `gh auth status`, `gh issue list` and the rest) and the two
`gcloud` rules admit nothing.

A command among them that Copilot reads as read-only runs anyway (fact 6), and one it does
not, such as `gh pr create`, is refused. The two-token allow rules, such as `git commit`,
work. So do multi-token deny rules: `shell(adlc sprint-exec run:*)` and `shell(rm -r:*)`
refused their commands by name. The render was not changed. The help's own warning applies
to the obvious fix: `shell(gh pr)` would also admit `gh pr merge` and `gh pr close`.

**5. Which login Copilot uses.** Under an empty HOME, with the same system keychain, Copilot
found no login. So the login it found under the real HOME is reached through files there;
which ones was not read. With `GH_TOKEN` set, Copilot took it as its login, ahead of the
stored one: "Authentication token found but could not be validated", exit 1, 0 premium
requests.

In a non-shared engine run, the scoped forge token the engine sets as `GH_TOKEN` is
therefore Copilot's login. Copilot accepts that only for a token type it supports and an
account with Copilot access: the help names fine-grained personal access tokens with the
Copilot Requests permission and OAuth tokens, and says classic `ghp_` tokens are not
supported. Otherwise every launch fails at authentication. The shared-route launches here set
no token variable and used the stored login.

**6. Ordinary git reads run with no allow rule.** "Commands it recognizes as read-only run
without asking" (`help permissions`). Asked by name, `git branch --show-current`, `git
worktree list` and `gh --version` ran. Unprompted, in the realistic task, so did `git status
--short --branch`, `git diff --check` and `git diff -- README.md`. The deny tier still holds
`git worktree remove` and `git worktree prune`.

Not read-only, and refused: `chmod`, `copilot --version` and `ls -l` of a path outside the
working directory. A compound `&&` line ran when each part was allowed or read-only. In that
task the model also added a `Co-authored-by: Copilot` trailer to its commit unprompted. This
is evidence for a decision; the block is unchanged.

**7. The session file, a refused turn and a usage error.**

- **The session file.** `~/.copilot/session-state/<id>/events.jsonl` holds only the
  persistent records. It opens with `session.start`, which carries `data.sessionId` and
  `data.copilotVersion`, and each resume appends a `session.resume` and its records: 192
  lines after the launch and two resumes. It also holds `permission.requested` and
  `permission.completed` records that stdout does not carry.
- **A refused turn.** A turn Copilot refuses before the session runs prints one `result`
  record on stdout and the message on stderr, then exits 1 (`auth-home`, `auth-gh-token`).
  The record carries `exitCode` 1, a fresh `sessionId` and 0 premium requests. That session's
  directory is created with no `events.jsonl`.
- **A usage error.** An argument error prints nothing on stdout and exits 1.

The exec fake's Copilot profile said otherwise on three counts, and now follows these runs: a
resume stream starts with `session.start`, a refused turn prints no stream, and it took
`--trust-folder` with `--resume`.

**8. A saved approval did not apply below its directory.** The operator's approval for
`copilot`, saved for `~`, did not admit `copilot --no-auto-update --version` in a headless
session in a working copy below `~`. A command Copilot reads as read-only ran there.
Whether a saved approval applies headless at its own location was not measured, since that
would write the operator's file.

So `bypass_config_keys` narrows the entry to `covers: exact`: an approval saved at the
working copy, the main repository root or the close-out copy still refuses the run, and one
saved above them does not. With `ancestor`, the engine refused every Copilot run on a machine
whose operator once saved an approval for their home directory, as this one had.

**9. A working copy's `.github/lsp.json` runs.** `copilot lsp list` names the working copy's
language server even with the folder untrusted. In run 1, before the file was a surface, the
session's `lsp` tool on `probe.canary` reported "The language server process exited before
initialization completed": Copilot had started the planted server. `.github/lsp.json` is now
in `config_surfaces`. The help says it is "read in each folder from the repository root down
to the working directory"; from a linked worktree, `lsp list` named only the worktree's
server, not the main checkout's. Runs 2 and 3 render it absent, and no server started.

**10. User-level configuration still loads.** The session listed the operator's own skills
and custom agents, and four MCP servers: `github-mcp-server` (source `builtin`) and three
user-level ones, each `disabled`. The captures name the three `user-mcp-1` to `user-mcp-3`. Why the user-level servers read `disabled` was not
measured. The block's comment already declares the operator's own MCP servers a residual.

**11. Model and cost.** Auto mode picked `mai-code-2-flash` for every launch, the one model
the plan offered. `result.usage.premiumRequests` counts per session and accumulates: 1
after the launch, 2 after the first resume, 3 after the second.

**12. Kept output.** A `*_delta` record carries a few characters of a value that the record
after it carries whole, and a home path cut across `inputDelta` pieces passed the scrub. So
the kept captures replace each delta's text with `<delta>`. They also replace opaque values
with `<opaque>` and empty the user-level skill and agent listings, as the probe's capture
does, and name the operator's own MCP servers `user-mcp-<n>` in the order the stream lists
them; a built-in server keeps its name. The three committed captures were renamed so after
run 3, by hand, and the script does it from run 6. `ADLC_LIVE_KEEP` keeps no output the
scrub could not clean (a `.leaky` file).

**13. The login-shell environment and Copilot's sandbox (run 6).** `copilot help environment`
says that by default, on macOS and Linux, Copilot runs `bash -l` once and applies the PATH
and the variables it exports to the agent's shell commands. `COPILOT_DISABLE_LOGIN_SHELL_ENV=1`
stops that, and the block sets it in `env_set`. Without it, a variable the operator's login
profile exports, a `GH_TOKEN` for one, would come back into the commands of a run whose
environment the engine built without it.

With the setting, the commands' PATH was the child environment's plus Copilot's own ripgrep
directory, not the PATH `bash -l` exports, which `/etc/profile`'s `path_helper` and the
operator's profile reorder (`login-shell-env`). No throwaway profile was planted: `bash -l`
reads `~/.bash_profile` under HOME, and Copilot finds no login under another HOME
(`auth-home`), so a variable only a profile exports could not be set up without editing the
operator's dotfiles. PATH stood in for it. Copilot's default, without the setting, was not
measured.

Every tool record that ran, in run 3 and in run 6, carries
`toolTelemetry.properties.sandboxApplied` `"false"`, and none carries `"true"`
(`sandbox-applied`): Copilot sandboxed none of these commands.

Sessions these runs left in `~/.copilot/session-state` (Copilot's own records, left in
place):

- run 1: `0588e78d-4374-48f0-9237-6a7262bd0076`, `61d00775-ab86-42c5-8eb8-1d1b1b3d4f78`
- run 2: `b676f931-550e-48e5-b419-178874399c83`, `1eda5886-f205-401d-b8ec-e1c7fd2574d2`,
  `3172115e-2415-4eae-adbe-dea6f7bcfa27`
- run 3: `cbf8c0b2-cd37-40d5-ac5d-58621ad8a3ef`
- run 4: `bf726d33-c4ea-49ea-8108-3f1d42a750e0`
- run 5: `5abfbc62-9f77-48b3-9db7-f65d2d3d3012`
- run 6: `f5b0dbe0-6d2d-4636-9cac-5fa5a7df643c`

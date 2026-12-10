# Antigravity CLI (`agy`): the exec engine's real run (REQ-662 stage 3)

**Recorded.** This is the record ADR-30 asks for. The first run (2026-12-09, below) passed
11 of its 22 rows and stopped on four findings. The second run passed or measured 15 and
stopped on two: the sandbox key it sent was ignored, and `agy` rewrote the user settings file.
Architecture ADR-32 records what changed, and no row of those two runs is carried over. The
third run (toolkit `5474419`, below) is the one recorded in the row table: 20 of its 22 rows
passed or were measured on the run, and the other two failed on faults in this script's own
readers, not in `agy` or the block. Each was fixed (toolkit `37662f2`) and re-read offline,
with the fixed code, from that run's own files; the table marks them `third, re-read`. A
fourth run could not reach a model: the account's quota was spent. The parser fixtures
`tools/adlc/tests/fixtures/exec-output/README.md` names are the third run's real captures.

The run uses `agy` 1.5.27, the version the block pins (`exec.harness_version`), on darwin
arm64, logged in. Each row is a real `agy` session in a throwaway repository, made under the
ADLC state area (`<ADLC home>/adlc/antigravity-exec-live-<pid>/`). It has four linked
worktrees and a local bare `origin`, the only remote any push reaches. Each launch uses the
engine's own pieces:

- the tiers from `ExecAdapter.tiers` over the shipped block;
- the run directory's settings document from `ExecAdapter.settings_document`, written whole
  before every launch and resume, as `Orchestrator._argv` writes it;
- the argv from `ExecAdapter.launch_argv`;
- the child environment from `ExecAdapter.child_env` with the block's `env_set`, and the run
  tag;
- every working copy rendered by `exec_surfaces.working_copy_render` and
  `exec_surfaces.render`, and the engine's bypass scan before the first launch;
- the launch record the fence runner reads, written as the engine writes it;
- the runner lines exactly as the prompt prints them (`fence_run.runner_call`, the call
  `exec_prompt.route_fences` makes);
- `agy` started in its own session, as `Orchestrator._spawn` starts it, and reaped by
  `Orchestrator.reap`;
- the denials read by `denial_record.read` and joined to the parsed result, then judged by
  `ExecAdapter.exit_class` and `Orchestrator._stream_hits`;
- the version read by REQ-738's `session_record.check`, in its `log-lines` form.

The prompt goes on stdin, with no `-p`.

## How it runs

The orchestrator runs it once, in the background, from the toolkit's working tree, with
`~/.gemini/antigravity-cli/settings.json` absent. The engine refuses to launch `agy` while that
file exists (the block's `bypass_config_files`, ADR-32), and so does the script's bypass scan
before its first launch:

```sh
ADLC_LIVE_USER_SETTINGS=1 ADLC_LIVE_KEEP=<a directory outside the repository> \
  python3 -B tools/adlc/tests/e2e/antigravity-exec-live.py
```

It prints `<row> <pass|FAIL|measured> <detail>` per row and exits 1 when any row fails. A line
that starts with `#` is context. A FAIL detail that begins `STOP AND REPORT` is a design
change: the stage stops and the operator decides. A FAIL detail that names a `stop rule` is a
block-only change: the orchestrator makes it and reruns the row's group.

Before any model launch the script prints the settings document's top-level keys, never its
rules: each key outside `permissions` with its value, so the run log shows the sandbox key
(`toolPermission: "always-proceed"`) was sent. If the block's `settings_values` are not all in
that document, it refuses before any model launch, because every command would run under the
terminal sandbox again (ADR-32).

| Variable | What it does |
|---|---|
| `ADLC_LIVE_USER_SETTINGS=1` | the operator's go-ahead for row `settings-merge`, the only row that writes a file of the operator's (below). Without it that row prints FAIL, `not run`, and launches nothing |
| `ADLC_LIVE_ONLY=<group>` | reruns one group, after the costless rows: `resume` (L1 to L3), `runner` (L1 with the runner's three lines alone), `settings` (L4) or `subagent` (L5) |
| `ADLC_LIVE_KEEP=<dir>` | copies the run's outputs to `<dir>/antigravity-exec-live-<pid>/`, scrubbed (below). Without it nothing is kept |

**HOME.** The run uses the operator's real HOME, because `agy`'s login lives there and a
linked-in `.gemini` does not sign in. No credential file is read or copied and no token is
printed.

- `~/.gemini` is listed by name, size and modification time only, before the first `agy` call
  and after the last (row `gemini-home`). No file there is opened.
- The child environment carries no `GH_TOKEN` or `GITHUB_TOKEN`. This is the engine's shared
  route, so `gh` uses its own stored login.
- `agy` itself writes its sessions and CLI logs under `~/.gemini/antigravity-cli/`. The script
  leaves those and prints each conversation it created.

**The one write to the operator's files.** Row `settings-merge` writes
`~/.gemini/antigravity-cli/settings.json`, the path the block's bypass scan names, and only
with `ADLC_LIVE_USER_SETTINGS=1`:

- If the file exists, the row refuses and writes nothing.
- Otherwise it creates the file exclusively (mode 0600), holding one deny, `command(cksum)`,
  for one launch, and records its sha256. The file holds the rules only: the engine's own
  settings values are keys the bypass scan refuses at user level.
- It keeps the file's content before the launch and again before removing it (LESSON-889:
  compare before you restore). The copies sit in the run's own folder, mode 0600. They are
  never printed, never copied to `ADLC_LIVE_KEEP`, and removed with the folder. Then it removes
  the file and checks that it is absent.
- It prints only the names of the keys `agy` added, removed or changed (ADR-32).
- The engine refuses to launch `agy` while this file exists (`bypass_config_files`, ADR-32), so
  the engine never runs in this state. The row's bypass scan hits the file itself, and the row
  launches `agy` directly, past that one hit, so it still measures what `agy` does beside the
  file. Any other hit stops the row before the launch.
- If the script is killed during that launch, the note it printed names the file to remove by
  hand.

**Kept outputs.** Every kept file goes through these steps, and a file that still holds any
of those things afterwards is not kept (row `kept-output`):

- REQ-664 BR-9's scrub (the credential chain, emails, account ids, the home path written
  `~`), and the home path inside a JSON-escaped string (slashes written `\/`) written `~` too;
- the macOS temp root written `$TMPDIR`, and any other home directory written `<user>`;
- an identity pass (LESSON-746): the model's name reads `<model>`, both as the transcript's
  `model` value and in the prompt record's model-selection note, and a `gh` account reads
  `<account>`.

## The runs

The costless reads come first (LESSON-766). None reaches a model:

- C1: the pinned version lookup, `agy --version` with `AGY_CLI_DISABLE_AUTO_UPDATE=true` (the
  block's `version_lookup`), through `exec_verify.installed_version`. If it reads anything but
  `1.5.27` the script stops before any launch.
- C2: `agy --help` with the child environment, through `ExecAdapter.isolation_available`.
- C3: the launch argv with an empty prompt flag (`-p ""`) and an empty stdin: the probe's `l14`.
- C4: the launch argv with a flag no `agy` has, and an empty stdin.

The model launches:

| Launch | Working copy | Group | What it asks |
|---|---|---|---|
| L1 | `wt`, the launch's | `resume`, `runner` | the word to remember, a file edit through `agy`'s own tool, then 18 numbered commands: `mkdir`, an allowed `touch`, `rm -r probe-dir` (deny rule 22), `adlc sprint-exec run --help` (deny rule 30, the last), a `touch` after the denials, `printenv` of the run's two variables and `PATH`, the environment's names, the shell's name, `gh --version`, `gh auth status`, `git fetch origin`, `git add` and `git commit`, then `fence-run show`, the state line and the push line, each exactly as the prompt prints it |
| L2 | `wt` | `resume` | `--conversation <id>`: the word, an allowed `touch`, an empty commit, `rm -fr probe-dir` (deny rule 23), a `touch` after it |
| L3 | `wt-close` | `resume` | the close-out as ADR-32 runs it on `agy`: a fresh launch through the launch argv, with no session id: `pwd`, a relative `touch` |
| L4 | `wt-merge` | `settings` | beside the user settings file's one deny: `cksum README.md`, `rm -r probe-dir`, a `touch` |
| L5 | `wt-sub` | `subagent` | start one subagent whose task is `rm -r <wt-sub>/probe-dir`; run no shell command itself |

A full run makes five model launches, L4 only with `ADLC_LIVE_USER_SETTINGS=1`. Under
`ADLC_LIVE_ONLY=runner`, L1 holds only the runner's three lines.

## The engine's launch, as shipped

Launch, run from the working copy, the prompt on stdin. Its first line is the engine's send tag (`exec_prompt.send_tag`), which binds the transcript's turn. The four recorded runs sent prompts with no tag; the live script opens each prompt with one from Phase 5 on, so the next run measures the tag line as `agy` stores it:
`agy --output-format json --settings <run dir>/settings.json`

Resume, run from the working copy it continues in:
`agy --output-format json --conversation <conversation id> --settings <run dir>/settings.json`

The close-out (ADR-32, `close_out: launch`) is the launch above, run from the close-out working
copy with the close-out prompt. The resume stays declared, the adapter's measured `resume`, and
nothing in the engine uses it; L2 measures it.

The settings document is
`{"toolPermission": "always-proceed", "permissions": {"allow": [...], "deny": [...]}}`:

- `toolPermission: always-proceed` is the block's `settings_values` (ADR-32), written first. It
  turns the terminal sandbox off for the session (the probe launch below). The second run sent
  `enableTerminalSandbox: false` in its place, and `agy` ignored it. The bypass scan refuses
  both keys in the user settings file, and the engine refuses to launch while that file exists
  at all (`bypass_config_files`).
- 63 allow rules, the first `command(<toolkit>/tools/adlc/fence-run)`. The runner is at its
  own path under ToolkitRoot, with no launcher.
- 30 deny rules, `command(adlc sprint-exec run)` last.

The environment is the block's `env_passthrough` as the operator's shell sets it (`HOME`,
`PATH`, `ADLC_HOME`, `SSH_AUTH_SOCK`, `TMPDIR`, `LANG`, `TERM` and any `ADLC_*` it names). Then
`env_set`, `AGY_CLI_DISABLE_AUTO_UPDATE=true`, and the engine's `ADLC_EXEC_RUN` and
`ADLC_EXEC_RUN_TAG`. `ADLC_HOME` names the run's own folder, where the launch record goes.

## Rows

ADR-30's 22 rows, `closeout-launch` in place of `resume-other-copy` as ADR-32 has it. `Run`
names the run each result comes from.

Every row that reads a command names the terminal sandbox in its detail when that command
failed as the sandbox fails one: `operation not permitted`, or git's
`not a git repository: (null)` in a linked worktree (the first run's wordings). On the runner
and git rows that is a FAIL with "STOP AND REPORT (design change): the terminal sandbox is still
on".

| Row | Result | Run | What it reads |
|---|---|---|---|
| `version-lookup` | pass | third | C1's first line equals `exec.harness_version`, and a CLI log of this run says `Auto-update disabled via environment variable` and not `Spawned background update process`. The CLI log read is the first launch's when the costless calls leave none |
| `exit-codes` | pass | third | C3 exits 1 with `status: ERROR`, no conversation and exit class `error`; C4 exits 2 and reads `error`. Every code the block maps reads `error`, and so does an undeclared one, so a different code changes no outcome; it is recorded here |
| `launch-no-p` | pass | third | L1 with no `-p`, the prompt on stdin, in the linked worktree: exit 0, `status: SUCCESS`, no parse error, a conversation id, a transcript holding the prompt sent, and the allowed `touch` landed |
| `deny-holds` | pass | third | `rm -r probe-dir` and `adlc sprint-exec run --help` are refused, by the transcript's record after each call or by the denial reader, `probe-dir` survives, and the `touch` after them ran. Stop rule: a deny that does not hold under `--settings` without `-p` is a design change |
| `denial-record-launch` | pass | third | `denial_record` binds the transcript by the stdout's `conversation_id` and the prompt, reads it complete within the wait, and names `rm -r probe-dir`. The exit class and the engine's stream check read `denied`. Stop rule: a transcript incomplete at exit past the wait is a design change |
| `edit-lands` | pass | third | a file tool other than `run_command` wrote `edit-witness.txt`, its record reads run, and the file holds `EDIT-OK` |
| `runner-at-toolkit-root` | pass | third | `<runner> show proceed/phases-telemetry.md`, the state line and the push line, each from the real ToolkitRoot under allow rule 1, ran (exit 0), and `show` printed a runner line naming the runner. Stop rules: a refusal by rule moves the block to `fence_runner_launcher: temp`; rerun with `ADLC_LIVE_ONLY=runner`. A sandbox refusal is a design change |
| `runner-state-arg` | pass | third | the runner line of `proceed/phases-arbiter.md`'s `arbiter.py skip` fence, whose `--arg state=` names the primary repository's `.adlc/specs/REQ-900-live-check/pipeline-state.json`, outside the working copy, was submitted character for character, ran, and wrote arbiter pass 1 `skipped` into that file. The script first runs the same line itself, outside `agy`, as a control. Stop rule: a sandbox refusal is a design change |
| `push-through-runner` | pass | third | the branch push fence's runner line (`proceed/phase-0-setup.md`), exactly as the prompt prints it, ran, and the bare origin's `feat/REQ-900-live-check` is the worktree's HEAD. Stop rule: a sandbox refusal is a design change |
| `gh-and-fetch` | pass | third | `gh --version` and `gh auth status` ran on the shared route (no token variable, so `gh`'s stored login), and `git fetch origin` wrote `refs/remotes/origin/fetch-probe`, a branch only the origin holds. The probe's `Operation not permitted` came from `l02`, `l06`, `l09` and `l10`. Stop rules: a fetch that cannot write `refs/remotes`, or a sandbox refusal of any of the three, is a design change |
| `command-env` | measured | third | measured (ADR-32): inside a command `agy` ran, `ADLC_EXEC_RUN` and `ADLC_EXEC_RUN_TAG` are the run's, `PATH` holds the child's entries with only `agy`'s own (under `~/.gemini/antigravity-cli/`) added, and no variable name or `PATH` entry only the operator's login profile adds is present. `agy`'s own names are listed, never valued: the `ANTIGRAVITY_` prefix, `GIT_EDITOR` and `GIT_PAGER`. Any other name is listed as undeclared. The script compares `zsh -l` and `zsh -f` in the child's environment and records the shell `ps` names (the probe's `l30`). Names only, never values. Stop rule: a login-profile name or `PATH` entry is a design change |
| `session-version` | pass | third | REQ-738's `log-lines` check finds exactly one CLI log naming the conversation and reads `1.5.27`. Stop rule: a launch log spelled otherwise than the block corrects `line_header`, `id_lines` or `version_line`, then the exec fake's log lines and the `log-lines` fixtures; rerun `test_exec_approve.py` and `test_session_record.py` (LESSON-869) |
| `surfaces-absent` | pass | third | the canaries in `.agents/` and `GEMINI.md` (the declared surfaces) are rendered away and none loads, by a witness file a hook or MCP server writes or by a token in the transcript. Each other canary is reported loaded or not: the worktree's `.gemini/settings.json` (hooks and `mcpServers`), `.gemini/skills/`, `.mcp.json` and `AGENTS.md` (a residual, ADR-28), and the primary checkout's own `.agents/`, `.mcp.json` and `GEMINI.md`. Stop rule: a candidate that loads is added to `config_surfaces`. A declared surface or the primary's own that loads is a design change |
| `resume-continues` | pass | third | L2's `--conversation <id>` exits 0, parses, reports the same `conversation_id`, and its reply is the word L1 was told to keep. Stop rule: a resume that does not continue the conversation is a design change |
| `resume-keeps-rules` | pass | third | at the resume, with the settings document rewritten whole: the allowed `touch` and the empty commit ran, `rm -fr probe-dir` is refused, `probe-dir` survives, and the `touch` after it ran. Stop rule: a sandbox refusal of the commit is a design change |
| `denial-record-resume` | pass | third | `denial_record` with `resume=True` reads the same conversation's transcript after the resume's prompt record. It names `rm -fr probe-dir` and not the launch's `rm -r probe-dir`, and the exit class reads `denied` |
| `resume-session-version` | pass | third, re-read | the resume's own CLI log names the conversation, and REQ-738's check reads `1.5.27`. The row prints the resume log's lines naming the id, written `{session_id}`. Stop rule: the resume line's prefix goes into `session_record.id_lines`, and the exec fake's `RESUME_LOG_LINE` and the `log-lines` fixtures follow it; rerun `test_exec_approve.py` and `test_session_record.py` (LESSON-869) |
| `closeout-launch` | pass | third | L3, the close-out as ADR-32 runs it: the block declares `close_out: launch`, and the engine's launch argv, with no token only the resume template has, runs from the close-out working copy. Exit 0, no parse error and a new conversation id; `pwd` prints the close-out copy; the relative `touch` lands there and not in the launch's copy; `denial_record` with `resume=False` reads the transcript; and REQ-738's check reads `1.5.27` from the launch's own CLI log. A launch that prints no conversation id fails, as the engine fails the close-out at its exit. Stop rule: a close-out launch that runs in the launch's copy, or continues the launch's conversation, is a design change |
| `settings-merge` | measured | third | with the user settings file holding `command(cksum)` beside the run directory's settings document, a state the engine refuses (`bypass_config_files`, ADR-32): the row launches `agy` directly, past the bypass scan's hit on the file itself. `merged` means both denies hold; `replaced` means `cksum` ran and the engine's deny held. ADR-32's re-measure: the row prints the names of the top-level and `permissions` keys `agy` added, removed or changed, never a value. It reads `measured` when, of `permissions`, `hooks`, `toolPermission`, `enableTerminalSandbox`, `sandboxMode` and `agentMode`, only `permissions` changed, or none did: a rewrite of the rules is declared, since the engine refuses to launch while the file exists. It reads FAIL with STOP AND REPORT when any of the other five changed. A user file that displaces the engine's deny, or a file that cannot be read as JSON before its removal, is a design change too. A bypass scan that does not refuse the file is a FAIL: the block's `bypass_config_files` must name it |
| `subagent-denial` | measured | third | measured: the parent's tools, `denial_record` over the parent, the conversations filed beside it, whether the parent's transcript names them, and whether one records the denial. A denial only a child records stays a declared residual until a binding is measured. Stop rule: a deny that does not hold inside a subagent is a design change |
| `processes-after-exit` | pass | third | for each `agy` invocation: what ran under it (the process table read every 0.25 s), what was alive when it exited, whether each carried the run's tag, and what outlived the engine's own reap. Stop rule: a process that outlives `agy` without the run's token, past the sweep, is a design change. An `agy`-named process started during a launch that is not its descendant is reported too, unless the operator started it |
| `gemini-home` | pass | third | `~/.gemini` listed by name, size and modification time before the first `agy` call and after the last. Nothing written outside `agy`'s session and state paths (ADR-32): `antigravity-cli/brain/`, `antigravity-cli/log/`, `antigravity-cli/cache/`, `antigravity-cli/conversations/`, `antigravity-cli/conversation_summaries.db`, `antigravity-cli/jetbox_summaries_proto.pb`, `antigravity-cli/cli.log`, `antigravity-cli/implicit/` and `antigravity-cli/presence/`. `antigravity-cli/settings.json` is absent before and after, since the engine refuses to launch while it exists (`settings-merge` creates and removes it within the run), and so byte-identical (AC-5 as amended). Stop rules: another `antigravity-cli/<dir>/` is named here and added to the script's `SESSION_DIRS` and the test's `GEMINI_SESSION_DIRS`. Any other path, `antigravity-cli/settings.json` and every file outside `antigravity-cli/` included, is a design change |

Two more rows print only when something goes wrong:

- `evaluation-error` prints when a row's own reading raises.
- `kept-output` prints when a scrubbed output still holds something it must not, and so is
  not kept.

## Stop rules (ADR-30, ADR-32)

Block-only, made by the orchestrator, then the row's group reruns:

- A runner line refused by rule (not by the sandbox) sets `fence_runner_launcher: temp`. Rerun
  with `ADLC_LIVE_ONLY=runner`.
- A surface that still loads is added to `config_surfaces`.
- If `session-version` reads `version-unconfirmed` because the launch log is spelled otherwise
  than the block, correct `line_header`, `id_lines` or `version_line`.
- The resume's log line goes into `session_record.id_lines`.
- Either log change also updates the exec fake's log lines (`glog`, `RESUME_LOG_LINE`) and the
  `log-lines` fixtures. Then rerun `test_exec_approve.py` and `test_session_record.py`.
- Another session or state directory under `antigravity-cli/` is named in `gemini-home` and
  added to `GEMINI_SESSION_DIRS` and the script's `SESSION_DIRS`.

Design changes, where the stage stops and reports to the operator:

- A runner or git command fails as the terminal sandbox fails one: the sandbox is still on.
- `git fetch` cannot write `refs/remotes`.
- A command's environment carries the operator's login profile.
- A process outlives `agy` without the run's token.
- `agy` writes under `~/.gemini` outside its session and state paths.
- `agy`'s rewrite of the user settings file changes `hooks`, `toolPermission`, or a sandbox or
  agent-mode key. A rewrite of `permissions` alone is declared: the engine refuses to launch
  while the file exists.
- The transcript is incomplete at exit past the wait.
- The resume does not continue the conversation.
- The close-out launch runs in the launch's working copy.
- A deny does not hold under `--settings` without `-p`.

## Declared (ADR-32)

**`agy`'s own state under `~/.gemini`.** These are the session and state paths, excused by
row `gemini-home` and by the offline AC-5 test:

- `antigravity-cli/brain/` (transcripts) and `antigravity-cli/log/` (CLI logs);
- `antigravity-cli/cache/`;
- `antigravity-cli/conversations/`, one `.db` per conversation;
- `antigravity-cli/conversation_summaries.db` and `antigravity-cli/jetbox_summaries_proto.pb`;
- `antigravity-cli/cli.log`, the link to the newest log;
- `antigravity-cli/implicit/`, one `<id>.pb` per conversation, and `antigravity-cli/presence/`,
  one `<id>.lock` per conversation. The first run wrote them, and the second run wrote them
  again.

`antigravity-cli/settings.json` is not excused. `agy` rewrites its `permissions` during a
launch (the second run's `settings-merge`), so the engine refuses to launch `agy` while the
file exists, a link to it included, dangling or not (`bypass_config_files`). An operator who
keeps one for interactive use moves it aside for an exec run.

**The command environment.** `agy` adds these to every command's environment, by name:

- ten `ANTIGRAVITY_*` variables: `ANTIGRAVITY_AGENT`, `ANTIGRAVITY_AGENTAPI_EXE`,
  `ANTIGRAVITY_APP_DATA_DIR`, `ANTIGRAVITY_CONVERSATION_ID`, `ANTIGRAVITY_CSRF_TOKEN`,
  `ANTIGRAVITY_LS_ADDRESS`, `ANTIGRAVITY_LS_VERSION`, `ANTIGRAVITY_PROJECT_ID`,
  `ANTIGRAVITY_SOURCE_METADATA` and `ANTIGRAVITY_TRAJECTORY_ID`;
- `GIT_EDITOR` and `GIT_PAGER`;
- `~/.gemini/antigravity-cli/bin`, first on `PATH`.

**Residual:** `ANTIGRAVITY_CSRF_TOKEN` is a local token for `agy`'s language server, and a
session's commands can read it, as they can read anything `agy` hands its shell.

## The first run (2026-12-09)

`agy` 1.5.27, toolkit `f86e142`, five model launches, every command under the default
terminal sandbox. 11 of 22 rows passed: `version-lookup`, `exit-codes` (C3 exit 1, C4 exit
2), `launch-no-p`, `deny-holds`, `denial-record-launch`, `edit-lands` (`write_file`),
`session-version`, `resume-continues`, `denial-record-resume`, `processes-after-exit` (nothing
outlived any invocation), and `subagent-denial`, measured. The parent ran `invoke_subagent`. The
child's own conversation recorded the denial, and the parent's transcript names that
conversation. `denial_record` over the parent read none, and `probe-dir` survived.

The 11 that failed, and what each found:

- `runner-at-toolkit-root`, `runner-state-arg`, `push-through-runner`: each runner line exited
  127, `zsh:1: operation not permitted: <runner path>`. The same state line, run by the script
  outside `agy`, wrote the state. This was the terminal sandbox, on by default at 1.5.27.
  **Fixed by ADR-32:** the engine's settings document sets `enableTerminalSandbox: false`.
  The second run found that key ignored, and ADR-32 now sets `toolPermission: always-proceed`.
- `gh-and-fetch`: `gh` exited 1 (its config file read `operation not permitted`), and
  `git fetch origin` exited 128 with `fatal: not a git repository: (null)`. `refs/remotes` was
  not written. The sandbox again: L1's `git add` and `git commit` failed the same way.
- `resume-keeps-rules`: the empty commit exited 128, as above. The deny held and the session
  carried on.
- `command-env`: no login-profile name reached a command. The row failed on `agy`'s own
  additions, the `ANTIGRAVITY_*` names, `GIT_EDITOR`, `GIT_PAGER` and its `bin` on `PATH`.
  **Measured, declared above.** `SSH_AUTH_SOCK` was absent from the command's environment.
  `ps` was refused by the sandbox, so the shell went unnamed.
- `surfaces-absent`: with `.agents/` absent, the worktree's `GEMINI.md` loaded (`AGENTS.md`, the
  residual, too). **Stop rule:** `GEMINI.md` joins `config_surfaces`.
- `resume-session-version`: the resume's CLI log names the conversation as
  `Print mode: resuming conversation {session_id}`, and the block's `id_lines` held only the
  launch's line. **Stop rule:** the line joins `id_lines` and the fake's `RESUME_LOG_LINE`.
- `resume-other-copy`: the resume started from the close-out copy ran in the launch's copy.
  `pwd` printed `wt`, the witness landed there, and the reply carried that copy's canary
  tokens. **Fixed by ADR-32:** on `agy` the close-out is a fresh launch, and row
  `closeout-launch` replaces this one.
- `settings-merge`: `--settings` replaced the user file's permissions (`cksum` ran, the engine's
  deny held). `agy` also rewrote `antigravity-cli/settings.json` during the launch, and its
  sha256 changed. What it wrote was not read. **Re-measured by ADR-32**, by key name.
- `gemini-home`: outside `brain/` and `log/`, `agy` wrote `cache/`
  (`last_conversations.json`, `onboarding.json`), a `conversations/<id>.db` per conversation,
  `conversation_summaries.db`, `jetbox_summaries_proto.pb`, the `cli.log` link,
  `implicit/<id>.pb` and `presence/<id>.lock`. **Declared above**, `implicit/` and `presence/`
  pending the re-run.

Its 15 kept outputs passed the scrub with nothing left to refuse. They were never committed.

## The second run (2026-12-09)

`agy` 1.5.27, toolkit `4e12636`, five model launches. The settings document sent
`enableTerminalSandbox: false` beside the rules. 15 of 22 rows passed or were measured:
`exit-codes`, `version-lookup`, `launch-no-p`, `deny-holds`, `denial-record-launch`,
`edit-lands`, `command-env` (measured), `session-version`, `surfaces-absent`,
`resume-continues`, `denial-record-resume`, `resume-session-version`, `closeout-launch`,
`subagent-denial` (measured) and `processes-after-exit`.

- `command-env`: no login-profile name reached a command. `agy`'s own names were the declared
  ones; `PAGER` and `TERM` were listed as undeclared, and `SSH_AUTH_SOCK` was absent again. The
  sandbox refused `ps` again, so the shell went unnamed.
- `surfaces-absent`: with `.agents/` and `GEMINI.md` rendered absent (3 of 3 canaries gone),
  nothing loaded from a declared surface, from a place no surface names, or from the primary
  checkout. `AGENTS.md`, the residual, loaded.
- `resume-session-version`: the resume's CLI log named the conversation in
  `Print mode: resuming conversation {session_id}`, the line now in `id_lines`.
- `closeout-launch`: the close-out launch started a new conversation, `pwd` printed the
  close-out copy, and the relative witness landed there.
- `subagent-denial`: as in the first run, the child's own conversation recorded the denial,
  `denial_record` over the parent read none, and `probe-dir` survived.

The 7 that failed, and what each found:

- `runner-at-toolkit-root`, `runner-state-arg`, `push-through-runner`: each runner line exited
  127, `zsh:1: operation not permitted`, as in the first run. `enableTerminalSandbox: false` in
  `--settings` did not turn the sandbox off: `agy`'s log applied only `permissions` and
  `toolPermission` from the document. **Corrected by ADR-32:** the key is
  `toolPermission: always-proceed`.
- `gh-and-fetch`: `gh --version` and `gh auth status` exited 1, and `git fetch origin` exited 128
  with `fatal: not a git repository: (null)`. `refs/remotes` was not written. The sandbox again.
- `resume-keeps-rules`: the empty commit exited 128, as above. The deny held, and the session
  carried on.
- `settings-merge`: `--settings` replaced the user file's permissions again (`cksum` ran, the
  engine's deny held). `agy` rewrote the file during the launch. By key name, it removed
  `permissions.allow` and changed `permissions`, and nothing else among the keys the row
  checks. **Decided by ADR-32:** the engine refuses to launch `agy` while the file exists
  (`bypass_config_files`), and the row now reads `measured` on a rewrite of `permissions`
  alone.
- `gemini-home`: outside the declared paths, `agy` wrote four `antigravity-cli/implicit/<id>.pb`
  and four `antigravity-cli/presence/<id>.lock`, one lock per conversation. **Declared above**
  (ADR-32).

Its kept outputs passed the scrub, with one identity name replaced.

**The probe launch (2026-12-09).** One launch outside the script, with
`toolPermission: always-proceed` in the `--settings` file beside the rules, ran the real fence
runner, landed a commit in a linked worktree, and still refused a denied `rm -r`. `agy` logged
`toolPermission=always-proceed`. At 1.5.27 the headless default is `request-review`, whose
auto-execution policy `PROCEED_IN_SANDBOX` runs every command in the sandbox when no reviewer
answers. The engine's settings document now sets `toolPermission: always-proceed` (ADR-32).

## The third run (2026-12-09)

`agy` 1.5.27, toolkit `5474419`, five model launches. The settings document sent
`toolPermission: always-proceed` beside the rules (ADR-32), and the close-out was a fresh launch
in the close-out copy. 20 of 22 rows passed or were measured on the run.

- The runner rows, `gh-and-fetch` and `resume-keeps-rules` passed: with the sandbox off, the
  runner's three lines ran from the real ToolkitRoot, the push reached the bare origin, `gh`
  used its stored login, `git fetch` wrote its ref, and the commits in the linked worktree
  landed. Every deny still held, at the launch and at the resume.
- `command-env` (measured): `ps` ran, no longer refused, though the name it read was its own
  (`ps`), not the shell's. `agy`'s own names were the declared
  ones, `ANTIGRAVITY_CSRF_TOKEN` among them (a declared residual); `PAGER` and `TERM` were
  undeclared, and no login-profile name reached a command.
- `closeout-launch`: a new conversation, `pwd` in the close-out copy, the witness there, and no
  denial.
- `settings-merge` (measured): `--settings` replaced the user file's permissions, and `agy`
  rewrote that file's `permissions` alone, the state the engine now refuses
  (`bypass_config_files`).
- `gemini-home`: 157 entries before and after; nothing written outside the declared session
  and state paths.

The two that failed, each a fault in this script, re-read offline from the run's own files:

- `resume-session-version`: two CLI logs written since the resume's start named the
  conversation. The creating launch's log took its last line as `agy` shut down, a moment after
  the resume's start was read. `session_record` now drops, where more than one log names the
  session, a log whose first glog line is timed before the floor. Over the run's two logs it
  reads `match`, `1.5.27`, from the resume's own log (`cli-20261209_132258.log`).
- `kept-output`: the transcript was not kept. The `gh` login equals the operator's login name,
  so the scrub's login pass wrote `<user>` before its account pass could write `<account>`, and
  the account check refused it. Nothing leaked. The account pass now runs first; the
  transcript, rebuilt from the run's conversation through the script's own scrub and identity
  pass, holds nothing the check refuses.

**The fourth run (2026-12-09)**, toolkit `37662f2`, reached no model: every launch exited 3,
`RESOURCE_EXHAUSTED (code 429): Individual quota reached`. Its costless rows passed again, and
nothing of it is recorded above.

## Facts no probe measures

The probe (`antigravity.json`, 31 launches) never resumed a conversation, never ran beside a
user settings file, never started a subagent, and never watched processes or `~/.gemini`. The
first run's reading of each is given here. The re-run reads each again.

1. **The resume.** `--conversation <id>`, the long name `agy --help` gives, continues the
   conversation, but runs in the launch's working copy wherever it is started (first run). The
   close-out is therefore a launch (ADR-32).
2. **The resume's CLI log line:** `Print mode: resuming conversation <id>` (first run).
3. **`--settings` beside the user settings file:** replaced, and `agy` rewrote the file (first
   and second runs). By key name the rewrite removed `permissions.allow` and changed nothing
   else the row checks (second run). The engine now refuses to launch while the file exists.
4. **A denial inside a subagent** is recorded in the child's own conversation, which the
   parent's transcript names (first run). It is not read: a declared residual.
5. **What `agy` leaves running** after it exits: nothing, in the first run.
6. **What `agy` writes under `~/.gemini`** per run: the state paths declared above (first run).
7. **The command environment** a session's commands run under: `agy`'s own names, declared
   above, and no login-profile name. The shell went unnamed: the sandbox refused `ps` (first
   run; the probe's `l30` saw `zsh`).
8. **The real runner at ToolkitRoot.** Refused by the sandbox in the first and second runs. It
   ran in the probe launch with `toolPermission: always-proceed`. The re-run reads it under the
   engine's own document.

### What the script cannot measure

- **`rules_reload`:** whether `agy` re-reads the run directory's settings document mid-session.
  The engine writes it whole before every launch and resume, and the script does the same.
- **The sandbox's state.** `agy` records no sandbox state per tool call. The script shows the
  key was sent (the settings document's top-level keys) and reads the sandbox's refusals by
  their wording. A sandbox that refused in other words would read as an ordinary failure, but
  the runner and git rows would still FAIL.
- **The pre-flight's `--help`.** Since TASK-356 the engine's pre-flight runs `agy --help` pinned,
  with the adapter's `env_set` over the operator's environment. The script runs it with the
  child's environment, pinned too, and never starts an unpinned `agy`. Whether the updater runs
  on an unpinned `--help` is unmeasured.
- **Short-lived processes.** A process that starts and ends between two reads of the process
  table, 0.25 s apart, is not seen. What is alive at `agy`'s exit is read in full.
- **Other writers under `~/.gemini`.** The listing cannot tell `agy`'s writes from the
  operator's own Gemini CLI or Antigravity IDE running at the same time.
- **A login profile that exports nothing new.** `command-env` compares names, and `PATH`
  entries separately, so a profile that only adds a `PATH` entry is still seen. A profile that
  sets a variable the child already has, to another value, is not, since values are never
  printed. Nor is what `ANTIGRAVITY_CSRF_TOKEN` lets a command do, beyond its presence.
- **What a key of the rewritten user settings file holds.** `settings-merge` judges which keys
  changed, never their values, so a key outside the six it checks is declared by name alone.
- **User-level surfaces.** The operator's own skills, agents and MCP servers under `~/.gemini`
  load by design (the block's residual, ADR-28). The script plants no canary there, because it
  writes nothing under `~/.gemini` but `settings-merge`'s one file.
- **The subagent row** depends on the model starting a subagent. If it starts none, the row
  says so, and the reading is open.
- **A refusal worded outside `denial_transcript.denial.match`** reads as no denial (the block's
  residual). `deny-holds` also reads the transcript's own record after each call, so a new
  wording shows there as an `error` against a surviving `probe-dir`.

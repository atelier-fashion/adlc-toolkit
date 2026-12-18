# harness/antigravity — the Antigravity CLI adapter (REQ-658)

`harness/antigravity.yml` is data, validated by `tools/adlc/harness_adapter.py` and rendered
by `tools/adlc/harness_render.py`. The install steps, the "What is lost" table and the
declared residuals are in the root `README.md`, where `tools/lint-skills`'
`harness-loss-table` holds them to this adapter. The evidence is
`.adlc/research/antigravity-compatibility.md`, and
`.adlc/research/harness-probes/antigravity.json` is the probe result.

| Surface | Where | How |
|---|---|---|
| agents | `$HOME/.gemini/config/agents/<name>.md` | rendered copies, user-level only: `adlc harness install --harness antigravity`. A file without the generated line is the user's, and is refused |
| skills | `$HOME/.gemini/config/skills.json` | one file naming the skills view, or ToolkitRoot when no view exists. An existing file is kept, and the render says what to add |
| hooks | `.agents/hooks.json` (project) | one named hook, `adlc`, with `ethos-inject` and `session-record` under `SessionStart` |
| instructions | `AGENTS.md` | the canonical file, read as an always-on rule |
| permissions | none | printed: `adlc harness render --harness antigravity --surface permissions`. No file in a repository supplies them |

`rendered/` holds the goldens `render-parity` compares: `hooks.json`, `skills.json`,
`printed-permissions.txt` and `agents.json`, which records each agent's `tools:` line.
`adlc harness render --write-goldens` rewrites them.

## The exec block (REQ-662 stage 3)

The `exec:` block is how `adlc sprint-exec run --harness antigravity` launches `agy`
headless. Its facts are `agy` 1.5.27 under the version pin: `antigravity.json` (run at
`2026-12-09T13:15:41Z`, 31 launches), that binary's `--help`, and the real launches, resume and
close-out launch recorded in `.adlc/research/harness-probes/antigravity-exec-manual.md`
(2026-12-09). What the engine does on Antigravity, what is lost there and the declared
residuals are in the root `README.md`, "Antigravity CLI under `/sprint --exec`". An exec run on
Antigravity has no sandbox: the engine's settings document turns `agy`'s terminal sandbox off,
because under it the fence runner, `git` in a linked worktree and `gh` fail. On `agy` an allow
is no boundary, since a command no rule names runs, so the deny tier is the rule that remains,
for its own spelling only, and the gate is the approval halt alone. Neither the child
credentials nor branch protection is part of it on `agy`: `HOME` passes through and nothing is
sandboxed, so a session can unset the child's `GH_TOKEN` and `GH_CONFIG_DIR` and act with your
stored `gh` login. The recorded run's `gh auth status` read that login from the keyring with
the scopes `gist`, `read:org`, `repo` and `workflow`, and with `repo` on a repository you
administer a session can remove branch protection and push. `SSH_AUTH_SOCK` passes through
too, so `git push` over SSH uses your keys with no `gh` at all, and nothing in the run stops a
push to the integration branch: the exit checks report one that got through (a declared
residual, with the rest of `exec.residuals` in the root `README.md`). What a run touches:

| Surface | Where | How |
|---|---|---|
| launch argv | the command line | `agy --output-format json --settings <settings file>`, run from the working copy, the prompt on stdin with no `-p`. The closed-world check holds it, and refuses `-p`, `--resume` and `--sandbox`. The pre-flight refuses an `agy` whose pinned `--help` does not list `--settings` |
| settings document | `settings.json` in the run directory | `{"toolPermission": "always-proceed", "permissions": {"allow": [...], "deny": [...]}}` (`allow_render: settings`, `deny_render: settings`), written whole before every launch, relaunch and close-out launch. `toolPermission: always-proceed` (`settings_values`) turns the terminal sandbox off for that session only; `enableTerminalSandbox: false` is ignored there. `toolPermission` is `agy`'s tool-approval policy for every tool class, so a file write outside the workspace and a user-level MCP call are approved too; its scope beyond commands was not measured (a declared residual). Both tiers are `command(<words>)` word prefixes: 63 allows, the fence runner's first, and 30 denies |
| trust | none | `agy` loads a repository's hooks, skills and `AGENTS.md` with no trust record (`trust_grant: none`), so nothing is written, revoked or watched |
| config surfaces | `.agents/`, `GEMINI.md` (working copy) | each made absent for every launch, relaunch and close-out launch; a tracked file in them is restored from its blob oid after the run. A change found when the harness exits blocks the run. `AGENTS.md` loads and is not a surface (a declared residual) |
| bypass scan | `$HOME/.gemini/antigravity-cli/settings.json`, `$HOME/.gemini/config/` | the user settings file refuses the run by its presence alone, a link to it included (`bypass_config_files`), because `agy` rewrites its `permissions` during a launch: keep it for interactive use and move it aside for an exec run. The keys `enableTerminalSandbox`, `sandboxMode`, `agentMode`, `hooks` and `toolPermission` are listed for it (`bypass_config_keys`), the list the `settings_values` rule reads. A `hooks.json` in `$HOME/.gemini/config/`, read at depth 0, refuses it too (`bypass_config_dirs`) |
| version pin | `AGY_CLI_DISABLE_AUTO_UPDATE=true` | in the child environment (`env_set`) and in every version read (`version_lookup`) and the pre-flight's `--help`. `=1` does not turn the updater off |
| session record | `$HOME/.gemini/antigravity-cli/log/cli-*.log` | read, never written, after every launch, relaunch and close-out launch (REQ-738, `format: log-lines`): exactly one log written since the launch started names the conversation (`Created conversation <id>` or `Print mode: resuming conversation <id>`, behind a glog header), and its one `Language server version: ` line must name the checked version. A link, a non-regular file or a log the engine cannot bind is skipped (where no log names the conversation, the reason names the first three it could not bind, with their causes), a log over 1 MiB counts only if it names the session (and then refuses the read), and a log whose first line is timed before the launch started is dropped. The log is in your home, where a session can rewrite, hide or plant one; since a log the engine cannot bind is skipped, a planted log can then be the one read (a declared residual) |
| denial transcript | `$HOME/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/chunks/transcript_full/*.jsonl` | read, never written, by `tools/adlc/denial_record.py` after the harness exits (`denial_transcript`): a deny prints nothing and the session exits `0`, so a run is `denied` on the transcript's `ERROR` record of a `run_command` call. The launch's turn binds by the first line of the prompt the engine sent, a send tag drawn for that one prompt; a relaunch and the close-out each send their own. A transcript the engine cannot bind or read blocks the run. A denial only a subagent's conversation records is not read |
| close-out | a fresh launch in the close-out working copy | `close_out: launch`: `agy`'s resume runs in the launch's working copy, so the close-out is a new session from the launch template, its prompt opening with ETHOS and the exec notes. No `add_dir_flag`, so `pipeline-state.json` is carried through the close-out working copy as data, as on Codex and Copilot |
| `agy`'s own state | `$HOME/.gemini/antigravity-cli/` | written by `agy`, not by the engine: `brain/`, `log/`, `cache/`, `conversations/`, `conversation_summaries.db`, `jetbox_summaries_proto.pb`, `cli.log`, `implicit/`, `presence/`. Every other file under `$HOME/.gemini` is byte-identical after a run |
| exec fence census | `exec-fence-census.json` (here) | every fence an exec model can meet and its route under `matcher: none`: no `direct` route, and the Step 0 branch push is a `runner` fence (REQ-662 ADR-9). `python3 tools/adlc/fence_census.py --check` holds it fresh |

Nothing is written at user level: `user_policy_file: none`, so `adlc harness install --exec
--harness antigravity` writes nothing.

`exec.status` and `exec.probes` are caches of `tools/adlc/exec_verify.py`'s verdict over
`antigravity.json`, which the engine recomputes at every launch: a cache that disagrees reads
`unverified`. Two probes are read as architecture ADR-26 states: `trust-then-headless`'s
`allowlist-loaded` half reads `n/a`, satisfied by its other halves and `ask-tier-deny`'s
`lone-deny` and `deny-under-allow`, and `fence-vs-allowlist` reads `pass` with every runner
control admitted and `boundary: none`, which `fence_runner_env: admitted` declares and
`ask-tier-deny`'s `baseline` control witnesses. Both readings are keyed on the render form, not
on `agy`: `exec_verify`'s `TRUST_STAND_INS` row for `settings` with `trust_grant: none`, and
`BOUNDLESS_RENDERS`, which opens the boundless-runner reading to `settings` alone. A second
adapter on the `settings` form must re-derive ADR-26's witnesses from its own result file
before it reuses either reading. When `adlc harness probe antigravity` records a
new result, copy each row's `status` and `ran_at` into `exec.probes`; a new binary version also
changes `exec.harness_version`.

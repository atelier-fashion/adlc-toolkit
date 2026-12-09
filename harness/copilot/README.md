# harness/copilot — the GitHub Copilot CLI adapter (REQ-656)

`harness/copilot.yml` is data, validated by `tools/adlc/harness_adapter.py` and rendered
by `tools/adlc/harness_render.py`. The install steps, the "What is lost" table and the
declared residuals are in the root `README.md`, where `tools/lint-skills`'
`harness-loss-table` holds them to this adapter.

| Surface | Where | How |
|---|---|---|
| agents | `$HOME/.copilot/agents/<name>.agent.md` | rendered copies, user-level only: `adlc harness install --harness copilot` or `adlc agents render --harness copilot`. A project render never writes them |
| permissions | a printed line | no committed form exists. `/init --harness copilot` prints one `copilot --allow-tool … --deny-tool …` line to paste into a shell alias |
| hooks | `.github/hooks/adlc.json` (project) | `sessionStart` carries `ethos-inject` and `session-record`; `subagentStart` carries `ethos-inject` |
| instructions | `AGENTS.md` (project) | the one instruction file |
| skills | `$HOME/.agents/skills` | the skills-only view install.sh mounts |

`rendered/` holds the goldens: `adlc.json`, `printed-permissions.txt` and `agents.json`,
each agent's file name and `tools:` line. `adlc harness render --check` holds them equal
to the renderer; `adlc harness render --write-goldens` rewrites them.

What it declares, and why:

- **Everything here is the vendor docs as read on 2026-10-30, not a run.** No `copilot`
  binary was available, and the dogfood (REQ-656 BR-13) is owed. What a probe would decide
  stays unverified: all four `deny_under_allow` shapes, and every `tier_map` entry, so no
  agent carries `model:`.
- **`allowlist_granularity: token-prefix`** is the plan's "subcommand prefix". REQ-657's
  `subcommand` caps a spelling at two tokens, which would turn `gh pr view` into `gh pr`
  and every deny into two tokens.
- **`deny_tier_render: {user: deny}`.** The printed line is the user-scope render, so it
  carries one hard `--deny-tool` per argv prefix of the deny tier, always spelled `:*`.
- **`hook_output: ethos-inject: json:additionalContext`.** Copilot takes hook context only
  as JSON and ignores plain stdout.
- **`subagent_start_hook: "no"`** although `subagentStart` is rendered: nothing yet shows
  it reaching a subagent, so the ETHOS-first line stays in every rendered agent.

## The exec block (REQ-662 stage 2)

The `exec:` block is how `adlc sprint-exec run --harness copilot` launches Copilot CLI
headless. Its facts are GitHub Copilot CLI 1.0.119 under the version pin: `copilot.json` (run
at `2026-12-08T18:54:37Z`), that binary's `--help` and `copilot help
config|permissions|environment|mcp|skills|hooks`, and the real launches and resumes in
`.adlc/research/harness-probes/copilot-exec-manual.md` (2026-12-08). What the engine does on
Copilot, what is lost there and the declared residuals are in the root `README.md`, "Copilot
CLI under `/sprint --exec`". An exec run on Copilot has no sandbox (the engine refuses its opt-in
one), so its allow and deny rules are defense in depth and the gate is the approval halt. What a run touches:

| Surface | Where | How |
|---|---|---|
| launch argv | the command line | `copilot --output-format json --no-ask-user --trust-folder --no-auto-update`, then `--disable-builtin-mcps --no-custom-instructions`, one `--allow-tool` with every allow rule (`write`, the fence runner's launcher, the routine tier as `shell(<argv>:*)`) and one `--deny-tool` with every deny rule. The prompt is on stdin. The resume drops `--trust-folder`, which Copilot refuses beside `--resume`, and adds `--resume <session id>`. The closed-world check holds both |
| trust | `--trust-folder`, one session | nothing is written or revoked (`trust_grant: flag`). `trust_watch` compares the `trustedFolders` list in `$HOME/.copilot/config.json` before and after each launch and logs `trust_file_changed` when Copilot added an entry |
| config surfaces | the working-copy paths `exec.config_surfaces` lists | each made absent for every launch and resume: the hook, MCP, skill, command, agent, extension and language-server files Copilot reads once a folder is trusted. A change found when the harness exits blocks the run |
| bypass scan | `$HOME/.copilot/settings.json`, the repository settings, `$HOME/.copilot/permissions-config.json`, `$HOME/.copilot/hooks/`, `$HOME/.copilot/extensions/` | `hooks`, `allowedUrls` and `sandbox.enabled` in a settings file, and a saved approval at the exact location of a working copy or the main repository root, refuse the run. Read with whole-line `//` comments dropped, then strict JSON. A hook file in `$HOME/.copilot/hooks/` or an extension in `$HOME/.copilot/extensions/` refuses it too (`bypass_config_dirs`): Copilot loads both in every repository. Not scanned, a declared residual: the hooks and extensions an installed plugin brings |
| version pin | `--no-auto-update`, `COPILOT_AUTO_UPDATE=false` | in the launch and the child environment, and in every version read (`version_lookup`): a plain `copilot` switches to a downloaded update |
| session record | `$HOME/.copilot/session-state/<session id>/events.jsonl` | read, never written, after every launch, relaunch and close-out resume: its `session.start` must name the checked version (REQ-738) |
| fence runner launcher | a per-run file under the system temp directory | Copilot lets a headless command touch only the working copy and the temp directory, so the engine reaches `tools/adlc/fence-run` through a launcher there that execs it. The path is kept for the run: a resume or close-out under another `TMPDIR` refuses. The temp directory must be owned by you or root, sticky if shared, and neither it nor `/tmp`, which Copilot admits beside it, may be, hold or sit inside `HOME`, the toolkit, a working copy or the primary repository. A runner line's `--arg state=<primary repo path>` is admitted (recorded, run 6) |
| close-out state | `pipeline-state.json` (close-out working copy) | no `add_dir_flag` (`--add-dir` also admits shell writes), so the engine carries the state file through the close-out working copy as data, as on Codex |
| exec fence census | `exec-fence-census.json` (here) | every fence an exec model can meet and its route under `matcher: none`: no `direct` route, and the Step 0 branch push is a `runner` fence (REQ-662 ADR-9). `python3 tools/adlc/fence_census.py --check` holds it fresh |

Nothing is written at user level: `user_policy_file: none`, so `adlc harness install --exec
--harness copilot` writes nothing.

Without `--shared-credentials` the scoped child token is Copilot's login, so the pre-flight
refuses a classic `ghp_` token, which Copilot rejects at authentication: use a fine-grained
personal access token with the Copilot Requests permission, or an OAuth token.

`exec.status` and `exec.probes` are caches of `tools/adlc/exec_verify.py`'s verdict over
`copilot.json`, which the engine recomputes at every launch: a cache that disagrees reads
`unverified`. Two probes are read as architecture ADR-14 states: `trust-then-headless`'s
`allowlist-loaded` half reads `n/a`, satisfied by its other half and `git-write-main`, and
`fence-vs-allowlist` reads `fail` on `runner-env-prefix` alone, which `fence_runner_env:
admitted` declares. When `adlc harness probe copilot` records a new result, copy each row's
`status` and `ran_at` into `exec.probes`; a new binary version also changes
`exec.harness_version`.

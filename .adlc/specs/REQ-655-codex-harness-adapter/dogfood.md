# REQ-655 dogfood records

BR-14 and AC-14 need one dogfood run on Codex: `/spec` → `/proceed` (lite) → `/wrapup` on one lite REQ in the `atelier-fashion` test bed. The record must give the session's tool-call evidence of the ETHOS injection and the git-write prompt outcome. The evidence below comes from Codex's own session log (the rollout), the daemon's update log and a log of every approval prompt, not from memory.

## DogfoodRun: Codex CLI, 2026-12-05 (`verdict: pass`)

| Field | Value |
|---|---|
| harness | `codex` (OpenAI Codex CLI), interactive TUI |
| version | **Mixed.** The TUI client is `codex-cli 0.166.0`, and `codex --version` reads that. The agent loop runs in Codex's managed app-server daemon, which updated itself from 0.166.0 to 0.174.0 at 21:06Z, during `/spec`. Everything after 21:07Z ran on 0.174.0, including all of `/proceed`. See finding 1 |
| model | `gpt-6-luna` (the TUI's default) |
| session | `01a24803-183b-7670-aa68-6230671e29ad`, rollout `~/.codex/sessions/2026/12/05/rollout-2026-12-05T13-01-32-01a24803-183b-7670-aa68-6230671e29ad.jsonl`. The `lite-reviewer` subagent ran as `01a2481a-549f-7990-a979-d75467e39c91`, whose rollout records `cli_version` 0.174.0 |
| test bed | `~/GitHub/atelier-fashion`, branch `dogfood/codex` at `8604e4a2` (`dev`, with the integration branch declared as `dev`) |
| toolkit | `ad6733c`, symlink route, `~/.agents/skills` → `~/.claude/adlc/skills-view` |
| setup | `adlc harness install --harness codex` (21 agent copies, user rules, user `AGENTS.md`), `adlc harness render --harness codex --scope project` (`.codex/rules/adlc.rules`, `.codex/hooks.json`, `.codex/config.toml`, left uncommitted), a `[projects."<test bed>"] trust_level = "trusted"` entry in the user config, and the three hooks trusted at the TUI's "Hooks need review" prompt (`/hooks`, then `t`). `doctor` read `harness:codex` and `render-currency:codex` PASS beforehand |
| span | 2026-12-05 21:01:32Z to 23:00:36Z. `/spec` took about 12 minutes. `/proceed` reached the merge prompt at about 21:35Z, about 20 minutes after it started. The merge waited for the operator until 22:57Z, and the close-out took 3 more minutes |
| operator | A Claude Code session drove the TUI through tmux, at the operator's request. It answered each prompt with "Yes, proceed" once, never with "don't ask again", and it stopped at both one-way moves. The operator approved the merge of #1704 in chat. The session approved the `git branch -D` itself, after confirming that #1704 had merged and the worktree held nothing unpushed |
| lite_req | REQ-737 (`document-snake-case-converter`), `lane: lite` by triage ("one component, documentation only"), `lane_forced: false`. Its spec and state file are kept in [`dogfood-codex-REQ-737/`](dogfood-codex-REQ-737/) |
| pr | [atelier-fashion#1704](https://github.com/atelier-fashion/atelier-fashion/pull/1704), squash-merged into `dev` as `9e5e30a0`. `build-test` passed. No separate close-out PR: Phase 8 wrote `lessonsWritten: NO_ENTRY`, and the "mark REQ-737 complete" commit rode in #1704 |
| prompts | 36, all approved: 35 by the driving session and the merge by the operator. 27 of the 36 were network access (finding 2) |
| verdict | **pass**. `/spec`, `/proceed` (lite) and its `/wrapup` close-out ran end to end on Codex, and the lite REQ merged. ETHOS reached the session through the hook. Git writes behaved as the README says. Finding 1 is resolved below: the exec engine is not affected, and the interactive path holds nothing that depends on the version |

### ETHOS injection (tool-call evidence)

The `SessionStart` hook's `ethos-inject` output reached the model as a developer message beginning `# Builder Ethos`, three times in the main rollout:

1. **Session start**, 21:02:01Z (line 11), right after the first `turn_context`.
2. **The daemon's restart**, 21:07:06Z (line 137). This turn began with `turn_trigger: daemon_recovery` after the daemon update force-stopped the running turn (finding 1).
3. **After an automatic compaction**, 21:32:35Z (line 993), straight after the `compacted` record. **This answers a Deferred item: an automatic compaction does fire `SessionStart` on Codex**, where the one manual compaction measured on 2026-10-31 did not.

The `lite-reviewer` subagent's rollout carries the same ETHOS text in developer messages. The model also ran `cat .adlc/ETHOS.md` itself, because `/spec`'s context block reads it, so ETHOS reached the session by both routes.

### Git writes

The render allows `git add`, `git commit` and `git worktree`. A matched `allow` runs outside the sandbox. `git push` is unmatched, and `git branch -D` is `prompt`.

| Command | Outcome |
|---|---|
| `git add … && git commit -m "chore(api): lite lane, status approved [REQ-737]"` (21:21Z) | ran, **no prompt** |
| `git add api/SHARED_UTILITIES.md && git commit …` (21:26Z) | ran, **no prompt** |
| `git worktree add -b feat/REQ-737-… <sibling>/.worktrees/REQ-737 …` in three sibling repos | ran, **no prompt** |
| `git worktree add … && mkdir -p …` in the primary | the chained `mkdir` is unmatched, so the line ran sandboxed and failed (exit 255). Codex then asked to run it outside the sandbox: **prompted** |
| `git push -u origin feat/REQ-737-…`, then `git push origin …` | first try failed in the sandbox (`Could not resolve host: github.com`), then **prompted**, both times |
| `git add … && git commit … && git push origin …` (21:33Z) | **prompted**: the chained push is unmatched |
| `adlc_forge_pr_merge …/pull/1704 --squash --delete-branch` | **prompted**, held, and approved by the operator |
| `git worktree remove … && git branch -D feat/REQ-737-…` | "requires approval by policy", the `prompt` rule holding. **Prompted**, held, approved after the merge was confirmed |

No `--force` push or deny-tier command was attempted.

### Prompts by cause

| Cause | Count |
|---|---|
| Network: the sandbox has `network_access: false`, so every `git fetch`, `git ls-remote`, `gh` and forge-adapter call left it (4 fetches and 4 `ls-remote`s across the four configured repos, 16 forge, manifest, trial-merge and lane-check fences, and 3 pushes) | 27 |
| A write outside the workspace: the id allocator's lock under `~/.claude`, the step telemetry under `~/Library/Logs`, and the run-outcome record. The fourth, a `delegate-gate` fence, gave no reason the log caught | 4 |
| Git LFS: `git status` and a read in the worktree needed LFS's object cache | 2 |
| `git worktree add` chained with `mkdir` | 1 |
| One-way moves: the merge, and `git branch -D` | 2 |

### Findings

1. **The agent loop ran on a Codex version the adapter does not pin.** Codex's TUI is a client of a managed app-server daemon (`~/.codex/packages/app-server-daemon/releases/<version>/bin/codex app-server`). An updater checks hourly and replaced the daemon with 0.174.0 at 21:06:03Z. It gave the running turn 60 s, forced it down at 21:07:04Z, and the TUI recovered the turn. `codex --version` still reads `codex-cli 0.166.0`, and dismissing the TUI's update banner does not stop the daemon from updating. So `harness/codex.yml`'s `codex-cli 0.166.0`, and every check that reads `codex --version`, may not name the version that runs the work. This is the same failure REQ-725 guarded against for `agy`. Whether `codex exec`, and so the exec engine, also runs through the daemon was not measured here.

   **Resolved 2026-12-06, by measurement.** These are the readings:
   - **`codex exec` does not run through the daemon.** With the daemon still serving 0.174.0, one `codex exec --json --sandbox read-only --skip-git-repo-check` launch from a throwaway folder (the prompt asked for one word and no commands) wrote a rollout whose `session_meta` reads `originator: codex_exec`, `source: exec`, `cli_version: 0.166.0`, the version `codex --version` reports. The daemon's log has no entry for that launch. So the exec engine's verdict, which compares the probe result's version with `codex --version`, compares the right version.
   - **The interactive path runs on the daemon's version, and nothing the toolkit renders for it depends on that version.** A `session_meta`'s `cli_version` is the version of whatever process created the thread: the main rollout, created before the update, reads 0.166.0, and the `lite-reviewer` subagent's, created after it, reads 0.174.0. The committed render's `deny_under_allow` records are mechanism `deny`, and its deny tier is `prompt` (mechanism `confirm`), so they restore no allow outside exec. `adlc harness doctor` checks the installed version only for its `exec:` line, which is the exec verdict. The record check compares a record's version with the probe result file's version, not with the installed binary. This run is the interactive evidence for 0.174.0, and it passed.
   - **The update can be switched off, but that is not verified.** The 0.174.0 daemon lists a `daemon_updates` feature (`stable`, `true`) beside `daemon_auto_start` and `in_app_updates`. 0.166.0 does not list it. Setting `[features] daemon_updates = false` in `~/.codex/config.toml` presumably stops the hourly updater, but no run has shown it, so the README names the flag and promises nothing.
   - **To see the version a TUI session runs on:** run `ps -axo command | grep 'app-server --listen'`, or read the newest directory under `~/.codex/packages/app-server-daemon/releases/`.
   - **What is left is a guard, not a gap.** If a later Codex routes `codex exec` through the daemon, `codex --version` would stop naming the exec engine's version, and nothing would notice. The engine already has each launch's session id. Reading `cli_version` from that session's rollout and refusing a mismatch would catch the change. **Built by REQ-738:** the exec engine now reads each launch's own `session_meta` and refuses a run whose session ran on another version (`version-moved`) or whose record cannot be read (`version-unconfirmed`); see the README's "Session version" row.
2. **Network prompts dominate.** The rendered `.codex/config.toml` sets `sandbox_mode = "workspace-write"` and nothing about network, so 27 of 36 prompts were the sandbox refusing the network. Allowing network in the workspace-write sandbox would remove most of them, but it is a change to the security posture and is not made here.
3. **The id allocator reports a refused write as lock contention.** Under the sandbox, `adlc_alloc_id req` could not create its lock under `~/.claude`. It printed `failed to acquire …/.global-next-req.lock.d after 50 retries` twice before Codex asked to leave the sandbox, which cost the run two retry loops and a misleading message.
4. **The lite lane leaves sibling branches behind.** Phase 0 created `feat/REQ-737-…` worktrees and branches in `infrastructure`, `admin-api` and `atelier-web`, then removed the worktrees once the lane said only the primary is touched. Their local branches stayed. Each held no commit of its own and was deleted at cleanup. This is not Codex-specific: the Copilot run saw the same Phase 0 worktrees (REQ-656 `dogfood.md`).
5. **Codex's question tool rejected the skill's confirmation.** `/spec`'s retrieval-query confirmation first went to a tool call the daemon refused (`unknown field question`), then the model asked in prose. The run continued unharmed.

### Deferred items this run answers or leaves

- **Live skill discovery: shown.** The skill picker listed `spec (adlc)` and `proceed (adlc)` from the `~/.agents/skills` mount, and `$adlc:spec` and `$adlc:proceed` ran them. No skill was reported dropped.
- **Automatic compaction: shown to fire `SessionStart`** (ETHOS item 3).
- **The user and project rules together: still unverified.** Both files were present, but the user file holds only the three delegate allows, and no delegate call was approved or refused in a way that shows which file matched.
- **Hook review: as the README says.** The project hooks did not run until they were trusted at the "Hooks need review" prompt.

### Cleanup (2026-12-05, after the run)

- atelier-fashion is back on `dev` at `9e5e30a0`. The `dogfood/codex` branch, the uncommitted `.codex/` render and the untracked copy of REQ-737's spec folder are removed. The spec itself is on `dev`.
- The three sibling repos' leftover `feat/REQ-737-…` branches are deleted (finding 4).
- The user config's trust entry for the test bed is removed. The user-level install (`~/.codex/agents`, `~/.codex/rules/adlc.rules`, `~/.codex/AGENTS.md`) and the hook approvals stay; the next run re-renders the project files.
- The REQ-737 id is spent, and its remote reservation ref stays, as `/spec` leaves any id it allocated.

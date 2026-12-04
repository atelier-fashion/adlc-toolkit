# REQ-656 dogfood records

BR-13 and AC-13 need one DogfoodRun record per harness with `verdict: pass` before REQ-656 is marked complete. A failed or stopped run is recorded too. The evidence below comes from the harness's own session log, not from memory.

## DogfoodRun: Copilot CLI, 2026-12-02 (stopped, `verdict: fail`)

| Field | Value |
|---|---|
| harness | `copilot` (GitHub Copilot CLI) |
| version | 1.0.119 (Homebrew cask `copilot-cli`) |
| model | `auto`. The session started on `mai-code-2-flash`, and Copilot switched it to `gpt-6-luna` at `/proceed` |
| session | `fedba3e5-1199-4cec-8527-961766ee1711`, transcript `~/.copilot/session-state/fedba3e5-1199-4cec-8527-961766ee1711/events.jsonl` |
| test bed | `~/GitHub/atelier-fashion`, branch `dogfood/copilot` at `0030aed9` (dev after the #1699 re-sync to toolkit `e3f4187`) |
| toolkit | `e3f4187`, symlink route, `~/.agents/skills` → `~/.claude/adlc/skills-view` |
| span | 2026-12-03 01:09:33Z to 01:48:18Z, about 39 minutes |
| lite_req | none. `/spec` produced REQ-731 (`pagination-negative-limit`) with `lane: "full"` |
| pr | none |
| verdict | **fail**. The operator stopped the run during `/proceed` Phase 0, so there was no lite REQ, no PR and no `/wrapup` |

### Launch line

The render output for the line the run was launched with is in [`copilot-render-2026-12-02.txt`](copilot-render-2026-12-02.txt). It holds 62 `--allow-tool` and 16 `--deny-tool` entries, and the run sourced it as [`copilot-alias.sh`](copilot-alias.sh). `adlc harness render --harness copilot` wrote `.github/hooks/adlc.json` and left `AGENTS.md` unchanged.

### What held

- **Trust.** `~/.copilot/config.json` was set to `"trustedFolders": []` before the run, because an earlier session from `~` had trusted the whole home directory. Copilot then showed its "Confirm folder trust" prompt for `~/GitHub/atelier-fashion` only, and the operator answered it.
- **ETHOS by hook: pass, once (OQ-1).** One `sessionStart` `hook.start`/`hook.end` pair, `success: true`, output `{"additionalContext": "# Builder Ethos …"}`. "Builder Ethos" appears in that one event and nowhere else. So the `.claude/settings.json` hooks did not fire a second copy, and OQ-1's proposed default stands. The model quoted principle 1 without a tool call.
- **Skill discovery.** `/spec`, `/validate`, `/proceed` and `/manifest` loaded from `~/.agents/skills` (`skill.invoked` events).
- **`$ARGUMENTS` as prose.** `/spec`'s request reached the model as text, as REQ-666 expects. The `` !`…` `` macros at the top of each skill were not run and were passed through as text.

### What failed or degraded

1. **No lite REQ: the request was a full-lane change.** REQ-731's `lane_reason` is "fixes API query validation for a shared pagination parser". That is REQ-652 BR-2 criterion 1 ("changes … an API contract, a validator"), so triage was right. The operator's request, `parsePageParams` returning a negative `limit`, was a poor lite candidate. This is not a toolkit fault. The next run needs a request that changes no validator, contract or schema.
2. **30 permission prompts in 39 minutes:** 22 shell, 7 read and 1 write. 29 were answered, 28 approved and 1 denied. One shell prompt was still pending when the run stopped.
   - **Read prompts for the toolkit's own skill files (adapter gap).** 7 prompts, one per companion file a skill opened: `spec/references/retrieval-body-read.md`, then `proceed/phases-state.md`, `phases-telemetry.md`, `phase-0-setup.md`, `phases-1-3-validation.md` and `phase-4-implementation.md`. `~/.agents/skills` resolves into `~/GitHub/adlc-toolkit`, outside the trusted folder, and the printed line has no read allowance for it. The first was denied, which cost the retrieval body read. Only "approved-read-only-for-session" on `proceed/` stopped the repeats. Every multi-file skill pays this cost on Copilot, and the README's loss table does not name it.
   - **Partial-sourcing fences: 11 prompts.** These are the shell commands that carry the `ADLC_TOOLKIT_ROOT=` line. They were expected: `fence.partial-source` is withheld by `accepted_fidelity`, and the README says so.
   - **Compound commands prompt even when each part is allowed.** `git fetch origin && printf …` prompted, although `shell(git fetch:*)` is on the line, and so did `for …; do git -C …` loops. This is the declared residual "Copilot's matching of chained commands is unverified", now observed: chains prompt rather than match. That is fail-closed, so it is not a security gap.
3. **`git`/`gh` calls that prompted** (the fail-closed evidence BR-13 asks for): `git fetch origin && printf …`, the three sibling-repo `for … git -C` probes, `git -C …/.worktrees/REQ-731 status …; git status …`, `gh repo view atelier-fashion/infrastructure … && git -C ../infrastructure branch -r`, and `git -C ~/GitHub/infrastructure worktree add -b feat/REQ-731-…`. All were approved. None was a deny-tier command, and no deny-tier command was attempted.
4. **`/proceed` Phase 0 opened worktrees in four repos.** As designed: `proceed/phase-0-setup.md` line 24 creates a worktree in every configured repo on a fresh full-lane pipeline, and Phase 2 prunes them. It created `feat/REQ-731-reject-negative-pagination-limits` worktrees in atelier-fashion, infrastructure, admin-api and atelier-web, all local and none pushed. It then stalled because `infrastructure` has no `origin/staging`. Whether Phase 0 should assume each sibling shares the primary's integration branch is a candidate toolkit question, independent of the harness.
5. **Time.** About 39 minutes to reach Phase 0, including a 5-minute delegated retrieval read and an operator restart after a first `/spec` on an unrelated request was aborted at 01:19:43Z.

### One-way moves

None ran. The run stopped before any push, PR, merge or deploy, and it attempted no deny-tier command, so it shows nothing about how the line's denies match. A multi-token deny was later observed to hold for `git push --force`: on Copilot CLI 1.0.120 a `--deny-tool 'shell(git push --force:*)'` refused `git push --force` under a `git push` allow (`multi-token-deny-under-allow` reads `pass` in `.adlc/research/harness-probes/copilot.json`, REQ-732). `gh` was not tested, there or here: whether the line's `gh pr merge` deny holds is unknown. A merge stays the operator's, run from their own shell.

### Open questions this run answers or leaves

- **OQ-1:** answered for `sessionStart`. ETHOS is injected once, with no doubling. `subagentStart` was not reached.
- **OQ-4 (`tier_map`):** still open. The session ran on `auto`, which resolved to `mai-code-2-flash` and then `gpt-6-luna`. The `/model` list was not captured.
- **OQ-8/OQ-9, Copilot's `:*` deny and three-token prefixes:** not exercised. No deny-tier command was attempted.

### Cleanup (2026-12-02, after the run)

- REQ-731's `requirement.md` and `pipeline-state.json` are kept as evidence in [`dogfood-copilot-REQ-731/`](dogfood-copilot-REQ-731/). The spec folder was then removed from atelier-fashion. It was never committed.
- The `.worktrees/REQ-731` worktrees and the local `feat/REQ-731-reject-negative-pagination-limits` branches are removed from atelier-fashion, infrastructure, admin-api and atelier-web. None held a commit of its own, and none was pushed.
- `.github/hooks/adlc.json` is removed from atelier-fashion. That checkout is back on `dev`, and the `dogfood/copilot` branch is deleted. The next run re-renders it with `adlc harness render --harness copilot`.
- The REQ-731 id stays burned. Its remote reservation ref is left in place, as `/spec` does for any id it allocated.

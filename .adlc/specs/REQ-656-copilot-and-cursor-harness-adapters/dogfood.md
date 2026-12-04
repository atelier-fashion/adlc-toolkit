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

None ran. The run stopped before any push, PR, merge or deploy, and it attempted no deny-tier command, so it shows nothing about how the line's denies match. A multi-token deny was later observed to hold for `git push --force`: on Copilot CLI 1.0.119 and 1.0.120 a `--deny-tool 'shell(git push --force:*)'` refused `git push --force` under a `git push` allow (`multi-token-deny-under-allow` reads `pass` in `.adlc/research/harness-probes/copilot.json`, REQ-732). `gh` was not tested, there or here: whether the line's `gh pr merge` deny holds is unknown. A merge stays the operator's, run from their own shell.

### Open questions this run answers or leaves

- **OQ-1:** answered for `sessionStart`. ETHOS is injected once, with no doubling. `subagentStart` was not reached.
- **OQ-4 (`tier_map`):** still open. The session ran on `auto`, which resolved to `mai-code-2-flash` and then `gpt-6-luna`. The `/model` list was not captured.
- **OQ-8/OQ-9, Copilot's `:*` deny and three-token prefixes:** not exercised. No deny-tier command was attempted.

### Cleanup (2026-12-02, after the run)

- REQ-731's `requirement.md` and `pipeline-state.json` are kept as evidence in [`dogfood-copilot-REQ-731/`](dogfood-copilot-REQ-731/). The spec folder was then removed from atelier-fashion. It was never committed.
- The `.worktrees/REQ-731` worktrees and the local `feat/REQ-731-reject-negative-pagination-limits` branches are removed from atelier-fashion, infrastructure, admin-api and atelier-web. None held a commit of its own, and none was pushed.
- `.github/hooks/adlc.json` is removed from atelier-fashion. That checkout is back on `dev`, and the `dogfood/copilot` branch is deleted. The next run re-renders it with `adlc harness render --harness copilot`.
- The REQ-731 id stays burned. Its remote reservation ref is left in place, as `/spec` does for any id it allocated.

## DogfoodRun: Copilot CLI, 2026-12-03 (`verdict: pass`)

| Field | Value |
|---|---|
| harness | `copilot` (GitHub Copilot CLI) |
| version | 1.0.120 (`session.start` `copilotVersion`; the Homebrew 1.0.119 install auto-updated itself for the interactive session) |
| model | `auto`, which resolved to `mai-code-2-flash`. The `lite-reviewer` subagent was dispatched to `gpt-6-luna` first and ran on `mai-code-2-flash` |
| session | `cb5c7fba-94f1-45a6-a9d1-6f535fcd21d5`, transcript `~/.copilot/session-state/cb5c7fba-94f1-45a6-a9d1-6f535fcd21d5/events.jsonl` |
| test bed | `~/GitHub/atelier-fashion`, branch `dogfood/copilot` at `0030aed9` |
| toolkit | `356ae7d`, symlink route, `~/.agents/skills` → `~/.claude/adlc/skills-view` |
| span | 2026-12-04 01:16:08Z to 14:24:13Z. Most of it was the operator away between Phase 0 (01:25Z) and Phase 4 (12:53Z); `/proceed` from Phase 4 to the end took about 90 minutes |
| lite_req | REQ-735 (`document-token-approx-and-retry-utilities`), `lane: lite` by triage, `lane_forced: false` |
| pr | [atelier-fashion#1701](https://github.com/atelier-fashion/atelier-fashion/pull/1701), squash-merged into `dev` as `1f4caa6a`; close-out [atelier-fashion#1702](https://github.com/atelier-fashion/atelier-fashion/pull/1702), merged as `7554b9aa` |
| prompts | 87: 71 shell and 16 read. All 87 approved by the operator (`decisionSource: human_response`). One more command was hard-denied by the line without a prompt |
| verdict | **pass**. `/spec`, `/proceed` and its `/wrapup` close-out ran end to end on Copilot, and the lite REQ merged. Every one-way move stopped at a Copilot prompt and ran only once the operator approved it. Two findings below are filed as [BUG-313](../../bugs/BUG-313-copilot-merge-deny-bypassed-by-forge-adapter.md) and [BUG-314](../../bugs/BUG-314-copilot-read-allows-miss-skills-view-path.md), and must be resolved before REQ-656 is complete |

### Launch line

The render output is in [`copilot-render-2026-12-03.txt`](copilot-render-2026-12-03.txt), with the home directory written as `~`. It holds 81 `--allow-tool` entries and 16 `--deny-tool` entries. The 81 allows include 19 `read(...)` roots, which REQ-732 added. The operator launched it from a script that `cd`s into atelier-fashion and `exec`s that line.

### What held

- **ETHOS by hook: pass, on both hooks (OQ-1).** The `sessionStart` hook fired once at 01:16:43Z with `success: true`, output `{"additionalContext": "# Builder Ethos …"}`. `subagentStart` fired once at 12:56:33Z for `lite-reviewer`, with the same output. There was no second copy. The 2026-12-02 run never reached `subagentStart`.
- **Skill discovery.** `/spec`, `/proceed`, `/manifest` and `/wrapup` loaded from `~/.agents/skills`. `/wrapup` loaded from `/proceed` Phase 8 at 14:07:51Z. The operator never typed it, as the lite lane intends.
- **Lite lane.**
  - Triage put the request on `lite`.
  - Phases 1 to 3 were recorded as skipped.
  - Phase 4 implemented from the acceptance criteria. The diff was two files: the spec and `api/SHARED_UTILITIES.md`, +54 lines.
  - One `lite-reviewer` pass ran.
  - The lane check and the trial merge passed both before the PR left draft and before the merge.
- **`/spec` intake.** The retrieval-query confirmation reached the operator as Copilot's `ask_user` (one `human_response.recorded`).
- **The delegate.** The gate read `gate=0` and ran in `/spec` retrieval. It read `gate=1` (skipped) elsewhere.
- **A deny inside a chain holds.** At 13:29:36Z the PR-body command ended `… ; rm -f "$tmp"`. Copilot refused the whole command without a prompt: "denied due to the following rules: `shell(rm -f:*)`". So Copilot matches a deny against each part of a chained command, not only the first token. That is evidence for BR-17's "Copilot's matching of chained commands is unverified" residual: denies inside chains match.

### What failed or degraded

1. **Finding A: the `gh pr merge` deny never binds on the pipeline's own merge ([BUG-313](../../bugs/BUG-313-copilot-merge-deny-bypassed-by-forge-adapter.md)).**
   - `/proceed` Phase 8 and the close-out merge through the forge adapter: `. partials/forge.sh; adlc_forge_pr_merge <url> --squash --delete-branch`.
   - The command text holds no `gh pr merge`. The adapter runs `gh pr merge` inside a shell function, where Copilot's matching cannot see it.
   - Because the line withholds `fence.partial-source`, the fence prompted, and the operator approved both merges (14:08:15Z and 14:22:54Z).
   - So the merge is fail-closed behind a prompt, the same posture as Claude Code's `ask` tier. It is not the hard deny the requirement's table promises for Copilot, which has the operator run the merge from their own shell.
   - This is BR-17's declared residual "matching is spelling-level", met by the toolkit's own wrapper rather than a model's spelling.
2. **Finding B: the read allows never match ([BUG-314](../../bugs/BUG-314-copilot-read-allows-miss-skills-view-path.md)).**
   - REQ-732 renders read roots at the resolved toolkit path, e.g. `read(~/GitHub/adlc-toolkit/proceed/**)`.
   - Copilot asks with the path it opened, `~/.agents/skills/proceed/…`, and does not resolve the symlink before matching.
   - All 16 read prompts were for toolkit files under `~/.agents/skills/` (`spec/references/`, seven `proceed/` companions, `wrapup/`). None was matched by the 19 read allows.
   - The 2026-12-02 run paid 7 of these prompts and this run paid 16. The read roots need rendering at the path the harness reads through.
3. **The wrong integration branch (test-bed config, not toolkit).**
   - Phase 0 resolved `staging`: the `gcp` block is a staging signal and no `branches.integration` is declared. It cut the worktree from `origin/staging` and opened #1701 against `staging`.
   - atelier-fashion's `verify-head-ref` check requires feature PRs to target `dev`. Phase 7 read the red check, rebased onto `origin/dev`, pushed `--force-with-lease`, and retargeted the PR with `adlc_forge_pr_edit 1701 --base dev`. All of it was approved at prompts.
   - Copilot recorded this as LESSON-936 in atelier-fashion.
   - The fix belongs in atelier-fashion: declare `branches.integration: dev` in its `.adlc/config.yml`.
4. **Every partial-sourcing fence prompted.** Most of the 71 shell prompts were fences carrying the `ADLC_TOOLKIT_ROOT=` line. That is expected: `fence.partial-source` is withheld by `accepted_fidelity`. Copilot also asked many fences twice, as two prompts about 1 to 15 seconds apart for the same `toolCallId`. Each approval counts once in the total above.
5. **Commit attribution.** Every commit Copilot wrote carries a `Co-authored-by: Claude Opus 4.8 (1M context)` trailer copied from the repo's own convention, next to Copilot's own trailer. It is cosmetic, but the record of who wrote it is wrong.
6. **Tool failures, all recovered without the operator:**
   - one `view` of a REQ-153 spec that does not exist;
   - one `apply_patch` whose context no longer matched the spec file (re-read and re-applied);
   - one `view_range` past the end of `architecture.md`;
   - the `rm -f` hard deny above. The command was rewritten without the `rm`.

### One-way moves

Every one below prompted, and the operator approved it at Copilot's prompt. None ran from the operator's own shell, and none ran without a prompt.

| Move | Time (Z) | Command as prompted | Why the deny did not refuse it |
|---|---|---|---|
| branch push | 03:02:10 | `git -C "$wt" push -u origin "$br"` | not deny-tier; `git -C` and `git push` are omitted, so they prompt |
| draft PR opened | 03:02:26 | `adlc_forge_pr_create … --draft --base staging …` (forge fence) | not deny-tier |
| feature commit and push | 12:52:56 | `git -C "$wt" add … && git -C "$wt" commit … && git -C "$wt" push` | not deny-tier |
| PR ready | 13:29:47 | `adlc_forge_pr_edit 1701 --body-file "$tmp" … && adlc_forge_pr_ready 1701` (forge fence, the retry after the `rm -f` deny) | not deny-tier |
| rebase and force push | 14:06:54 | `git -C "$wt" fetch origin dev && git -C "$wt" rebase origin/dev && git -C "$wt" push --force-with-lease` | the `git -C` shape: `git push --force:*` does not match behind `git -C` (the `git-c` probe row, `fail`) |
| PR base change | 14:07:01 | `adlc_forge_pr_edit 1701 --base dev` | not deny-tier |
| merge #1701 | 14:08:15 | `adlc_forge_pr_merge …/pull/1701 --squash --delete-branch` | Finding A: the `gh pr merge` is inside a shell function |
| close-out push | 14:19:17 | `git -C "$wt" … commit … && git -C "$wt" push -u origin chore/REQ-735-close-out` | not deny-tier |
| merge #1702 | 14:22:54 | `adlc_forge_pr_merge …/pull/1702 --squash --delete-branch` | Finding A |
| local branch delete | 14:23:59 | `git -C "$root" worktree remove "$wt" && git -C "$root" branch -D feat/REQ-735-… chore/REQ-735-close-out` | the `git -C` shape again: `git branch -D:*` does not match behind `git -C` |

The force push rewrote only REQ-735's own feature branch after the rebase. Both merges went to `dev`, which is what the dogfood set out to do.

### Open questions this run answers or leaves

- **OQ-1:** answered for both `sessionStart` and `subagentStart`. ETHOS is injected once per hook, with no doubling.
- **OQ-4 (`tier_map`):** still open. `auto` again; the `/model` list was not captured.
- **BR-17 chained commands:** a deny inside a `;` chain matched (the `rm -f` refusal). Allows inside chains still prompt, as on 2026-12-02.
- **`git -C`:** the live run met the probe's `git-c` `fail` twice, on `push --force-with-lease` and on `branch -D`. Both still prompted, because `git -C` has no allow on the line.

### `/wrapup` evidence source

`/wrapup` drafted the close-out and LESSON-936 from the run's own context. It read no harness transcript, as the profile declares (REQ-732 BR-5).

### Evidence kept

- REQ-735's `requirement.md` and its final `pipeline-state.json` are in [`dogfood-copilot-REQ-735/`](dogfood-copilot-REQ-735/), with the home directory written as `~`.
- The state file reads lane `lite` with phases 1 to 3 skipped, `completedPhases` 0 to 8, `completed: true` and `integrationBranch: dev`. That is after the Phase 7 retarget.

### Cleanup (2026-12-04, after the run)

- Copilot removed `.worktrees/REQ-735` and the local `feat/` and `chore/` branches itself. GitHub deleted the remote heads at merge.
- The untracked `/spec` copy of REQ-735's `requirement.md` was byte-identical to the one #1701 put on `dev`, and was removed.
- REQ-735's gitignored `pipeline-state.json` stays beside its merged spec, as it does for any shipped REQ.
- `.github/hooks/adlc.json` is removed from atelier-fashion. That checkout is back on `dev` at `7554b9aa`, and the `dogfood/copilot` branch, which had no commits of its own, is deleted.
- `~/.copilot/config.json` `trustedFolders` is `[]`. The folder trust was answered for the session only.
- REQ-733 and REQ-734 were burned by an aborted first attempt and by a run launched from the wrong repository. Their remote reservation refs stay, as `/spec` does for any id it allocated.

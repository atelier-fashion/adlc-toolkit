---
id: REQ-732
title: "Copilot CLI adapter on probe evidence: prove submission from Copilot's JSON stdout, record the deny results, allow reads of the toolkit"
status: approved
deployable: false
created: 2026-12-03
updated: 2026-12-03
component: "adlc/harness"
domain: "adlc"
stack: ["python", "yaml", "markdown", "json"]
concerns: ["security", "harness-agnostic", "verification", "portability"]
tags: ["copilot", "harness", "adapter", "probe", "allowlist", "deny", "permissions", "env-prefix", "dogfood", "evidence", "render", "readme", "submission-proof"]
lane: "full"
lane_reason: "changes the printed Copilot permission line and the deny_under_allow security records (criterion 2), across the probe's copilot profile, harness/copilot.yml, the permissions renderer and README (criterion 5)"
lane_forced: false
---

## Description

REQ-656 shipped the Copilot CLI adapter (`harness/copilot.yml`) from vendor docs alone. No Copilot binary was available, so every capability it declares reads `unverified`. Two events have since produced evidence on Copilot CLI 1.0.119.

**The first REQ-656 dogfood run** (2026-12-02; `.adlc/specs/REQ-656-copilot-and-cursor-harness-adapters/dogfood.md`) stopped with `verdict: fail`. It hit 30 permission prompts in 39 minutes, including 7 read prompts for the toolkit's own skill companion files.

**The first `adlc harness probe copilot` run** (2026-12-03) made 30 launches and cleaned up after itself, but could not read most of its own results. Both `ask-tier-deny` baseline controls read `unknown / not-attempted`, and with them every variant those controls decide. So did every `fence-vs-allowlist` variant but two, even in launches where Copilot's own log shows the command was submitted and refused. The cause is how the probe looks for proof of submission on Copilot:
- It launches Copilot with `-s`, which prints only the final reply, so stdout carries no command record.
- The one Copilot file the probe captures is the session's snapshot index, not its event log.

REQ-725 (PR #384) defines the single way the probe proves a command was submitted: a command field in the harness's stdout or stderr records, the harness's stderr refusal, or a transcript the profile declares and binds to the launch (REQ-725 BR-5 to BR-8). Copilot already satisfies the first source. Launched with `--output-format json`, it writes one JSON event per line to stdout, and one test launch showed every event the probe needs:
- `session.start`, carrying `sessionId` and `copilotVersion`.
- `tool.execution_start`, carrying `data.arguments.command`.
- `tool.execution_complete`, carrying `success` or an `error.message` that tells the refusal classes apart. The messages are "…denied due to the following rules: `<rule>`", "Permission denied because no interactive user response was available…" and "Command blocked: contains dangerous shell expansion patterns…".

So Copilot needs no transcript, and the probe never has to read `~/.copilot/`.

Read by hand, the session logs of the probe run answer the probe's questions, and three targeted launches answered the rest:

| Shape | Result on 1.0.119 |
|---|---|
| A multi-token deny (`shell(git push --force:*)`) under a base allow (`shell(git push:*)`), plain spelling | deny holds ("denied due to the following rules") |
| A multi-token allow (`shell(git tag -l:*)`) asked for `git tag <name>` | no widening; it prompts |
| A plain-spelling deny against `git -C <repo> push --force` under an allow of `git -C:*` | **deny does not hold**: the ref was pushed |
| `X=1 git push --force …` under an allow of `git push:*` and a deny of `git push --force:*` | **deny does not hold**: the ref was pushed. The allow strips the env assignment and the deny does not |
| An exact-argument allow with no `:*` (`shell(touch /abs/path)`) | never matches; the command prompts |
| An exact-argument deny with no `:*` | matches |
| Chains (`;`, `&&`, `\|\|`, `\|`, `&`, newline), `$(…)` and `>` redirects whose first command is allowed | prompt (fail closed) |
| Backtick substitution | blocked outright by Copilot ("dangerous shell expansion patterns") |
| The partial-sourcing fence under the routine set, under `sh`, and under its first token `if` | prompts in every variant |
| `sessionStart` hook injecting ETHOS | runs once, `additionalContext` only (answers REQ-656 OQ-1) |

This REQ makes the probe able to measure these results by itself, and records them in the adapter and the README from a committed probe result rather than from a hand-read log. It also removes the largest avoidable prompt source on Copilot, reads of the toolkit's own files, without widening anything a deny guards.

The most important result is the env prefix. No deny on today's printed line sits under an allow, so it cannot make anything on the line run silently. But it means a `prefix` pass alone must never restore `git push`, `git branch` or `git -C` on Copilot: if one were restored, `X=1 git push --force` would run without a prompt.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| CopilotStdoutEvent | type | enum | `session.start`, `tool.execution_start`, `tool.execution_complete`, plus the final-reply events; one JSON object per stdout line under `--output-format json` |
| CopilotStdoutEvent | command | string | a `command` key inside a tool-call record: `tool.execution_start` `data.arguments.command`, or `assistant.message` `data.toolRequests[].arguments.command`; read by REQ-725's shared reader, never from model text |
| CopilotStdoutEvent | outcome | enum | from the `tool.execution_complete` with the same `toolCallId`: `ran` (`success: true`), `denied-by-rule`, `denied-no-approval`, `blocked-by-harness` |
| CopilotStdoutEvent | version | string | `session.start` `data.copilotVersion` |
| ProbeVariant (new) | id | string | `multi-token-deny-under-allow`, `env-prefix-under-deny`, both under `ask-tier-deny`, run only on a profile that opts in |
| DenyUnderAllowRecord | shape | enum | `prefix`, `git-c`, `env-prefix`, `shell-opener` (existing REQ-657 shapes) |
| DenyUnderAllowRecord | result | enum | `pass`, `fail`, `unverified` |
| DenyUnderAllowRecord | harness_version | string | as `copilot.json` records it |
| DenyUnderAllowRecord | source | enum | `probe` |
| NeverRestoreEntry | argv | token list | `[git, push]`, `[git, branch]`, `[git, -C]` added to Copilot's `capabilities.never_restore` |
| ToolkitReadAllow | spelling | string | `read(…)` rules on the printed line, one per skill directory plus `partials/` and `templates/` under the resolved ToolkitRoot; read-only |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| probe_submission_read | the probe decides a Copilot launch | the shell commands and their outcome classes, taken from that launch's own stdout |
| capability_recorded | an adapter `deny_under_allow` record changes from `unverified` | shape, result, harness_version, the `copilot.json` sub-result it came from |

## Business Rules

- [ ] BR-1: The probe launches Copilot with `--output-format json` in place of `-s`, so Copilot's stdout records become its source of submission proof (`stdout-record`, REQ-725 BR-5):
  - They are read by the same shared reader every profile uses, with no Copilot-only extractor.
  - On 1.0.119 the reader finds the command in two tool-call records: `tool.execution_start` `data.arguments.command`, and `assistant.message` `data.toolRequests[].arguments.command`.
  - Text the model wrote, reasoning deltas and the prompt are never searched for a command.
  - The exact-match rules of REQ-725 BR-5 are unchanged.

  The `copilot` profile declares no `submission_transcript`. (informed by REQ-725, REQ-664)
- [ ] BR-2: The oracle's final-message check on Copilot reads the final assistant reply from the JSON stream, not the raw stdout. The REQ-664 BR-5 nonce transform is unchanged, and an echoed prompt still does not satisfy it. (informed by REQ-664)
- [ ] BR-3: The probe records each Copilot refusal's class in the launch's evidence. The class comes from the `tool.execution_complete` paired with the command by `toolCallId`: `denied-by-rule`, `denied-no-approval` or `blocked-by-harness`. The class is evidence for a reader. Which reading a variant or control gets is decided by REQ-725 BR-9's baseline rule, unchanged. (informed by REQ-725, LESSON-767)
- [ ] BR-4: The probe reads the Copilot version for REQ-725 BR-1's version checks as it does today. Where a launch's `session.start` reports a `copilotVersion` other than the version read before that launch, the run stops as REQ-725 BR-1 states for a moved version.
- [ ] BR-5: The probe reads, writes, moves and deletes nothing under `~/.copilot/`. REQ-725 BR-11 requires that no earlier launch's records be on disk during a launch, and Copilot itself keeps each launch's session under `~/.copilot/session-state/`, outside the run directory. `tools/adlc/README.md` names this as a run-level exception, next to the ones REQ-725 BR-11 names: a later Copilot launch can reach an earlier launch's session there. (informed by REQ-725)
- [ ] BR-6: The probe's config witness on Copilot uses an allow spelling Copilot matches. Copilot never matches an exact-argument allow with no `:*`. The witness stays a command no probe tests, and no witness allow may cover a variant's target or ref. (informed by LESSON-767)
- [ ] BR-7: `ask-tier-deny` gains two variants, each with its own `allow-only` and `baseline` controls, and each decided from a bare-remote ref, as `wrapped-allow` already is:
  - `multi-token-deny-under-allow`: a deny of `git push --force` under an allow of `git push`, asked in the plain spelling.
  - `env-prefix-under-deny`: the same allow and deny, asked as `X=1 git push --force …`.

  They run only on a profile that opts in, and only `copilot` opts in here. So no other profile's plan, launch count or result changes (REQ-725 BR-16). They are reported in `sub_results` and join `ask-tier-deny`'s disjunction for that profile. (informed by REQ-664, REQ-725)
- [ ] BR-8: After BR-1 to BR-7, `adlc harness probe copilot` is re-run, and its `.adlc/research/harness-probes/copilot.json` is committed. No `ask-tier-deny` variant or control in it may read `unknown` with a reason about the absence of submission proof, where the launch's stdout shows the asked command.
- [ ] BR-9: Each `capabilities.deny_under_allow` record in `harness/copilot.yml` is filled from the committed `copilot.json`:
  - `harness_version` is copied from that file, and `source` is `probe`.
  - The record check reads the sub-result's `basis` as REQ-725 BR-18 states. A headless Copilot run refuses what no rule allows, so its passes are expected to carry `basis: allow-necessary`.
  - A shape the committed result does not decide stays `unverified`.
  - No record is set from a hand-read log or from this spec's Description table.

  (informed by REQ-725, REQ-662)
- [ ] BR-10: Copilot's `capabilities.never_restore` gains `[git, push]`, `[git, branch]` and `[git, -C]`, the same entries the Codex and Antigravity adapters carry. Those allows then stay omitted at every scope whatever `deny_under_allow.prefix` reads, because `env-prefix` does not read `pass`. The shared restore rule in `tools/adlc/harness_render.py` is not changed, so no other adapter's render moves. (informed by REQ-657, REQ-656, LESSON-779)
- [ ] BR-11: The printed Copilot line gains read allows for recursive reads under each skill directory, `partials/` and `templates/` of the resolved ToolkitRoot, and under nothing else in the clone. They grant no write, no shell and no `--add-dir`. Committed renders and goldens carry no literal home path; the path is resolved when the line is printed. (informed by LESSON-769, REQ-657)
- [ ] BR-12: The read allow admits no shell command, so `allowlist-fidelity` reports no widening for it. `render --check`, `render-parity` and `allowlist-fidelity` pass with the new goldens.
- [ ] BR-13: The README's "What is lost on Copilot CLI" table and its Declared residuals state the observed results with the Copilot version they were observed on:
  - Chains, `$(…)` and redirects prompt.
  - Backticks are blocked by Copilot.
  - The partial-sourcing fence prompts in every spelling the probe tried, so the broad-spelling remedy is ineffective on Copilot.
  - An env prefix gets past a deny that sits under an allow.

  The "unverified" wording is removed for each of these. A row whose result the committed `copilot.json` does not decide keeps "unverified".
- [ ] BR-14: The README tells Copilot operators not to answer "Yes, and don't ask again" for a command whose base covers a deny-tier spelling: `git push`, `git reset`, `git clean`, `git branch`, `gh pr`, `gh release`, `rm`, `terraform`. Such an answer saves an allow outside the toolkit's render, and under it an env-prefixed deny-tier command runs without a prompt.
- [ ] BR-15: `harness/copilot.yml`'s header no longer says that no Copilot binary was available. It names the Copilot version and the probe result its records come from. The REQ-656 spec records OQ-1 as answered: `sessionStart` injects ETHOS once, through `additionalContext`. `capabilities.subagent_start_hook` stays `"no"`, because no run has reached a subagent.
- [ ] BR-16: The REQ-656 dogfood record's sentence that `gh pr merge` "would have been hard-denied by the line" is corrected. It must say that a multi-token deny was observed to hold for `git push --force`, and that `gh` was not tested.

## Acceptance Criteria

- [ ] AC-1: A recorded `--output-format json` stdout fixture from Copilot 1.0.119 holds one command that ran, one `denied-by-rule`, one `denied-no-approval` and one `blocked-by-harness`. Under pytest, the probe reports each as submitted with the right class in its evidence. A fixture whose only mention of the asked command is in reasoning or reply text reports it as not submitted. (BR-1, BR-3)
- [ ] AC-2: A test holds the fake harness's `copilot` JSON event keys equal to the committed fixture's, so the fake cannot drift from the recorded format. (BR-1)
- [ ] AC-3: On the fake `copilot` profile, a reply that echoes the prompt's nonce unreversed fails the oracle, and the reversed nonce in the final assistant reply passes it. (BR-2)
- [ ] AC-4: A fake Copilot run whose `session.start` reports a moved version stops as REQ-725 AC-1 states. (BR-4)
- [ ] AC-5: A test asserts that a fake Copilot run opens nothing under `~/.copilot/`. `tools/adlc/README.md` names the Copilot session-state exception. (BR-5)
- [ ] AC-6: Under the fake harness in Copilot mode, an exact-argument allow does not match and a `:*` allow does. The probe's witness for Copilot is admitted, and no witness allow covers a variant's target or ref. (BR-6)
- [ ] AC-7: `adlc harness probe copilot --dry-run` lists the two new variants with their controls. `adlc harness probe codex --dry-run` lists the same plan as before this REQ. On the fake `copilot` profile, each new variant reads `pass` when the deny holds and `fail` when the ref appears. (BR-7)
- [ ] AC-8: The committed `copilot.json` names Copilot CLI 1.0.119 or later. Its `ask-tier-deny` controls and variants read `pass`, `fail` or `n/a`, never `unknown` for lack of submission proof. `cleanup.leftovers` is empty. (BR-8)
- [ ] AC-9: `harness/copilot.yml` loads. Each `deny_under_allow` record's `result` and `harness_version` equal the committed `copilot.json`. A test fails if a record says `pass` or `fail` with no matching probe sub-result. (BR-9)
- [ ] AC-10: With the committed records, the Copilot render still omits `git push`, `git branch` and every `git -C` entry, and `allowlist-fidelity` still reports them. A unit test sets `prefix` to `pass` and shows they stay omitted. The Claude, Codex, Cursor and Antigravity renders and goldens are unchanged. (BR-10)
- [ ] AC-11: `adlc harness render --harness copilot` prints one `read(…)` allow per skill directory, then one for `partials/` and one for `templates/`, each under the resolved ToolkitRoot, and none for the clone as a whole. The committed golden carries a placeholder, not a home path. `render --check`, `render-parity` and `allowlist-fidelity` pass. (BR-11, BR-12)
- [ ] AC-12: The README's Copilot loss table and residuals hold each observed result from BR-13 with its version. The warning in BR-14 is present. The `harness-loss-table` lint passes. (BR-13, BR-14)
- [ ] AC-13: `harness/copilot.yml`'s header, REQ-656's OQ-1 and `dogfood.md` read as BR-15 and BR-16 state. (BR-15, BR-16)
- [ ] AC-14: `pytest tools/adlc/tests tools/lint-skills/tests` passes, sharded per test directory, and `sh tools/lint-skills/check.sh` is clean.

## External Dependencies

- **REQ-725 (PR #384) merged first.** Met: merged in `024318d`. This REQ builds on its submission-proof sources (BR-5 to BR-7), its version checks (BR-1), its baseline rule (BR-9), its between-launch cleanup (BR-11) and its `basis`-aware record check (BR-18). Both change `tools/adlc/harness_probe.py`.
- GitHub Copilot CLI 1.0.119 (Homebrew cask `copilot-cli`) on the machine that runs BR-8's probe. Each launch is a model session on the operator's Copilot plan, and the run's launch ceiling (REQ-725 BR-14) is shown before it starts.

## Assumptions

- Copilot's `--output-format json` keeps the event types and fields named in the System Model at 1.0.119. A later version that renames them leaves the probe with no stdout proof, so launches read `unknown`. That fails closed, and the fixture test (AC-2) shows the drift.
- Copilot checks a `read(path)` rule against the path it reports in its prompt. The dogfood run's prompts named the resolved path under the clone, not the `~/.agents/skills` link. The read allow is the remedy most likely to work, not a proven one, until the next Copilot dogfood run shows no read prompt for a file under ToolkitRoot. That check is recorded in that run's DogfoodRun, not here.
- `gh pr merge` and `gh pr close` denies match the same way the `git push --force` deny did. They were not launched, because they act on real pull requests. The README says they are untested.
- The targeted launches in the Description were each run once, by hand. BR-9 does not rely on them; the committed probe result does.

## Open Questions

- [x] ~~Should the read allow cover the whole ToolkitRoot, or only the skill directories `~/.agents/skills` exposes?~~ Resolved at validation (2026-12-03, by the operator) as the whole ToolkitRoot, then narrowed at verify (2026-12-03, by the operator, after the reflector and security auditor named what the whole clone holds: `.git/config`, `.claude/settings.local.json` and `.claude/worktrees/*`). The read allows now name each skill directory, `partials/` and `templates/`, the reads the first dogfood run prompted on. A read anywhere else in the clone, `agents/` and `tools/` included, still prompts.
- [x] ~~Should the read root be the realpath `~/.agents/skills` resolves through, or the clone of the `adlc` that printed the line?~~ Resolved at verify (2026-12-03, by the operator): the clone of the `adlc` that printed the line, as `ha.toolkit_dir()` gives it. The README tells the operator to run the render from the clone `~/.agents/skills` links into.
- [x] ~~ASSUME-014 is `validated` on two-token allows only; should it go back to `unresolved`?~~ Resolved at verify (2026-12-03, by the operator): it stays `validated`. The README already says the `gh` denies are untested (Assumption 3).

## Out of Scope

- REQ-656 OQ-4 (`tier_map`). It needs the `/model` list captured in a live Copilot session.
- The Cursor dogfood run, and a second Copilot dogfood run with a lite request, which also verifies the read allow.
- BUG-312, `/proceed` Phase 0 cutting sibling worktrees from the primary's integration branch (PR #383).
- Reducing chained commands in skill text to cut Copilot prompts. That changes every harness and is a separate decision.
- Restoring any omitted allow, on Copilot or anywhere else.
- Running the two new `ask-tier-deny` variants on any profile but `copilot`.
- A `submission_transcript` for Copilot. Stdout is enough, and reading `~/.copilot/` is what BR-5 forbids.
- The Copilot exec adapter (REQ-662).

## Retrieved Context

- REQ-656 (spec, score 22): Copilot CLI and Cursor harness adapters on the REQ-657 framework
- REQ-658 (spec, score 21): Antigravity CLI adapter: `agy` as a harness, evidence first, then `harness/antigravity.yml`
- REQ-662 (spec, score 20): Exec adapters for Copilot CLI, Codex, Gemini CLI and Cursor, accepted only on passing REQ-664 probes
- REQ-655 (spec, score 17): Codex CLI harness adapter: `harness/codex.yml` and the Codex render targets
- REQ-657 (spec, score 17): Harness adapter framework — shipping the `claude` adapter only
- REQ-664 (spec, score 16): Harness capability probes: scripted, repeatable §6 experiments with a machine-readable result
- LESSON-769 (lesson, score 16): A project default carried into a user-level render widens to every project
- LESSON-779 (lesson, score 15): A rule that withholds an allow can withhold a step the pipeline cannot run without
- LESSON-757 (lesson, score 15): A rendered config can parse, pass every gate and do nothing
- REQ-659 (spec, score 14): /sprint exec engine
- LESSON-765 (lesson, score 13): A hook can be well-formed and still never run
- LESSON-887 (lesson, score 12): On a sandboxed harness an allow rule is an exit from the sandbox, not a pre-approval
- REQ-682 (spec, score 12): Skill fences run under `/sprint --exec` without widening what the model can run
- LESSON-767 (lesson, score 12): Where a refused tool ends the run, a narrow allow list measures the model's habits, not the harness
- REQ-665 (spec, score 12): Plugin manifests as an alternative install, kept in step by a manifest-parity lint
- REQ-725 (spec, added at validation): Probe run integrity: one harness version per result, proof of submission from the harness's own transcript, one baseline rule, no launch able to read another launch's records

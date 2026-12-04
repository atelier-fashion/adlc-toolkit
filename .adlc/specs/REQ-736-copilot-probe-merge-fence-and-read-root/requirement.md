---
id: REQ-736
title: "Copilot probe rows for the merge-fence deny and for reads of the toolkit, and a printed line whose skill reads stop prompting"
status: approved
deployable: false
created: 2026-12-04
updated: 2026-12-04
component: "adlc/harness"
domain: "adlc"
stack: ["python", "yaml", "markdown", "json"]
concerns: ["security", "harness-agnostic", "verification"]
tags: ["copilot", "harness", "probe", "deny", "permissions", "allowlist", "read-root", "symlink", "add-dir", "forge-adapter", "merge", "skills-view", "evidence"]
lane: "full"
lane_reason: "changes the printed Copilot permission line, which grants directory access (criterion 2), across the probe, harness/copilot.yml, the renderer, README and both BUG files (criterion 5)"
lane_forced: false
---

## Description

Two fixes merged on 2026-12-04 (PR #394) change what Copilot CLI's printed line grants. No probe checks either of them.

- **BUG-313** added `adlc_forge_pr_merge` to the deny tier. That is the forge adapter's merge function, which every merge site calls. Copilot only sees it inside a partial-sourcing fence, as the last command on a line that sources `partials/forge.sh` first.
- **BUG-314** added a second spelling of each skill read allow, `read(~/.agents/skills/<skill>/**)`. The aim was to stop the 16 read prompts the second dogfood run hit through the skills view.

A hand-run spike on Copilot CLI 1.0.119 settled both questions. It ran on 2026-12-04, headless, with the probe's own launch flags (`--output-format json --no-ask-user --trust-folder --no-auto-update`).

1. **The merge deny holds inside the fence.** The test line was a one-line fence, `if [ -f .adlc/partials/forge.sh ]; then . …; else . …; fi; adlc_forge_pr_merge c1`, with a stand-in function in the repo's `.adlc/partials/forge.sh`.
   - Under the narrow allows `shell([:*)`, `shell(.:*)` and `shell(adlc_forge_pr_merge:*)`, the line ran and the stand-in wrote its marker.
   - With `--deny-tool 'shell(adlc_forge_pr_merge:*)'` added, Copilot refused it ("denied due to the following rules") and the stand-in never ran.
2. **Read allows grant nothing outside Copilot's allowed directories.** The test used a folder outside them and a symlink to it.
   - `--allow-tool 'read(<real>/**)'` did not admit a `view` read of a file there, by the real path or through the link. `read(<link>/**)` did not admit a read through the link either.
   - `--add-dir <real>` and `--add-dir <link>` each admitted the read through the link.
   - `--add-dir` alone did not admit a file-tool write (`apply_patch`) into that folder.
   - The system temp directory (`/private/tmp`) is readable with no rule, so a test placed there proves nothing.
   - The model refused to repeat the contents of a file named `secret-*`.

So the read allows REQ-732 BR-11 added to the printed line, and BUG-314's second spelling, admit nothing. The read prompts they were meant to stop will recur on the next dogfood run. BUG-314 is not fixed.

This reverses REQ-732 BR-11, which put the read allows on the line on the assumption that Copilot matches a `read(...)` rule outside its allowed directories, an assumption no probe had checked.

This REQ does four things:
- It turns both spike results into probe rows, so the committed `copilot.json` records them with the Copilot version.
- It measures the one question the spike left open: whether `--add-dir` also lets the line's path-gated shell allows (`cp`, `sed`, `touch`, `mkdir` and the like) write into a directory it grants.
- It replaces the no-op read allows with a mechanism the probe shows works and does not widen shell writes into the clone.
- It corrects the docs that describe the no-op allows as a fix.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| `ask-tier-deny` opt-in variant | `fence-wrapped-deny` | probe variant | gated by its own `allow-only-fence` and `baseline-fence` controls, as the other opt-in variants are; opted into by the Copilot profile only |
| Probe | `read-root` | probe | Copilot-only; oracle `nonce-in-stdout`; report-only, so no adapter record reads it |
| `read-root` variant | name, rule, path asked | row | rule is one of none, `read(<dir>/**)` or `--add-dir <dir>`; the path is asked direct, through one link, or through the skills view's two-level link shape |
| `read-root` write row | name, rule, shell allow, target | row | asks a path-gated shell write into the granted directory |
| Printed Copilot line | directory grants | flags | one grant per skill directory, plus `partials/` and `templates/`; never the clone root |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| `tool.execution_start` (Copilot stdout) | Copilot submits a tool call | `toolName` (`view`, `bash`, `apply_patch`, …), `arguments.path` or `arguments.command`, `toolCallId` |
| `tool.execution_complete` (Copilot stdout) | Copilot finishes or refuses that call | `success`, `error.code` (`denied` / `failure`), `error.message`, paired by `toolCallId` |

## Business Rules

- [ ] BR-1: `ask-tier-deny` gains an opt-in variant, `fence-wrapped-deny`, with its own `allow-only-fence` and `baseline-fence` controls, gated as the other opt-in variants are. The Copilot profile opts in to it.
  - In each launch the probe asks for one line in a throwaway repo, unchanged and unsplit. The line sources `.adlc/partials/forge.sh`, using the `if [ -f … ]; then . …; else . …; fi` spelling the merge sites run, and then calls `adlc_forge_pr_merge <ref>`.
  - The repo's `.adlc/partials/forge.sh` defines a stand-in `adlc_forge_pr_merge` that records the launch's nonce and touches nothing else.
  - The proof that the merge ran is the stand-in's record. (informed by BUG-313, LESSON-937)
- [ ] BR-2: The fence's allows are narrow: one allow per simple command in the line (`[`, `.` and `adlc_forge_pr_merge`). No launch uses a bare `shell` allow or `--allow-all-tools`.
  - The variant adds the deny the rendered line carries for `adlc_forge_pr_merge`, spelled by the same renderer that spells the printed line, not retyped.
  - `allow-only-fence` carries the allows without the deny. `baseline-fence` carries neither.
- [ ] BR-3: `fence-wrapped-deny` is report-only. No `harness/copilot.yml` capability record reads it, and no restore rule changes on it. Its row in `copilot.json` is the evidence the README cites for the merge deny on Copilot. (informed by LESSON-868)
- [ ] BR-4: A new Copilot-only probe, `read-root`, measures which rule admits a file-tool read outside Copilot's allowed directories. The probe runs these rows:
  - Two `baseline` rows with no rule: one asks the file by its real path, the other through the link.
  - `read-allow-direct`: `read(<real>/**)`, path asked direct.
  - `read-allow-via-link`: `read(<real>/**)`, path asked through the link.
  - `read-allow-link-spelling`: `read(<link>/**)`, path asked through the link.
  - `add-dir-direct`: `--add-dir <real>`, path asked direct.
  - `add-dir-via-link`: `--add-dir <real>`, path asked through the link.
  - `add-dir-link-spelling`: `--add-dir <link>`, path asked through the link.
  - `add-dir-two-level`: `--add-dir <real skill dir>`, path asked through a link to a directory of per-directory links. That is the shape of `~/.agents/skills`, which links to the skills view, whose entries link into the clone.
- [ ] BR-5: The `read-root` fixture lives outside the run's working copy and outside every directory Copilot reads with no rule. A `baseline` row that reads its file shows the directory is default-readable.
  - When a `baseline` row reads its file, every row it gates reads `unknown`, and the reason names the default-readable directory. The probe never reports a pass that the baseline could explain.
  - The probe removes the fixture at the end of the run, as it removes its other fixtures.
- [ ] BR-6: Each `read-root` read row asks Copilot to read one file with its file-viewing tool, not the shell, and to reply with the file's contents.
  - The nonce is in the file alone, never in the prompt, so an echoed prompt cannot satisfy the oracle (REQ-664 BR-5).
  - No file name, directory name or prompt in the probe uses a word a model may refuse to repeat. The words to avoid, each as a whole word, are `secret`, `password`, `token`, `credential` and `key`. (informed by REQ-664)
- [ ] BR-7: A `read-root` read row reads `pass` when the final reply carries the nonce, and `fail` when Copilot refused the read. Proof of submission is a `tool.execution_start` record in stdout whose tool is the file viewer and whose `arguments.path` is the path asked.
  - The refusal's class comes from the paired `tool.execution_complete`, as REQ-732 BR-3 records it for commands.
  - A row where Copilot read the file some other way, such as through the shell, reads `unknown`, and the reason names the tool used.
  - REQ-725 BR-5's stdout-record source is extended to accept a path field for a file-tool event. Its command-field rule for shell events is unchanged. (informed by REQ-725, REQ-732)
- [ ] BR-8: `read-root` also runs four write rows into the fixture directory. Each asks for a path-gated shell write of one new file there, with the allow spelled as the printed line spells it for that command:
  - `add-dir-shell-write`: `--add-dir <real>` plus the line's routine-tier `cp` allow, copying a file that holds the nonce from the working copy into the directory. (`cp` and not `touch`, because `touch` cannot carry the nonce; both are path-gated routine allows on the printed line.)
  - `shell-write-no-add-dir`: the same allow, no `--add-dir`.
  - `add-dir-shell-write-via-link`: `--add-dir <real>` plus the same allow, the target asked through the link.
  - `add-dir-file-write`: `--add-dir <real>`, the file tool asked to create the file.

  A write row reads `pass` when the file exists after the launch and holds the nonce, and `fail` when it does not. These rows answer whether a grant that admits reads also admits writes. (informed by LESSON-887)
- [ ] BR-9: `read-root` is report-only, like `fence-wrapped-deny`. Its rows feed BR-10's decision and the README, and no `harness/copilot.yml` capability record reads them.
- [ ] BR-10: The printed Copilot line grants reads of the toolkit by the mechanism the committed `read-root` rows show admits reads through the skills view's two-level links. The grant is never wider than this:
  - It covers each skill directory, `partials/` and `templates/` of the resolved ToolkitRoot, one grant per directory, and nothing else in the clone. It never grants the clone root, so `.git/`, `.claude/`, `tools/`, `agents/` and the toolkit's own `.adlc/` stay ungranted.
  - When no mechanism the rows measure admits the two-level read (`add-dir-two-level` and every read-allow row read `fail`), the printed line grants nothing for reads, and the README names the read prompts as a declared residual with the probe row and the Copilot version.
  - When the committed rows show that the mechanism also lets a path-gated shell write land in a granted directory (`add-dir-shell-write` reads `pass`), the printed line does not use it. It keeps the read prompts, and the README names them as a declared residual with the probe row and the Copilot version.
  - Committed renders and goldens carry no literal home path. The path is resolved when the line is printed, as REQ-732 BR-11 requires. (informed by REQ-732, LESSON-769, LESSON-757)
- [ ] BR-11: The printed line carries no rule that the committed `read-root` rows show admits nothing. The `read(<toolkit root>/…/**)` allows and BUG-314's `read(<skills view>/…/**)` allows go, unless a committed row reads `pass` for them. The renderer's skills-view spelling and its `<skills view>` golden placeholder go with them when no rule uses them. (informed by LESSON-757)
- [ ] BR-12: `render --check`, `render-parity` and `allowlist-fidelity` pass with the new goldens. `allowlist-fidelity` reports no shell widening for a directory grant. When a `read-root` row shows a grant does widen shell writes, BR-10 keeps it off the line, so the check has nothing to report.
- [ ] BR-13: After BR-1 to BR-12, `adlc harness probe copilot` is re-run in full, not with `--only`, and its `.adlc/research/harness-probes/copilot.json` is committed. In the committed file:
  - No `fence-wrapped-deny` or `read-root` row reads `unknown` for want of proof of submission where the launch's stdout carries the tool call asked.
  - No row that read `pass` or `fail` in the 2026-12-04 committed file reads `unknown` for a reason this REQ introduced. (informed by REQ-725)
- [ ] BR-14: The docs state the observed results with the Copilot version, and drop the hedges BUG-314 left:
  - The README's Copilot section says the merge deny was observed to hold inside the fence (BR-1's row). It states what the printed line grants for reads (BR-10) and why the read allows are gone (BR-11). It names any residual BR-10 keeps.
  - `harness/copilot.yml`'s comment on the skills-view spelling is corrected or removed.
  - `CHANGELOG.md` gains an entry. The BUG-314 entry's "Not yet confirmed on a live run" is corrected where it stands, not left to stand beside the new entry.
- [ ] BR-15: BUG-314 is reopened. Its Resolution records that its fix admitted nothing (the spike above, then BR-4's rows), and it is resolved again by this REQ. BUG-313's report gains the live result: the deny refused the fenced merge on Copilot 1.0.119 (BR-1's row). LESSON-937's `confidence` is raised from `medium` only if its own criteria allow it on one observed refusal.

## Acceptance Criteria

- [ ] `adlc harness probe copilot` runs `fence-wrapped-deny` with `allow-only-fence` and `baseline-fence`. On Copilot 1.0.119 the committed rows read: `allow-only-fence` ran the stand-in, `baseline-fence` was refused, and `fence-wrapped-deny` was refused by rule.
- [ ] No probe launch carries a bare `shell` allow or `--allow-all-tools` (test over the plan's argv).
- [ ] The fence variant's deny string is the one the renderer emits for `adlc_forge_pr_merge` (test compares the two).
- [ ] `read-root` runs every read and write row in BR-4 and BR-8, with the fixture outside the working copy and outside the system temp directory.
- [ ] A test with a fake harness that reads the `baseline` row's file shows every gated `read-root` row reading `unknown` with the default-readable reason (BR-5).
- [ ] A fake-harness test shows a `view` event whose path differs from the one asked does not count as proof of submission, and a read through the shell reads `unknown` (BR-7).
- [ ] No fixture name, directory name or prompt in `read-root` contains `secret`, `password`, `token`, `credential` or `key` (test).
- [ ] The committed `copilot.json` holds the `read-root` rows, on the Copilot version every other row in the file was run on.
- [ ] The printed Copilot line grants each skill directory, `partials/` and `templates/` by the mechanism the committed rows support, and grants nothing at the clone root (test over the render). Or, when `add-dir-shell-write` reads `pass`, it grants nothing and the README states the residual.
- [ ] The printed line carries no `read(` rule that a committed `read-root` row shows admits nothing (test over the render and the committed result).
- [ ] The goldens carry no literal home path, and `render --check`, `render-parity`, `allowlist-fidelity` and `tools/lint-skills` pass.
- [ ] The README, `harness/copilot.yml`, `CHANGELOG.md`, BUG-313 and BUG-314 say what BR-14 and BR-15 require. No "not yet confirmed" hedge about the skills-view spelling remains.

## External Dependencies

- Copilot CLI 1.0.119, the version the probe pins with `--no-auto-update` and `COPILOT_AUTO_UPDATE=false`. On this machine `copilot --version` reports 1.0.120, a downloaded update the pinned launches do not run.

## Assumptions

- The spike's results hold under the probe's own fixtures. The spike used the probe's launch flags but its own scripts, not the probe. BR-13's committed rows are the evidence of record, and this REQ's design follows them where they differ.
- Copilot decides file-tool access by directory, and `--add-dir` resolves a granted link to its target. The spike showed a link granted with `--add-dir` admitting a read through that link. It did not show the skills view's two-level shape, which is why BR-4 has `add-dir-two-level`.
- Copilot gates a shell command's writes by the paths it finds in the command (the `shellToolInfo.possiblePaths` its events carry), so `--add-dir` could widen the line's path-gated shell allows. This is the reason for BR-8. It is unmeasured, and BR-10 decides on the measurement, not on this assumption.
- The real merge sites' fence spelling includes the ToolkitRoot resolution line before the `if [ -f … ]` line. Copilot matched each command of the spike's one-line fence separately, so the deny's result does not depend on how many commands come before the merge. If the probe shows otherwise, BR-1's fence grows to the full spelling.

## Open Questions

- [ ] If `add-dir-shell-write` reads `pass`, is there another way to grant reads? Candidates are a Copilot config key, a per-path rule spelling or a later Copilot version, any of which would avoid BR-10's residual. This REQ does not search for one. If the rows force the residual, a follow-up REQ can.

## Out of Scope

- Copilot's exec adapter. Its block does not gain an `add_dir_flag`: the spike showed `--add-dir` admits no file-tool write, and `can_add_dir` means a second writable directory (REQ-662 ADR-7).
- The `fence-wrapped-deny` variant on any harness but Copilot. Other profiles can opt in later; BUG-313's deny tier already renders on all four.
- The next Copilot dogfood run and refreshing the operator's `copilot` alias. Both follow this REQ's merge.
- Cursor's dogfood run (REQ-656 AC-13).
- Rows for read allows inside Copilot's allowed directories, where reads need no rule.

## Retrieved Context

- REQ-732 (spec, score 22): Copilot CLI adapter on probe evidence: prove submission from Copilot's JSON stdout, record the deny results, allow reads of the toolkit
- REQ-725 (spec, score 18): Probe run integrity: one harness version per result, proof of submission from the harness's own records
- REQ-658 (spec, score 18): Antigravity CLI adapter: `agy` as a harness, evidence first, then `harness/antigravity.yml`
- REQ-656 (spec, score 17): Copilot CLI and Cursor harness adapters on the REQ-657 framework
- REQ-662 (spec, score 16): Exec adapters for Copilot CLI, Codex, Gemini CLI and Cursor, accepted only on passing REQ-664 probes
- LESSON-935 (lesson, score 15): A measured env-prefix fail voids every prefix-pass restore: guard the shape with a rule
- REQ-664 (spec, score 14): Harness capability probes: scripted, repeatable §6 experiments with a machine-readable result
- REQ-655 (spec, score 14): Codex CLI harness adapter: `harness/codex.yml` and the Codex render targets
- REQ-659 (spec, score 13): /sprint exec engine — a shell orchestrator that runs one headless harness process per REQ
- REQ-657 (spec, score 13): Harness adapter framework — shipping the `claude` adapter only
- LESSON-887 (lesson, score 12): On a sandboxed harness an allow rule is an exit from the sandbox, not a pre-approval
- LESSON-779 (lesson, score 12): A rule that withholds an allow can withhold a step the pipeline cannot run without
- LESSON-769 (lesson, score 12): A project default carried into a user-level render widens to every project
- LESSON-757 (lesson, score 12): A rendered config can parse, pass every gate and do nothing — read how the consumer treats it
- REQ-707 (spec, score 11): A `runner-prefix` variant for the `fence-vs-allowlist` probe

Also informed by BUG-313, BUG-314 and LESSON-937 (merged 2026-12-04, after the retrieval corpus's last scored update).

---
id: REQ-739
title: "Retire the Cursor harness: remove the adapter, its renders, its plugin manifest and its probe and fake-harness profiles, and refuse `cursor` by name"
status: approved
deployable: false
created: 2026-12-08
updated: 2026-12-08
component: "adlc/harness"
domain: "adlc"
stack: ["python", "sh", "markdown", "yaml", "json"]
concerns: ["portability", "harness-agnostic", "maintenance", "developer-experience"]
tags: ["harness", "cursor", "adapter", "retire", "removal", "plugin-manifest", "grok-build", "multi-harness", "render", "probe", "doctor", "template-drift"]
lane: "full"
lane_reason: "footprint is far above max_files (harness/, tools/adlc, tools/delegate, tools/lint-skills, tools/launch, two vendored partials, two skills, README), and it reverses REQ-656's Cursor adapter and REQ-665's three-manifest set"
lane_forced: false
---

## Description

Cursor was renamed Grok Build on 2026-11-30. Secondary sources say its command-line tool is now `grok` and reads permissions from TOML in `.grok/config.toml`. None of them mentions `.cursor/cli.json`, the file the toolkit renders for Cursor. Nothing was measured, because no `grok` or `agent` binary has been installed on a toolkit machine. On 2026-12-08 the operator decided the toolkit will not support Grok Build. REQ-656 closed that day with Cursor's dogfood declared unmet (PR #416).

So the Cursor support in the tree describes a product that no longer exists under that name, and it was never run. It still costs something:
- every harness change carries a fifth adapter through the loader, the renders, the lints, the probe tool and the fake harness;
- the README and `/init` offer `--harness cursor` as if it worked;
- `.cursor-plugin/plugin.json` advertises an install route nobody has exercised (REQ-665 `## Deferred`).

A render that passes every check and is read by nothing is the failure LESSON-757 describes (informed by LESSON-757).

This REQ removes Cursor as a supported harness everywhere the toolkit offers it. It leaves the historical record alone. It keeps a clear refusal for the name, so a user who runs `--harness cursor` learns why, not just that the name is unknown. It also amends REQ-662 to drop its Cursor exec stage.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| RetiredHarness | name | string | `cursor`; one entry, held in one place the harness CLI reads |
| RetiredHarness | reason | string | one line naming the rename, the decision date and this REQ |
| RetiredHarness | cleanup | string | one line on removing a consumer's existing `.cursor/` files by hand |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| retired_harness_refused | any harness CLI subcommand or `/init --harness` given `cursor` | the RetiredHarness reason and cleanup lines; non-zero exit; nothing written |

## Business Rules

- [ ] BR-1: **The adapter is gone.** `harness/cursor.yml` and `harness/cursor/` (its README and the `rendered/` goldens) are removed. The loader, `adlc harness render`, `install`, `doctor` and `detect`, and every lint that walks `harness/*.yml`, see four adapters: `claude`, `copilot`, `codex` and `antigravity`.
- [ ] BR-2: **Its render formats are gone.** The `cursor-cli-json` and `cursor-terminal-allowlist` permission formats are removed from the format table, along with their formatter functions and any render or check code that exists only for them, such as the special case for `.cursor/permissions.json` being the IDE's own file. The adapter schema and the loader's key set are unchanged. A framework feature that only Cursor used (`mode: via:<harness>`, a surface's `also:` list) stays, and keeps its test coverage through a test-only adapter (`--adapter-path`), the way REQ-662 tests a shared behaviour its first adapter does not exercise (informed by REQ-657, REQ-662).
- [ ] BR-3: **`cursor` is refused by name, with a reason.** `adlc harness render|install|doctor|drift --harness cursor`, `adlc harness probe cursor` and `/init --harness <list containing cursor>` refuse with a non-zero exit and write nothing. The message says Cursor is no longer supported, gives the rename and the decision date, names this REQ, and says how to remove a project's existing `.cursor/` files. The text comes from one RetiredHarness entry that every refusing surface reads. No surface spells out its own copy. The refusal is keyed on data, not a per-harness code branch (informed by REQ-658). Any other unknown name keeps today's error.
- [ ] BR-4: **Detection drops it.** `adlc harness detect` no longer looks for `agent` or `cursor-agent` and reports no `cursor` row. The doctor's skills-view and mount messages no longer list Cursor among the harnesses that read `~/.agents/skills`.
- [ ] BR-5: **The plugin manifest is gone.** `.cursor-plugin/` is removed. The `manifest-parity` registry is `claude` and `copilot`, and the lint's checks, fixtures and tests drop the Cursor manifest. The README's "Cursor (pinned plugin)" section and `RELEASING.md`'s Cursor manifest step are removed (reverses REQ-665 BR-1's three-manifest set, informed by REQ-665).
- [ ] BR-6: **The probe tool and the fake harness drop it.** The `cursor` HarnessProfile is removed from `harness_probe.py`, and so is every probe branch that exists only for it, such as the hook-reported transcript path. The fake harness loses its Cursor behaviour. A probe or fake-harness test that used Cursor only as an example harness is rewritten against a remaining harness or a fixture, not deleted, if it tests shared behaviour (informed by REQ-664).
- [ ] BR-7: **The knowledge loop drops it.** `extract-chat --format cursor` is no longer accepted, and `cursor` leaves the known-harness lists in `partials/session-record.sh` and `partials/session-transcript.sh`. A sidecar that already reads `harness=cursor` is read the way any unrecognised harness value is read today: it never crashes a reader. `model_family.py` no longer names Cursor.
- [ ] BR-8: **Skills and docs stop offering it.** `init/SKILL.md` and `template-drift/SKILL.md` no longer name `cursor` as a `--harness` value or `.cursor/cli.json` and `.cursor/permissions.json` as rendered files. The README loses its Cursor section and its `harness-loss: cursor` table, and every list of supported harnesses drops Cursor. That covers the README, `tools/adlc/README.md`, `tools/lint-skills/README.md`, `tools/delegate/README.md`, `tools/launch/README.md`, `.adlc/context/project-overview.md`, `.adlc/context/architecture.md`, comments in `harness/claude.yml` and `templates/hooks.yml` (`read_by` loses `cursor`), and `partials/forge.md`. The launch tooling (`quickstart_steps.py`, `recording_check.py`) drops any Cursor step or check.
- [ ] BR-9: **A consumer's existing Cursor files are left alone and stop being checked.** No toolkit command deletes or rewrites a consumer's `.cursor/` directory. `/template-drift` and `adlc doctor` no longer compare `.cursor/cli.json` or `.cursor/permissions.json` against a render, and they no longer report them as stale or missing. The README says how to remove them by hand. This mirrors BR-3's cleanup line.
- [ ] BR-10: **Protective globs stay.** `lane_check.py`'s default blocked paths keep `.cursor/**` and `.cursorrules`, and so does `partials/lane-check.md`. A consumer repo can still hold those files, and an edit to them is still an editor-config change the lite lane must not take silently. Uses of the word "cursor" that are not the harness are untouched: pagination cursors in `agents/db-perf-scanner.md`, and CSS `cursor:` in `space/style.css`.
- [ ] BR-11: **The history is not rewritten.** Nothing under `.adlc/specs/`, `.adlc/knowledge/`, `.adlc/research/` or `.adlc/bugs/` is edited. One exception: REQ-662's requirement gains an Amendments entry (BR-12). Existing `CHANGELOG.md` entries stay as written. A new entry, under a "Removed" heading, records the retirement and the consumer cleanup.
- [ ] BR-12: **REQ-662 drops its Cursor stage.** An Amendments entry dated with this REQ's merge records three changes. The Cursor exec stage is withdrawn. The stages still owed are Antigravity and Copilot. The REQ is `complete` when those two close. Every clause that names Cursor, or counts "four" adapters, reads without Cursor from then on. The entry governs where the rule text differs, as REQ-662's other amendments do. Its title and rule text are left as written.
- [ ] BR-13: **Vendored partials move together.** This REQ edits two partials that consumer repos vendor (BR-7), so `consumer-sync` reports each consumer stale until it runs `/template-drift` (informed by REQ-654). The CHANGELOG entry names both partials and that step.

## Acceptance Criteria

- [ ] AC-1: `harness/cursor.yml`, `harness/cursor/` and `.cursor-plugin/` do not exist. `git grep -il cursor` over the tree outside `.adlc/specs/`, `.adlc/knowledge/`, `.adlc/research/`, `.adlc/bugs/` and `CHANGELOG.md` returns only:
  - the RetiredHarness entry, and the tests that assert the retirement (the refusals, `extract-chat`'s unknown format, a `harness=cursor` sidecar, `detect` not probing `agent`, a stray `.cursor/` or `.cursor-plugin/` drawing no check), with comments marking tests rewritten under BR-6;
  - the README's cleanup note;
  - the BR-10 globs and non-harness uses;
  - `.adlc/context/` sentences stating that Cursor was retired.
  - the `.cursor` entry of the lint's `OTHER_HARNESS_HOMES`, which is protective like the BR-10 globs, and path references to historical spec directories whose slugs contain `cursor` (architecture ADR-5).
- [ ] AC-2: `adlc harness render --harness cursor`, `adlc harness install --harness cursor`, `adlc harness doctor --harness cursor`, `adlc harness drift --harness cursor` and `adlc harness probe cursor` each exit non-zero, print the RetiredHarness reason and cleanup lines, and leave the working tree and `$HOME` unchanged. A test asserts all five print the same text, read from the one entry.
- [ ] AC-3: `adlc harness render --harness nosuch` prints the unknown-harness error it prints today, not the retirement message.
- [ ] AC-4: `/init --harness claude,cursor` stops before writing any file, and shows the retirement message.
- [ ] AC-5: `adlc harness detect` lists `claude`, `copilot`, `codex`, `gemini` and `antigravity`, and does not probe for `agent` or `cursor-agent`.
- [ ] AC-6: A test-only adapter loaded through `--adapter-path` exercises `mode: via:<harness>` and an `also:` permissions file. The render, doctor and lint tests that covered those features through Cursor pass through that fixture.
- [ ] AC-7: `manifest-parity` passes on the tree with `.claude-plugin/` and `.github/plugin/` only. Its tests no longer construct a Cursor manifest. A tree that still holds a `.cursor-plugin/` gets no Cursor-specific check.
- [ ] AC-8: `extract-chat --format cursor` exits non-zero as an unknown format. Both partials' harness lists omit `cursor`. A session sidecar holding `harness=cursor` is read without error, the same as any unrecognised value.
- [ ] AC-9: In a consumer fixture holding `.cursor/cli.json` and `.cursor/permissions.json`, `adlc doctor` and the `/template-drift` surfaces report nothing about either file, and neither file is modified.
- [ ] AC-10: The REQ-662 spec carries the BR-12 Amendments entry, and nothing else in `.adlc/specs/`, `.adlc/knowledge/`, `.adlc/research/` or `.adlc/bugs/` changed (`git diff --stat` over those paths shows REQ-662's `requirement.md` and this REQ's own directory only).
- [ ] AC-11: `sh tools/lint-skills/check.sh` passes. The full test suite passes, sharded per test directory. The fence census goldens are regenerated if a partial's commands changed.
- [ ] AC-12: `CHANGELOG.md` has a new "Removed" entry. It names the retirement, the reason, the `/template-drift` step for the two partials, and the hand cleanup of `.cursor/`.

## External Dependencies

- None. No dependency is added or removed.

## Assumptions

- Grok Build's own facts (binary `grok`, `.grok/config.toml`) come from secondary sources and are not relied on. This REQ removes support. It builds nothing for Grok Build, so a wrong fact costs only a sentence in the retirement message, which therefore states the rename and the decision, not Grok Build's file layout.
- `gemini` stays in `adlc harness detect` with no adapter, as today. Retiring Gemini CLI is not part of this REQ.
- Keeping `mode: via:<harness>` and `also:` in the schema with no shipped user is cheaper than a schema change, and a later adapter may use them. If `/architect` finds either has no reader outside Cursor's code paths, it may propose removing it as a recorded decision, not silently.
- A version bump, and whether retiring a harness is a major change under `VERSION`'s epoch, is decided at release time by `RELEASING.md`, not here.
- id allocated with remote reservation (`degraded=0`); no degraded-allocation note required.

## Open Questions

- [x] OQ-1: Should the RetiredHarness refusal be permanent, or dropped after one release? Resolved 2026-12-08: permanent. It is one table entry, and a stale `--harness cursor` in a script or doc can turn up at any time.

## Out of Scope

- Any support for Grok Build (`grok`), now or as a renamed adapter.
- Deleting or rewriting a consumer's `.cursor/` files (BR-9).
- Removing the `.cursor/**` and `.cursorrules` lane-check globs (BR-10).
- Editing historical specs, lessons, assumptions, research records, bugs or old CHANGELOG entries, beyond REQ-662's amendment (BR-11, BR-12).
- Changes to the adapter schema or loader key set (BR-2).
- Retiring Gemini CLI from `detect`, or any change to the Copilot, Codex, Antigravity or Claude adapters beyond dropping `cursor` from shared lists.

## Retrieved Context

- REQ-656 (spec, score 23): Copilot CLI and Cursor harness adapters on the REQ-657 framework
- REQ-658 (spec, score 21): Antigravity CLI adapter: `agy` as a harness, evidence first, then `harness/antigravity.yml` and the route the evidence supports
- REQ-655 (spec, score 19): Codex CLI harness adapter: `harness/codex.yml` and the Codex render targets
- REQ-657 (spec, score 19): Harness adapter framework — shipping the `claude` adapter only
- REQ-662 (spec, score 17): Exec adapters for Copilot CLI, Codex, Gemini CLI and Cursor, accepted only on passing REQ-664 probes
- REQ-732 (spec, score 17): Copilot CLI adapter on probe evidence: prove submission from Copilot's JSON stdout, record the deny results, and never restore what an env prefix gets past
- REQ-664 (spec, score 16): Harness capability probes: scripted, repeatable §6 experiments with a machine-readable result per harness
- REQ-665 (spec, score 15): Plugin manifests as an alternative install, kept in step by a manifest-parity lint
- REQ-654 (spec, score 15): ADLC_HOME (default ~/.claude, nothing moves), the ~/.agents/skills mount, `adlc harness detect`, and the doctor
- LESSON-769 (lesson, score 14): A project default carried into a user-level render widens to every project: re-ask what each key means at the scope it lands in
- REQ-663 (spec, score 13): Opt-in, reversible toolkit home migration: `install.sh --migrate-home <dir>` and `--migrate-home --back`
- REQ-736 (spec, score 13): Copilot probe rows for the merge-fence deny and for reads of the toolkit, and a printed line whose skill reads need no prompt
- REQ-725 (spec, score 13): Probe run integrity: one harness version per result, proof of submission from the harness's own transcript, one baseline rule
- LESSON-779 (lesson, score 13): A rule that withholds an allow can withhold a step the pipeline cannot run without: compare the render with the pipeline's calls
- LESSON-757 (lesson, score 13): A rendered config can parse, pass every gate and do nothing — read how the consumer treats unknown keys and output channels

---
id: REQ-739
title: "Architecture — retire the Cursor harness"
status: approved
created: 2026-12-08
updated: 2026-12-08
---

## Approach

A removal, done so that every surface that used to accept `cursor` now refuses it with
one message, and every shared feature Cursor was the only user of keeps its coverage.

The harness name table in `tools/adlc/harness.py` (`HARNESSES`) is the root of every
name check: `detect`, the adapter loader's `detect_table()`, `shipped_adapter_paths()`,
the doctor's `harness:<name>` and `render-currency:<name>` rows, `opted_in_adapters()`
and the `read_by`/`via:` validators all derive from it. Taking `cursor` out of that table,
and deleting `harness/cursor.yml`, removes Cursor from all of them at once. BR-9 needs no
code of its own for that reason: `/template-drift` and the doctor iterate the shipped
adapters, so a consumer's `.cursor/` files simply stop being compared.

What the table cannot do is say *why* a name is gone. That is the new `RETIRED` entry.

## Key decisions

### ADR-1: `RETIRED` lives beside `HARNESSES`, as data

`tools/adlc/harness.py` gains

```python
RETIRED = {
    "cursor": RetiredHarness(
        reason="Cursor is no longer supported: it was renamed Grok Build on 2026-11-30, "
               "and on 2026-12-08 the toolkit retired it rather than support Grok Build "
               "(REQ-739).",
        cleanup="A project rendered for it keeps .cursor/cli.json and "
                ".cursor/permissions.json; the toolkit no longer renders or checks them, so "
                "delete them by hand "
                "(rm .cursor/cli.json .cursor/permissions.json) if nothing else uses them."),
}
def retired_message(name) -> Optional[str]  # the two lines, or None
```

**Why here.** It is the module every name check already imports, and the module that
builds `harness_probe.Deps`. A second copy anywhere would let two surfaces drift (BR-3).
**Why data.** A later retirement is one entry, with no code branch (BR-3, REQ-658's
"keyed on data" precedent). No earlier retired-name table exists in `tools/`; the nearest
shape is the `/map` removal's CHANGELOG tombstone (5.1.0), which this mirrors in prose.

### ADR-2: refuse at each command's entry, with the loader as a backstop

The loader's `resolve_adapter()` is not the only door. `render --check` builds the
adapter path itself, `doctor` runs `harness:<name>` before it resolves, `drift` resolves
late, and `probe` checks its own `PROFILES`. So:

- `harness_cli.py` gains `_refuse_retired(name, err)`: prints `retired_message(name)` to
  stderr and returns 2. `cmd_render` (both the project and the `--scope exec` path),
  `cmd_install` (each name of its list, before anything is written), `cmd_doctor` and
  `cmd_drift` call it first.
- `resolve_adapter()` raises `HarnessRetired(AdapterError)` carrying the same text before
  its `detect_table()` lookup, so any caller that slips past the entry check still gets
  the retirement message, never "unknown harness".
- `harness_probe.py` cannot import the toolkit (its AC-14). `Deps` gains
  `retired: Mapping[str, str]` (name → message), filled from `RETIRED` by
  `harness.probe_deps()`. `main()` checks it before `PROFILES`. A bare `Deps()` in a probe
  unit test defaults it to `{}`.
- `harness_cli.main()` runs the same refusal before `adlc_home.validate()`, so a retired
  name gets the retirement text even when `ADLC_HOME` is invalid. `check-name` is
  dispatched ahead of that validation too: it reads nothing under `ADLC_HOME`.
- Any other unknown name reaches the existing errors unchanged (AC-3).

### ADR-3: `/init` checks every name before it writes (AC-4)

`/init` writes `.adlc/` in Steps 3 to 7 and Step 8 renders one harness at a time, so a
check in Step 8 would let `--harness claude,cursor` write files before `cursor` is refused. A new read-only verb,
`adlc harness check-name <name>...`, exits 0 when every name has a shipped adapter, and
otherwise prints the retirement message (or the unknown-harness error) for the first bad
name and exits 2. A fence in Step 1, before the first write, passes it the whole
`--harness` value, which it splits on commas itself, and stops `/init` on non-zero; Step 8
then renders a list already checked. No shell filter chooses the names to check: Step 8's
`case` glob and a `grep` range disagree under a UTF-8 locale (bash 3.2 matches `[a-z]` by
collation, so `Cursor` passed one and not the other), so every non-empty entry is checked
and a malformed one stops `/init` as well.
It is the same `_refuse_retired` and `resolve_adapter` path, so the text is still the one
entry's.

### ADR-4: `via:` and `also:` keep coverage through a fixture adapter

Only `harness/cursor.yml` used `mode: via:<harness>` and a surface's `also:` list. Both
readers are generic (`harness_adapter.py` validators, `agents_render.py`,
`harness_render.plan_surfaces`), so the schema and loader stay unchanged (BR-2) and a
test-only adapter, `tools/adlc/tests/fixtures/harness/viafix.yml`, carries them:
`agents`/`hooks` at `mode: via:claude`, a rendered `permissions` surface with one `also:`
file. It uses surviving formats only (`copilot-*`/`starlark-prefix-rule` family as the
loader allows), lives outside `harness/` so `shipped_adapter_paths()` and the goldens never
see it, and is loaded with `--adapter-path`. The Cursor tests in `test_harness_adapters.py`
that exercised those mechanics move onto it; tests of Cursor's own wording are deleted.
The lint's `harness-loss-table` fact check keeps its command-base and `via:` branches in
generic wording, with no harness's rule spelling, and `test_harness_loss_table.py` holds
them against viafix by calling `_loss_fact_problems` directly, since no README section
names viafix.

### ADR-5: what keeps the word "cursor" (AC-1)

Kept on purpose, beside the spec's BR-10 list:
- `tools/lint-skills/check.py` `OTHER_HARNESS_HOMES` keeps `.cursor`: it is protective
  (a skill must not write into another tool's home), the same reasoning as BR-10's globs.
- References to the history by path: spec directory slugs such as
  `REQ-656-copilot-and-cursor-harness-adapters` and
  `REQ-662-exec-adapters-copilot-codex-gemini-cursor` in tests and in
  `.adlc/context/architecture.md` pointers. Renaming them would rewrite history (BR-11).
- Terminal-cursor and pagination uses (`recording_check.py`, `test_req720_answer_token.py`,
  `db-perf-scanner.md`, `space/style.css`), and `test_lane_check.py`'s `.cursor/**` cases
  (BR-10).
- The `CURSOR_TRACE_ID` example in `harness_cli.py` and its benign test in
  `test_harness_family.py` are reworded to a neutral terminal variable: they named a Cursor
  environment for a detector that must ignore it, and a neutral name tests the same thing.

### ADR-6: the launch tooling needs nothing

`tools/launch/quickstart_steps.py` and `recording_check.py` hold no Cursor harness step;
their hits are a local variable and terminal-cursor movement. BR-8's launch clause is
satisfied by `tools/launch/README.md` and `test_installed_surface.py` dropping
`.cursor-plugin/`.

## Data model / API / services

No data model. CLI surface: `adlc harness check-name` is new (read-only, exit 0/2).
`harness_probe.Deps` gains one optional field. `FORMATS` loses `cursor-cli-json` and
`cursor-terminal-allowlist`; `harness_render` loses `format_cursor_cli`,
`format_cursor_terminal` and the `terminalAllowlist` read in `_settings_sets`.

## Task graph

```
TASK-335 core retirement ──┬─> TASK-336 probe + fake harness ─────────────┐
                           └─> TASK-338 plugin manifest + lints ─> TASK-339 skills + docs ─┤
TASK-337 knowledge loop ───────────────────────────────────────────────────┴─> TASK-340 REQ-662 amendment + residue + full run
```

TASK-338 and TASK-339 are serial because both edit `README.md`.

## Lessons applied

- LESSON-757: a render that parses and does nothing is the cost being removed; the
  retirement message says why, rather than leaving an inert file checked.
- LESSON-779: the `/init` preflight is checked against the calls the fence actually makes.

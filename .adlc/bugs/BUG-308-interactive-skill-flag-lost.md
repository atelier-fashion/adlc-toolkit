---
id: BUG-308
title: "/analyze and /spec lose the skill flag between their telemetry fences, so every record they write says no-flag"
status: resolved
severity: low
created: 2026-12-02
updated: 2026-12-02
component: "adlc/partials/emit-step-telemetry"
domain: "adlc"
stack: ["sh", "markdown", "python"]
concerns: ["reliability", "observability"]
tags: ["skill-flag", "telemetry", "analyze", "spec", "fence", "trap", "cross-fence-state"]
introduced_by: [REQ-522]
attribution: derived
---

## Description

BUG-307 (PR #370) fixed the skill-flag telemetry for `/proceed` Phase 5 and `/wrapup` Step 4. Its Follow-ups named four more call sites with the same create fence, which it left alone because the exec runner does not route them:

- `analyze/SKILL.md` Step 1.5 and Step 1.6;
- `spec/references/intake-source-read.md` (Step 1.4, step 3);
- `spec/references/retrieval-body-read.md` (Step 1.6, sub-step 7).

At each of them:

- **The create fence prints nothing.** It runs `flag=$("$DELEGATE_TOOLS"/skill-flag.sh create)` and marks `start_s`, so the path lives only in that fence's shell variable.
- **Its trap removes the flag.** `trap '"$DELEGATE_TOOLS"/skill-flag.sh clear "$flag" 2>/dev/null || true' EXIT` fires when the fence's shell ends, taking the flag and its `start_s` mark with it.
- **The resolution fence takes no flag.** It calls `_adlc_emit_step_telemetry <skill> <step>`. In its own shell `$flag` is unset, so the resolver's first branch records `"mode":"fallback","reason":"no-flag","duration_ms":"-"`.

These skills run interactively, where every fence is its own shell, so every `/analyze` and `/spec` telemetry record says `no-flag`. That hides the delegated, ghost-skip and api-error modes that REQ-424's telemetry exists to show (`/analyze` Step 1.8 counts them).

## Reproduction Steps

1. Run `/analyze` (or `/spec` through Step 1.4 or 1.6) in any harness.
2. Each fence runs in a fresh shell. The create fence exits 0 and prints nothing; its trap clears the flag.
3. The gate fence's `skill-flag.sh mark "$flag" reason …` has no path to mark.
4. The resolution fence writes `"reason":"no-flag"` to the telemetry log.

## Expected Behavior

The create fence prints the flag's path and leaves the flag in place. Every later fence of the step starts with `flag='<path>'`, and the resolution fence passes it to the resolver. The record carries the gate's reason and a duration.

## Actual Behavior

No path is printed, the flag is gone when the create fence ends, and the record says `no-flag` with no duration.

## Environment

- Platform: macOS; any interactive harness (Claude Code, Codex)
- Version: toolkit `main` at `4547503` (BUG-307 merged as `4de824e`)

## Root Cause

Prior lessons consulted:
- LESSON-924 — Splitting one shell's steps into fences keeps its one-shell habits: print every handle a later fence needs, drop an EXIT trap that would clear it, and name it in the fence that reads it (score 14)
- LESSON-925 — Before giving an unroutable prose step a route, find what reads its result in that mode: when the reader is excised, drop the step and pin that premise in a test (score 8)
- LESSON-012 — Prose-only 'do this' instructions inside skill markdown are honor-system enforcement — the LLM at runtime will rationalize past them. Structural telemetry (temp-file flag + emit-at-the-end) makes the behavioral gap visible and audit-able. (score 8)
- LESSON-899 — A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning of its failure line beside the fence (score 7)
- LESSON-716 — A validator for a format another reader consumes must parse the way that reader does — enumerate last-wins keys, key spellings and continuations, and fail closed on anything it cannot see (score 7)

LESSON-924 describes this failure exactly, and this fix applies its remedy. REQ-522 split REQ-424's one-shell telemetry into fences and called the flag path "a literal the skill threads through", but these create fences kept two one-shell habits: they capture the path into a variable without printing it, and they keep REQ-424's `trap … EXIT`, which in a fence of its own clears the flag every time the fence ends. The resolution fences name no flag, so only the sourced partial reads `$flag`, and it is unset there.

Unlike BUG-307's call sites, none of these is routed through the exec runner: `analyze/SKILL.md` is not in the exec file set, and every fence of the two `/spec` references is `excised` in both census goldens (`/spec`'s reads run when a spec is written, never inside an exec pipeline). So the fix is interactive only, and the census changes only in fence ids. LESSON-925's advice is applied by pinning that premise in a test, so routing these fences into an exec run later fails loudly.

Attribution: `git blame` names two REQs. `analyze/SKILL.md`'s lines blame to REQ-522. The two `/spec` references blame to REQ-661, which moved the text out of `spec/SKILL.md`; `git blame -C -C` follows the move back to REQ-522 (`55c9ba7`). The owner chose REQ-522 alone on 2026-12-02: it split the telemetry into fences and left these create fences printing nothing under their `EXIT` trap; REQ-661 only moved the `/spec` text.

## Resolution

- `analyze/SKILL.md` (Steps 1.5, 1.6), `spec/references/intake-source-read.md`, `spec/references/retrieval-body-read.md`: the create fence marks `start_s`, prints `flag=<path>` and has no `trap`. BUG-307's sentence beside it says where the path goes: `flag='<path>'` at the top of each later fence of the step, and the resolution fence clears it. The resolution fence calls `_adlc_emit_step_telemetry <skill> <step> "$flag"`, using the third argument `partials/emit-step-telemetry.sh` already takes (BUG-307).
- `partials/emit-step-telemetry.md`: the `$3` entry names every toolkit call site (a two-argument call is now a vendored skill's), and the call-site protocol's example passes `"$flag"`.
- `harness/{claude,codex}/exec-fence-census.json`: regenerated (`fence_census.py --write`; `--check` exit 0). Four fence ids change; every route stays `excised`.
- No digest pin in `tools/lint-skills/tests` covers the edited sections (the only one, `test_cross_family_skill_text.py`, pins `/proceed`'s pre-pass).
- The cost BUG-307 named applies here too: a step that stops between its create and resolution fences leaves its flag and `.state` file in `$TMPDIR`.

## Regression Test

Regression tests are off for this project (no `.adlc/config.yml`). A test was still written first and run against the unfixed tree.

- Test path: `tools/adlc/tests/test_bug308_interactive_skill_flag_threaded.py`. Its module docstring and every case name cite this bug's id. Each case runs the create, gate and resolution fences in separate shells (`sh`, `bash`, `zsh`), threading the printed path as the prose says.
- Command run: `python3 -m pytest -q tools/adlc/tests/test_bug308_interactive_skill_flag_threaded.py`, under `env -i` with a throwaway `HOME`, `ADLC_HOME` and short `TMPDIR`, plus `USER`, `LOGNAME` and `PYTHONUSERBASE`.
- Without the fix: 16 of 17 cases fail. The first failing assertion is `AssertionError: the create fence printed no flag path: ''` (12 end-to-end cases); the 4 skill-text cases fail on the `trap`. The premise case (these fences stay outside the exec runner) passes on both trees.
- With the fix: 17 of 17 pass.

## Files Changed

- `analyze/SKILL.md`: Steps 1.5 and 1.6, create and resolution fences
- `spec/references/intake-source-read.md`: create and resolution fences
- `spec/references/retrieval-body-read.md`: create and resolution fences
- `partials/emit-step-telemetry.md`: the `$3` entry and the call-site example
- `harness/claude/exec-fence-census.json`, `harness/codex/exec-fence-census.json`: regenerated
- `tools/adlc/tests/test_bug308_interactive_skill_flag_threaded.py`: new

## Deployment

Merged as `ba93172` (PR #373, squash, pinned to the tested head `410b6d6`) on 2026-12-02. The
branch was rebased from BUG-307's branch onto `main` at `4547503` after #370 merged; `main` then
gained BUG-309 (`621005f`, `ed8f7d8`), which touches none of this fix's files. A trial merge of
the head with that `main` passed `fence_census.py --check` and 214 tests across the BUG-308,
BUG-307, BUG-309 and fence-census files. Before the rebase the full sharded suite ran green:
`tools/adlc` 3685 passed and 256 skipped, `tools/delegate` 1240, `tools/launch` 518,
`tools/lint-skills` 1518, `tools/dataset` 449, and `partials/tests/run.sh` rc 0. The toolkit has
no deploy target. The regression gate read `off` (no `.adlc/config.yml` on `origin/main`). No
interactive `/analyze` or `/spec` run has written a record since the fix.

## Lessons

- NO_ENTRY: LESSON-924 already states the rule this bug breaks (print the handle, drop the `EXIT`
  trap, name the flag in the fence that reads it), and BUG-307 named these four call sites as its
  follow-up; the fix applied that remedy unchanged, so nothing new survived.

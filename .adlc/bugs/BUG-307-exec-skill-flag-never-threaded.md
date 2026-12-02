---
id: BUG-307
title: "No fence hands an exec session the skill flag its telemetry fences take, so every exec telemetry record says no-flag"
status: resolved
severity: low
created: 2026-12-01
updated: 2026-12-02
component: "adlc/partials/emit-step-telemetry"
domain: "adlc"
stack: ["sh", "markdown", "python"]
concerns: ["reliability", "unattended", "observability"]
tags: ["sprint-exec", "fence-run", "fence-census", "skill-flag", "telemetry", "proceed", "wrapup", "codex", "claude"]
introduced_by: [REQ-522]
attribution: derived
---

## Description

Under `adlc sprint-exec`, the skill-flag telemetry fences take a flag path that no fence ever gives the session.

- **The gate fences take `--arg flag='<flag>'`.** These are `proceed/SKILL.md#2` in the pipeline and `wrapup/SKILL.md#4` in the close-out.
- **The create fence prints nothing.** `proceed/SKILL.md#1` and `wrapup/SKILL.md#3` (both `b9a5cf7b`) run `flag=$(skill-flag.sh create)`, and their `trap … EXIT` removes the flag and its `start_s` mark when the fence's own shell ends.
- **The resolution fences take no flag.** `proceed/SKILL.md#4` and `wrapup/SKILL.md#11` source `partials/emit-step-telemetry.sh`. The resolver reads `$flag`, but the fence's text never names it, so the census gives the fence no `flag` value, and every exec telemetry record says `no-flag`.

The `flag` value (`fence_census.VAR_PLACEHOLDERS`) admits only `/…/adlc-skill-flag.XXXXXX`. In Codex launch 14 (`.adlc/research/harness-probes/codex-exec-manual.md`, fact 18), the session made its own `adlc-skill-flag.CLOSE01` in its working copy to pass to `wrapup/SKILL.md#4`. That stays inside the sandbox rules, but it is improvised, and the telemetry state is lost either way.

## Reproduction Steps

1. Run an exec REQ on either exec adapter, with the fake harness and the mock forge. The pipeline session runs, through `fence-run`, `proceed/SKILL.md#1`, then `#2` and `#4` with the path `#1` printed.
2. `#1` exits 0 and prints nothing.
3. `#2 --arg flag=""` exits 65: `value for flag does not match …`.
4. `#4 --arg flag=…` exits 65: `flag is not a value this fence takes (it takes: none)`. Run without the value, its record is `"mode":"fallback","reason":"no-flag","duration_ms":"-"`.
5. The close-out's `wrapup/SKILL.md#3`, `#4` and `#11` behave the same way.

## Expected Behavior

The create fence tells the session the flag's path and leaves the flag in place. Each later fence that reads the flag takes it as a value. The telemetry record carries the gate's reason and a duration.

## Actual Behavior

The session gets no path, and the flag is gone before the next fence runs. The resolution fence cannot be given a flag at all. A session that follows the gate fence's stub has to invent a flag file.

## Environment

- Platform: macOS, `adlc sprint-exec`, Claude and Codex exec adapters, fake harness, mock forge
- Version: toolkit `main` at `14e7bb5`

## Root Cause

Prior lessons consulted:
- LESSON-920 — An exec prompt cut from a skill keeps the skill's prose commands, and the fence census never sees them: give each one a route, or state what the engine already read in its place (score 11)
- LESSON-921 — A guard that lists a prompt's unroutable commands by name sees only the family it was written for: list them by the route the session lacks (score 11)
- LESSON-899 — A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning of its failure line beside the fence (score 10)
- LESSON-626 — A rule written about one actor does not settle the case for another — bound machine conflict-resolution to a property a machine can check, and write the audit record at the moment of the event (score 10)
- LESSON-897 — A static check that traces values through shell fails open: admit a closed set of shapes and refuse the rest (score 9)

REQ-522 moved the telemetry state from shell variables into the flag's sidecar, because fences share no shell state. Its design treats the flag path as "a literal the skill threads through" (`partials/emit-step-telemetry.md`; `tools/lint-skills/check.py` exempts `$flag` from the cross-fence check by name for the same reason). Two pieces of REQ-424's one-shell design survived the split:

- **The create fence still captures the path into a variable and prints nothing.** Nobody, model or runner, ever sees the literal it is meant to thread.
- **The fence keeps REQ-424's `trap … clear "$flag" EXIT`.** In one shell that was cleanup on abort. In a fence of its own, it removes the flag and its `start_s` as soon as the fence ends, every time.

The exec census adds a third gap. It finds values only in a fence's own text (`fence_census.plan`): `$flag` in the gate fence becomes a `flag` value, but the resolution fence calls `_adlc_emit_step_telemetry <skill> <step>`, and only the sourced partial reads `$flag`. Under the runner that variable is unset, so the resolver's first branch (`[ -z "$flag" ]`) records `no-flag`.

The same pattern sits in `/analyze` and `/spec` (`spec/references/*-read.md`). Those fences are not routed through the exec runner with a flag, so this bug leaves them alone (see Follow-ups).

None of LESSON-920/921 applies directly. This defect is a fence the census routes correctly but that gives the session nothing to pass on, not a prose command. LESSON-899 is the nearest: the fence that creates the flag is the place to say what it prints and where the path goes.

### Route chosen

The create fence prints `flag=<path>` and sets no trap, and the resolution fence passes `"$flag"` as the resolver's third argument. The other route was for the engine to create the flag and state it in the prompt. It was not taken, for these reasons:

- **The skill design already says the path is threaded.** This route makes the create fence do what REQ-522 assumed, on every harness, interactive runs included (interactively the path was lost the same way).
- **An engine-made flag would need three more pieces of engine state.** The create fence would still be a `runner` fence that makes its own flag, so the prompt would have to say to skip it. The engine would have to mark `start_s` at a time that is not the step's start. And it would own the cleanup of a file outside the working copy whenever a launch fails.
- **The resolution fence needs a `flag` value on either route.** No route keeps the census goldens byte-identical, so that is not a reason to pick the engine.

### Census goldens and REQ-726

Both goldens change: the four fence ids (`proceed/SKILL.md#1` and `#4`, `wrapup/SKILL.md#3` and `#11`) and two new `flag` values. No route changes and no reach changes.

REQ-726 BR-10 / AC-7 enumerates the commands the exec file set asks a session to run outside a fence. This fix adds none: the path goes to two `runner` fences as `--arg flag=`, and nothing is run in prose. AC-9's "census golden byte-identical to `main`" is measured against `main`, so REQ-726 (PR #366) has to rebase onto these goldens.

## Resolution

- `proceed/SKILL.md` (#1, #4) and `wrapup/SKILL.md` (#3, #11): the create fence marks `start_s`, then prints `flag=<path>` and has no `trap`. The prose beside it says where the path goes: `flag='<path>'` at the top of each later fence, or `--arg flag='<path>'` under `--exec`. The resolution fence calls `_adlc_emit_step_telemetry <skill> <step> "$flag"`.
- `partials/emit-step-telemetry.sh` takes the flag as an optional `$3`, and falls back to the caller's `$flag` otherwise, so `/analyze`, `/spec` and vendored two-argument call sites resolve as before. `partials/emit-step-telemetry.md` documents the third argument.
- `harness/{claude,codex}/exec-fence-census.json` were regenerated (`fence_census.py --write`; `--check` exit 0).
- `tools/adlc/tests/e2e/claude-exec-live.sh`: the live `fence-every-partial` row passes the flag to the resolution fence and checks the telemetry record, because the resolver now clears the sidecar that row used to grep. Not run here: it launches real Claude.
- `tools/adlc/tests/fake_harness/exec_harness.py`: the close-out honours `commands`, as a launch does.
- One cost: a run that stops between the create and resolution fences leaves its flag and `.state` file in `$TMPDIR`. The trap used to remove them, along with the state every later fence needed.

## Regression Test

Regression tests are off for this project (no `.adlc/config.yml`). A test was still written first and run against the unfixed tree.

- Test path: `tools/adlc/tests/test_bug307_skill_flag_threaded_under_exec.py`. Its module docstring and every case name cite this bug's id.
- Command run: `python3 -m pytest -q -rA tools/adlc/tests/test_bug307_skill_flag_threaded_under_exec.py`, under `env -i` with a throwaway `HOME`, `ADLC_HOME` and `TMPDIR`, plus `USER`, `LOGNAME` and `PYTHONUSERBASE`.
- Without the fix: 9 of 10 cases fail. The first failing assertion is `AssertionError: the create fence printed no flag path: 'create_rc=0\n\nfence_run_bad_value: proceed/SKILL.md#2:901fb63a: value for flag does not match …'`. That holds for the pipeline and the close-out, on claude and on codex. The census, skill-text and resolver cases fail too. The two-argument resolver case passes on both trees: it pins backward compatibility.
- With the fix: 10 of 10 pass.

## Files Changed

- `proceed/SKILL.md`: Phase 5's create fence prints the flag and sets no trap; the resolution fence passes `"$flag"`
- `wrapup/SKILL.md`: Step 4's create and resolution fences, the same way
- `partials/emit-step-telemetry.sh`, `partials/emit-step-telemetry.md`: the optional third argument
- `harness/claude/exec-fence-census.json`, `harness/codex/exec-fence-census.json`: regenerated
- `tools/adlc/tests/test_bug307_skill_flag_threaded_under_exec.py`: new
- `tools/adlc/tests/fake_harness/exec_harness.py`: close-out `commands`
- `tools/adlc/tests/e2e/claude-exec-live.sh`: the `fence-every-partial` row
- `tools/adlc/README.md`: "What BUG-307 changes"

## Follow-ups

- `/analyze` (Steps 1.5, 1.6) and `/spec` (`spec/references/intake-source-read.md`, `retrieval-body-read.md`) carry the same create fence. Interactively, their flag is lost the same way, so their records say `no-flag`. They are outside the exec runner's flag routes, so they are left as they were. Fixed by BUG-308 (PR #373, `ba93172`).

## Deployment

Merged as `4de824e` (PR #370, squash, pinned to the tested head `04f43d9`) on 2026-12-02. Before
the merge the branch was rebased onto BUG-303 (`7985a6b`) with no conflict. On the rebased tree,
269 tests across the BUG-303, BUG-307, exec-prompt, census, exec-docs and cross-family-text files
passed, `tools/lint-skills/check.sh` and `fence_census.py --check` exited 0, and the full sharded
suite ran green apart from the 22 `test_harness_probe_e2e.py` cases that fail on `main` under a
long `TMPDIR`. The toolkit has no deploy target. The regression gate read `off` (no
`.adlc/config.yml` on `origin/main`). No real exec launch has run against the fix.

## Lessons

- LESSON-924: when one shell's steps move into separate fences, print every handle a later fence
  needs, drop an `EXIT` trap that would clear it, and name it in the fence that reads it.

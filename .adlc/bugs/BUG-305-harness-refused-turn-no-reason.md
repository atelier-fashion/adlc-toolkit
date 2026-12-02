---
id: BUG-305
title: "A launch the harness refuses with an error and no terminal claim ends with no reason the operator can read"
status: resolved
severity: medium
created: 2026-12-01
updated: 2026-12-02
component: "adlc/sprint-exec"
domain: "exec"
stack: ["python"]
concerns: ["operability"]
tags: [sprint-exec, exec-engine, on-exit, is-error, relaunch, answer, dashboard, claude]
introduced_by: [REQ-659]
attribution: derived
---

## Description

When the harness ends a launch's turn itself, on an error and with no terminal claim, the exec
engine records nothing the operator can read about why. On a relaunch it re-blocks the run on
the previous launch's blocker, so the dashboard asks the question the operator has just
answered.

Found by the first real `/sprint --exec` run on Claude (engine `913cae3`, `claude` 2.1.316),
recorded in `.adlc/research/harness-probes/claude-exec-manual.md`, section "One `/sprint
--exec` run on Claude, answered and approved", fact 3 (PR #362). Codex fact 16 in
`codex-exec-manual.md` is the same gap on a close-out.

## Reproduction Steps

1. Run a REQ until it blocks on the session's own account (launch 1: `gates-not-run`).
2. `sprint-exec answer` it, while the harness's login has expired.
3. The relaunched `claude -p` exits 1 in 0.4 s with `is_error: true`, `terminal_reason:
   api_error` and `result: "Failed to authenticate: OAuth session expired and could not be
   refreshed"`, and writes nothing in the working copy.

## Expected Behavior

The run ends on a terminal state chosen for this case, and the dashboard row has a line that
quotes the harness's message and says what to do.

## Actual Behavior

The engine classed the exit `error`, read the working copy's state (still launch 1's `status:
blocked`) and ended the run `blocked` on launch 1's blocker. A second run-outcome line read
`blocked`. The row showed launch 1's blocker and launch 1's refused-line note. No line named
the authentication failure.

A first launch refused the same way ended `failed`, with the message in a note. Its run-outcome
line read `req: "-"`, because the session had written no state and the engine passed no
`--req`.

## Environment

- Platform: macOS, `claude` 2.1.316, logged in through claude.ai
- Version: engine `913cae3`; still present on `main` at `649216b`

## Root Cause

Prior lessons consulted:
- LESSON-903 — A second attempt inherits what the first left behind: time it from its own start, and make a create ask the system of record, not a note the agent was to write (score 4)
- LESSON-917 — Printing a secret on a surface makes every caller-supplied field on that surface attack surface: sanitize the whole surface, not the lines you added (score 3)
- LESSON-902 — An agent's account of why it stopped is a guess when the harness refused its line: show the harness's own record beside the account, whatever the agent claims (score 3)
- LESSON-920 — An exec prompt cut from a skill keeps the skill's prose commands, and the fence census never sees them: give each one a route, or state what the engine already read in its place (score 2)
- LESSON-921 — A guard that lists a prompt's unroutable commands by name sees only the family it was written for: list them by the route the session lacks (score 2)

`Orchestrator.on_exit` (`tools/adlc/sprint_exec.py`) chooses a run's terminal from the working
copy's `pipeline-state.json` before it looks at the result's `is_error`. The branch
`state.get("status") == "blocked"` re-blocks on `_halt_token(state)`, and the branch
`state.get("status") == "awaiting_approval"` halts at the gate. A relaunch reuses the working
copy, so when the harness refuses the turn before the session runs, that state is the previous
launch's. This is LESSON-903's failure: a second attempt inherits what the first left behind,
and the engine read it as the second attempt's. The result's own message reached only
`finalReport`, which the row does not show. LESSON-902 applies to the remedy: the harness's own
record goes beside the session's account.

The close-out path has the same gap: `_close_out` reports `the resumed session ended %s, rc %s`,
which reads `ended None, rc 1` when the harness ended the turn.

Attribution: `git blame` on the root-cause lines names two REQs, REQ-659 (the engine and its
state-driven exit branches) and REQ-662 (the exit classes the branch order now uses). The operator
picked REQ-659, whose state-driven exit branches read a relaunch's stale state.

### The terminal state: `blocked`, not `failed`

An `is_error` result with no terminal claim is the harness ending the turn, not the session
reporting an outcome. The observed causes are the operator's account (an expired login, a plan's
usage limit), which the operator can put right and the REQ cannot. `blocked` keeps the way on:
`answer` relaunches the run once the cause is fixed, and `abort` still drops it. `failed` would
leave the working copy to a person with no command that relaunches it, so the operator would
start over for a problem outside the REQ. In launch 2 itself, the run staying `blocked` is what
let the same answer start launch 3 once the operator had logged in again.

The new branch comes after the straggler, Rule B and `denied`-exit-code checks, which keep
their precedence, and before the `awaiting_approval` halt. A relaunch only ever starts from
`blocked`, and a run the engine blocked at the gate check still has `awaiting_approval` in its
working copy, so with the old order a refused relaunch of such a run would halt at the gate on
stale state. A session that wrote `awaiting_approval` and then had its turn ended by the
harness is blocked too: one `answer` lets it re-halt.

## Resolution

- `on_exit` reads a result with `is_error: true` and no terminal claim as the harness ending
  the turn. The run ends `blocked` on a new blocker, `launch N: the harness ended the turn with
  an error: <message>`, last in the list. A note says the blockers above it may be an earlier
  launch's, and that the operator should put right a login or usage-limit cause, then answer
  again. The working copy's state no longer decides this case. The message passes through
  `_one_line`, so it stays one printable line (LESSON-917).
- A close-out the harness ends that way reads `the harness ended the resumed session with an
  error, rc N: <message>` in place of `ended None, rc N`.
- `_emit` passes `--req`, so a launch whose session wrote no state still gets a run-outcome
  line naming its REQ. A `req` in the state still wins.
- Not changed: the Codex adapter declares no `is_error` and reads neither the `error` nor the
  `turn.failed` event, so a Codex turn ended this way still shows only the parse failure. That
  is a follow-up in `harness/codex.yml`'s `output` block.

## Regression Test

(regression tests are off for this project; the tests below were still written failing-first)

- Test path(s): `tools/adlc/tests/test_bug305_harness_refused_turn.py`
- Command run: `cd tools/adlc && python3 -m pytest -q tests/test_bug305_harness_refused_turn.py`
- Without the fix: 4 of 5 fail. The relaunch case's first failing assertion is
  `assert AUTH in blockers[-1]["reason"]` with blockers `[{… 'reason': 'gates-not-run'}]`,
  which is fact 3 itself. The first launch ends `failed`, and the close-out reads `the resumed
  session ended None, rc 1`.
- With the fix: 5 passed

## Files Changed

- `tools/adlc/sprint_exec.py`: `HARNESS_ENDED` and `HARNESS_ENDED_LINE`, the new `on_exit`
  branch with `_harness_ended` and `_harness_said`, the close-out reason, and `--req` in `_emit`
- `tools/adlc/tests/fake_harness/exec_harness.py`: the `refuse_turn` scenario key, for a launch
  and a close-out
- `tools/adlc/tests/test_bug305_harness_refused_turn.py`: new
- `tools/adlc/tests/test_exec_launch.py`: `test_exit_classification` reads the first-launch
  case as `blocked`

## Deployment

Merged as `19bbf41` (PR #364, squash, head `65f80b4`) on 2026-12-02, onto `810c4de`. The
toolkit has no deploy target. The regression gate read `off` (no `.adlc/config.yml` on
`origin/main`). No live `claude` launch has run against the fix: the next relaunch the harness
refuses is the first to show the harness's message on the dashboard.

## Lessons

- No new lesson. The failure is LESSON-903's: a relaunch read the state launch 1 left behind.
  The Codex half, a turn ended on `turn.failed`, went to BUG-309 and LESSON-926.

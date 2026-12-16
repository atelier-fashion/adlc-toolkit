# REQ-742 — Architecture: per-phase cost on the run-outcome line

## Approach

The run-outcome line stays derived by code from `pipeline-state.json` (REQ-648,
LESSON-012). This REQ adds one derivation and two writers, and teaches the two engines
that do not run the Gate Protocol themselves to write what the derivation reads:

| Piece | Where | What it does |
|---|---|---|
| Derivation | `tools/delegate/run_outcome.py` `build_record` | `phaseSeconds` from `startedAt` + `phaseHistory`; `phaseAgents` from `agentUsage` |
| Writer: phase | `run_outcome.py record-phase` | appends one `{phase, name, completedAt}` entry, stamped by the code |
| Writer: agents | `run_outcome.py record-agent-usage` | appends (or, for one agent name, replaces) `agentUsage` entries, validated |
| Report | `tools/delegate/check-run-outcomes.sh --cost` | per phase: runs, median and p90 seconds, median tokens |
| Workflow engine | `workflows/adlc-sprint.workflow.js` | one phase-mark leaf per transition: `record-agent-usage` + `record-phase` |
| Exec engine | `tools/adlc/usage_record.py`, `sprint_exec.py`, `harness/claude.yml` | reads the session transcript's usage at each terminal, per phase |

A solo `/proceed` and a `/sprint` subagent-mode runner change nothing at run time: they
already write `phaseHistory` through the Gate Protocol, the emitter now derives seconds
from it, and they write no `agentUsage` because the Agent tool hands no usage back (BR-4).

## Data model

`pipeline-state.json` gains one optional key (`proceed/phases-state.md`):

```json
"agentUsage": [ { "phase": 5, "agent": "review-correctness", "tokens": null, "at": "2026-12-15T10:36:00Z" } ]
```

`phase` an integer 0–8; `agent` matches `^[a-z0-9][a-z0-9._-]{0,63}$`; `tokens` a
non-negative integer or `null`; `at` the writer's `_iso_now()`. Absent means "not
recorded", and nothing reads it for control flow. `record-harness --fresh` adds it to
`RUN_KEYS`, so a fresh run clears it (BR-10).

The run-outcome line gains two optional objects, after `elapsed_s` and before
`adversary`, each emitted only when non-empty:

```json
"elapsed_s":"5400","phaseSeconds":{"0":"60","1":"900","4":"2400"},"phaseAgents":{"5":{"agents":"7","tokens":"-"}},"adversary":{...}
```

## Key decisions

**ADR-1 — placement and encoding (BR-11).** `check-run-outcomes.sh` reads a flat key as
its *first* `"key":"` occurrence, the arbiter object as the *last* `"arbiter":{` with no
`{` after it, and the cross-family block by scanning `"status":"` to the end of the line.
So the new objects sit before every existing nested object, carry no `status` key, and
use only inner keys (`"0"`…`"8"`, `agents`, `tokens`) that no flat reader names. Every
value is a string, as on the rest of the line; an unknown token total is `-`. Keys are
in numeric phase order. A line with neither object is byte-identical to today's (BR-5).

**ADR-2 — the interval rule (BR-2, BR-3, BR-6).** One pure function,
`phase_seconds(started_at, history)`, walks `phaseHistory` in written order with a
cursor that starts at `startedAt`. A completion entry (`phase` an int 0–8 and a
`completedAt`) contributes `completedAt − cursor` to its phase unless it is
`"skipped": "lite"`, then moves the cursor to its `completedAt`. An escalated entry moves
the cursor to its `at` and contributes nothing. A timestamp that does not parse drops
that entry's contribution (and, when it is the cursor's next value, leaves the cursor
where it was) with one `run-outcome:` stderr line; an end before the cursor contributes
nothing, prints one stderr line, and still moves the cursor. A phase with two completions
sums them. Seconds are integers, truncated. Intervals are wall-clock (BR-3). A `startedAt`
that does not parse yields no `phaseSeconds` at all. Phase 1 includes the spec attack,
because the attack runs before Phase 1's completion entry (BR-8).

**ADR-3 — the worktree copy at early terminals (BR-1).** R5 reads the primary-path copy,
and in a solo run `startedAt` and `phaseHistory` reach it only through R4 in Step 8b. When
the primary-path copy has no `phaseHistory` list, `build_record` reads the worktree copy:
`repos[<primary>].worktree` (an absolute path) joined with
`.adlc/specs/<the state file's parent directory name>/pipeline-state.json`, through
`read_state(missing_ok=True)`. Only `startedAt` and `phaseHistory` are taken from it, and
only for `phaseSeconds`: `elapsed_s` and every other field keep reading the primary-path
copy, so no existing value changes (BR-5). A worktree copy that is absent or unreadable
leaves the key absent; a relative or non-string worktree path is not read. The second copy
is read-only: the emitter never writes it.

**ADR-4 — writers are code, stamped by code.** `record-phase --state S --phase N --name X`
appends `{phase, name, completedAt}` with the code's own clock; `name` is cut to the
`[A-Za-z0-9 ._()-]` charset and 64 characters. `record-agent-usage --state S --entries
FILE|- [--replace AGENT]` appends validated entries (each `{phase, agent, tokens}`; `at`
is stamped), refusing the whole input on any invalid entry (exit 2, nothing written);
`--replace AGENT` first removes every entry with that agent name, so a writer that
re-reads a whole transcript at each terminal never doubles it. Both go through
`emit-run-outcome.sh`, which always exits 0.

**ADR-5 — the workflow engine (BR-4, BR-9).** The script has no clock and no filesystem,
so a phase boundary is a leaf. `runReq` calls `markPhase(id, P, repos, n, name)` after
phases 0 to 7 complete (phase 8's entry is already written by the close-out, and a halt
leaves its phase without one, BR-2). The leaf runs `record-agent-usage` for the phase's
leaves and then `record-phase`, against the primary-path state (`lessonsStatePath`), with
`effort: 'low'`. Every `agent()` call made for a REQ goes through `reqLeaf(prompt, opts)`,
which records the leaf's label under the REQ's current phase in a per-REQ tally (pure
helpers `tallyLeaf`, `takeTally`, `usageEntries` in the PURE block), so the count is code,
not the model's. The mark leaf counts itself in the phase it closes. `tokens` is
`leafTokens(result)`: the workflow runtime's `agent()` returns the agent's text or schema
object and no usage figure, and the only counter it offers, `budget.spent()`, is shared by
the main loop and every concurrent agent, so a delta of it is not one leaf's usage (the
REQ-742 spec attack, A3). `leafTokens` therefore returns `null` for every result the
runtime returns today, and the line reads `tokens: "-"`. The leaves dispatched after a
REQ's last mark (the in-flight phase of a halt, or phase 8's merge and close-out) are
flushed by the run-outcome emit leaf, which runs `record-agent-usage` before it emits; the
emit leaf itself belongs to no phase. The engine wrote no `startedAt` before this REQ; the
Step-0 lessons leaf, the state file's first writer, now stamps it with `record-phase --start`
(kept when present), so Phase 0's workflow interval starts after the worktree is created. Adding leaves changes the positional journal cache,
so a run started under the old script does not replay through this one; that is true of
every change that adds a leaf.

**ADR-6 — the exec engine (BR-4).** The exec session is one process running every phase,
and its own usage is recorded per message in its session transcript. A new optional adapter
field, `exec.usage_transcript: {root, file, record, timestamp, id, usage}`, says where it is
and how to read it; `tools/adlc/usage_record.py` reads it after the harness is reaped, bound
to the launch by the session id the launch's own stdout reported (as `denial_record.py`
binds, through `session_record.open_bound`: a regular file, no link, real path inside the
root). Claude Code 2.1.348's transcript (`$HOME/.claude/projects/<dir>/<session_id>.jsonl`)
writes `type: assistant` records with `timestamp` and `message.usage`, and writes one
message's usage on several records with one `message.id`; the reader counts each id once
(the last record's usage). A record's tokens are `input_tokens + output_tokens +
cache_creation_input_tokens + cache_read_input_tokens`. Each record is attributed to the
phase whose ADR-2 interval holds its timestamp, read from the primary-path state's
`phaseHistory`; a record outside every completed interval (the in-flight phase) is not
attributed and is counted in the read's log line. The engine writes one entry per phase,
`agent: "session"`, through `record-agent-usage --replace session`, at every terminal,
before `_emit`. A transcript that cannot be bound or read writes nothing and logs one line;
usage is telemetry and never changes the run's outcome. Only `harness/claude.yml` declares
the field; an adapter without it writes nothing. **Residual:** subagent transcripts are not
read (no fixture shows where this Claude Code version writes them), and only the last
launch's session id is read, so a resumed run's earlier launches are not counted.

**ADR-7 — `--cost` (BR-7).** POSIX `sh` + `awk`, as the rest of the reader. It keeps the
latest line per REQ (in file order, as every mode does), takes each line's
`"phaseSeconds":{...}` and `"phaseAgents":{...}` substrings, and prints one row per phase
0–8: `phase runs median_s p90_s median_tokens`, `no data` for a phase no line carries,
and `-` for tokens when no line carries a known total for it. Median of an even count is
the floor of the mean of the two middle values; p90 is the ⌈0.9·n⌉-th smallest. With
`--window <N>d` it is limited to the window, as the summary is. No existing mode changes.

## Lessons applied

- LESSON-626, LESSON-012: every new fact is written by code at the moment it occurs; the
  model relays nothing.
- LESSON-719: resume is decided from the progress record; the interval rule reads the
  history in order and never asks whether a key exists.
- LESSON-899: the new fences say beside them what must exist first.
- LESSON-906: the interval rule's must-not-fire neighbours (lite skips, escalations,
  repeated completions, a backwards clock) are tested in the same change.
- LESSON-934: the exec transcript is bound to the launch's own session id, never found by
  time or by a path the model names.

## Files

- `tools/delegate/run_outcome.py`, `tools/delegate/emit-run-outcome.sh`,
  `tools/delegate/tests/test_run_outcome.py`
- `tools/delegate/check-run-outcomes.sh`, `tools/delegate/tests/test_check_run_outcomes.py`
- `workflows/adlc-sprint.workflow.js`, `workflows/tests/helpers.test.js`
- `tools/adlc/usage_record.py`, `tools/adlc/harness_adapter.py`, `tools/adlc/sprint_exec.py`,
  `harness/claude.yml`, `tools/adlc/tests/test_usage_record.py`
- `proceed/phases-state.md`, `proceed/phases-telemetry.md`, `.adlc/context/architecture.md`,
  `tools/delegate/README.md`, `CHANGELOG.md`

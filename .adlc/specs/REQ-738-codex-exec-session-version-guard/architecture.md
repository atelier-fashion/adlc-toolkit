---
req: REQ-738
created: 2026-12-06
updated: 2026-12-06
---

# REQ-738 architecture: the Codex exec session-version guard

## Approach

One new standard-library module reads and binds a launch's session record; the adapter
declares where the record is; the engine stores the version each gate read and compares it
with the record after every launch. The rest of the engine is unchanged.

| Piece | Where | What |
|---|---|---|
| Reader | `tools/adlc/session_record.py` (new) | `check(spec, session_id, started, checked, home)` returns `{result, version, record, reason}`, `result` one of `match`, `version-moved`, `version-unconfirmed`. Pure apart from the read: the clock and the sleep are injectable, so the wait is tested without a real delay |
| Schema | `tools/adlc/harness_adapter.py` | `session_record` joins `_EXEC_KEYS`; `_exec_session_record` validates the seven keys (BR-1) beside `_exec_output` |
| Adapter | `tools/adlc/exec_adapter.py` | `ExecAdapter.session_record`, the declared block or None |
| Declaration | `harness/codex.yml` | the block, with the 2026-12-06 measurement in its comment |
| Engine | `tools/adlc/sprint_exec.py` | `_gate` reads `--version` once, passes it to `exec_verify.verdict` and stores it as `exec.checkedVersion`; `_launch_first` stores `exec.launchStarted` (epoch seconds, taken before the harness starts); `on_exit` and `close_out` call `_session_version` and act on a non-match |
| Fake | `tools/adlc/tests/fake_harness/exec_harness.py` | the jsonl profile writes a rollout for each new session and appends to it on a resume |

## Key decisions

### ADR-1: A module of its own, not the probe's transcript reader

REQ-725's `harness_probe.read_transcript` binds a different file shape (one directory, a
prompt record, tool-call records) and lives in the probe tool, which the engine does not
import. The binding rules are short, so `session_record.py` restates them for this record
rather than making the engine depend on the probe. The two share the id rule
(`^[A-Za-z0-9-]{1,64}$`) and the realpath, no-link and mtime checks by statement, and the
README names both.

### ADR-2: The version compared with is stored at the gate, not read again at exit

`_gate` already runs `--version` (through `exec_verify.recompute`). It now calls
`exec_verify.installed_version` and `exec_verify.verdict` itself, which is what `recompute`
does, and keeps the value it read on `run.exec["checkedVersion"]`. A second `--version` at
exit would compare with the version installed at exit, not the one the verdict was made for,
and an exit read by a later supervisor would have nothing to compare with. `recompute` is
unchanged for its other callers.

### ADR-3: A moved or unread version ends the run `failed`, with reason `other`

The probe's refusal writes nothing and stops the run. The engine's equivalent is the `failed`
terminal: trust revoked, render restored, no further launch, no gate, no `answer`. `blocked`
would let an `answer` relaunch, which is safe (the relaunch is read again) but invites a
retry that cannot succeed while Codex routes exec through another version. The run-outcome
reason stays `other`, so `run_outcome.py`'s closed list does not change, and the note names
`version-moved` or `version-unconfirmed`. Surviving stragglers keep their `blocked`, because
a live process is a person's to see, and the version note is added to the run's notes.

### ADR-4: The close-out reads the creating launch's record

A `codex exec resume` writes no `session_meta` (measured on this machine's 2026-11-23 and
2026-12-01 resumed rollouts). So the close-out finds the session's file by the id it resumed,
binds it with the close-out's own start as the mtime floor (the resume must have appended to
it), searches the dated directories of the creating launch's start as well as the
close-out's (the file stays where the session was first filed, so an approval days later
still finds it; Phase 5's finding), requires the resume's own output to name the session it
resumed, and compares the first record's version with the close-out gate's. The check runs after
the reap and the surface checks and before anything the close-out wrote is carried back or
pushed, through `_close_out_failed`, so the REQ's merge stands.

### ADR-5: Dated directories for both readings of the date

Codex names the directory for the session's start in its own local time, which need not be
the engine's (`TZ` is not passed to the child). The reader looks in the directory of every
date the launch's start and the read have in some time zone, UTC-12 to UTC+14, plus the
engine's local date: usually one to three directories. Exactly one matching file is required
across them. (Phase 5 widened this from local and UTC only.)

### ADR-6: The wait is two seconds

`codex exec` writes the first record before it prints `thread.started`, so a record absent at
exit is an anomaly. Two seconds, polled every 100 ms, covers a write not yet visible, and a
real launch pays nothing when the record is there.

## Testing

- `tools/adlc/tests/test_session_record.py`: the reader over a sandbox `HOME`, one case per
  BR-3 and BR-6 condition (AC-3 at the reader, every file byte-identical afterwards), the
  benign cases (a match, a late record through an injected clock, a garbage second line), and
  the loader refusals and acceptance (AC-6).
- `tools/adlc/tests/test_req738_session_version.py`: the engine with the fake, end to end: a
  match reaches the gate and merges with its close-out (AC-1, AC-5 benign), a mismatch fails
  the run (AC-2), no session id and no record fail it `version-unconfirmed` (AC-3), a
  relaunch is read again (AC-4), a close-out mismatch and a resume that appended nothing fail
  the close-out with no chore push (AC-5), and the fake's record keys are the fixture's
  (AC-7).
- The shipped `codex` block now carries the declaration, so every existing engine test on it
  exercises the guard through the fake's rollouts, which is the benign path at scale.

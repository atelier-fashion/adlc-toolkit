---
id: REQ-738
title: "The exec engine reads each Codex launch's own version from its rollout and refuses a run whose session ran on a version other than the one its verdict checked"
status: complete
deployable: false
created: 2026-12-06
updated: 2026-12-07
component: "adlc/sprint"
domain: "adlc"
stack: ["python", "yaml", "markdown"]
concerns: ["security", "verification", "harness-agnostic", "testing"]
tags: ["exec", "sprint-exec", "codex", "version", "self-update", "daemon", "rollout", "session", "transcript", "fake-harness"]
lane: "full"
lane_reason: "adds an optional key to the exec adapter schema that harness_adapter.py validates (criterion 1), changes what the exec gate trusts (criterion 2), and touches the engine, the loader, the Codex adapter, the fake and two READMEs, above max_files"
lane_forced: false
---

## Description

The exec engine (`adlc sprint-exec`, REQ-659, REQ-662) trusts a harness only on its
verdict: `exec_verify.verdict` compares the probe result's version with what the installed
binary reports (`<binary> --version`) and refuses an unverified harness at every launch,
relaunch and close-out (REQ-662 BR-11). The verdict is evidence for one version, and only
if the process that runs the session is that version.

On 2026-12-05, during the REQ-655 Codex dogfood, Codex's managed app-server daemon updated
itself from 0.166.0 to 0.174.0 in the middle of a TUI session, and `codex --version` kept
reporting 0.166.0 (REQ-655 `dogfood.md`, finding 1). On 2026-12-06 one `codex exec` launch
was measured with the daemon serving 0.174.0: its rollout's `session_meta` recorded
`originator: codex_exec` and `cli_version: 0.166.0`, and the daemon logged nothing. So
today `codex exec` runs in its own process, and the verdict's `codex --version` names the
version that runs the session.

Nothing holds that true. If a later Codex routes `codex exec` through the daemon, the
verdict would go on reading `codex --version` and would describe a version that did not run
the session, and no check would notice. That is the failure REQ-725 BR-1 closed for the
probe ("a result is for one harness version, and a run stops where the version moves"),
reached by another road.

Codex records the version of the process that created a session in the first record of the
session's rollout, `~/.codex/sessions/YYYY/MM/DD/rollout-<local time>-<session id>.jsonl`,
and the engine already reads each launch's session id from its `--json` stream
(`thread.started.thread_id`). This REQ makes the engine read that record after every launch
of a harness that declares one, bound to the launch the way REQ-725 BR-6 binds a
transcript, and refuse the run when the recorded version is not the one the launch's
verdict checked, or cannot be read.

A measurement made while writing this spec shapes the close-out rule (BR-8): a
`codex exec resume` appends to the session's existing rollout and writes no new
`session_meta`. Two resumed exec sessions on this machine (2026-11-23, a 25 h 48 min gap,
and 2026-12-01, a 2 h 27 min gap) each hold exactly one `session_meta`, at line 1, and no
record the resume appended names a version. So a resume's own process version is not
recorded anywhere, and the guard can only hold the session to one version: the one that
created it.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| ExecAdapter | session_record | struct or absent | new, optional, under `exec:`: where a launch's session record lies and how its version is read (BR-1). Absent on every adapter but `codex` |
| SessionRecord | root | string | a path that starts `$HOME/`, expanded with the engine's own `HOME`; the sessions root |
| SessionRecord | dirs | string | a `strftime` pattern of `%Y`, `%m`, `%d` and `/` only, naming the dated directory under `root` |
| SessionRecord | name | string | the file name, with exactly one `{session_id}` and at most one `*`, nothing else special |
| SessionRecord | record_type | string | the `type` the first record must carry (`session_meta`) |
| SessionRecord | id_key | string | dotted key path of the session id inside the first record (`payload.id`) |
| SessionRecord | version_key | string | dotted key path of the version (`payload.cli_version`) |
| SessionRecord | reported_as | string | how the binary's `--version` line spells that version, with one `{version}` (`codex-cli {version}`) |
| RunRecord (`exec`) | checkedVersion | string or null | new: the version the launch's own gate read from `<binary> --version`, set at the gate that admitted the launch (BR-4) |
| RunRecord (`exec`) | sessionVersion | struct | new, on adapters that declare `session_record`: `{version, record, result, reason}` for the last pipeline launch: the version read or null, the `~`-relative record path or null, and `match`, `version-moved` or `version-unconfirmed` (BR-5) |
| RunRecord (`exec`) | closeOutSessionVersion | struct | the same for the close-out's resume (BR-8) |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| session_version_read | a launch of an adapter that declares `session_record` exits and its record is read | REQ, launch, session id, the version read, the version checked, `result`, and the reason when not `match` |

## Business Rules

- [ ] BR-1: **The adapter declares the record; the engine names no harness.** An exec adapter may declare `exec.session_record` with the seven keys of the System Model, all required when the block is present. The loader refuses, naming the key: an unknown key, a `root` that does not start `$HOME/`, a `dirs` with anything but `%Y`, `%m`, `%d` and `/`, a `name` without exactly one `{session_id}`, with more than one `*`, or with `/`, `[`, `]`, `?` or another `{…}`, a `reported_as` without exactly one `{version}`, and a key path that is empty or has an empty segment. `harness/codex.yml` declares it from what codex-cli 0.166.0 records: `root: $HOME/.codex/sessions`, `dirs: "%Y/%m/%d"`, `name: "rollout-*-{session_id}.jsonl"`, `record_type: session_meta`, `id_key: payload.id`, `version_key: payload.cli_version`, `reported_as: "codex-cli {version}"`. No other adapter declares it, and no engine code branches on a harness name (REQ-658 BR-3). An adapter without the block launches, exits and is judged exactly as today. (informed by REQ-725, REQ-658)
- [ ] BR-2: **Every launch is read: the first, every relaunch, and the close-out's resume.** On an adapter that declares `session_record`, the engine reads the launch's session record after the harness process has exited and been reaped, and before anything decides the run's outcome from what the session did: before the halt at the merge gate, a `blocked` read from the working copy's state, a denial, a harness-ended turn or a completed phase. The relaunch an `answer` or an engine drain starts is a new session (`launch` template, a new thread) and is read as a first launch is. The close-out's resume is read under BR-8.
- [ ] BR-3: **The record is bound to the launch, as REQ-725 BR-6 binds a transcript.** The session id is the one that launch's own stdout reports through the adapter's `output.session_id`, and nothing else: never a path or id the model's text names, never a file found by scanning for one that mentions the run. The record is accepted only when all of these hold: the id matches `^[A-Za-z0-9-]{1,64}$`; the file lies in one of the dated directories `dirs` names for every date the launch's start and the read have in some time zone (UTC-12 to UTC+14; for the close-out, also the start of the launch that created the session), de-duplicated, and its name matches `name` with the id substituted; exactly one such file exists across them; its `realpath` is inside the `realpath` of `root`; it is a regular file and not a symlink, opened so a symlink swapped in after the check is refused; its modification time is at or after the launch's start; its first line, read up to `SESSION_RECORD_READ_CAP` bytes (1 MiB), ends within the cap and parses as one JSON object; that object's `type` is `record_type`; and its `id_key` value equals the session id. A record not found at exit is looked for again until a bound the architecture sets (2 s unless it finds a reason for another value), then read as absent. Only the first line is read. The file is never written, moved or deleted, and nothing under the home directory outside `root` is opened for this purpose.
- [ ] BR-4: **The version compared with is the one the launch's verdict checked.** At the verdict check that admits a launch (the first launch, a relaunch and the close-out, and the second check REQ-726 makes when a launch's sandbox commit mode changes), the engine records the version it read from `<binary> --version` as `exec.checkedVersion`. The record's version is compared with it after formatting through `reported_as`: equal strings are a match, and nothing else is. A launch admitted under `--allow-unverified` is compared with the version that gate read, whatever its verdict said. The comparison reads the stored value, so an exit read by a later supervisor process (a harness that outlived its supervisor, REQ-662 BR-5) compares with what the admitting gate read.
- [ ] BR-5: **A version that moved stops the run (`version-moved`).** When the bound record's version, formatted, differs from `checkedVersion`, the run never trusts the launch: it does not halt at the merge gate, is not left `blocked` for an `answer`, and no further launch starts for it. It ends `failed`, with trust revoked and the render restored as any failed run (REQ-662 BR-17), and a note that names both versions, the launch number and the session id, and says the verdict was made for a version that did not run the session. The run-outcome reason is `other`, so `run_outcome.py`'s closed reason list does not change, and the note carries `version-moved`. The exit checks, the Rule B violation records and the line events still run and are recorded before the outcome is decided, as on every exit. The only outcome that takes precedence is a surviving straggler, which leaves the run `blocked` as today, with the version problem added to its notes so the next launch cannot start unread (BR-2 reads it again).
- [ ] BR-6: **A version that cannot be read is not a version that matched (`version-unconfirmed`).** Each of these ends the run as BR-5 does, with `version-unconfirmed` and the failed condition named in the note: the launch's stdout carries no session id; the id fails the charset; no record file is found within the bound; more than one is found; a BR-3 binding condition fails; the first line is cut at the cap, does not parse, is not a JSON object, has another `type`, or has another id; the version key is absent, not a string or empty; or `checkedVersion` is absent or unread (REQ-725 BR-2: an unread version matches nothing). A launch whose stdout carries no session id is no exception, whatever else its output says. Before this REQ such a launch halted at the gate as one that cannot resume (a missing id is not a parse failure); on an adapter that declares `session_record` it now ends `failed`. A turn Codex ends itself after it started the session (BUG-305, BUG-309) carries its `thread.started`, so its record is read and, on a match, the run is `blocked` as today.
- [ ] BR-7: **A match changes nothing.** When the formatted version equals `checkedVersion`, the launch's outcome is what it is today, the same terminal, status, notes and run-outcome line, plus the `sessionVersion` field with `result: match`. A record that appears within the wait bound is a match like any other. A record whose later lines are malformed, long or unread is not a problem: only the first line is read.
- [ ] BR-8: **The close-out's resume holds the session to one version.** A `codex exec resume` appends to the session's existing rollout and records no version of its own (measured on codex-cli 0.166.0 rollouts, Description). So the close-out reads the same file's first record, the version of the launch that created the session, bound under BR-3 with the close-out's start as the modification-time floor, so a resume that appended nothing is not bound, and searched for in the dated directories of the creating launch's start as well, because the file stays where the session was first filed. The resume's own output must name the session it resumed. It is compared with the version the close-out's gate checked. A mismatch or an unread version fails the close-out as its other failures do: the REQ's merge stands, no chore commit is pushed and no chore PR is opened, and the reason names `version-moved` or `version-unconfirmed` and the condition. The resume's own process version stays unrecorded, so a resume routed through another version while the record stays as it was is not caught, and both READMEs say so.
- [ ] BR-9: **Recorded where a person reads the run.** `exec.sessionVersion` (and `exec.closeOutSessionVersion` for the close-out) carries the version read, the `~`-relative record path, the result and the reason. The engine's log carries one `session_version_read` line per read. The record path is written `~`-relative, never with the home directory spelled out.
- [ ] BR-10: **Nothing else moves.** `exec_verify.verdict`, `adlc harness doctor`, the probe tool and its result files, the render, every other adapter and every other exec outcome are unchanged. No launch, resume or relaunch argv changes, and the engine passes the harness nothing new. New Python is standard library only. (informed by REQ-725 BR-16)
- [ ] BR-11: **Tested with the fake, and no real launch.** Every rule here is exercised under pytest with the exec fake harness on a sandbox `HOME`. The fake's jsonl profile writes a rollout for each new session in codex-cli 0.166.0's shape, a first `session_meta` line whose `payload.id` and `payload.cli_version` it takes from the session id and the scenario's version (by default the version its own `--version` reports), and a resume appends to that file without a new `session_meta`. A committed, trimmed fixture holds the record's shape, and a test holds the fake's first-record keys to it. No test, and no step of this REQ's implementation or review, launches a real `codex`. (informed by REQ-725 BR-15, LESSON-847)
- [ ] BR-12: **Documentation ships in the same change.** `README.md`'s Codex section and `tools/adlc/README.md` say what the guard reads, what it refuses with which name, that only the creating launch's version is recorded for a resume, and that a run refused by it can be started again once `codex --version` names the version the sessions run on. REQ-655's `dogfood.md` finding 1 records the guard as built, and `CHANGELOG.md` carries the entry.

## Acceptance Criteria

- [ ] AC-1: Benign path. On the Codex-shaped fake adapter with `session_record` declared, a run whose fake records the version its `--version` reports reaches the merge gate (`awaiting_approval`) exactly as the same run without the declaration does, and its run record holds `sessionVersion.result: match` with a `~`-relative record path. A record the fake writes 1 s after the process exits is read and matches. A record whose second line is garbage still matches. (BR-3, BR-7)
- [ ] AC-2: A fake that records `cli_version` 0.174.0 while `--version` reports 0.166.0 ends the run `failed`, not `awaiting_approval` and not `blocked`, with a note naming both versions, `version-moved`, the launch and the session id; trust is revoked and no further launch starts. The same mismatch on a run whose state says `blocked` also ends it `failed`. (BR-4, BR-5)
- [ ] AC-3: Each of these ends the run `failed` with `version-unconfirmed` and the condition named: no `thread.started` event; a session id of `../x`; no record file; two files matching the id in the searched directories; a record that is a symlink to a file inside the root; a record outside the root reached through a symlinked dated directory; a record older than the launch's start; a first line over the cap; a first record with another `type`; a first record with another id; a first record without `cli_version`; and an unread `checkedVersion`. In none of them is any file under the sandbox `HOME` written by the engine's read, and the record files are byte-identical afterwards. (BR-3, BR-6)
- [ ] AC-4: A relaunch after `answer` is read as a first launch: a relaunch whose new session records a different version ends the run `failed`, and one that matches proceeds as before. (BR-2)
- [ ] AC-5: The close-out. A resume that appends to the session's rollout and whose first record matches the close-out gate's version opens and merges the chore PR as today. A rollout whose first record names another version fails the close-out with `version-moved`, the REQ's merge stands, and the mock forge shows no chore branch push and no chore PR. A rollout the resume did not append to (its modification time before the close-out's start) fails it with `version-unconfirmed`. (BR-8)
- [ ] AC-6: The loader refuses each malformed `session_record` of BR-1 with an error naming the key, and accepts `harness/codex.yml`. A `grep` finds `session_record` declared in `harness/codex.yml` only, and no new harness-name branch in `tools/adlc/sprint_exec.py`. On the adapters without the block (claude, and the Codex-shaped fixture without it), the existing exec launch tests pass unchanged. (BR-1, BR-10)
- [ ] AC-7: A test fails when the fake's first rollout record uses keys for the type, the id or the version that differ from the committed fixture's, and the fixture carries no home path and no instruction text. (BR-11)
- [ ] AC-8: `pytest` over the exec test files and the adapter loader tests passes, the docs tests pass, `sh tools/lint-skills/check.sh` is clean, and no test invokes a `codex` outside the sandbox `PATH`. (BR-10, BR-11)
- [ ] AC-9: `README.md`'s Codex section and `tools/adlc/README.md` carry the BR-12 items, `dogfood.md` finding 1 says the guard is built, and `CHANGELOG.md` has the entry. (BR-12)

## External Dependencies

- None. Standard library only.

## Assumptions

- The rollout's dated directory is named for the session's start in local time, as the 2026-12-05 dogfood's file shows (`2026/12/05/rollout-2026-12-05T13-01-32-…` for a 21:01:32Z start). Searching both the local and the UTC date of the launch's start and of the read covers a session that starts near midnight in either reading, so the guard does not depend on which one Codex uses.
- The first record of every codex-cli 0.166.0 rollout is the creating process's `session_meta`, and a forked subagent's rollout adds the parent's as a second record (seen on the 2026-12-05 `lite-reviewer` rollout). The first record is the launch's own, so the rule reads only it.
- The largest first record on this machine is about 20 KiB (741 rollouts read on 2026-12-06), so a 1 MiB cap leaves room for growth, and a record that outgrows it is refused by name rather than read in part.
- `codex exec` writes the rollout's first record before it prints `thread.started`, so a record absent at exit is an anomaly, and the short wait covers a write not yet flushed.

## Open Questions

- [ ] Should `adlc harness doctor` read the newest exec session record and report a mismatch before any run? Not in this REQ: the guard is per launch, and the doctor reads no session.

## Out of Scope

- The interactive TUI path and its daemon. Nothing the toolkit renders for it depends on the version (REQ-655 `dogfood.md`, finding 1).
- Switching off Codex's daemon updates (`[features] daemon_updates`).
- The probe tool. Its own version rule is REQ-725 BR-1.
- A new run-outcome reason. The note carries `version-moved` or `version-unconfirmed`, and the reason stays `other`.

## Retrieved Context

- REQ-725 (spec, score 17): Probe run integrity: one harness version per result, proof of submission from the harness's own transcript
- REQ-662 (spec, score 14): Exec adapters for Copilot CLI, Codex, Gemini CLI and Cursor, accepted only on passing REQ-664 probes
- REQ-736 (spec, score 12): Copilot probe rows for the merge-fence deny and for reads of the toolkit
- REQ-732 (spec, score 12): Copilot CLI adapter on probe evidence
- REQ-659 (spec, score 12): /sprint exec engine
- REQ-726 (spec, score 12): On Codex an exec session's own work stays inside the sandbox
- REQ-682 (spec, score 11): Skill fences run under `/sprint --exec` without widening what the model can run
- REQ-655 (spec, score 10): Codex CLI harness adapter
- LESSON-935 (lesson, score 10): A measured env-prefix fail voids every prefix-pass restore
- REQ-720 (spec, score 10): A blocked exec run is answered with a one-time token
- REQ-658 (spec, score 10): Antigravity CLI adapter
- REQ-719 (spec, score 10): The exec engine's open findings from its first real run
- REQ-664 (spec, score 10): Harness capability probes
- REQ-707 (spec, score 10): A `runner-prefix` variant for the `fence-vs-allowlist` probe
- LESSON-847 (lesson, score 10): A probe reads `refused` only with proof the command was submitted, taken from the harness's tool-record fields

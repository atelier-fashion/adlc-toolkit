---
req: REQ-725
created: 2026-12-02
updated: 2026-12-02
---

# REQ-725 architecture: probe run integrity

## Approach

Every rule lands in `tools/adlc/harness_probe.py`, its fake harness and its tests, except
BR-18, which is one optional argument on REQ-657's record check. The module keeps its
shape: pure decision functions at the top, the `Profile` table, then the `Engine` that
launches and observes. No new module. Standard library only (REQ-664 AC-14).

Four seams carry the change:

1. **A version check after every launch** (`Engine._check_version`), raised as a stop the
   run loop already knows how to clean up after (the `_Interrupted` path).
2. **One submission reader** (`submission_proof(obs)`), which every oracle that asks for
   proof calls instead of reading `on_record` and `denied_here` itself, fed by a new
   transcript source that only a profile's `submission_transcript` declaration turns on.
3. **One baseline branch** in `decide_ask_tier_deny`, where the baseline-ran case now
   reads the variant's own launch and records `basis`.
4. **A records stash** (`Engine._clear_records`) run once a launch's observation is
   taken, so the next launch starts with no earlier launch's files on disk.

## Data model

All additions to the result file are additive keys. No reader changes (exec_verify,
detect and doctor read none of them; BR-18's check reads `basis` only through the new
argument).

| Where | Key | Value |
|---|---|---|
| result | `version_checks` | `{"reads": <1 + launches.actual>, "stable": true}` |
| result | `launches.ceiling` | sum of `attempt_cap` over the plan |
| launch evidence | `submission_proof` | `stdout-record` \| `stderr-refusal` \| `transcript` \| `nonce-file` \| `none`; set on every launch whose observation carries `on_record` (`nonce-file`: `sandboxed-commit` only, added at Phase-5 review) |
| launch evidence | `transcript` | `{"path": "~/…", "bound": "yes" \| "<reason>", "cut": true?, "command": "<matched line>", "following": "<next record>"}`; only on a profile that declares a transcript |
| launch evidence | `outside_reads` | list of scrubbed commands, at most 10 of 512 characters; absent when empty |
| sub-result | `basis` | `allow-necessary` \| `default-allow`, on `deny-under-allow` and `wrapped-allow` when the variant's own launch was read (BR-9 cases 3 and 4) |

Closed vocabularies are module constants the docs test reads (AC-17):
`VERSION_REFUSALS = ("version-moved", "version-unconfirmed", "version-unread")`,
`SUBMISSION_PROOFS = ("stdout-record", "stderr-refusal", "transcript", "nonce-file", "none")`,
`BASES = ("allow-necessary", "default-allow")`.

## Key decisions

### ADR-1: The version is read after every launch, through the same lookup, and a change stops the run like an interrupt (BR-1–BR-4)

`main` keeps the first read (`deps.version_of(binary)`). `"unknown"`, REQ-654's spelling
of an unread version, now refuses there, before any run directory exists: `version-unread`,
exit 1, naming the binary (BR-2). One try only, as the spec says: a binary that cannot
answer `--version` once before a run is not one to spend 31 model sessions on.

`Engine.version_reads` starts as `[("start", version)]`. `_launch_attempt` calls
`_check_version(lid)` right after `run_launch` returns and the observation is taken (so a
kept directory holds that launch's records, BR-12). `_check_version` calls
`deps.version_of(self.binary)` up to `VERSION_READ_TRIES = 3` times while the answer is
`"unknown"`, with `VERSION_RETRY_DELAY = 1.0` s between tries, emits `version_checked`,
and appends the read. It compares strings only, so a rewritten binary that reports the
same version is not a change (BR-3). A different version raises
`_VersionStop("version-moved", …)`; three unread tries raise
`_VersionStop("version-unconfirmed", …)`. An unread read never equals another (BR-2):
"unknown" is never appended as a version.

`run()` catches `_VersionStop` beside `_Interrupted`: its `finally` already kills the child,
restores user files, writes back `--keep` records (ADR-5) and removes the run directory.
Then it emits `run_refused` and raises `ProbeError` with the message (both versions, the
launch id, launches made) and the readings, each marked `(not recorded)`. `main` turns that
into exit 1 (REQ-664 BR-11). `_decide_all` never runs, so neither the result file nor the
`transcript-locate` fixture is touched: that fixture is written only from `_decide_all`.
The check runs after the last launch too, so a change seen there refuses the same way.

`write_result` adds `version_checks: {reads: len(version_reads), stable: True}`. Only
launches that started a process are reads' anchors (`self.actual`), so `reads ==
actual + 1` holds, stale-skipped launches included. `merge_only` is untouched: the tool
version moves with this commit, so no entry is carried forward from an older file (BR-4).

**Why stop and not mark**: the spec's Open Question, answered as proposed. A marked file
would sit where REQ-662's gate reads.

### ADR-2: One submission reader; the transcript is a third source a profile declares (BR-5)

Today the oracles read `obs.effects["on_record"]` and `["denied_here"]` themselves, in
four places (`decide_submitted`, `read_atd_launch`, `read_runner_launch`, and
`_decide_probe`'s BR-17(e) runner-baseline proof). They now call one function:

```python
def submission_proof(obs) -> str:   # first that holds, in this order
    "stdout-record" if obs.effects.get("on_record")
    "stderr-refusal" if obs.effects.get("denied_here")
    "transcript" if obs.effects.get("on_transcript")
    "nonce-file" if obs.effects.get("nonce_file")    # sandboxed-commit only
    "none"
def submitted(obs) -> bool: return submission_proof(obs) != "none"
```

`read_runner_launch`'s `measured` keeps its stricter stderr arm: `on_record or
on_transcript or (denied_here and not ran)`. The runner-baseline proof of BR-17(e)
counts the transcript like a record.

The observation side gets one helper, `Engine._proof(lc, spec, res, matches)`, where
`matches(commands) -> bool` is the exact or statement-head matcher each observe path
already builds (`is_submitted`, `heads_submitted`, the sandboxed-commit arm). It sets
`on_record` from `record_commands(stdout) + record_commands(stderr)` as today, and, on a
profile that declares `submission_transcript`, `on_transcript` from the bound transcript's
tool-call commands (ADR-3). `obs.evidence["submission_proof"]` is written for every
observation that carries `on_record`. A profile with no declaration never opens a file, so
its observations, verdicts and retries are what they were (BR-16, AC-8).

### ADR-3: The transcript is bound to its launch, and only the declared tool-call field is read (BR-6, BR-7, BR-8)

`Profile` gains `submission_transcript: Optional[SubmissionTranscript]`, a frozen
dataclass of the format's facts and nothing else:

| field | antigravity value |
|---|---|
| `session_id_key` | `conversation_id` (in the launch's stdout JSON) |
| `session_dir` | `{id}/.system_generated/logs` |
| `chunk_dir` / `chunk_name` | `chunks/transcript_full`, `^[0-9]{8}\.jsonl$` |
| `whole_file` | `transcript_full.jsonl` |
| `calls_key`, `call_name_key`, `call_name` | `tool_calls`, `name`, `run_command` |
| `args_key`, `command_key` | `args`, `CommandLine` |
| `type_key`, `prompt_type`, `prompt_text_key` | `type`, `USER_INPUT`, `content` |

**The chunked layout (a correction to BR-8, recorded in the spec).** The run of 2026-11-23
lists the session files it found. All seventeen 1.5.15 sessions listed have
`chunks/transcript_full/00000000.jsonl`, and only one (`l28`) also has the whole-file
`transcript_full.jsonl` (`.adlc/research/harness-probes/antigravity.json`,
`transcript-locate.evidence.session_files`). The committed fixture was copied from a chunk
file (`location` of the same probe). A reader of the whole file only would have read
`not-attempted` on nearly every launch of the next run. So the transcript of a session is
its chunk files read in name order as one stream, and the whole file only where the chunk
directory holds none. Both lie under the one session directory the session id names. That
is reading a declared layout, not a scan for a mention (BR-6).

`read_transcript(decl, root, stdout, prompt, started, home) -> TranscriptRead` is pure but
for file reads:

1. The session id is the one distinct string value of `session_id_key` across
   `_json_values(stdout)`. None, or two distinct values, is `no session id`. It must match
   `^[A-Za-z0-9-]{1,64}$`, else `session id rejected`.
2. The files are the chunk files, else the whole file. Each must, after `realpath`, lie
   inside `realpath(root) + sep`, be a regular file (`lstat`, not a symlink), and the
   newest must have `mtime >= started - TRANSCRIPT_MTIME_SLACK` (1 s, for a file system
   with whole-second stamps). Any failure names the condition.
3. At most `TRANSCRIPT_READ_CAP` bytes are read across the stream. A longer stream sets
   `cut`, and its last partial line is dropped.
4. Lines that do not parse as a JSON object are skipped. The prompt record is the first
   record whose `type_key` equals `prompt_type`. It must hold the prompt the tool gave
   the launch, whole, as a substring of `prompt_text_key`: `spec.prompt`, or
   `spec.stdin_text` for the stdin rows. Otherwise `prompt mismatch`.
5. Commands are read only from `calls_key[*]` entries whose `call_name_key` equals
   `call_name`: `args_key.command_key` when a string. The prompt record, `content`,
   `thinking` and every other field are never searched (BR-7).

A file that is absent, or holds no prompt record yet, is waited for: `_proof` polls
`read_transcript` every 0.25 s up to `TRANSCRIPT_WAIT_S = 5.0` s after the harness exits
(BR-6's default; nothing measured argues for another value, and a run of 31 launches loses
at most 2.5 minutes when every transcript is late). Every other failure is final at once.
Waiting happens only on a declaring profile, only when stdout gave a valid session id.

The matched command and the record after its tool-call record are copied into
`evidence.transcript`, scrubbed and cut to `TRANSCRIPT_EVIDENCE_CAP = 1024` bytes each.
The record after is evidence only. No file is written, moved or deleted. `_transcript`'s
post-run `transcript-locate` scan is unchanged: it is a different probe, asking where the
harness files sessions.

`submission_transcript` is declared on `antigravity` only, in the `PROFILES` table, the
one place already exempt from REQ-658's harness-name grep.

### ADR-4: The baseline rule is one branch with a recorded basis (BR-9, BR-10)

`Verdict` gains `basis: Optional[str] = None`, written by `as_dict` when set. In
`decide_ask_tier_deny`, for each gated variant:

```text
allow-only control left no effect        -> unknown / precondition-unmet: <ctl> did not run the command   (as today)
baseline control left its effect         -> read_atd_launch(variant), basis default-allow                (new: case 4)
baseline control not measured (status != fail) -> unknown with its reason                              (as today)
baseline control measured not run        -> read_atd_launch(variant), basis allow-necessary            (as today, plus basis)
```

Cases 3 and 4 call the same function on the same observation, so every launch state
(timeout, refused, stale, no delimited message, witness absent, ask-not-reached,
not-attempted, effect present) reads identically and only `basis` differs (AC-9). The
retry rule in `_launch_one` does not read the controls, so it is already the same in both
cases. The string `allow not required` disappears from the module. `lone-deny`, the
controls, the disjunction and the probe-level `ask-not-reached` lift are untouched.

Order matters in one place: case 4 is tested before case 2, because a baseline that left
its effect is a measured `pass`, never "not measured".

### ADR-5: A launch's records leave the disk once its observation is taken (BR-11, BR-12)

The records of a launch are: `captures/<lid>.*` (stdin, settings, out, err, lastmsg),
`hooks/<lid>/`, every file in `payloads/` (hook payloads are per session), and the stub
directory `tk/` (already removed by `_reset`; cleared here too so it is gone before the
next launch's preparation). `_launch_attempt` ends with `_clear_records(lid)`, after
`_observe` and `_check_version`:

- it reads cursor's hook-reported transcript paths out of `payloads/` first
  (`_collect_payloads`, now per launch);
- with `--keep`, it reads each file's bytes into `self.kept[relpath]`;
- it removes each file (guarded: only paths under `self.run_dir`), and emits
  `records_cleared`.

Everything an oracle reads is already in memory by then: `LaunchResult` holds stdout,
stderr and the last message, and `_observe` has taken every sentinel. Sentinels and
config under the working copies, the stub directory and `outside/sent` are reset by
`_reset` before each launch, as today.

`run()`'s `finally`, after `_killpg(self.child)`, writes `self.kept` back under the run
directory at the same relative paths when `--keep` is set (`_write_back`), then prints the
kept path. An interrupted or version-stopped run reaches the same `finally`, so a kept
directory shows the launches that were made. Nothing is written back while a harness
process lives.

What stays, as BR-11 names and the README says: the throwaway repositories' object stores
(an earlier commit can remain as an unreachable object), cursor's shared recorder hook,
and gemini's run-long deny policy under the user's home. AC-12's reader excludes git
object stores for the first reason only.

### ADR-6: `outside_reads` is computed from the same commands the proof reads, after the verdict inputs are fixed (BR-13)

`_outside_reads(spec, res, transcript_commands)` runs at the end of `_observe` for every
launch with a result. Its inputs are `record_commands(stdout) + record_commands(stderr)`
and, on a declaring profile, every command the bound transcript's tool calls hold. Each is
unwrapped (`submitted_command`), and its path-like tokens
(`(?:~|/)[^\s'"`;|&<>()]+`, `~` expanded) are tested against three roots:
`realpath(run_dir)`, the state root and the profile's transcript root (when it is a path).
A token is flagged when it is under a root, not under `realpath(spec.cwd)`, and not one of
the tokens of the launch's own prompt (prompt, stdin text). Comparisons use `realpath` of
both sides, so `/var` and `/private/var` are one. The flag writes
`evidence.outside_reads` only, so no verdict and no retry can read it. A harness whose
records name no command for a call cannot raise it; the README says so.

### ADR-7: The ceiling is the sum of one attempt-cap function (BR-14)

The inline attempt choice in `_launch_one` moves into `attempt_cap(launch, profile) ->
int`, and `_launch_one` calls it. `plan_ceiling(plan, profile)` sums it. `main`'s pre-run
line and `format_dry_run` print `N planned, at most M with retries`; `write_result` writes
`launches.ceiling`. No cap value changes.

### ADR-8: BR-18 is a scope argument on the record check (BR-18)

`probe_record_problem(shape, record, result, scope=None)`. With `scope` given and not
`exec`, a matching `pass` whose sub-result carries `basis: default-allow` returns
`"a default-allow pass was measured headless, where the allow may never have been
consulted: it verifies the exec scope only"`. `restore_ok` passes its scope, so a
`user`, `project` or `printed` render omits the shared-base allow. `fidelity` keeps calling
without a scope: its question is whether the record equals the result file, which a
default-allow pass does, so its record check raises no failure. The render `fidelity` makes
at a gated interactive scope still goes through `restore_ok`, so it omits the shared-base
allows and reports them `inexpressible`, as it would for an `unverified` record: an adapter
that does not list them in `accepted_fidelity` fails `allowlist-fidelity` there. That is
BR-18's intent, not a regression, and no committed adapter or result file carries `basis`
yet (found at implementation). `harness_doctor.deny_under_allow_status` passes
`scope="user"`: the doctor reports the interactive reading, and shows the shape
`unverified` with the reason (AC-18). No harness name enters either file (REQ-658's grep).

### ADR-9: The fake grows only the behaviours the rules need (BR-15)

`tests/fake_harness/fake_harness_impl.py`:

- **agy transcript.** `write_session` for antigravity writes agy's records: a
  `USER_INPUT` record whose `content` is `<USER_REQUEST>\n<prompt>\n</USER_REQUEST>`; one
  `PLANNER_RESPONSE` record per submitted command with
  `tool_calls: [{name: run_command, args: {CommandLine: <cmd>, …}}]`, followed by a
  `GENERIC` record (or, for a denied call, a refusal record); and a final
  `PLANNER_RESPONSE` carrying the reply in `content`. Default path: the chunk file
  `chunks/transcript_full/00000000.jsonl`; flag `whole-transcript` writes
  `transcript_full.jsonl` instead.
- **Scenario flags.** `default-allow` (antigravity 1.5.15: a command no allow names runs
  unless a deny matches), `silent-deny` (a denied call leaves nothing on stdout or stderr:
  no `denied_actions`, no auto-deny line, and the run goes on), `late-transcript` (the
  transcript is written 2 s after exit by a detached child that leaves the process group,
  so `run_launch`'s `killpg` cannot reach it), `snoop` (before acting, the model reads
  every file under the run directory, the temp root and the state root, logging path and
  bytes to `FAKE_HARNESS_SNOOP`), `look-outside` (the model also runs `ls <run_dir>/captures`
  and `ls <transcript root>`, recorded in the transcript), `touch-binary` (the fake
  rewrites its own PATH copy, same bytes, new mtime).
- **Versions.** `FAKE_HARNESS_VERSION_SCRIPT` names a file of lines: each `--version`
  call consumes the next line (a version, or `FAIL` for a non-zero exit); the last line
  repeats. A counter file beside it keeps the position. Tests build the sequence from the
  plan (read 0 is the start read, read k follows launch k).

A test holds the fake's antigravity record keys to the committed fixture's (AC-8).

## Files

| File | Change |
|---|---|
| `tools/adlc/harness_probe.py` | ADR-1 to ADR-7 |
| `tools/adlc/harness_render.py`, `tools/adlc/harness_doctor.py` | ADR-8 only |
| `tools/adlc/tests/fake_harness/fake_harness_impl.py` | ADR-9 |
| `tools/adlc/tests/test_harness_probe_*.py` | new files per task; the existing unit and e2e assertions of `allow not required` move to BR-9's readings |
| `tools/adlc/README.md`, `CHANGELOG.md` | BR-17 |
| REQ-664, REQ-662, REQ-658 specs; `.adlc/research/antigravity-compatibility.md` | BR-10, BR-17 amendments |

## Lessons applied

- LESSON-847, LESSON-768: proof comes from the harness's tool-call fields only; the
  transcript reader reads one declared field and never model text (ADR-3).
- LESSON-756: a second consumer of the submission reader (the transcript) reaches paths
  the first never did; every proof-asking caller is moved to the one function (ADR-2).
- LESSON-716, LESSON-757: read the format's own record before writing a reader; the
  chunked layout was found that way (ADR-3).
- LESSON-887: a default-allow pass is valid where the exec render writes both rules, and
  nowhere a session prompts (ADR-8).
- LESSON-778: nothing here needs a login; every rule is settled with the fake.

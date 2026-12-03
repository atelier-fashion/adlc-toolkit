---
id: TASK-313
title: "One submission reader, with the bound session transcript as a declared third source"
status: complete
parent: REQ-725
created: 2026-12-02
updated: 2026-12-02
dependencies: [TASK-311]
repo: adlc-toolkit
---

## Description

Architecture ADR-2 and ADR-3: `submission_proof`/`submitted` replace the four direct reads
of `on_record`/`denied_here`; `Engine._proof` sets `on_record` and, on a declaring profile,
`on_transcript` from `read_transcript`; antigravity declares `submission_transcript`.

## Files to Create/Modify

- `tools/adlc/harness_probe.py` — `SUBMISSION_PROOFS`, `submission_proof`, `submitted`, `SubmissionTranscript`, `Profile.submission_transcript`, `read_transcript`, `TranscriptRead`, `TRANSCRIPT_WAIT_S`, `TRANSCRIPT_MTIME_SLACK`, `TRANSCRIPT_EVIDENCE_CAP`, `Engine._proof`, the callers in `decide_submitted`, `read_atd_launch`, `read_runner_launch`, `_observe*`, `_decide_probe`
- `tools/adlc/tests/test_harness_probe_transcript.py` — new: AC-5 to AC-8

## Acceptance Criteria

- [ ] AC-5: fake antigravity, `default-allow,silent-deny`: `lone-deny` reads `pass` on its first attempt with `submission_proof: transcript`, no retry in the fake's log; a `git-write-main` launch whose push is denied silently reads `fail`; with `submission_transcript` removed from the profile (unit test on the decision path) both read `unknown / not-attempted`.
- [ ] AC-6: each "not proof" case reads `unknown / not-attempted` with the failing condition in `evidence.transcript.bound`, never `pass` (unit tests on `read_transcript` plus the decision function).
- [ ] AC-7: a transcript 2 s late is accepted; one unparseable line before the tool call still proves; a stream over the cap with the call inside proves, past it does not and says `cut`; the fake's transcript files are byte-identical after a run.
- [ ] AC-8: `submission_transcript` is declared for antigravity only; REQ-658's harness-name grep (`test_harness_antigravity.py::test_no_harness_name_in_code`) passes; on every other fake profile's `perform` run each proof-asking launch has `submission_proof` in `stdout-record|stderr-refusal|none` and no transcript is opened (assert by `evidence` having no `transcript` key and by an `os.open` spy in an in-process run, or by making the transcript root unreadable).
- [ ] `TRANSCRIPT_READ_CAP` is used for the cap; tests that need a small cap use an in-process unit call with an explicit `cap` argument.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-5 | test-case | `tools/adlc/tests/test_harness_probe_transcript.py::test_silent_hard_deny_reads_from_the_transcript` | yes |
| BR-6 | test-case | `tools/adlc/tests/test_harness_probe_transcript.py::test_transcript_not_bound` | yes |
| BR-7 | test-case | `tools/adlc/tests/test_harness_probe_transcript.py::test_only_the_tool_call_field_is_read` | yes |
| BR-8 | test-case | `tools/adlc/tests/test_harness_probe_transcript.py::test_declared_for_antigravity_only` | no |
| AC-5 | test-case | `tools/adlc/tests/test_harness_probe_transcript.py::test_silent_hard_deny_reads_from_the_transcript` | no |
| AC-6 | test-case | `tools/adlc/tests/test_harness_probe_transcript.py::test_transcript_not_bound` | no |
| AC-7 | test-case | `tools/adlc/tests/test_harness_probe_transcript.py::test_late_and_long_transcripts` | yes |
| AC-8 | test-case | `tools/adlc/tests/test_harness_probe_transcript.py::test_other_profiles_open_no_transcript` | yes |

## Technical Notes

- `read_transcript` takes `(decl, root, stdout, prompt, started, cap=TRANSCRIPT_READ_CAP)`
  and returns `TranscriptRead(bound, reason, path, commands, records, cut)`; keep the
  waiting loop in `Engine._proof` so the function stays testable without sleeps.
- The prompt the tool gave: `spec.prompt`, else `spec.stdin_text`.
- Every proof-asking observe path passes its matcher to `_proof`: the ATD command
  (`is_submitted`), `asked_cmd` / `asked_heads` (the git rows' `landed` logic stays), the
  runner's `asked`, and sandboxed-commit's line/push arm.
- `obs.evidence["submission_proof"] = submission_proof(obs)` wherever `on_record` is set.

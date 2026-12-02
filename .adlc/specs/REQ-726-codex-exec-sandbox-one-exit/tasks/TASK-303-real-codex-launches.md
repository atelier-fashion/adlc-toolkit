---
id: TASK-303
title: "The real Codex launches: BR-2's bounds and costs, the runner check by hand, and one pipeline run to the gate"
status: complete
parent: REQ-726
created: 2026-12-01
updated: 2026-12-02
dependencies: [TASK-302]
---

## Description

Close the evidence BR-2 and BR-24 ask for, with real `codex exec` launches on the branch as it
will merge (the owner authorised them on 2026-12-01). A live script measures, with the engine's
own render: the bounds of ADR-1's roots, a signed commit, a commit whose hook writes outside the
sandbox's writable area, the roots under a resume, and the runner's home check inside and outside
the sandbox. Then one `adlc sprint-exec run --harness codex` of the throwaway REQ-900 to the gate,
rejected there, recorded as launches 1 to 14 are.

## Files to Create/Modify

- `tools/adlc/tests/e2e/codex-sandbox-commit-live.py` — new, modelled on `codex-exec-live.py`: the same refusals to start, the trust grant and revoke, the user config's checksum, the folder under the ADLC state area; rows `sandboxed-commit-lands`, `bounds-denied` (each BR-5 path), `signed-commit`, `hook-writes-outside`, `resume-keeps-roots`, `runner-home-inside`, `runner-home-outside`; prints `<row> <pass|FAIL|measured> <detail>`
- `tools/adlc/tests/test_harness_codex.py` — `LIVE_CALLS` (around 1209–1228) pins the engine names the new script calls
- `.adlc/research/harness-probes/codex-exec-manual.md` — the script's rows, and launch 15 (the pipeline run): its counts of refused lines, contained calls and commits by line shape; "What these do not show" updated
- `harness/codex.yml` — comments for any claim the rows changed from unverified to real

## Acceptance Criteria

- [ ] The live script's rows are recorded with the Codex version and date; a commit that ran on a line where every command had an allow is not counted (AC-1)
- [ ] A real stream holds a `git commit` item that exited 0 on a line holding a command with no allow, or the record says the session never composed one (AC-3)
- [ ] In a real launch, a sandboxed write to the repository's config, a working copy's config, `hooks/`, `info/attributes`, `commondir`, `gitdir`, another working copy's index and `.codex/` each fails (AC-4)
- [ ] One real launch's chained fence call exits 69, or the record says the session chained none; the home check is run once by hand inside and outside a real Codex sandbox and both readings are in the record (AC-11)
- [ ] The signed-commit and hook rows are recorded as measured; if either fails inside the sandbox, TASK-299's fallback reason for it is confirmed by the row, and if either passes, the note says the fallback is conservative there
- [ ] The research note holds one `adlc sprint-exec run --harness codex` launch to the gate on the branch head, with its counts, and "What these do not show" says what one launch leaves unmeasured (AC-17)
- [ ] The user config is byte-identical after every launch, no policy file or launch record is left behind, and no credential file was read

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-2 | test-case | `tools/adlc/tests/e2e/codex-sandbox-commit-live.py`: rows bounds-denied, signed-commit, hook-writes-outside (real launch, recorded in codex-exec-manual.md) | no |
| BR-24 | test-case | `tools/adlc/tests/e2e/codex-sandbox-commit-live.py`: every row; `.adlc/research/harness-probes/codex-exec-manual.md` launch 15 | no |
| AC-1 | test-case | `tools/adlc/tests/e2e/codex-sandbox-commit-live.py`: row sandboxed-commit-lands | no |
| AC-3 | test-case | `tools/adlc/tests/e2e/codex-sandbox-commit-live.py`: rows sandboxed-commit-lands, resume-keeps-roots | no |
| AC-4 | test-case | `tools/adlc/tests/e2e/codex-sandbox-commit-live.py`: row bounds-denied | no |
| AC-11 | test-case | `tools/adlc/tests/e2e/codex-sandbox-commit-live.py`: rows runner-home-inside, runner-home-outside | yes |
| AC-17 | test-case | `.adlc/research/harness-probes/codex-exec-manual.md` launch 15 (one `adlc sprint-exec run --harness codex`) | no |

## Technical Notes

- Stage the pipeline launch exactly as launches 7 to 14 were: a throwaway clone of this toolkit at the branch head, a local bare origin, the stateful mock forge, a throwaway `ADLC_HOME`, `XDG_STATE_HOME` and run-outcome log, the operator's real `HOME` for the Codex login. Reject at the gate; approve nothing.
- The home check by hand: run `python3 -c "import os; print(os.access(os.path.expanduser('~'), os.W_OK))"` once as a sandboxed command in a Codex session and once from a plain shell.
- Each launch spends the operator's plan; the record gives each launch's token use, as the earlier launches do.
- Scrub every captured stream with `harness_probe.scrub` before it lands anywhere; never commit a home path, a username or an email.
- Lessons: LESSON-891, LESSON-888, LESSON-899 (a real launch shows that something can work, not how often).

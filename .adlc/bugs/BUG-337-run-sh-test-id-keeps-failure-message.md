---
id: BUG-337
title: "test_baseline.py's run-sh parser keeps a check's whole FAIL text as its test ID, so a check whose message carries a random path reads NEW on every run"
status: resolved
severity: medium
created: 2026-12-16
updated: 2026-12-16
component: "tools/adlc"
domain: "adlc"
stack: ["python", "shell"]
concerns: ["correctness", "verification", "test-gate"]
tags: [test-baseline, run-sh, test-id, full-suite-gate, targeted-mode, false-failure, req-743]
introduced_by: [REQ-743]
attribution: derived
regression_tests: []
regression_waiver: ""
---

## Description

REQ-743's test baseline judges a branch by comparing failing test IDs with the
integration branch's: a failure is `NEW` only when its ID is absent from the baseline.
That works only if a test's ID is the same on every run.

For `run-sh` suites (`partials/tests/run.sh` and its `*.test.sh` harnesses),
`parse_run_sh` in `tools/adlc/test_baseline.py` (line 244 at `4cf9e47`) builds the ID
from the whole text after `FAIL: `:

```python
tid = f"{cur[0]}:{cur[1]}:{m.group(2).strip()}"
```

Harnesses print a check's name and its diagnostics on the same line, for example:

```
FAIL: recheck collision renumber command (got: WARNING: merged-artifact scan could not run for REQ in '/tmp/idalloc.J4m2QP/repos/proj' ...
```

The `got:` part contains a `mktemp` directory, so the ID differs on every run. A check
that fails identically on the base and on the branch therefore has two different IDs,
and the diff reports it as `NEW`. The full-suite gate then sends the run back to
Phase 5 Step C for a failure the branch did not cause, and after two returns hands it to
the operator.

`parse_pytest` does not have this problem: it keeps only the node ID before ` - `.

## Reproduction Steps

1. In an environment where `partials/tests/id-alloc.test.sh` fails (see BUG-338: a git
   whose `init.defaultBranch` is unset or `master`), run `adlc tests gate` (or `diff`)
   on any branch that touches nothing under `partials/`.
2. Read the verdict lines.

## Expected Behavior

Checks that fail the same way at the base read `still`, and the gate passes on them.

## Actual Behavior

Each such check reads `NEW`: REQ-747's first full-suite gate reported 33 `NEW` id-alloc
and id-recheck failures that also failed on `main`. REQ-747 passed only by re-running
the gate with `init.defaultBranch=main` set for the test command, which hides this bug
rather than fixing it.

## Environment

- Platform: every engine that runs REQ-743's targeted mode or full-suite gate
- Version: adlc-toolkit `main` at `4cf9e47`

## Evidence

- REQ-747's run (session report, PR #465 body): gate attempt 1 had 33 id-alloc/
  id-recheck `NEW` lines whose IDs embed `/tmp/idalloc.*` paths; the same checks fail
  on a clean `origin/main`.
- Reproduced here: `bash partials/tests/id-alloc.test.sh` with git's default branch
  unset prints 21 `FAIL:` lines, 16 of them containing a `/tmp/` path.
- `git log -S'_RUNSH_LINE' -- tools/adlc/test_baseline.py` attributes the parser to
  `0714516` (REQ-743).

## Root Cause

Prior lessons consulted:
- LESSON-615 — One interpreter rule must check the package, not the interpreter, and must reach every call site
- LESSON-963 — A check on another module's output must be tested against that module's writer, not a shape remembered from reading it
- LESSON-971 — A check that free text names a path must match whole path tokens, not substrings: a short cited path is inside almost any longer one
- LESSON-961 — A state step that records a claim about an artifact must check the artifact, or the session's word becomes the gate
- LESSON-780 — A mock returns the shape its author assumed: run each new forge field once, read-only, against the real CLI

`parse_run_sh` (`tools/adlc/test_baseline.py:244-268` at `15c8937`, REQ-743) built a
run-sh test ID from everything after `PASS: ` / `FAIL: `. The harnesses under
`partials/tests/` put no separator between a check's name and what it saw. The shared
`check()` helper prints `<name> (= <actual>)` on a pass and
`<name> (expected '<want>', got '<actual>')` on a failure. Other helpers print
`(got: …)`, `(no '…' in: …)`, `(missing '…' in: …)`, `(found '…')`, `(rc=…)`,
`(stderr: …)`, `(out: …)` and similar. This caused three problems:

1. A failure whose diagnostics held a `mktemp` path got a new ID on every run, so the
   diff read a failure shared with the base as `NEW` (the reported symptom).
2. A check's PASS and FAIL lines never had the same ID. A check that moved from failing
   to passing read as one vanished failure plus one unrelated pass, so a `check()`
   assertion was never reported as `fixed`.
3. A few names carry the `mktemp` directory in the name itself
   (`hooks.test.sh`'s `case_session_record_transcript_contained: $tp — …`,
   `regression-check.test.sh`'s `dotdot_root_goes_to_engine: '$dir/…'`). Cutting at the
   diagnostics still leaves a per-run ID there.

LESSON-963 applies: the fix's tests build their run-sh input from real failing lines and
from a fixture harness that uses the harnesses' own `pass`/`fail`/`check` helpers, not
from a remembered shape. LESSON-971 applies in spirit: the rule matches whole diagnostic
openers, not any ` (`.

**Rule chosen.** A check's ID ends before its first diagnostic parenthetical. That is ` (`
followed by a digit (a measured value: `(1s)`, `(200, 201)`), `= `, `expected`, `got`,
`no '`, `missing '`, `found '`, `rc`, or a label of one or two words and then `=` or `: `
(`(stderr: `, `(git ran: `, `(veto=`). Any `mktemp`
directory still in the name then reads `<prefix>.XXXXXX`. That covers
`/tmp/<prefix>.<6+ alphanumerics>`, macOS's `/var/folders/…/T/…`, and paths under
`$TMPDIR`. Cutting at the first ` (` was rejected because it merges distinct checks:
`auto github (https)` and `auto azure-devops (ssh)`, `… is not read (transcript_path)`
and `… (cwd)`, and the three `interpreter rule (REQ-654): …` checks.

**Checked against real output.** `partials/tests/run.sh` was run twice on the same
`origin/main` checkout (`15c8937`), in this environment where `id-alloc.test.sh` fails
(BUG-338). The first run stood in for the base and the second for the branch:

| ID rule | failing (base / branch) | NEW | still | IDs not in both runs |
|---|---|---|---|---|
| old: whole text | 156 / 155 | **33** | 122 | 264 |
| new: `runsh_check_name` | 156 / 155 | **0** | 155 | 4 |

The old rule reproduces REQ-747's 33 false `NEW` failures exactly. The four IDs that still
differ come from how two harness checks are written, not from diagnostics, and both pass
here:
- `id-alloc.test.sh` prints `ASSUME two-clone race: one wins 1, the other gets 2 (…)` on a
  pass and `ASSUME two-clone race 1/2 (got …)` on a failure, so its pass and failure names
  differ.
- `hooks.test.sh` prints `… an open stdin ended in 3s, inside timeout_s`, with the timing
  inside the name rather than in parentheses.

The first run printed 8,454 PASS/FAIL lines, and the rule merges exactly one pair of
checks among them.
It is in `tests-diff.test.sh`, whose two `select|0` rows print the same three check names.
They differ only in the verdict value: `(= tests-select: targeted)` and
`(= tests-select: whole)`. Their other two checks already shared a name before this
change. The merged ID fails if either row fails, so no failure is hidden. Giving those
rows distinct names would change the harness, which is out of scope here
(`partials/tests/` is being changed under BUG-338).

**No message store.** `Result` keeps only sets of IDs, and `parse_pytest` drops its
` - <message>` the same way. The full line stays in the suite's own output and is not
copied into the baseline.

**Cached baselines.** The cache key is `<baseSha>-<toolSha16>`, and `toolSha` hashes
`test_baseline.py` (`TOOL_FILES`). The parser change produces a new key, so a baseline
cached under the old IDs is never compared with the new ones. The old file is simply
never read again.

## Resolution

`parse_run_sh` now builds `<shell>:<harness>:<check>` from `runsh_check_name(text)` instead
of the whole text. That is the line up to its first diagnostic parenthetical, with
`mktemp` directories masked. Since two lines can now share an ID, a `FAIL:` line wins over
a `PASS:` line with the same ID, as in `parse_pytest`. The module docstring and
`tools/adlc/README.md` document the ID format. The harnesses are unchanged.

## Regression Test

(filled by /bugfix when the project sets `bugfix.regression_test: required`; stays empty
when regression tests are off for the project)

## Files Changed

- `tools/adlc/test_baseline.py`: adds `_RUNSH_DIAG`, `_mask_mktemp` and `runsh_check_name`.
  `parse_run_sh` uses them, and a failure now wins over a pass with the same ID. The
  docstring documents the ID format.
- `tools/adlc/tests/test_test_baseline_select.py`: BUG-337 parser tests.
  - A real `id-alloc` failing line, run with two different `/tmp/idalloc.*` paths, gives
    one ID.
  - Each `check()` PASS/FAIL pair reads `fixed`.
  - Names with their own parentheses stay distinct.
  - `mktemp` directories inside a name are masked.
- `tools/adlc/tests/test_test_baseline_diff.py`: BUG-337 end-to-end `diff --full` on a
  fixture `run.sh` suite. Its harness uses the shared helpers and prints a `mktemp` path.
  A failure shared with the base reads `still` (exit 0), and one that starts passing reads
  `fixed`.
- `tools/adlc/README.md`: the run-sh ID format and how the cache is invalidated.

## Deployment

- Merged: PR #470, squash commit `0f0f553`, on 2026-12-16.
- No deploy target. The toolkit is not deployed through Cloud Run or iOS, so the fix
  takes effect when an installed toolkit updates to `0f0f553` or later. Baselines
  cached under the old engine hash are not reused.
- Lesson: `.adlc/knowledge/lessons/LESSON-973-a-test-id-names-the-test-not-its-output.md`.
- Follow-ups, left to harness owners because `partials/tests/` was out of scope:
  `id-alloc.test.sh`'s two-clone race check prints different names on a pass and on a
  failure, `hooks.test.sh` puts a timing in a check's name (`ended in 3s`), and
  `tests-diff.test.sh`'s two `select|0` rows print the same check names.

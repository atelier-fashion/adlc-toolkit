# REQ-743 — Architecture: test baseline, targeted selection and the full-suite gate

## Approach

One stdlib engine, `tools/adlc/test_baseline.py`, decides every test question the
pipeline asks: which suites a repo has, which tests a change can affect, what already
fails at the base, and what is new. People run it as `adlc tests <verb>`; skill fences
reach it through one partial, `partials/tests-diff.sh`, which runs the installed
toolkit's copy (ToolkitRoot), never the branch's (BR-1, LESSON-718). The model never
re-diffs a log: it reads the engine's verdict line and exit code.

The pipeline uses it in two modes:

- **targeted** (`adlc tests diff --base <ref>`): `task-implementer` step 7, `/proceed`
  Phase 4 step 4 and Phase 5 Step C run only the tests `TestMap` selects for the
  branch's changed paths, compared with the baseline, and gate each commit on the exit
  code (BR-5).
- **full** (`adlc tests gate --base <ref> --state <state>`): one run of every suite after
  Step C and Step D, before Phase 6, on the committed tree (BR-6). The engine records
  each gate attempt in the state file and says what happens next (BR-11), so a resume
  decides from the record, not from memory (LESSON-719).

## Components

### `tools/adlc/test_baseline.py` (new, stdlib only, plus sibling `harness_yaml.py` and `adlc_home.py`)

**Runner registry (BR-8, the one place).** `RUNNERS` maps a runner name to how a suite of
that kind is run for a selection and how its output becomes test IDs:

| runner | selector | test ID | ran |
|---|---|---|---|
| `pytest` | a test file (repo-relative) or `*` | pytest node ID from `-rA` summary lines (`PASSED`/`FAILED`/`ERROR <nodeid>`) | passed + failed + errors |
| `run-sh` | a harness file name (`lane-check.test.sh`) or `*` | `<shell>:<harness>:<check>` from `PASS: <check>` / `FAIL: <check>` lines; a harness that exits non-zero with no `FAIL:` line fails as `<shell>:<harness>` | PASS + FAIL lines, plus one per harness that printed neither |
| `node-test` | a test file or `*` | `<file>::<test name>` from TAP `ok` / `not ok` lines | ok + not ok lines |
| `lint-skills` | `*` only | `<check>:<file>` from `file:line: check: message` findings (line dropped, so an edit above a finding does not renew it) | the `scanned N SKILL.md file(s)` count |
| `command` (any other runner a config names) | `*` only | the suite name itself: whole-suite pass/fail (BR-8 fallback) | 1 when the command ran |

A `run-sh` selection runs each selected harness directly under each installed shell of
`bash zsh /bin/sh dash`, as `run.sh --inner` does, with `ADLC_TEST_SHELL` set and the
same variables unset; `*` runs `run.sh` itself.

**Suites.** Discovered in the tree under check, then extended or overridden by the
`tests.suites` block of `.adlc/config.yml` **read at the base commit** (`git show
<baseSha>:.adlc/config.yml`), so a branch cannot redefine its own gate (BR-1). Discovery:

- a directory named `tests` holding `test_*.py` → a `pytest` suite named by its parent
  (`tools/adlc`); a `tests` directory inside another suite's `tests` belongs to it;
- a directory named `tests` holding `*.test.js` → a `node-test` suite (`workflows`);
- `<dir>/tests/run.sh` → a `run-sh` suite (`partials`);
- `tools/lint-skills/check.py` → the `lint-skills` suite.

Skipped while walking: `.git`, `.worktrees`, `.claude`, `node_modules`, `__pycache__`,
`fixtures`, and any directory under a discovered `tests` directory.

**TestMap (BR-4).** Built-in naming rules, then `tests.map` entries from the base
config, which extend them:

- a changed file inside a suite's `tests` directory: a test file selects itself; any other
  file there (conftest, helper, fixture, `run.sh`) selects the whole suite;
- a changed `<dir>/<stem>.<ext>` whose suite is `<dir>/tests` (pytest, node-test, run-sh)
  selects `test_<stem>.py`, `test_<stem>_*.py`, `<stem>.test.js` or `<stem>.test.sh` there,
  with `-` and `_` treated as one;
- `lint-skills` runs in every targeted run (it is cheap) but covers no path, so a skill
  edit still selects every suite unless something else maps it (LESSON-742);
- a changed path no rule covers selects **every** suite (whole);
- a selector naming a test file absent from the branch's tree is dropped; if that leaves a
  suite with nothing while a changed path still maps to it, that suite runs whole (BR-4,
  adversary A6). A deleted path selects nothing of its own.

`adlc tests select --base <ref>` prints the selection without running anything.

**Base SHA (BR-1, BR-7).** `git merge-base HEAD <ref>`, where `<ref>` is the full ref
`refs/remotes/origin/<integrationBranch>` the caller passes. A branch that merges the
integration branch moves its merge-base, and the next run uses the new SHA's baseline.

**Baseline cache (BR-1, BR-10).** One JSON file per key at
`<ADLC_HOME>/cache/test-baselines/<baseSha>-<toolSha[:16]>.json`, outside every working
copy. `toolSha` is the SHA-256 over the running engine's own files (`test_baseline.py`,
`harness_yaml.py`, `adlc_home.py`), read from the copy that runs. The record:

```json
{"baseSha": "…", "toolSha": "…", "suites": {"tools/adlc": {"runner": "pytest",
  "covered": ["tools/adlc/tests/test_lane_check.py"], "failing": ["…::test_x"],
  "ran": 41, "builtAt": "2026-12-15T…Z"}}}
```

`covered` is the list of selectors run at base, or `["*"]`. A selection is answered from
the entry only for selectors the entry covers (`*` covers all); the rest is built in a
detached worktree at `baseSha` (`git worktree add --detach` into a temporary directory,
removed after, never the REQ's worktree) and merged in. A whole-suite request on an entry
that covers only files builds the suite whole and replaces it. A test file absent at base
is covered with no failures: every failure in it is new.

Writes take a `mkdir` lock beside the file (stale after 30 minutes), re-read the file
under the lock, merge (union of `covered` and `failing` per suite, so coverage never
shrinks), write a temporary file and `os.replace` it (BR-1, adversary A5). Readers never
lock: `os.replace` means they see the old file or the new one. Building runs outside the
lock, so two builders of one key may both build; the merge keeps both.

A baseline that cannot be built (base SHA not present, worktree add fails, a runner that
cannot start at base) is reported as `baseline: unavailable — <reason>` and the run
continues without one (BR-9).

**Diff (BR-2, BR-3, BR-8, BR-9).** For each selected suite: run the selection on the
branch's working tree, then compare IDs with the baseline entry:

- `new` = failing on the branch, not in the baseline's failing set (exact ID, BR-2);
- `fixed` = in the baseline's failing set for a covered selector, passing on the branch;
- `still` = failing in both;
- a `command`-runner suite that fails is always `new` (BR-8, adversary A4);
- a suite that ran zero tests is `vacuous` (BR-3).

Output, first line the verdict:

```
tests-diff: pass | fail | unjudged | error
base <sha12> (merge-base with <ref>); baseline <built N suites | cached | unavailable — reason>
suite <name>: ran=N new=N fixed=N still=N [vacuous]
NEW <suite> <id>
FIXED <suite> <id>
UNJUDGED <suite> <id>          (no baseline)
```

Exit: `0` pass, `1` fail (a new failure or a vacuous suite), `3` unjudged (no baseline
and at least one failure, BR-9: never 0, never 1), `2` error (usage, not a git work tree,
no `--base`, the engine inside the tree under check). An error is never a pass.

**Gate (BR-6, BR-9, BR-11).** `adlc tests gate --base <ref> --state <state>` runs `diff
--full`, refuses a dirty tree (exit 2: the gate runs on the committed tree, LESSON-947),
appends `{at, baseSha, verdict, newFailures}` to the state key `testsGate.attempts`, and
prints one action line:

```
tests-gate: pass                          exit 0
tests-gate: back to Step C (failure 1 of 2)   exit 1
tests-gate: test failures — ask the operator (solo) or end blocked (/sprint)   exit 3
```

Attempt counting reads the record: a `fail` attempt is the first or second return to
Step C, the third `fail` is exit 3; an `unjudged` attempt is exit 3 at once (adversary
A3: Step C cannot supply a baseline). A `pass` closes the record. Under `/sprint` the
same exit 3 ends the run `blocked`; solo it is a question (the existing "test failures"
error handling, not a halt point).

### `partials/tests-diff.sh` + `partials/tests-diff.md` (new)

`adlc_tests <select|diff|gate> [args]` runs `<ToolkitRoot>/tools/adlc/test_baseline.py`
through `_adlc_forge_python` with `-E`, exactly as `partials/regression-check.sh` runs
its engine, passes stdout and the exit code through when the first line is a verdict
that code means, and otherwise prints the two-line error contract and returns 2. The
engine refuses (exit 2) when its own directory is inside the tree under check. The
`.md` is the contract other skills read.

### Skill and agent text

- `agents/task-implementer.md` step 7, and its rules: run targeted mode through the
  partial; commit only on exit 0; a `fail` names the new failures to fix; `unjudged`
  is reported, not committed past silently.
- `proceed/phase-4-implementation.md` step 4: the same, with the fence.
- `proceed/SKILL.md` Phase 5 Step C item 1: targeted mode after each fix cluster; and a
  new short **Full-suite gate** paragraph after Step D's "Record the fixes", before the
  end-of-phase log, pointing at the companion. Kept under the 500-line budget; REQ-744
  edits Step A only.
- `proceed/phases-tests.md` (new companion): the targeted fence, the gate fence, the
  exit-code table and the loop back to Step C.
- `proceed/phases-state.md`: the additive `testsGate` key.
- `.adlc/context/conventions.md`: a new "Test runs in the pipeline" section (REQ-744
  edits other sections).
- `tools/adlc/README.md`: the `tests` command.

### Workflow engine (`workflows/adlc-sprint.workflow.js`)

`implementPrompt`, `fixFindingsPrompt` and `fixPassTwoPrompt` name targeted mode and
the commit gate. A new `fullSuiteGate(id, P, worktree, repos)` runs between `verify()`
and `openPRs()`: one I/O leaf runs the gate fence and returns `{exit, verdict, detail}`
(`TESTS_GATE` schema); the pure `testsGateNext(exit)` maps it to `pass`, `fix` or
`blocked`; `fix` runs one `task-implementer` leaf with the new failures, then the gate
again. `blocked` returns `blocked(id, 'test-failures', …)`. The loop is bounded by the
engine's record (at most two fixes), and the workflow also caps its own loop at three
gate leaves so a leaf that never records cannot spin.

## ADRs

**ADR-1 — One engine, read from ToolkitRoot.** Every rule with a right answer (suites,
map, IDs, cache, diff, gate counting) is Python with tests, not prose (LESSON-012).
The partial runs the installed copy, so a branch that edits the engine does not change
its own verdict (BR-1, AC-3); the tool hash comes from the running copy, so an engine
change invalidates old baselines.

**ADR-2 — The base is the merge-base, not the tip.** Comparing a branch with a tip it
does not contain charges it for fixes it never received (adversary A2). The merge-base
is what the branch's tree is built on; merging main moves it (BR-7).

**ADR-3 — Coverage-keyed cache entries.** BR-10's lazy, partial builds make "is this test
in the baseline" depend on what was run at base. Each entry lists its selectors, and a
test outside them is never read as passing at base (adversary A1).

**ADR-4 — Exit 3 is its own outcome.** A run without a baseline cannot say new or old;
exit 0 would pass a regression and exit 1 would loop to Step C, which cannot fix it. The
gate sends it to the operator at once (BR-9).

**ADR-5 — Config from the base commit.** `tests.suites` and `tests.map` are read from
`.adlc/config.yml` at the base SHA, the same rule `regression_check.py --base` uses, so
a branch cannot map its own changes away from tests. Discovery reads the branch's tree,
so a test the branch adds is found.

**ADR-6 — Toolkit-shaped discovery stays data.** The four discovery rules and the
`lint-skills` suite are rows in the registry, not branches in callers; a consumer project
with another layout declares `tests.suites` and `tests.map`.

## Testing

- `tools/adlc/tests/test_test_baseline.py`: a fixture git repo with a `pytest` suite (two
  tests failing at base, one new failing test on the branch), a `run-sh` suite and a
  `command` suite; cases for AC-1 to AC-9, BR-8's fallback, the lock/merge, the dirty-tree
  refusal and the gate's attempt counting. `ADLC_HOME` points at `tmp_path`; the fixture
  never reaches the network.
- `partials/tests/tests-diff.test.sh`: the wrapper's pass-through and error contract
  under every shell `run.sh` drives, registered on its own line (LESSON-738).
- `workflows/tests/helpers.test.js`: `testsGateNext`, and the gate's place between
  `verify` and `openPRs` in the source.
- `tools/lint-skills`: the skill text, the dispatch paragraph and the line budget.

## Lessons applied

LESSON-718 (a gate never runs the tree's own copy), LESSON-616 (targeted while building,
full once at the end), LESSON-947 (the gate runs on a committed tree), LESSON-719 (resume
from the record), LESSON-782 (no test asserts a file is unchanged against main),
LESSON-738 (own line in `run.sh`), LESSON-742 (skill edits run partials harnesses),
LESSON-846 (pin locations in tests with stubbed git).

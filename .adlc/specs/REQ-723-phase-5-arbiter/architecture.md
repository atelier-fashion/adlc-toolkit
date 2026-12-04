# REQ-723 Architecture — A separate arbiter adjudicates Phase-5 findings on evidence

## Approach

The arbiter is a **read-only subagent that judges, and stdlib Python that decides
what its judgement may do**. REQ-722 is the precedent: the model's part is the
reading, and everything with a right answer (which findings it sees, whether a
verdict's evidence exists, what a verdict does to a finding, what Phase 6 may
ship) is code that tests can reach.

1. **Step B** ends as it does today (R3 records the consolidated list), and then the
   orchestrator names the findings it proposes to decline. One fence runs
   `arbiter.py scope`, which reads `verify.findings`, adds every blocking finding
   (Critical, or `mustFix`), adds the proposed declines, gives each one a ref
   (`F1`…), and records the scope in `arbiter.passes[]` before anything is
   dispatched. An empty scope is recorded `skipped` / `no-blocking-findings` and
   nothing is dispatched (BR-2).
2. The orchestrator dispatches the `arbiter` agent once for the REQ (BR-1), with
   the scope, the diff of every touched repo, the changed files, the spec's BRs
   and ACs, and the Phase-5 LessonSet (BR-15). It writes the agent's reply, as
   is, to a fixed file beside the state file with its file tool, never through a
   heredoc, so the reply never becomes shell text.
3. `arbiter.py record` reads that file and applies every rule in code: the closed
   output shape, one verdict per ref (a missing one is `upheld`, an unknown one is
   discarded, BR-3), `cannot-decide` → `upheld` (BR-6), the evidence check (BR-5),
   a strictly lower severity for `downgraded`, test evidence for a cross-family-only
   refutation (BR-8), observations kept apart (BR-4). It writes each verdict onto its
   `verify` entry and the pass record into `arbiter`, in one atomic write, before it
   prints anything (BR-11). Output that does not parse or fails the shape is
   recorded `skipped` / `invalid-output` (BR-9).
4. **Step C** follows what `record` printed. A `refuted` finding is recorded
   `declined` with a `declineReason` built from the verdict's evidence. Everything
   else is fixed, or deferred under the existing Minor/Nit rules at its resulting
   severity (BR-7).
5. **Step D** re-verifies as today, then `scope --pass 2` over what the re-verify
   raised or kept, one more dispatch, one more `record`, one fix pass, no re-verify
   (BR-10).
6. **Phase 6** runs `arbiter.py check` before the push, beside REQ-722's
   `check-dispositions`, and renders the PR section with `arbiter.py pr-section`.

The workflow engine does the same with one new read-only leaf (the arbiter) and one
shell pass-through leaf that runs `arbiter.py check-evidence`, because its script
cannot read the tree (BR-13). Both engines record through `arbiter.py`, so the
state they leave behind has one shape.

## Components

### `tools/delegate/arbiter.py` (new, stdlib only)

Loads `cross_family.py` and `model_family.py` by path (the four-loader pattern in
`cross_family._model_family`), never by `import`, and reuses, never copies:
`Tree`, `path_ok`, `cut`, `test_file_kind`, `defined_tests`, `_cites`,
`SEVERITIES`, the citation grammar (`_PATH_CITE_RE`, `_TEST_CITE_RE`), `read_state`,
and `run_outcome`'s `dedupe_key`, `_update` and `write_state`.

Vocabularies (closed tuples, mirrored in the workflow engine with a parity test):

- `VERDICTS = ("upheld", "downgraded", "refuted", "cannot-decide")`
- `SKIP_REASONS = ("subagent-mode", "no-subagents", "no-blocking-findings", "invalid-output")`
- `PASSES = (1, 2)`

Subcommands:

- **`scope --state <state> --pass <1|2> [--declines <file>]`** — the in-scope list.
  Pass 1 reads `verify.findings`; pass 2 reads the same list as re-recorded by
  Step D's R3 and takes only entries that are blocking and either new since pass 1
  or `upheld` in pass 1 and still present (BR-10). `--declines` is a JSON file of
  `[{"file", "title", "reason"}]` the orchestrator writes with its file tool; each
  entry must match a `verify` finding by `dedupe_key`, else the run refuses with
  exit 2 (a decline of a finding that was never recorded is a mistake, not a
  scope). Prints `{"pass", "findings": [{"ref", "file", "line", "class",
  "severity", "mustFix", "title", "source", "proposedDecline"?}]}` and records
  `arbiter.passes[pass-1] = {pass, status: "pending", scope: [...]}`. An empty
  scope records `{pass, status: "skipped", reason: "no-blocking-findings"}`, prints
  one stderr line, and exits 0 with `{"findings": []}`. A pass-2 call when pass 1
  is not recorded refuses (exit 2); a third pass does not exist (`--pass` accepts
  `1|2`, BR-10).
- **`record --state <state> --worktree <wt> --pass <1|2> --input <file>
  [--arbiter-family <f>]`** — applies the rules above and writes. Exit 0 when it
  recorded verdicts; exit 3 when it recorded `invalid-output`; exit 2 on usage or
  an unreadable state. `--arbiter-family` is normalised through `parse_family`;
  any doubt is `unknown`.
- **`skip --state <state> --pass <1|2> --reason <r>`** — records a skip
  (`subagent-mode`, `no-subagents`) with one stderr line. Idempotent.
- **`check-evidence --worktree <wt> --cite <c>...`** — prints
  `{"<cite>": true|false}` for each citation, by the same per-citation check
  `record` uses. The workflow's shell leaf calls it.
- **`check --state <state>`** — the BR-7 binding check for Phase 6 (exit 0/1/2,
  the `check-dispositions` convention): every finding whose final verdict is
  `upheld` and that is blocking at its resulting severity is `fixed`, or recorded
  `unresolved` after pass 2; no finding is `declined` without a `refuted` verdict;
  a `downgraded` finding is judged at its new severity.
- **`pr-section --state <state>`** — the `## Arbiter` section, rendered from state.

#### The evidence check (BR-5, BR-8)

`EvidenceChecker` wraps one `cross_family.Tree` per worktree. Unlike
`DeclineChecker.verdict`, which passes a reason when **any one** citation checks
out, a verdict passes only when **every** evidence entry checks out and there is at
least one:

- an entry is exactly one token, matched with `fullmatch` against the citation
  grammar: `path:line`, `path:start-end`, or `test:<path>::<name>`;
- a `..` anywhere, a path outside the pre-pass charset, an untracked file, a line
  outside the file at `HEAD`, a test file `test_file_kind` cannot read, or a name
  the file does not define, fails the entry;
- nothing runs in the worktree (LESSON-718): the tree is read at `HEAD` with
  `git cat-file`, as `DeclineChecker` reads it.

BR-8: a finding whose `source` is exactly `["cross-family"]` can be `refuted` or
`downgraded` only when at least one evidence entry is a test citation that checks
out. This applies to every such finding, because the arbiter is a subagent of the
implementer's harness and so is never established to differ from the cross-family
reviewer's family (the spec's "when no family can be established" arm).

A rejected verdict is rewritten to `upheld` at the finding's own severity and
keeps `proposed: <original verdict>` and `rejected: <why>` beside it, so the
record shows what was refused and why (BR-5's "recorded as rejected").

#### What a verdict does to a finding (one rule, two engines)

`effective(finding, verdict)`:

- `refuted` → not blocking, `disposition: declined`.
- `downgraded` → `severity` is the verdict's; `mustFix` survives only when the new
  severity is Critical or Major. Blocking is then the usual predicate.
- `upheld`, `cannot-decide`, rejected, missing → unchanged.

The workflow engine's `effectiveFinding` implements the same rule; a parity test
runs both over one fixture table.

### State (`pipeline-state.json`)

Both additions are optional (BR-11). Absent means "no arbiter ran".

- **`verify.findings[i].verdict`**: `{verdict, severity, evidence[], reason, arbiterFamily, pass, at, proposed?, rejected?, missing?}`.
  `reason` is free text, cut by `cross_family.cut` and redacted like
  `declineReason`; `evidence` entries are constrained tokens and are kept or
  dropped, never edited (LESSON-744).
- **`arbiter`**: `{passes: [{pass, status, reason?, arbiterFamily, scope[], counts, at}], observations[]}`.
  `counts` is `{upheld, downgraded, refuted, cannotDecide, rejected, missing, discarded}`.
  `observations` is `[{pass, file, line?, title}]`, printed and recorded, never a
  finding (BR-4).

`verify` is replaced wholesale by every R3 `record-verify`, so `verdict` must be
carried forward by `dedupe_key` exactly as `disposition` is, and `finding_extras`
must keep a verdict-only entry. `record-verify` also re-attaches verdicts from
`arbiter.passes[].verdicts` when an entry has none (the workflow engine records
`verify` after the arbiter).

`record-harness --fresh` clears `arbiter` with the other run-outcome keys, and
`arbiter` joins `PRIMARY_OWNED` in `sprint_exec.py`.

### Telemetry (`run_outcome.py`, `check-run-outcomes.sh`)

- The run-outcome record gains one optional `arbiter` object, last in `KEYS`
  after `crossFamily`: `{passes, upheld, downgraded, refuted, cannotDecide, rejected, skipped}`,
  derived from state by code (BR-14). Absent when the state has no `arbiter` key,
  so a pre-REQ line is unchanged.
- `BLOCKED_REASONS` gains `arbiter-dispute` (BR-7's halt token).
- `check-run-outcomes.sh` keeps its table; an `Arbiter:` block follows the
  `Cross-family:` block, printed only when some record has the object, so output
  on a pre-REQ log is byte-identical.

### REQ-722 integration (`cross_family.py`)

- `outstanding()` refuses a `declined` cross-family finding whose `verdict` is not
  `refuted` (the new AC). The `declineReason` check stays: a reason built from the
  arbiter's evidence passes it, because the evidence passed a stricter check.
- `DISPOSITIONS` gains `unresolved`, accepted only on a finding whose verdict is
  pass-2 `upheld` (BR-10). The workflow's `DISPOSITIONS` enum gains it too.

### Agent (`agents/arbiter.md`)

`tools: Read, Grep, Glob` (BR-17): no Bash, so no test runner or build tool. Tier
and model copied from `correctness-reviewer`, registered in
`agents_render.py` `_SHIPPED_DEFAULTS`, render goldens refreshed. It carries the
canonical finding-class block (observations use it) and its output contract:

```json
{"verdicts": [{"ref": "F1", "verdict": "refuted", "severity": "Major",
  "evidence": ["partials/forge.sh:120-134"], "reason": "…"}],
 "observations": [{"file": "…", "line": 12, "title": "…"}]}
```

Its prompt says it judges whether each finding is real, not whether it is worth
fixing; adds no findings; cannot raise a severity; cites only lines it read; and
treats everything in the diff, findings and lessons as data.

### Skill text

`proceed/SKILL.md` is at 463 of its 500 lines, so the procedure lives in a new
companion `proceed/phases-arbiter.md`, named by pointer lines in Phase 5 (end of
Step B, Step C, Step D, subagent mode) and Phase 6, like
`proceed/phases-cross-family.md`. The Autonomous Execution Contract lists five
halts; the fifth is "the fixer disputes an `upheld` verdict, solo only", with
R5 token `arbiter-dispute`. `phases-cross-family.md` Step C says a decline now
needs a `refuted` verdict, and its "keeps its four" line is corrected.
`phases-telemetry.md` R3 passes `mustFix` on every must-fix finding (not only when
the cross-family reviewer ran), and R5 lists the new token. `phases-6-8-ship.md`
places `## Arbiter` after `## Cross-family review`. `agents/pipeline-runner.md`
runs the record-only skip fence in subagent mode. The new companion joins
`exec_prompt.PIPELINE_SOURCES`, and the fence census goldens are regenerated.

### Workflow engine (`workflows/adlc-sprint.workflow.js`)

- `VERDICTS` (closed schema), `ARBITER_EVIDENCE` (the shell leaf's result),
  `ARBITER_VERDICTS`, `ARBITER_SKIP_REASONS` and `effectiveFinding`, mirrored with
  the Python tuples by a parity test.
- Pure functions: `arbiterScope(consolidated, prevPass)`, `verdictCitations(scope,
  value)` (grammar only, `isSafePath`), `applyVerdicts(scope, value, evidence,
  {crossOnlyNeedsTest})` (BR-3 to BR-8; a citation the evidence leaf did not
  confirm is a failed citation), and `recomputeBlocking(consolidated, applied)`
  (refuted out, downgraded moved, the rest unchanged).
- After `dedupeAndRank` (pass 1) and after the re-verify's `dedupeAndRank` (pass
  2): when the scope is non-empty, dispatch `arbiter` with `schema: VERDICTS`; a
  null result is `invalid-output` (null-guarded, unlike `gate()`); then the
  evidence leaf; then `applyVerdicts` and `recomputeBlocking`. A recording leaf
  runs `arbiter.py record` with the leaf-relayed output so the state has the same
  shape as a `/proceed` run.
- `verifyEntry` records a refuted finding `declined` with a `declineReason` from
  its evidence, and a pass-2 upheld finding still unfixed `unresolved`. The PR leaf
  runs `arbiter.py check` with `check-dispositions` and renders `pr-section`;
  `dispositionHold` reads both results.

### `/status`

`status/SKILL.md` reads neither `verify` nor `crossFamilyReview`, so it already
treats an absent `arbiter` as "no arbiter ran" (BR-11) and is not changed.

## Key decisions

**ADR-1: The arbiter is an agent, its consequences are Python.** Judging whether
code contradicts a finding needs a reader, so the arbiter is a subagent (BR-1).
Every consequence of a verdict is a property code can check, so the agent's
output is data that `arbiter.py record` admits or rewrites. The agent never writes
state and never runs a check on its own evidence.

**ADR-2: The reply reaches Python through a file, not a heredoc.** The arbiter
reads the tree under review, which may contain text written to steer it. A
quoted heredoc ends at the first line equal to its delimiter, so a reply holding
that line would run the rest as shell. The orchestrator writes the reply with its
file tool to `<spec dir>/arbiter-pass-<n>.json` beside the state file
(gitignored with it, and kept for a resume), and the fence passes that path.

**ADR-3: Every evidence entry must check out, not one.** REQ-722's decline check
accepts a reason when any citation checks out, so a reason can carry one true
citation and several invented ones. A verdict is binding, so BR-5 holds each
entry. The stricter check is a new class beside `DeclineChecker`, not a change to
it, so REQ-722's semantics are unchanged.

**ADR-4: BR-8 applies to `downgraded` as well as `refuted`.** A downgrade of a
cross-family-only Critical to a Minor takes it out of `blocking` as surely as a
refutation, on the same same-family reading BR-8 distrusts. Holding both to test
evidence is the safe direction. This is stricter than the spec's wording, which
names only `refuted`.

**ADR-5: The in-scope predicate is the engine's blocking predicate.** BR-2 says
"Critical or must-fix Major". The workflow engine blocks on `Critical ||
mustFix`, at any severity. Using one predicate in both engines keeps one scope;
a must-fix Minor is rare and is in scope in both.

**ADR-6: The fifth halt is solo-only and has its own token.** BR-7's dispute
halt exists only where a person is present. A `/sprint` runner and the exec
engine fix the finding instead. The token `arbiter-dispute` joins the closed
`blocked_reason` enum so the run-outcome log can count disputes, which is the
evidence the spec's second Open Question needs.

**ADR-7: `unresolved` is a disposition, bounded to pass 2.** BR-10 ends the loop
after pass 2's fixes with no re-verify. A blocking finding the fixer could not
fix then needs a record that Phase 6 accepts and the PR lists. `unresolved` is
accepted only on a pass-2 `upheld` verdict, so it cannot become a general way
to skip a finding.

## Lessons applied

- **LESSON-008:** the arbiter's reply is untrusted; every constrained field is
  validated, a `..` fails, free text is cut.
- **LESSON-330:** the arbiter is told BRs and ACs; the Phase-5 panel's coverage
  role is unchanged.
- **LESSON-331:** `VERDICTS` lands in the same task as the leaf that returns it.
- **LESSON-391:** every diff is against `origin/<integrationBranch>`.
- **LESSON-626:** the machine's permission (to retire a finding) is bounded by a
  property a machine checks (the evidence exists), and the record is written at
  the moment of the verdict.
- **LESSON-718:** nothing runs in the tree under review; test evidence is read,
  never executed.
- **LESSON-719:** pass numbers and resume are read from `arbiter.passes`, not from
  whether a file exists.
- **LESSON-742:** `partials/tests/run.sh`, the workflow tests and the fence census
  goldens run on the final tree.
- **LESSON-744:** `ref`, `verdict`, `severity` and evidence tokens are validated,
  not redacted; only `reason` and titles are free text.

## Implementation notes

Deviations from the design above, recorded as Phase 4 found them.

- **Agent count (TASK-307).** Four tests that pin the rendered agent count were
  bumped the way REQ-722 bumped them: 21 agents, 19 restrained on Codex, and a
  new stored digest of the Codex `agents.json` in `test_exec_docs.py`.
- **`unresolved` also follows a pass-2 `downgraded` verdict (TASK-305).** A
  finding still blocking after a downgrade would otherwise have no disposition
  Phase 6 accepts. The ADR above names only `upheld`.
- **A refused decline can give two lines (TASK-305).** `check-dispositions`
  reports the missing refutation and a bad reason separately, in its existing
  format.
- **The PR section has a "Downgraded" heading (TASK-305),** because BR-12 asks the
  PR body to show every finding left unfixed.
- **Evidence the credential redaction would alter is dropped from the PR, not
  edited (TASK-305).** `pr-section` has no worktree to confirm a citation against,
  so a real citation that looks like a credential shows as "(1 not shown)".
- **Carried verdict evidence is checked on grammar alone (TASK-306).**
  `run_outcome.py carry_forward` keeps an evidence entry with no credential match
  even if it no longer checks out at HEAD, because a fix moves lines. The HEAD
  check belongs to `arbiter.py`.
- **A verdict's `reason` is redacted but not re-cut (TASK-306),** because cutting
  mangles an existing `[REDACTED]`.
- **`arbiter-dispute` is accepted from any engine (TASK-306),** not only `solo`.
- **Per-class arbiter fields (Phase 5).** BR-14 says "per class". The line
  carries run totals and two more keys, `refutedClasses` and `downgradedClasses`:
  the sorted, unique classes of the findings refuted and downgraded, or `-`.
- **Step D records the re-verify's list with R3 before pass-2 scope (TASK-308),**
  because `scope` reads `verify.findings` and ignores `fixed` entries.
- **`.gitignore` covers `arbiter-*.json` (TASK-308),** so the declines file is
  ignored with the pass files.
- **The workflow engine's arbiter prompt carries the changed-file list, not the
  diff text (TASK-309).** The arbiter reads the files itself; the script cannot
  read the tree.
- **`arbiterHold` is a sibling of `dispositionHold` (TASK-309),** not folded into
  it, and `applyVerdicts` always applies the cross-family test-evidence rule.
- **Every workflow `verify` entry carries `mustFix` and `line` (TASK-309),** so
  two older assertions and the PR-body wording assertion changed.
- **Phase 5 fixes.** The panel's must-fix findings were fixed in one pass:
  - R3 ignores a verdict in its input, and the arbiter's record always wins;
  - `deferrable` reads the severity a downgrade left;
  - a skipped pass 2 makes a held pass-1 verdict unresolved;
  - `scope` records `no-consolidation` when there is no consolidated verify record;
  - free text is redacted before it is cut, and again after;
  - the engine's scope titles use the same free-text rule as Python;
  - evidence for a sibling repo's finding is rejected.
  The panel's minor fixes:
  - `arbiter-verdicts` is a blocked reason;
  - `/init` gitignores `arbiter-*.json`;
  - the loader comment is corrected;
  - a replayed record keeps the evidence that was checked when it was recorded.
- **Deferred from Phase 5, as follow-ups:**
  - the evidence check proves a cited line exists, not that it supports the verdict;
  - the engine can drop a decline reason's citation;
  - `stillPresent`'s file-and-class fallback replaces the earlier record;
  - pass 2 re-judges fixes no reviewer re-checked;
  - the arbiter's free text reaches a shell leaf's prompt;
  - the duplicated sibling loader and match loop, and the size of `arbiter.py`;
  - no audit record of a halt-5 override;
  - the caps parity between Python and JS, and the single record leaf.
- **Step D re-verify fixes.**
  - A single-repo run never treats a finding's repo as a sibling.
  - In cross-repo mode with no marked primary, every repo is outside.
  - A sibling finding that shares a primary finding's dedupe key makes its refutation rejected.
  - In the engine, a finding the first fix fixed stays `fixed` when pass 2 is skipped.
  - Only an `invalid-output` or `no-blocking-findings` pass-2 skip makes a pass-1 verdict final (`FINAL_SKIPS`, mirrored by `ARBITER_FINAL_SKIPS`).
- **Deferred from Step D:**
  - REQ-722's `describe` cuts a title before it redacts it.
  - A present but invalid `repo` on an R3 input is dropped rather than treated as outside.
  - The duplicated 200-character cap in the engine is not named.
- **The arbiter could not be dispatched on this REQ's own run.** The agent is
  installed from `main`, which does not have it yet, so pass 1 was recorded as
  skipped with `no-subagents` (BR-17), and no finding was declined.

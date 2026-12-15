# REQ-740 Architecture — /proceed attacks every validated spec with the adversary before architecture

## Approach

The attack follows the pattern REQ-722 and REQ-723 set: **a model reads, and stdlib
Python decides what its output may do.** The `adversary` agent attacks the spec and
returns findings. Everything with a right answer is code that tests can reach:

- which findings must be dealt with;
- whether a decline stands;
- what state records;
- what the report and the PR section say;
- whether Phase 1 may end.

Phase 1 becomes:

1. `/validate` runs its loop as today, recording R2 attempts 1 to 3 (unchanged).
2. On APPROVED, **if the record says the attack has not run**, the session reads
   `proceed.adversary.spec` from `.adlc/config.yml` with its file tool. When it is
   `false`, one fence records `skipped` / `disabled-by-config` and Phase 1 ends as
   today.
3. Otherwise the session first commits `requirement.md` if the `/validate` loop left
   it changed: the arbiter reads evidence at `HEAD`, and `record` refuses a spec that
   differs from `HEAD`. It then dispatches the `adversary` agent with the spec lens, or
   runs its checklist inline where it cannot dispatch (BR-13). It asks for the reply as one
   JSON object carrying the agent's existing Finding schema, and writes that reply
   with its file tool to `<spec dir>/adversary-reply.json`, never through a heredoc
   (REQ-723 ADR-2). `spec_attack.py record` validates the reply, gives each finding a
   ref (`A1`…) and writes `specAttack` at stage `attacked`.
4. The session proposes a disposition for every finding. It writes the proposals to
   `<spec dir>/adversary-dispositions.json` with its file tool, and `spec_attack.py
   propose` checks them (BR-3).
5. Each proposed decline of a `critical` or `major` finding goes to the `arbiter`
   agent in its new spec mode. `spec_attack.py judge` applies the verdicts, and only a
   `refuted` verdict whose evidence checks out at `HEAD` lets a decline stand. When the
   arbiter cannot be dispatched, `spec_attack.py judge --skipped <reason>` turns every
   proposed decline into `fixed` (BR-4, REQ-723 rule).
6. The session edits `requirement.md` for every finding that is to be fixed, and
   writes each `open-question` into `## Open Questions` verbatim from the reply,
   tagged with its ref (`(adversary A3)`). `spec_attack.py report` renders
   `adversary-report.md` from the record. The session commits the
   spec and the report, and `spec_attack.py settle` records stage `fixed`.
7. If any finding is an `open-question`, the run halts (BR-5). A solo run stops at
   halt #2 with the R5 token `adversary-questions`, and a runner or an exec run
   returns `blocked` with that token. When resumed, the session writes the answer
   into the spec in place of the question, commits it, and runs `spec_attack.py
   answer`.
8. If the spec changed, `/validate` runs again in a new loop of up to three
   attempts, R2-numbered on from `validateAttempts.phase1` (BR-6).
9. `spec_attack.py check` must exit 0 before Phase 1 is marked complete. On the full
   lane it also runs in Phase 6, in the list of checks that already names
   `check-dispositions` and the arbiter's check.

The workflow engine does the same with leaves, recording through the same
`spec_attack.py`, so the state either engine leaves behind has one shape.

## Components

### `tools/delegate/spec_attack.py` (new, stdlib only)

It loads `arbiter.py`, `run_outcome.py` and `cross_family.py` by path (the loader
pattern in `arbiter.py`), and reuses them rather than copying:
- `EvidenceChecker`;
- the arbiter's reply shape check, parameterised by ref pattern (below);
- `read_state`, `write_state` and `_update`;
- `cut` and the redaction chain;
- `cross_family.Tree`, for every read of the spec at `HEAD`.

It imports no `subprocess`, as `test_arbiter.py` pins for `arbiter.py`: its only git
reads are `Tree`'s `cat-file` and `ls-files`. It is the sixth by-path loader, so the
comments that say "five by-path loaders, kept alike" (`run_outcome.py`,
`_machine_config.py`, `arbiter.py`) say six.

**Vocabularies.** These are closed tuples, mirrored in the workflow engine and held
equal by a parity test:

- `STATUSES = ("ran", "skipped")`
- `SKIP_REASONS = ("disabled-by-config", "lite-lane", "invalid-output")`. `invalid-output`
  is added by this architecture; see ADR-3 and the spec amendment.
- `STAGES = ("attacked", "proposed", "judged", "fixed", "questions", "answered", "done")`
- `SEVERITIES = ("critical", "major", "minor")`
- `CONFIDENCES = ("high", "medium", "low")`
- `DISPOSITIONS = ("fixed", "declined", "deferred", "open-question")`
- `REF_PATTERN = ^A[0-9]{1,4}$`

**Subcommands.** Every subcommand takes `--state <pipeline-state.json>`. Exit codes
follow `arbiter.py`: 0 ok, 1 check problems, 2 usage or out of order, 3
invalid-output.

- **`skip --reason <r>`.** Records `{status: skipped, skipReason, at}`. It is
  idempotent. It refuses (exit 2) when a `ran` record exists, because a skip never
  replaces an attack.
- **`reset --reason lite-lane`.** This is the escalation path. It removes the record
  only when it is `skipped` / `lite-lane`, and is a no-op otherwise, so the attack runs
  on re-entry (BR-7).
- **`record --input <file> --spec <requirement.md> --worktree <wt>`.**
  - It refuses (exit 2) when the spec on disk differs from the spec at `HEAD`, because
    the arbiter judges on `HEAD`. It stores the SHA-256 of the spec's bytes at `HEAD`
    as `base`.
  - It checks the reply's closed shape: `verdict`, then `findings[]` of `{severity,
    confidence, location, breakScenario, refutationAttempt}`, then `coverage`. The
    agent's Finding schema has no title, so a finding is labelled by its location.
  - It gives refs `A1`… in reply order, cuts free text, and redacts it.
  - It writes `status: ran`, stage `attacked`, the verdict, the findings and the
    coverage. It prints one line per finding.
  - A reply that does not parse or fails the shape is recorded `skipped` /
    `invalid-output` (exit 3).
  - A verdict of `found problems` with zero findings fails the shape, and so does
    `could not find a problem` with any.
  - A second `record` when one is recorded reprints it and writes nothing, which is
    what makes a resume safe (BR-2).
- **`propose --input <file>`.** Reads `[{ref, disposition, note}]`. It refuses (exit
  1, one line each) when:
  - a ref is unknown or missing;
  - a disposition is outside the vocabulary;
  - a `critical` or `major` finding is `deferred`;
  - a note is empty on anything other than `fixed`.

  It records stage `proposed`.
- **`scope`.** Prints the arbiter's spec-mode scope, `{"mode": "spec", "findings":
  [{ref, file, severity, location, breakScenario, proposedDecline}]}`, for
  every proposed `declined` finding that is `critical` or `major`. `file` is the
  spec's path. An empty scope records stage `judged` and prints `{"findings": []}`.
- **`judge --worktree <wt> --input <file>` / `judge --skipped <reason>`.**
  - It applies the arbiter's verdicts. A `refuted` verdict whose every evidence
    entry passes `EvidenceChecker` at `HEAD` keeps `declined`.
  - Any other verdict, a rejected refutation or a missing verdict turns the decline
    into `fixed`, with `proposed: declined` and the reason kept beside it.
  - `--skipped` (`subagent-mode`, `no-subagents`, `invalid-output`) turns every
    proposed decline into `fixed`.
  - Either way it records stage `judged`.
- **`settle --spec <requirement.md> --worktree <wt>`.** Confirms that `report` was
  rendered beside the spec, and that the spec's `## Open Questions` at `HEAD` has an
  item tagged `(adversary A<n>)` for each `open-question` finding. The recorded break
  scenario has been cut and redacted, so it cannot be compared with the spec's text:
  the tag is what the code checks, and the companion tells the session to copy the
  break scenario from the reply verbatim. It records stage `fixed`, or `questions`
  when any finding is an `open-question`, and `specChanged`: whether the SHA-256 of
  the spec at `HEAD` differs from `base`.
- **`answer`.** Records stage `answered` after the session has written the operator's
  answers into the spec.
- **`done`.** Records stage `done`. It refuses unless a record exists and `check`
  would pass. This, with the Gate Protocol rule below, is where BR-9's "always
  recorded" is enforced.
- **`check`.** The binding check (exit 0/1/2).
  - An absent record passes, printing a "not recorded" line, so a REQ that finished
    Phase 1 before this step existed can still ship.
  - A skipped record passes.
  - Otherwise it passes when every `critical` or `major` finding is `fixed`,
    `declined` with a `refuted` verdict, or an `open-question` at stage `answered` or
    later, and every `minor` finding has a disposition.
- **`report --spec <requirement.md>`.** Writes `adversary-report.md` beside the spec,
  so no exec placeholder is needed for its path. It renders the record: the target,
  the verdict, each finding with its break scenario, refutation attempt, disposition
  and note, and the coverage statement. The bytes are stable for one record, so a
  resume that re-renders it changes nothing.
- **`pr-section`.** Renders the `## Adversary` section from the record: the verdict,
  counts by severity and by disposition, and one line per finding that is not
  `fixed`. A skip prints one line naming its reason. An absent record prints a
  "not recorded" line, as `arbiter.py` does.
- **`summary`.** The run-outcome object (see "Telemetry").

The record is written atomically through `run_outcome.write_state`, before anything is
printed, as `arbiter.py` does (REQ-723 BR-11).

### `tools/delegate/arbiter.py` (small change)

`check_shape`, and `parse_reply` which calls it, take a compiled ref regex (default
`_REF_RE`, the `F…` pattern). The "not F<number>" message names the expected prefix.
The other `_REF_RE` users (`judge`, `check`, `_verdict_line`) stay Phase-5 only. Its
behaviour for Phase 5 is otherwise unchanged. Nothing in Phase 1 reads or writes
`arbiter.passes`, so Phase 5's two passes, `check`, `pr-section` and
`arbiter_summary` see no Phase-1 data.

### Agent (`agents/arbiter.md`)

A new section, **Phase 1: spec findings**, says:

- In spec mode, the prompt gives the scope (`mode: "spec"`, refs `A…`), the spec's
  path in the worktree and the files the spec names.
- The question is whether each proposed decline is right: is the finding wrong about
  what the spec says, or does the spec already cover it?
- Evidence cites lines of the spec or of a file it names, in the same grammar.
- `downgraded` is not used in this mode, and is applied as `upheld`.

Every phrase the tests pin stays byte for byte: the Phase-5 LessonSet line, "This file
is never run inline.", `tools: Read, Grep, Glob`, and the finding-class block. The
rendered `agents.json` goldens record only the `tools:` line, plus Codex's
`restraint` while `RESTRAINT_SENTENCE` is in the file. A body-only edit therefore
leaves them and their stored digest unchanged, and `render-parity` must still pass.

`agents/adversary.md` and `adversary/SKILL.md` do not change (spec Out of Scope). The
JSON shape is a serialisation of the agent's existing Finding schema, asked for in the
dispatch prompt.

### State (`pipeline-state.json`)

There is one new optional key, `specAttack`, and absent means "not recorded":

```
specAttack: {
  status, skipReason?, stage?, base?, verdict?,
  findings?: [{ref, severity, confidence, location, breakScenario,
               refutationAttempt, disposition?, note?, proposed?, verdict?, evidence?, rejected?}],
  coverage?, specChanged?, revalidateFrom?, at
}
```

Readers and writers that change:
- `run_outcome.RUN_KEYS` gains `specAttack`, so `record-harness --fresh` clears it.
- `sprint_exec.PRIMARY_OWNED` gains it, and `CLOSE_OUT_KEEPS` follows, since it is derived from that list.
- R4 carries it, as it carries every key.

**Resume (BR-2, LESSON-719).** The progress record is `specAttack.stage`, never
whether a reply file exists. `phases-state.md` Gate Protocol gains a rule: Phase 1
ends only when `spec_attack.py check` exits 0 and the record is `skipped` or at stage
`done`. It is numbered after item 8, because items 7 and 8 are `exec_prompt` anchors
whose text includes their numbers. A resumed Phase 1 starts from the stage after the one recorded:

| Recorded stage | What a resume does |
|---|---|
| none, after `/validate` approved | config read and attack |
| `attacked` | propose |
| `proposed` | judge |
| `judged` | fix and settle |
| `questions` | halt again, or apply the answer |
| `answered` or `fixed` | re-validate if the spec changed, then `done` |

Phase 1's closing rule is replaced by this one in both texts: "APPROVED → mark
`approved`, advance." in `proceed/SKILL.md`, and item 2 of `phases-1-3-validation.md`.

### Telemetry (`run_outcome.py`, `emit-run-outcome.sh`, `check-run-outcomes.sh`)

- The run-outcome record gains an optional `adversary` object, built by
  `spec_attack.summary()` from state. All its leaves are strings:
  - `attack`: `ran`, or `skipped:<reason>`;
  - `verdict`;
  - `critical`, `major`, `minor`;
  - `fixed`, `declined`, `deferred`, `openQuestions`;
  - `revalidations`: the attempts after the attack, so `validate_retries` can be read
    net of them.
- It is placed **first** among the optional keys, before `crossFamily` (ADR-5). It
  carries no `status` key, and no key that is also a top-level key name.
- It is absent when the state has no `specAttack` key, so a pre-REQ line is
  byte-identical.
- `BLOCKED_REASONS` gains `adversary-questions`, and `normalize_blocked_reason`, R5,
  `sprint_exec._halt_token`, the workflow's blocked tokens and the `blocked_reason`
  list in `tools/delegate/README.md` learn it.
- `emit-run-outcome.sh` needs no new pass-through: `spec_attack.py` is invoked
  directly, as `arbiter.py` is.
- `check-run-outcomes.sh` prints an `Adversary:` block before `Cross-family:`, only
  when some record has the object. Its reader skips an `"adversary":{` inside
  `crossFamily.repos`, as the arbiter reader skips a repo named `arbiter`.
- `validate_retries` is unchanged. Attempts 4 to 6 count as retries, which they are
  (the spec had to be validated again), and `revalidations` separates them.

### Skill text

- **`proceed/phases-adversary.md`** (new read-and-follow companion). It holds steps
  2 to 9 above with their fences, the resume table, subagent and exec arms, and the
  JSON reply contract. Its opening says no fence runs on reading (LESSON-899). It
  carries the canonical dispatch paragraph (`dispatch-has-fallback`), and is added to
  `DISPATCHING_FILES`.
- **`proceed/SKILL.md`.** Phase 1 gets one pointer sentence ("Read
  `proceed/phases-adversary.md` and follow it before you continue."). Contract item 2
  gains "or the adversary's open questions in Phase 1" and stays item 2 of five. The
  full-lane Phase-6 list that names `check-dispositions` and the arbiter's check
  gains `spec_attack.py check`. The file is at 472 lines; the lint flags 500 or more,
  and this adds at most 5.
- **`proceed/phases-1-3-validation.md`.** Phase 1 item 2 now runs the companion before
  marking `approved`. Item 3's loop text says a second loop follows a changed spec. The
  `_VALIDATION_PAIRS` anchor in Phase 2 is untouched.
- **`proceed/phases-state.md`.** Adds the `specAttack` schema and the resume rule.
- **`proceed/phases-telemetry.md`.** R1's `--fresh` list and R5's token list gain the
  new entries, placed beside the anchored spans and never inside them. No fence is
  added before R3. The pins on the `--fresh` wording
  (`test_arbiter_skill_text.py:619` and `:623`) are updated with it.
- **`proceed/phases-6-8-ship.md`.** The PR template gains `## Adversary` before `##
  Cross-family review`, filled from `pr-section`. The Phase-6 check fence itself lives
  in `phases-adversary.md` "Phase 6", as the arbiter's lives in `phases-arbiter.md`.
- **`proceed/phases-lite.md`.** Step 0 item 5 runs `spec_attack.py skip --reason
  lite-lane`. The escalation steps run `spec_attack.py reset --reason lite-lane`. The
  lite PR body gets the one-line section. None of this text names the arbiter, as a
  test requires. The new skip fence comes before the lane check, so the lane check
  becomes `phases-lite.md#3`, and the e2e live script's `fid proceed/phases-lite.md#2:`
  (`tools/adlc/tests/e2e/claude-exec-live.sh`) changes with it.
- **`agents/pipeline-runner.md`.** Phase 1 runs the adversary checklist inline. The
  arbiter is skipped as `subagent-mode`, so every proposed decline of a `critical` or
  `major` finding is fixed. Open questions mean `blocked` / `adversary-questions`.
- **`sprint/SKILL.md`.** The workflow engine's blocked causes gain the Phase-1
  questions, and `cross-family-dispositions` and `arbiter-verdicts`, which the list
  already misses. Every place that describes `args.answers` as one string per REQ
  (the close-out retry sentence and the resume example) shows the keyed form
  (ADR-6). The unattended dispatch block that `exec_prompt` rewrites is untouched.
- **`templates/config-template.yml`.** A commented `#   adversary:` / `#     spec:
  true` entry goes after the pinned `proceed.ci` lines, not between them.
- **`.gitignore` and `/init`'s gitignore lines** gain `.adlc/specs/*/adversary-*.json`.
  `adversary-report.md` stays tracked.

### Exec engine (`exec_prompt.py`, `fence_census.py`, census goldens)

- `proceed/phases-adversary.md` joins `PIPELINE_SOURCES`.
- `adversary` joins `EXEC_AGENTS`. Under exec, both agents run inline per the exec
  notes, so the adversary runs inline (BR-13) and the arbiter is skipped as
  `no-subagents`.
- `SCOPES` and `PLACEHOLDERS` gain the three reply-file scopes:
  - `adversary-reply.json`;
  - `adversary-dispositions.json`;
  - `adversary-verdicts.json`.

  Each is under the spec directory, matched like the arbiter's. The report needs no
  placeholder, because `report` and `settle` derive its path from `--spec`.
- Every new fence uses existing placeholders otherwise, and none is a heredoc.
- The four census goldens are regenerated.
- `test_fence_census.py`'s "file no text names" example moves off
  `agents/adversary.md`.

### Workflow engine (`workflows/adlc-sprint.workflow.js`)

**PURE block:**
- the mirrors `ATTACK_SKIP_REASONS`, `ATTACK_DISPOSITIONS`, `ATTACK_SEVERITIES` and
  `ATTACK_REF_PATTERN`, held equal to the Python tuples by a parity test;
- the schemas `ATTACK` (the adversary's reply) and `DISPOSITIONS_PLAN` (the
  proposals);
- the pure helper `attackScope(record, plan)`;
- `answerFor(ans, token)` (ADR-6);
- `SPEC_VERDICTS`: the arbiter's verdicts schema built with `ATTACK_REF_PATTERN`.
  Today `VERDICTS` and `arbiterReply` hard-code `ARBITER_REF_PATTERN` (`F…`), which
  would reject every spec-mode reply and so turn every decline into a fix. The
  schema becomes `verdictsSchema(refPattern)`, `VERDICTS` keeps the `F…` build, and
  `arbiterReply` takes the pattern.

**`gate()`** gains an `attemptBase` argument (default 0). It adds `attemptBase` to
the loop counter in `validateAttemptLines`, so the second loop records attempts 4 to
6 when the first used 3. On a pass it returns `{ passed: true, attempts }` instead of
`true`, because the loop counter is the only record of the count; the Phase-1 and
Phase-3 callers test `passed`.

**`runReq`, after `specOk === true`:**
1. **Config leaf.** A small default leaf reads `proceed.adversary.spec` with its file
   tool and runs `skip` when it is off.
2. **Attack leaf.** `agentTypeFor('adversary', AGENT_NS)` with `schema: ATTACK`. A
   null result is recorded `invalid-output`.
3. **Record leaf.** Writes the reply with its file tool and runs `record`.
4. **Plan leaf.** Returns `DISPOSITIONS_PLAN` and runs `propose`.
5. **Arbiter.** When the scope is non-empty, the `arbiter` leaf runs in spec mode,
   then `judge`.
6. **Fix leaf.** A `task-implementer`, as Phase 1's fix agent is today, edits the
   spec, renders the report, commits and runs `settle`.
7. **Open questions.** `blocked(id, 'adversary-questions', { questions })` unless
   `answerFor(ans, 'adversary-questions')` is set. On resume, an answer leaf writes
   the answer, commits and runs `answer`.
8. **Re-validation.** When `specChanged`, a second `gate()` with `attemptBase` equal
   to the first gate's attempt count.
9. **Done leaf.** Runs `check` and `done`.

**Elsewhere:**
- `openPRsPrompt` renders `spec_attack.py pr-section` before the cross-family
  section. Its "both sections" text names three, and the pin on that text
  (`helpers.test.js:1726`) changes with it. It runs `spec_attack.py check` beside its
  `check-dispositions` and arbiter checks.
- The run-outcome leaf needs nothing new, because `summary` is read by
  `run_outcome.py`.
- `workflows/README.md` lists the step.

On a lite REQ the engine runs Phase 1 on the full lane (REQ-652 ADR-11), so the attack
runs and records `ran`. The `lite-lane` skip never occurs in this engine. That is
correct, because the skip exists only where Phase 1 is skipped.

## BR-12 census: every site that runs Phase 1

| Site | Runs Phase 1? | Change |
|---|---|---|
| `proceed/SKILL.md` Phase 1 | solo, and subagent mode | pointer to the companion, contract item 2, the Phase-6 check list |
| `proceed/phases-1-3-validation.md` | step list (delivered to exec) | item 2 runs the companion, second loop |
| `proceed/phases-lite.md` | records Phase 1 skipped; escalation re-enters it | `skip lite-lane`, `reset`, PR line |
| `agents/pipeline-runner.md` | legacy `/sprint` runner, inline | inline adversary, arbiter skipped, blocked token |
| `workflows/adlc-sprint.workflow.js` `runReq` | its own Phase 1 | leaves above |
| `tools/adlc/exec_prompt.py` | delivers the skill text to exec runs | `PIPELINE_SOURCES` |
| `tools/adlc/fence_census.py` and four goldens | route exec fences | `EXEC_AGENTS`, `SCOPES`, regenerate |
| `sprint/SKILL.md` | dispatches; surfaces `blocked` | causes list, keyed answers |
| `sprint/references/exec-engine.md` | `answer` relaunches a blocked run | one sentence: a Phase-1 question resumes the same way |
| `proceed/phase-0-setup.md` | no; mentions the five-halt quota only | not applicable: the quota is unchanged |
| `status/SKILL.md` | reads `currentPhase` only | not applicable: BR-2 keeps phase meaning |
| `validate/SKILL.md`, `adversary/SKILL.md`, `agents/adversary.md` | called, not changed | not applicable: Out of Scope |
| `proceed/phases-adversary.md` (new) | holds Phase 1's attack, and Phase 6's binding check and PR section | 14 fences, all routed `runner` under exec |
| `proceed/phases-state.md`, `proceed/phases-telemetry.md` | no; Phase 1's state and log text | the `specAttack` schema and Gate rule 9; `--fresh` list and the `adversary-questions` token |
| `proceed/phases-6-8-ship.md` | no; Phase 6 | `## Adversary` in the PR template, before `## Cross-family review`; the binding check in Phase 6's precondition |
| `agents/arbiter.md` | judges Phase 1's proposed declines | the spec-mode section |
| `tools/delegate/spec_attack.py` (new), `arbiter.py`, `run_outcome.py`, `check-run-outcomes.sh`, `README.md` | the record every engine writes in Phase 1 | the module; `check_shape`'s ref pattern; the `adversary` object, `RUN_KEYS` and both blocked tokens; the `Adversary:` block; the `blocked_reason` list |
| `tools/delegate/cross_family.py`, `tools/delegate/_machine_config.py` | no | loader comments say six |
| `tools/adlc/sprint_exec.py` | no; owns state keys and halt tokens for exec | `PRIMARY_OWNED` and `_halt_token` |
| `tools/adlc/tests/e2e/claude-exec-live.sh` | no; a live exec run that calls fences by id | the lane check's fence id moves to `phases-lite.md#3` |
| `templates/config-template.yml` | no; the switch Phase 1 reads | the commented `proceed.adversary.spec` entry |
| `.gitignore`, `init/SKILL.md` | no | ignore `.adlc/specs/*/adversary-*.json` |
| `workflows/README.md` | no; documents the engine's Phase 1 | lists the step |
| `README.md`, `.adlc/specs/REQ-662-*/architecture.md` ADR-21 | no | the runner-fence count a test pins: 36 of the 64 runner fences take `--arg state=` |

The test files the change touched are not sites and are not listed. The branch also
carries REQ-741's draft spec, which is a separate REQ and changes nothing here.

## Key decisions

**ADR-1: A new module, not new `arbiter.py` subcommands.** The spec attack has its own
record, vocabularies, report and PR section. Putting them in `arbiter.py` would mix a
Phase-1 record into a module whose state, `check` and summary are Phase 5's, and
`arbiter.py` is already large (a REQ-723 deferred item). `spec_attack.py` reuses the
arbiter's evidence check and shape check by loading them, so the rules a refutation
must meet are one implementation.

**ADR-2: The adversary's reply is JSON, asked for in the dispatch prompt.** The agent
writes markdown today, and changing it is out of scope. The Finding schema (severity,
confidence, location, break scenario, refutation attempt) is unchanged, and only its
serialisation is specified, in `phases-adversary.md` and in the workflow's `ATTACK`
schema. The report a person reads is rendered by Python from the record, so its
content is what was recorded, not a second free-form write.

**ADR-3: `invalid-output` is a skip reason.** The spec's closed vocabulary has
`disabled-by-config` and `lite-lane`. A reply that does not parse leaves no findings to
act on, and retrying until it parses has no bound. Recording `skipped` /
`invalid-output` is the REQ-722 and REQ-723 precedent. It is visible in state, in the
PR section and on the run-outcome line (BR-9's point), and the run continues. The spec
is amended to name it.

**ADR-4: Spec declines reuse the arbiter agent in a spec mode, recorded in
`specAttack`, never in `arbiter.passes`.** BR-4 asks for REQ-723's rule. A second
judge agent would duplicate its prompt and its evidence discipline. Recording in
`arbiter.passes` would use up Phase 5's two passes and leak into its check and
summary. Evidence is checked at `HEAD`, so the decline is judged on the committed spec,
before the fix pass edits it; the spec is committed before `record` so that `HEAD`
holds the text the adversary attacked.

**ADR-5: `adversary` goes first among the optional run-outcome keys.**
`check-run-outcomes.sh` reads the arbiter object as the last `"arbiter":{` with no `{`
after it, and reads the cross-family block by scanning `"status":"` to the end of the
line. An object appended after either breaks that reader silently. Placing `adversary`
before `crossFamily`, with no `status` key, leaves both readers byte-for-byte correct,
and the key-order tests are updated in the same task.

**ADR-6: Workflow resume answers can be keyed by halt token, at every read site.**
Today `args.answers[id]` is one string, read once in `runReq` and used in six places:
both `gate()` calls (Phase 1 and Phase 3), `verify`'s reflector halt, its
`applyResumeAnswer`, the Phase-5 fix guidance, and the close-out guidance through
`EVIDENCE`. A REQ resumed after a Phase-1 halt would therefore skip its Phase-5
reflector halt (`verify` halts only when `!ans`) and feed the Phase-1 answer to the
Phase-5 fix. `answerFor(ans, token)` returns `ans[token]` when `ans` is an object, and
`ans` itself when it is a string. Every read site selects through it with its own
key:

- `spec-validation` for both Phase-1 gates;
- `arch-validation` for Phase 3;
- `adversary-questions` for the attack;
- `reflector-questions` for all three `verify` uses;
- `close-out` for the close-out leaf.

A site whose key is absent sees no answer, so its prompt is byte-identical and the
journal replays it, and an object never reaches a template literal as
`[object Object]`. Keying only the new site would have broken every other one the
moment `/sprint` wrote an object. A string keeps today's meaning exactly, the
existing leak included. `/sprint` writes keyed answers from now on, so that leak is
left only to a hand-written string.

**ADR-7: A config value other than `false` means on.** The default is on
(BR-8). A typo turning the step off would be a silent skip, which BR-9 exists to
prevent, so anything that is not the literal `false` runs the attack, and the session
says so in one line.

**ADR-8: The open-question halt reuses halt #2 with its own token.** BR-5 keeps five
halts, so contract item 2's wording is extended rather than a sixth item added. That
keeps the tests that pin "exactly five" and item text true. A separate R5 token,
`adversary-questions`, lets the log count Phase-1 halts apart from reflector halts.

## Lessons applied

- **LESSON-330:** the adversary's coverage statement enumerates every BR and AC.
  Phase 5's coverage role is unchanged.
- **LESSON-712:** the census above, and a parity test for every mirrored vocabulary.
- **LESSON-718:** nothing runs in the tree being judged. Evidence is read at `HEAD`
  with `git cat-file`.
- **LESSON-719:** resume reads `specAttack.stage`, and Phase 1's closing rule is
  replaced in both texts.
- **LESSON-729:** the run-outcome object, its writer and both readers land in one task
  (TASK-360).
- **LESSON-742:** `partials/tests/run.sh`, the workflow tests, `tools/*/tests` and the
  census goldens run on the final tree.
- **LESSON-899:** the companion says no fence runs on reading, and names what each
  fence needs first.
- **LESSON-906:** the fixed spec is re-validated, and the Phase-5 confirmation brief is
  unchanged.

## Implementation notes

Deviations from the design above, recorded as Phase 4 found them.

- **`_machine_config.py` is in `tools/delegate/`, not `tools/adlc/` (TASK-359).**
  `cross_family.py`'s loader comment says six as well.
- **The record carries `spec` (TASK-359),** the spec's path in the worktree. `scope`
  names it as each finding's `file`, and `judge`, `settle` and `report` refuse a `--spec`
  or a `HEAD` that does not hold it.
- **`spec_attack.py` loads `arbiter.py` alone (TASK-359),** and reuses the
  `cross_family` and `run_outcome` modules `arbiter.py` has already loaded.
- **The `coverage` shape is fixed (TASK-359):** `{lensesRun: [str], lensesSkipped:
  [{lens, reason}], rules: [{rule, status, reason?}]}`, where `rule` is `BR-n` or
  `AC-n` and `status` is `attacked` or `not-attacked`. The workflow's `ATTACK` schema
  mirrors it.
- **`propose` refuses a `declined` `minor` finding (TASK-359).** Only the arbiter can
  let a decline stand, and it judges only `critical` and `major` findings.
- **Each verb checks its stage (TASK-359).** `judge --input` exits 2 when the spec at
  `HEAD` is no longer `base`. A verdicts reply that fails the shape turns every decline
  into `fixed` and exits 3. `settle` exits 1 when `adversary-report.md` at `HEAD` is not
  the report rendered from the record, or an open question has no tag. `answer` sets
  `specChanged` and `revalidateFrom`. `done` refuses unless the stage is `fixed` or
  `answered`.
- **Scope severities are capitalised (TASK-359, TASK-361).** `scope` prints
  `Critical` and `Major`, because `check_shape` accepts only those. `agents/arbiter.md`
  said lowercase and was aligned in a follow-up commit.
- **`agents/arbiter.md` names the adversary in plain text (TASK-361).** A backticked or
  bold agent name made the fence census treat `agents/adversary.md` as invoked before
  TASK-364 added it to `EXEC_AGENTS`.
- **`adversary_summary()` loads `spec_attack.py` only when `specAttack` exists
  (TASK-360),** through `run_outcome._sibling()`. A malformed record gives `attack: -`.
- **`normalize_blocked_reason` also maps the free text "adversary questions" (TASK-360).**
- **The `Adversary:` reader takes the first `"adversary":{` that opens with
  `"attack":"` (TASK-360),** rather than skipping one inside `crossFamily.repos`. A repo
  named `adversary` cannot match it. Its columns are `runs ran skipped found_problems
  critical major minor fixed declined deferred open_questions revalidations
  skip_reasons`.
- **The workflow engine has a second blocked token, `adversary-findings` (TASK-365).**
  It ends a run when an attack step cannot complete, and it is the Phase-6 hold
  (`adversaryHold`). `run_outcome.BLOCKED_REASONS` and `tools/delegate/README.md` learned
  it in a follow-up commit.
- **The workflow's plan leaf runs no shell (TASK-365).** `attackPlan` applies
  `propose`'s rules in the script, and a separate leaf runs `propose` and `scope`.
- **The workflow writes its reply files beside the state file (TASK-365),** as its
  arbiter leaves do, not in the spec directory.
- **The workflow's second gate has its own prompts (TASK-365):**
  `phase1RevalidatePrompt` and `phase1RefixPrompt`.
- **A record leaf that reports nothing is followed by a skip leaf (TASK-365),** which
  records `invalid-output`. A null attack reply still goes to the record leaf, and
  `record` records it.
- **The workflow's PR body puts `## Adversary` first (TASK-365),** before the
  cross-family and arbiter sections.
- **Halt #5 applies in Phase 1 (TASK-362).** When the fix pass disputes an `upheld`
  spec-mode verdict, the companion's Step 4 asks the operator, as Phase 5 does.
- **Gate Protocol rule 9 (TASK-362).** The `specAttack` schema is written inline in
  `phases-state.md`.
- **`phases-lite.md` gained two fences (TASK-363):** the skip at `#1` and the reset at
  `#4`. The lane check is now `#3`.
- **The lite PR body's `## Adversary` line is literal text (TASK-363),** held equal to
  what `pr-section` prints for a `lite-lane` skip by a test.
- **The companion has 14 fences (TASK-362, TASK-363),** all `runner` on every adapter.
  The delivered text kept the adversary unbackticked and named no `spec_attack.py`
  command in a code span until TASK-364 admitted them.
- **Three placeholders are new (TASK-364):** `<adversary-reply>`,
  `<adversary-dispositions>` and `<adversary-verdicts>`, with the args `adversary_reply`,
  `adversary_dispositions` and `adversary_verdicts`.
- **Exec tests that the census reads changed with it (TASK-364).** The fake exec
  harness resolves `{runner}` on every profile. `test_fence_census.py`'s example agent
  moved to `agents/latency-scanner.md`. `test_fence_run.py`, `test_req726_runner.py` and
  `test_req726_outside_fence_commands.py` gained rows for the commands
  `agents/adversary.md` names: `git show` and `git diff` as read-only, and `gh pr view`.
- **The pinned runner-fence count moved (TASK-364).** `README.md` and REQ-662's ADR-21
  now say 36 of the 64 runner fences take `--arg state=`.
- **The AC-1 dogfood evidence is in `dogfood-spec-attack/` (TASK-366).** It was
  committed in `dogfood/`, which the dataset export's classifier names neither as a
  kind nor as an exclusion, so four `tools/dataset` current-tree tests failed.
  `dogfood-<name>/` is the existing "dogfood capture" exclusion, so the files moved
  there unchanged.
- **The suites on the final tree (TASK-366, BR-15).** This REQ leaves no regression,
  but not every suite is green in the container it was built in. The failures below
  also fail on a clean checkout of `origin/main` there, and none of them read a file
  this REQ changed:
  - `tools/delegate/tests`: 18 failures (no `openai` module; running as root).
  - `tools/adlc/tests`: 96 failures (copilot-parametrised cases, temp-directory and
    Python 3.13 frozen-module cases, and `test_bug287_the_old_line_is_the_one_that_fails`).
  - `tools/launch/tests`: 1 failure (`test_child_environment_holds_only_the_allowlist`).
  - `partials/tests/run.sh`: 124 failed checks in `id-alloc`, `id-recheck-rewrite`,
    `forge` and `plugin-route`.
  `tools/lint-skills` (check and tests), `tools/dataset/tests` and the workflow tests
  pass in full.
- **The spec's three events** are not separate emits. `spec_attack_ran` is `record`
  writing `status: ran` and printing the findings. `spec_attack_skipped` is the
  `/proceed: spec attack skipped: <reason>` stderr line that `skip` and an
  `invalid-output` `record` print. `spec_attack_fixed` is `settle` moving the record
  to `fixed` with `specChanged`. All three reach telemetry through the run-outcome
  line's `adversary` object.
- **Phase-5 review changes.**
  - `settle` refuses a finding marked `fixed` while the spec at `HEAD` is still the
    attacked one (BR-3). It also refuses an open question the credential redaction
    would change. The open question is copied from the report, which is redacted.
  - `done` refuses a changed spec until a `/validate` attempt past `revalidateFrom`
    is recorded (BR-6).
  - A refutation stands only when its evidence cites the spec (BR-4).
  - Break scenarios and refutation attempts are stored and reported whole, up to
    1500 characters, with sentence punctuation (`_prose`), not cut to 200.
  - `record` stores `coverage.missing`, the spec's BR and AC ids the reply did not
    list, and the report and PR section print them.
  - The workflow closes every Phase-1 exit through the done leaf, skips included,
    and checks the fallback skip leaf. It numbers the second gate from the
    `revalidateFrom` that `settle` or `answer` printed. It redacts open questions
    and caps them at 20 of 1500 characters.
  - `/sprint` says the Phase-6 and Phase-1 holds have no answer site.
  - The resume table resets a `lite-lane` skip left by an interrupted escalation.

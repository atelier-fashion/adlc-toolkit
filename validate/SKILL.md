---
name: validate
description: Validate any ADLC phase output before advancing
argument-hint: REQ-xxx ID or phase name (spec, architecture, tasks, implementation)
---

# /validate — ADLC Phase Validation

You are validating ADLC artifacts to ensure quality before advancing to the next phase.

## Ethos

!`test -s .adlc/ETHOS.md && cat .adlc/ETHOS.md || echo No ethos found — run /init, or /adlc:init on the plugin install, to vendor .adlc/ETHOS.md`

## Context

Run this block first, with your shell tool, and read its output before you continue. Each read prints a notice instead of failing when its file is absent.

```sh
# adlc-context
echo '--- Active specs'
grep -rlx -e status:.draft -e status:.approved -e status:.in-progress --include requirement.md .adlc/specs 2>/dev/null || echo 'No active specs'
```

## Input

The target is the argument: whatever follows `/validate` in the invocation (on Claude Code it can also arrive as an `ARGUMENTS:` line appended to this text), a REQ, TASK or BUG id. With none, Step 1 works out what to validate.

## Prerequisites

Before proceeding, verify that `.adlc/specs/` exists. If it doesn't, stop and tell the user: "The `.adlc/` structure hasn't been initialized. Run `/init` (`/adlc:init` on the plugin install) first."

## Instructions

### Step 1: Identify What to Validate
1. If given a REQ ID, locate all artifacts under `.adlc/specs/REQ-xxx-*/`
2. If given a phase name, validate the most recently modified artifacts for that phase
3. Determine the current phase based on what artifacts exist:
   - **Spec phase**: Only `requirement.md` exists
   - **Architecture phase**: `architecture.md` exists alongside requirement
   - **Task phase**: `tasks/` directory with task files exists
   - **Implementation phase**: Tasks have status `complete` or code changes exist

### Step 2: Validate Based on Phase

#### Validating a Requirement Spec
- [ ] Frontmatter has valid id, title, status, created, updated fields
- [ ] Description clearly explains what AND why
- [ ] Acceptance criteria are specific, testable, and use checkbox format
- [ ] No implementation details in the requirement (belongs in architecture)
- [ ] Assumptions are explicitly stated
- [ ] Out of scope items are defined to prevent scope creep
- [ ] External dependencies are identified
- [ ] No duplicate or overlapping requirements with existing specs

**Only when the spec has an `## Innovation Brief` section** (a bake-off brief, REQ-741), check the brief too. A spec without the section skips this block and is validated exactly as above. The brief must hold every required field:

- [ ] **Fixed interface** (`fixedInterface`): a `**Fixed interface:**` line that names the entry points, signatures, commands or file formats every entry must expose. One that reads `none`, or names no interface, fails: entries with different interfaces cannot share one test suite.
- [ ] **Open axes** (`openAxes`): at least one axis listed under `**Open axes:**`.
- [ ] **Criteria** (`criteria`): at least one row in the `| Criterion | Weight | Measure |` table, each with a name unique among the criteria, a weight that is a positive integer and a measure that starts `test:`, `benchmark:` or `review:`. A `benchmark: <name>` measure names a row of the Benchmarks table.
- [ ] **Benchmarks** (`benchmarks`, optional): when the `| Benchmark | Command | Direction |` table is present, each row has a name unique among the benchmarks, a command, and a direction of `lower-is-better` or `higher-is-better`.
- [ ] **Stances** (`stances`): between two and four rows in the `| Stance | Directive |` table, each with a directive and a name that is a slug (`^[a-z][a-z0-9-]{1,30}$`), unique among the stances, and not `gate`, which is reserved.

A brief that fails any item fails validation, and the report names each missing or bad field, one per line, by the names above.

#### Validating Architecture
- [ ] Architecture follows existing patterns from `.adlc/context/architecture.md`
- [ ] New ADRs include rationale (not just decisions)
- [ ] Data model changes are compatible with existing Firestore schema
- [ ] API endpoint design follows REST conventions from `.adlc/context/conventions.md`
- [ ] Service layer follows the layered pattern (routes → services → repositories)
- [ ] No architectural conflicts with other in-progress requirements

#### Validating Tasks

**The mechanical items are decided by code (REQ-746).** Run the task lint first. It is the
same engine `/architect` Step 4.6 runs before it returns, so the two cannot disagree, and it
runs from ToolkitRoot, never a copy in the tree under check (LESSON-718). `<requirement.md>`
is the REQ's spec:

```sh
ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
command python3 -E "$ADLC_TOOLKIT_ROOT/tools/adlc/task_lint.py" lint --spec "<requirement.md>"
```

Report every `BLOCKER` line as a **Blocker** and every `WARNING` line as a **Warning**,
verbatim, and each `note:` line as **Info**. Exit 1 means at least one blocker; exit 2
(`task-lint: error — …`) is itself a Blocker, "the task lint could not run", never a pass.
Do not re-check by hand what it decides, and do not soften a line it printed: it reads
task frontmatter as the pipeline does (an unparseable or repeated line, a missing key, an
`id` or `parent` that does not match), dependency ids and cycles (cross-repo edges
included), that each task lists files under `## Files to Create/Modify`, cross-repo
`repo:` values, the `## Shared Contracts` names each task cites in `contracts:`, and, as
warnings, BR/AC obligation coverage, benign paths, more than 3 dependencies, a task set
with no task on the primary, `## Files` coverage and a missing Shared Contracts section.

Then the judgement items, which stay with you:
- [ ] Every acceptance criterion from the requirement is covered by at least one task (the work, not only a citation)
- [ ] Tasks are appropriately scoped (not too large, not too granular)
- [ ] Test requirements are included in task acceptance criteria
- [ ] Every value two or more tasks share is in `## Shared Contracts`, spelled as the code will write it

**Verification obligations (REQ-595)** — three checks over the task set's
`## Verification` blocks (shape defined in `.adlc/templates/task-template.md`).
Read the REQ's rules at run time; never carry a copy of them here, because an
enumeration in a skill rots the moment a spec changes. The task lint above decides
the first two and prints them as `WARNING … coverage` and `WARNING … benign-path`
lines; the rules below say what they mean. The third needs a runner's output, so it
stays here.

A task file with **no** `## Verification` section is valid. Its absence is
reported by the coverage check below, not treated as a malformed task.

- [ ] **Obligation coverage** — every numbered **BR and AC** in the REQ is cited by
      at least one task's `## Verification` block. Report the unmapped ids by name.
      **Severity: Warning (advisory, non-blocking) in epoch 1.**
      - ACs are addressed by **1-based ordinal** within the REQ's
        `## Acceptance Criteria` list — the requirement template does not print AC
        numbers, so position is the addressing.
      - BR and AC coverage are gated **on the same footing**. Acceptance criteria do
        not reduce to business rules — a REQ can carry ACs with no one-to-one BR —
        so reporting BRs alone would leave half the omission class open.
      - A REQ with **zero numbered BRs** passes trivially: emit a notice and move
        on. Do not invent rules to check. An unnumbered legacy prose spec is not
        gate-able, and fabricating ids to gate it would report failures against
        rules nobody wrote.
- [ ] **Benign-path coverage** — every BR describing detection, refusal, or a halt
      carries at least one obligation with `benign_path: yes` (a case asserting the
      detector does *not* fire on the legitimate actor). A detector validated only
      against adversarial inputs ships broken and passes its own suite.
      **Severity: Warning (advisory, non-blocking) in epoch 1.**
      - Match the rule text on case-insensitive **stems** — `detect`, `refus`,
        `halt`, `reject`, `block`, `flag` — so `refusal`/`refuses` and
        `blocking`/`blocked` both hit. Do **not** use `\b` word anchors: BSD
        `grep -E` on macOS does not honor them, and the check would silently never
        fire on the dominant developer platform.
- [ ] **Vacuous verification run** — a verification run that exits 0 having done no
      work is a failure, not a pass. **Severity: Blocker.**
      - Work is defined **per kind**, because the kinds are not commensurable: a
        `test-case` obligation reports **executed cases**; a `structural-check`
        obligation reports **files scanned** by the lint invocation (many
        obligations legitimately share one invocation, so per-obligation case counts
        do not exist for that kind).
      - **Read the count from whichever runner the obligation's `artifact` names**,
        and treat a status that runner reserves for "collected/scanned nothing" as a
        zero count. Do not assume a runner here — which one a project uses is the
        project's choice, read from its `stack:`, and a runner named in this skill
        would be the wrong one for the next project.
      - Most runners already signal an empty run, so this needs no new tooling. In
        *this* repo the two surfaces are concrete: `tools/lint-skills` prints
        `scanned <N> SKILL.md file(s)` to stderr and exits `255` when N is zero, and
        the `tools/` test runner exits `5` on zero collected. Consult the consumer
        project's own runner for the equivalent signal rather than porting these.
      - Either count reaching zero fails the gate.
      - This one blocks from epoch 1 while the two above do not, and the asymmetry is
        deliberate: the checks above are coverage *judgments* about obligation shape,
        whereas a zero-work run is evidence the verification **did not run at all**.
        A green suite that executed nothing proves nothing.

**Why two advisory and one blocking**: a coverage gate that blocked on day one
would fail every in-flight REQ written before obligations existed. The advisory
epoch lets the corpus accumulate obligations first; promotion to blocking is a
separate follow-up REQ. The two advisory checks share a posture on purpose — both
are obligation-shape judgments, and a mixed gate where one new shape check blocks
and the other does not is incoherent to anyone reading the output.

**Cross-repo tasks** — only applies if `.adlc/config.yml` in the primary repo declares more than one entry under `repos:`. Skip these checks in single-repo mode. The task lint decides that every task has a `repo:` naming a declared id (Blocker), and warns when no task targets the primary; a warning there passes when a follow-up confirms the primary needs no code changes. These stay with you:
- [ ] No task modifies files outside its declared `repo:` — all paths under "Files to Create/Modify" live in that repo
- [ ] Cross-repo dependencies make sense (e.g., a frontend task depending on a backend task, not the reverse)

#### Validating Implementation
- [ ] All task acceptance criteria are met
- [ ] Tests pass (`npm test` or equivalent)
- [ ] Code follows conventions from `.adlc/context/conventions.md`
- [ ] No new lint warnings or errors
- [ ] All requirement acceptance criteria are satisfied
- [ ] ADLC artifacts are updated (task statuses set to `complete`)
- [ ] **Applicable lessons are acknowledged (REQ-647 BR-4, standalone only — no pipeline calls this phase).** Run the same check `/proceed` Phase 5 Step B runs. It reads `lessons.phase5` from the REQ's `pipeline-state.json` (the primary repo path's copy) when one is recorded; otherwise pass `--spec` and one `--component` per changed path's most specific component, and it computes a Phase-5-style set from the diff:

      ```sh
      ADLC_TOOLKIT_ROOT="${CLAUDE_PLUGIN_ROOT}"; [ -n "$ADLC_TOOLKIT_ROOT" ] || [ ! -d "$HOME/.claude/skills/partials" ] || ADLC_TOOLKIT_ROOT="$HOME/.claude/skills"; [ -n "$ADLC_TOOLKIT_ROOT" ] || ADLC_TOOLKIT_ROOT=$(cat "$HOME/.claude/adlc/plugin-root" 2>/dev/null); export ADLC_TOOLKIT_ROOT="${ADLC_TOOLKIT_ROOT:-$HOME/.claude/skills}"
      if [ -f .adlc/partials/lessons.sh ]; then . .adlc/partials/lessons.sh; else . "$ADLC_TOOLKIT_ROOT/partials/lessons.sh"; fi
      adlc_lessons ack-check --state "<pipeline-state.json>" --root . --worktree . --base "origin/<integration-branch>" --tasks-dir "<.adlc/specs/REQ-xxx-*/tasks>" --spec "<requirement.md>" --component "<component>"
      ```

      Report each `Applicable lesson not acknowledged: …` line, and the `(+N more …)` line, as **Info** — never Warning or Blocker. A return of 2 (`lessons: unavailable — …`) is reported as one Info line and the validation continues.

### Step 3: Report Results
1. Display validation results as a checklist with pass/fail for each item
2. Categorize issues by severity:
   - **Blocker**: Must fix before advancing (e.g., missing acceptance criteria, a task lint `BLOCKER` line such as a circular dependency, a task lint that could not run, a vacuous verification run)
   - **Warning**: Should fix but won't block (e.g., vague wording, missing edge case, unmapped BR/AC obligations, a detector rule with no benign path)
   - **Info**: Suggestions for improvement

   **Advisory obligation findings (REQ-595)**: report unmapped BR/AC ids and
   missing benign paths as **Warning**, and say plainly in the output that they do
   not block advancement in this epoch. Do not silently omit them because they are
   non-blocking — an unreported gap is exactly the omitted-requirement failure the
   check exists to surface, and an advisory finding nobody sees is worth nothing.
   Conversely, do not present them as Blockers: promotion to blocking is a named
   follow-up REQ, and pre-empting it here would fail every REQ written before
   obligations existed.
3. If all checks pass, confirm the artifact is ready to advance
4. If blockers exist, list specific fixes needed

### Step 4: Recommend Next Action
- Spec validated → "Ready for `/architect`"
- Architecture validated → "Ready for implementation"
- Tasks validated → "Ready for implementation"
- Implementation validated → "Ready for `/review` (`/adlc:review` on the plugin install)"

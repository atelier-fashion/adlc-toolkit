# REQ-746 — Architecture: the task-lint preflight, Shared Contracts and the tier check

## Approach

One stdlib Python engine, `tools/adlc/task_lint.py`, decides every mechanical question
this REQ raises, and the skill text only runs it and reads its exit code (LESSON-616,
LESSON-012):

- `task_lint.py lint --spec <requirement.md>` reads the REQ's task files,
  `architecture.md` and the repo's `.adlc/config.yml`, and prints one verdict line, then
  one `BLOCKER` or `WARNING` line per finding. Exit 0 no blocker, 1 a blocker, 2 it could
  not run. `/architect` runs it before its footprint publish and Step 6, at most three
  runs (BR-2); `/validate` runs the same fence for its mechanical task items (BR-3).
- `task_lint.py tier-check --root <worktree> --spec <requirement.md> --integration-branch <b>`
  scans the string literals on the lines the branch has added since its merge-base with
  `origin/<b>`, outside `.adlc/specs/`, for spelling variants of the values Shared
  Contracts lists (BR-8). Exit 0 none, 1 a variant, 2 it could not run. Phase 4 runs it
  after each tier, then the tier's targeted tests through the existing
  `test_baseline.py diff` fence (REQ-743).

`architecture.md` gains a `## Shared Contracts` table, written by `/architect` every
time (BR-5), and each task names the contracts it uses in a `contracts:` frontmatter
list (BR-6). The workflow engine runs the same tier check after each tier group of its
serial Phase 4 (BR-9).

## Files

- `tools/adlc/task_lint.py`
- `tools/adlc/tests/test_task_lint.py`
- `tools/adlc/tests/test_task_lint_tier.py`
- `tools/adlc/adlc.py`
- `tools/adlc/README.md`
- `tools/adlc/fence_census.py`
- `harness/antigravity/exec-fence-census.json`
- `harness/claude/exec-fence-census.json`
- `harness/codex/exec-fence-census.json`
- `harness/copilot/exec-fence-census.json`
- `architect/SKILL.md`
- `validate/SKILL.md`
- `templates/task-template.md`
- `agents/task-implementer.md`
- `proceed/phase-4-implementation.md`
- `proceed/SKILL.md`
- `tools/lint-skills/check.py`
- `workflows/adlc-sprint.workflow.js`
- `workflows/tests/helpers.test.js`

## Shared Contracts

| name | kind | values | producers | consumers |
|------|------|--------|-----------|-----------|
| `lint-verdict` | token | `task-lint: pass`, `task-lint: blocked`, `task-lint: error` | TASK-400 | TASK-403 |
| `tier-verdict` | token | `tier-check: pass`, `tier-check: blocked`, `tier-check: error` | TASK-401 | TASK-404, TASK-405 |
| `finding-line-kind` | token | `BLOCKER`, `WARNING`, `VARIANT`, `ADVISORY` | TASK-400, TASK-401 | TASK-403, TASK-404, TASK-405 |
| `lint-cli` | flag | `tier-check`, `--integration-branch` | TASK-400, TASK-401 | TASK-402, TASK-403, TASK-404, TASK-405 |
| `contract-kind` | enum | `enum`, `token`, `key`, `flag`, `schema`, `format` | TASK-400 | TASK-403 |
| `contracts-key` | key | `contracts:` | TASK-400 | TASK-403 |
| `contracts-heading` | format | `## Shared Contracts`, `None — no value crosses a task boundary.` | TASK-400 | TASK-403 |
| `state-integration-branch` | key | `integrationBranch` | TASK-404 | TASK-405 |
| `tier-check-schema` | schema | `TIER_CHECK` | TASK-405 | TASK-405 |

## Components

### `tools/adlc/task_lint.py` (new, stdlib only)

Runs as `python3 -E <ToolkitRoot>/tools/adlc/task_lint.py <verb> …` and as
`adlc task-lint <verb> …`. It imports `lessons.py` (frontmatter reader) and
`harness_yaml.py` (the config reader `test_baseline.py` uses) from its own directory.

**Inputs.** `--spec` is the REQ's `requirement.md`. The spec directory is its parent; the
REQ id is the `REQ-<n>` prefix of the directory name; the tasks are
`<spec-dir>/tasks/TASK-*.md`; the architecture is `<spec-dir>/architecture.md`; the repo
root is the directory above `.adlc/`, and its `.adlc/config.yml` is read when present.

**Reading a task file (BR-4, LESSON-716).** The block is found with
`lessons.read_frontmatter`, the reader `/proceed`'s lesson and acknowledgement steps
already use, so a value means what the pipeline reads. Every line inside it must then be
blank, a YAML comment (optional indent, then `#`), or `key: value` matching
`lessons.KEY_RE`. Anything else blocks, naming file and line: a block-style list item
(`  - TASK-401` under `dependencies:`, which that reader reads as an empty value), a
continuation, or a key spelled outside `KEY_RE`. A repeated key blocks too, because
`/architect`'s footprint fence reads `repo:` first-wins while the reader is last-wins.
`dependencies` and `contracts` must be inline lists (`[]`, `[TASK-401]`).

**Lint checks (BR-1).** The severities are the spec's:

| check | severity |
|-------|----------|
| missing required key; `id` not the file's `TASK-<n>`; `parent` not the REQ | BLOCKER |
| unparseable or repeated frontmatter line | BLOCKER |
| dependency id not in the task set; dependency cycle (each cycle printed once) | BLOCKER |
| no path under `## Files to Create/Modify` | BLOCKER |
| cross-repo: no `repo:`, or one the config's `repos:` does not declare | BLOCKER |
| a `contracts:` name missing from Shared Contracts (or the section or file absent); a malformed Shared Contracts row | BLOCKER |
| numbered BR or AC no `## Verification` row cites | WARNING |
| a BR matching a detector stem with no `benign_path: yes` row | WARNING |
| more than 3 dependencies | WARNING |
| cross-repo: no task on the primary | WARNING |
| a `## Files` path in `architecture.md` no task lists (skipped with a notice when the section is absent) | WARNING |
| no `## Shared Contracts` section; a contract's producer or consumer task that does not cite it | WARNING |

Cross-repo mode is the config's `repos:` mapping holding more than one entry, as
`/validate` says today. BRs are the `BR-<n>` ids at the start of a bullet under
`## Business Rules`; ACs are the bullets under `## Acceptance Criteria`, numbered by
1-based ordinal (REQ-595). A `## Verification` row is a table row whose first cell
matches `^(BR|AC)-[0-9]+$`; its fourth cell `yes` is a benign path.

**Shared Contracts.** The section runs from `## Shared Contracts` to the next `## `. It
holds either the line `None — no value crosses a task boundary.` or a table whose header
is `name | kind | values | producers | consumers`. A row's name is `^[a-z0-9][a-z0-9-]*$`
(backticks optional), its kind is one of `contract-kind`, its values are every backtick
span in the cell (at least one), and producers and consumers are `TASK-<n>` ids. A row
that does not parse, or a repeated name, blocks.

**Output.** First line `task-lint: pass (<n> tasks, <w> warnings)`,
`task-lint: blocked (<b> blockers, <w> warnings)` or `task-lint: error — <reason>`; then
`BLOCKER <where> <check>: <text>` and `WARNING <where> <check>: <text>` lines, blockers
first, in a stable order. `<where>` is a task id, a file and line, or `architecture.md`.

**Tier check (BR-8).** Committed changes only: the added lines of
`git diff <merge-base>..HEAD` with `origin/<integration-branch>`, skipping any path under
`.adlc/specs/`. The scope is the branch's added lines rather than one tier's, so a resume
needs no tier start SHA; lines from earlier tiers already passed, so it reports the same
variants a per-tier diff would, and a fix that removes a variant clears it. A literal is
the text between a matching pair of `"`, `'` or backticks on one line (scanned left to
right, non-overlapping). `norm(s)` lowercases, removes `-`, `_` and spaces, then drops one
trailing `s`. A literal `L` is a variant of value `V` when `L != V` and
`norm(L) == norm(V)`, unless `L` equals a listed value of any contract: those print
`VARIANT <path>:<line> "<L>" is a variant of <contract> value "<V>"`. A literal in a file
listed by a producer or consumer task of a contract, that is no listed value, is no
variant, and whose `norm` is within Levenshtein distance 2 of the `norm` of a value at
least 6 characters long (shorter values make every short word a near miss), prints
`ADVISORY …`. A value should be distinctive: since `norm` drops separators, a common
word listed as a value (`lint`, `--spec`) makes its ordinary uses variants, so
`/architect` lists the spellings that can drift, as they are written where they are used. First line `tier-check: pass (<n> literals in <f> files)`,
`tier-check: blocked (<v> variants)` or `tier-check: error — <reason>`. A section of
`None` (or none at all) passes with zero values.

### Skill and agent text

- `architect/SKILL.md`: Step 3 always writes `architecture.md` with `## Shared Contracts`
  (the table above) and Step 4 adds `contracts:` to each task; a new **Step 4.6** runs the
  lint fence, fixes and re-runs, at most three runs, before Step 5's footprint publish;
  the Quality Checklist points at it.
- `validate/SKILL.md`: "Validating Tasks" runs the same fence and reports each `BLOCKER`
  line as a Blocker and each `WARNING` line as a Warning; the items it decides leave the
  prose, which keeps scope, test requirements, cross-repo judgement and the vacuous-run
  check.
- `templates/task-template.md`: a commented `contracts: []` key.
- `agents/task-implementer.md`: copy contract values verbatim; report a missing one.
- `proceed/phase-4-implementation.md`: after each tier, the tier check (the tier-check
  fence, then targeted mode), and the BR-7 amendment step; `proceed/SKILL.md` Phase 4
  says so in one sentence. Edits stay inside the steps this REQ owns: REQ-747 adds its
  own trial merge after each tier in the same file.
- `tools/adlc/fence_census.py` routes the three new fences (`task_lint.py` added to
  `TOOLKIT_SCRIPTS_BY_PATH`) and moves the excised `validate/SKILL.md` acknowledgement
  fence to its new index; the goldens are rewritten with `--write-goldens`.
- `tools/lint-skills/check.py`: a new `architect-preflight` check holds AC-3: the
  architect skill has a fence running `task_lint.py" lint` before `### Step 5` and
  `### Step 6`, and its step names the exit code and the three-run bound.

### Workflow engine (`workflows/adlc-sprint.workflow.js`)

`implement()` groups its tier-ordered tasks by `tier`; after the last task of each group
it runs one `tierCheck` leaf that runs the tier-check fence and the targeted-mode fence
from ToolkitRoot and reports both exit codes and verdict lines (schema `TIER_CHECK`).
The pure `tierCheckNext(report)` reads `pass` only from exit 0 with `tier-check: pass`
and `tests-diff: pass`; exit 1 with a blocked or fail line is `fix`; anything else is
`blocked`. A `fix` runs one `task-implementer` fix leaf and checks again, at most three
check leaves per tier; the third failure returns a `blocked` terminal (`tier-check`).
The Phase-2 architect prompt names Shared Contracts and the lint preflight.

## ADRs

- **ADR-1: one engine, two verbs.** The lint and the tier check share the Shared
  Contracts parser, so they live in one module; two modules would parse the table twice
  and drift (LESSON-945).
- **ADR-2: the pipeline's reader, then fail closed.** The lint reads frontmatter with
  `lessons.read_frontmatter` rather than its own parser and refuses every line that
  reader would skip or misread (LESSON-716).
- **ADR-3: the branch's added lines, not a tier SHA.** A per-tier base would be state the
  model writes and a resume must recover (LESSON-719); the branch-wide added lines are a
  superset that reports the same variants.
- **ADR-4: the exemption is exact equality with any listed value.** That is what keeps a
  repo with both `Major` and `major` as real values from blocking itself (BR-8, AC-7).
- **ADR-5: run from ToolkitRoot.** Every fence runs the installed engine, never a copy in
  the tree under check, as the REQ-743 gate does (LESSON-718).

## Testing

`tools/adlc/tests/test_task_lint.py` and `test_task_lint_tier.py` build fixture REQs in
`tmp_path` and a real git repo for the tier check; `workflows/tests/helpers.test.js`
covers `tierCheckNext`, the tier grouping and the tier-check prompt;
`tools/lint-skills/tests` covers `architect-preflight` on the real tree and on a decoy.

## Lessons applied

LESSON-716 (parse as the reader does, fail closed), LESSON-404 (anchor the section and
table parsers at line start), LESSON-616 and LESSON-012 (exit code, not the model's
reading), LESSON-718 (gates run from ToolkitRoot), LESSON-945 (one implementation),
LESSON-963 (fixtures built from the real reader).

---
id: REQ-744
title: "Architecture — Phase 5 diff digest, per-reviewer slices and one owner per concern"
created: 2026-12-15
updated: 2026-12-16
---

# Architecture — REQ-744

## Approach

Phase 5 reads the diff once, in code, and hands every panel member the same
digest plus a slice of its own. Three pieces, each with one writer:

1. **`tools/delegate/diff_digest.py`** (new, stdlib) builds, validates, slices and
   renders the digest. It is the only thing that decides which paths a reviewer
   starts from (BR-11), and the only thing that checks the explorer's surfaces
   (BR-1). The model never computes a slice.
2. **`tools/delegate/verify_panel.py`** (new, stdlib) owns the `verify.panel`
   schema shared with REQ-745 (BR-8): one validator and one atomic writer into the
   primary-path `pipeline-state.json`. `run_outcome.py record-verify` keeps the
   `panel` key when it rewrites `verify` (today it replaces the whole object).
3. **The six agent files** carry one owner per concern (BR-4). The owner table
   lives in `.adlc/context/conventions.md` between `<!-- concern-owners -->`
   markers, and a new `tools/lint-skills` check, `concern-owners`, holds each
   panel agent's checklist headings equal to its rows (AC-3).

`/proceed` Phase 5 Step A (main and subagent mode) and the workflow engine's
`verify()` both run the same three digest commands, so the engines stay in
parity (BR-9). The steps live in a new companion, `proceed/phases-digest.md`,
because `proceed/SKILL.md` is at 476 of its 500-line budget.

## The digest (DiffDigest)

`diff_digest.py build --repo <id> <worktree> <base> [--repo …] --tasks-dir <dir> --out <file>`

- `files`: one entry per path in `git diff --name-only <base>...HEAD` of each
  repo, `{ path, repo, component, status, hunks: [{ header, text }], surfaces: [] }`.
  `component` is `<first dir>/<second dir>` of the path (`tools/delegate`), the
  first directory alone for a file one level deep (`agents`), `(root)` for a
  top-level file. Hunks come from `git diff -U3`, cut at 400 lines a file (a
  `truncated: true` flag says so; the reviewer reads the file).
- `coverageMap`: `{ "BR-n" | "AC-n": [path] }` from every task's `## Verification`
  table: the rule maps to that task's `## Files to Create/Modify` paths that are in
  the digest. Empty when there are no tasks (allowed).
- `surfacesSkipped`: present until `surfaces` applies a reply; its reason is
  `not-run` at build.
- Written to `git rev-parse --git-path adlc/diff-digest.json` of the primary
  worktree by default: inside the git dir, so it can never be committed, and per
  worktree, so concurrent REQs cannot share one.

`validate --digest F` re-reads every repo's changed-file list and exits 1 naming
each file the digest lacks (BR-1, AC-1, LESSON-010). `build` runs it before it
writes, so a build that would omit a file fails.

`surfaces --digest F (--input REPLY | --skipped REASON)`: the explorer's reply is
`{"surfaces": [{"path", "name"}]}`. Code keeps a surface only when `path` is a
digest file and `name` occurs in one of that file's hunks (`+`/`-` lines), drops
the rest with a count, and replaces `surfacesSkipped`. `--skipped` (subagent mode,
no subagents, a reply that does not parse) leaves every `surfaces` empty and
records the reason (BR-1 benign path, AC-9). Neither stops Phase 5.

`slices --digest F` prints `{ agent: { paths, rationale } }` for the four
sliced members by BR-11's rules (regexes over hunk text and path patterns, named
constants in the module). correctness-reviewer and the reflector get no slice: each
gets every hunk (BR-3; the reflector since the REQ-740 pilot, `pilot/README.md`). A slice its rule leaves empty becomes every changed file
with `rationale` saying so (AC-8).

`render --digest F --agent NAME` prints the text block a prompt carries: the
digest summary (files by component, hunk headers, surfaces, coverage map), the
agent's slice and rationale, and the hunk bodies — every hunk for
correctness-reviewer and the reflector, the slice's hunks for the others (AC-2). Every reviewer is
told the slice is a starting set and it keeps Read/Grep over the worktree (BR-2).

`panel --digest F --agents-dir D [--failed REASON] [--state S]` builds one
`verify.panel` entry per panel member: `{ agent, status: "dispatched", slicePaths,
model }`, the model read from the agent file's `model:` frontmatter. `--failed`
(a build that failed) adds `digest: "failed"`, `digestReason` to each entry and
`slicePaths` is every changed file (BR-1's failed-build path). With `--state` it
records through `verify_panel.record`.

### A failed build

When `build` exits non-zero, Phase 5 does not halt: the panel is dispatched as
before this REQ (full changed-file list, no digest block), and `panel --failed`
records it. The list of changed files then comes from `git diff --name-only`, which
the orchestrator already holds.

## verify.panel (shared with REQ-745)

`[{ agent, status, rule?, reason?, slicePaths?, model?, digest?, digestReason? }]`,
one entry per panel member per run. `verify_panel.validate_entries` refuses an
unknown key, a `status` outside `dispatched|skipped`, `rule`/`reason` on a
dispatch, `slicePaths`/`model` on a skip, a repeated agent, and `digest` other
than `failed`. REQ-745 adds skips through the same module; neither renames a field.

## Concern owners (BR-4)

| concern | owner | checklist headings |
|---|---|---|
| logic and edge cases | correctness-reviewer | Logic Errors, Async & Concurrency, Error Handling, Edge Cases |
| security | security-auditor | Input Validation, Authentication & Authorization, Data Exposure, Rate Limiting, Error Information Leakage, Dependency Vulnerabilities |
| test coverage and mocks | test-auditor | Coverage Gaps, Mock Completeness, Test Quality, Test Determinism, Integration Tests |
| conventions | quality-reviewer | Naming Conventions, Logging, Configuration, Code Duplication, Validation Consistency, API Response Format, Import/Export Style |
| architecture and contracts | architecture-reviewer | Layered Architecture Compliance, Separation of Concerns, API Contract Compliance, Backward Compatibility |
| BR/AC completeness and intent | reflector | BR/AC Coverage, What the Change Leaves Out, Completeness |
| second look: logic and edge cases | reflector | Correctness (Second Look) |

**ADR-6 (2026-12-16): the reflector is the panel's one deliberate second reader.** The
REQ-740 pilot lost an upheld blocking defect that only the old reflector and the old
correctness-reviewer had raised. The reflector keeps its completeness role and regains
an independent correctness pass over every hunk, recorded as a `second look:` row, which
the lint accepts for the reflector alone, over a concern another row owns.

Removed: correctness-reviewer `Security`; architecture-reviewer `Test Coverage`,
`Mock Completeness` and its response-format bullets (quality's); reflector
`Correctness`, `Convention Compliance`, `Architecture`, `Testing`; quality's
"no sensitive data in logs" bullet (security's Data Exposure). quality's `Input
Validation` becomes `Validation Consistency`, so no heading is shared.

The reflector's output gains a `coverage:` table in `lite-reviewer`'s row format
(`| id | status | evidence |`, `met|partial|unmet`), an `unmet` row a Critical and
a `partial` row a Major finding (BR-5), plus "What the change leaves out".
`/reflect` says it is now the completeness-and-intent check and points to
`/review` for the rest.

## Models (BR-7)

`_SHIPPED_DEFAULTS["reflector"]` becomes `("reviewer", "sonnet")` and
`agents/reflector.md` `model: sonnet`, so `adlc agents render --check` stays clean
(AC-7). security-auditor, correctness-reviewer and the arbiter stay on Opus.

## Workflow engine (BR-9)

`verify()` gains, before the panel, one IO leaf per touched repo (`digestPrompt`,
Haiku) that runs `build` and prints the digest path, one explorer leaf (Haiku,
`SURFACES` schema) and one IO leaf that runs `surfaces`, `slices`, every member's
`render` and `panel --state`, returning `DIGEST` (`{ status, digestPath, blocks: {
agent: text } }`). `reviewPrompt` takes the member's rendered block and puts it in
the prompt. A digest leaf that fails or returns `status: failed` gives every member
no block, and the leaf's `panel --failed` records it. Step D's re-check prompts
pass no block (Out of Scope: Step D keeps its full-diff inputs).

## Key decisions

- **ADR-1: code builds the slices, the explorer only names surfaces.** The model
  cannot narrow a reviewer, and a surface it invents is dropped by a text match.
- **ADR-2: the digest lives in the git dir.** It is a per-run working file, never
  an artifact, so it must not be committable or shared between worktrees.
- **ADR-3: a failed build fails open.** More review, never less: the panel runs as
  it did before this REQ and the failure is recorded on every entry.
- **ADR-4: the old panel is kept by reference, not by copy.** BR-10's comparison
  uses the six agent files and `proceed/SKILL.md` at this REQ's merge base, read
  with `git show <base>:agents/<name>.md`, so no second copy of the checklists ships.
- **ADR-5: the explorer is a harness built-in explorer at the Haiku tier**, not a
  new toolkit agent: no agent file, render default or vendoring change for a
  prompt that only lists symbol names.

## Lessons applied

LESSON-010 (a digest that drops a file fails its build), LESSON-330 (the reflector
keeps the BR/AC cross-check), LESSON-729 (`verify.panel`'s writer and its reader
`record-verify` change in one task), LESSON-906 (the slice rules get must-not-fire
cases), LESSON-960 (trial-merge at Phase 4 entry and before review).

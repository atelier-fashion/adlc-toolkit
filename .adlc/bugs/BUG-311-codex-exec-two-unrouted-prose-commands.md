---
id: BUG-311
title: "On Codex the exec prompt still asks for Phase 4's trial merge and Step 0's prCreatedAt read, which have no route"
status: resolved
severity: low
created: 2026-12-02
updated: 2026-12-02
component: "adlc/exec-prompt"
domain: "exec"
stack: ["python", "markdown"]
concerns: ["correctness"]
tags: [exec-prompt, codex, sandbox, sandbox-pairs, trial-merge, overlap-gate, pr-created-at, outside-fence-commands, br-10]
introduced_by: [REQ-726]
attribution: derived
---

## Description

Under `/sprint --exec` on Codex, a harness that runs what no rule matches inside a sandbox,
REQ-726 BR-10 requires every command the exec text asks a session to run outside a fence to
have a route: the sandbox, an exit, a runner fence, the engine, or named and not asked for.
Two had none, and REQ-726 declared them a follow-up (finding F20, BR-10 partial). They are
the two rows of `OPEN` in `tools/adlc/tests/test_req726_outside_fence_commands.py`:

- **Phase 4's early overlap gate** (`proceed/SKILL.md`, "Precise overlap gate"): the text
  has the session source `partials/trial-merge.sh` and run
  `adlc_trial_merge "<worktree>" origin/<integrationBranch>`. No fence holds it, and no exec
  allow admits `.` or `source`; the exec notes themselves say "Never source a partial
  yourself".
- **Step 0's `prCreatedAt`** (`proceed/phase-0-setup.md`, item 8a): the text has the
  session record `prCreatedAt` "from `adlc_forge_pr_view <n> --json number,url,createdAt`".
  The draft-PR runner fence prints `url=` and `number=` only, and no fence makes that read.

## Reproduction Steps

1. Build the Codex pipeline prompt: `exec_prompt.pipeline_prompt(..., adapter=<codex>)`.
2. Read the Phase 4 and Step 0 sentences above in it: both are still there.
3. `test_req726_outside_fence_commands.py` holds both to the `open` disposition, and
   `OPEN` names them.

## Expected Behavior

Each command has a route on Codex, and Claude's exec prompts and a solo `/proceed` stay byte
for byte as they are (REQ-726 BR-22).

## Actual Behavior

The Codex session is asked for two commands it cannot run: one it is also told never to run
(source a partial), and one forge read with no fence.

## Environment

`adlc sprint-exec run --harness codex`, toolkit at 8773c89.

## Root Cause

Prior lessons consulted:
- LESSON-926 — A streamed harness can end a turn on a failure event instead of the success one (score 13)
- LESSON-920 — An exec prompt cut from a skill keeps the skill's prose commands, and the fence census never sees them: give each one a route, or state what the engine already read in its place (score 3)
- LESSON-921 — A guard that lists a prompt's unroutable commands by name sees only the family it was written for (score 3)
- LESSON-925 — Before giving an unroutable prose step a route, find what reads its result in that mode: when the reader is excised, drop the step and pin that premise in a test (score 3)
- LESSON-887 — On a sandboxed harness an allow rule is an exit from the sandbox, not a pre-approval (score 3)

The pipeline prompt is cut from the skills, so it keeps their prose commands (LESSON-920).
REQ-726 gave the prose `git fetch` calls a route with `exec_prompt.SANDBOX_PAIRS`, rewrites
applied on a sandboxing harness only, and left these two without one.

LESSON-925 decides both: before routing a prose step, ask what reads its result in this mode.

- **The trial merge.** Its result decides whether Phase 4 returns `blocked` early, to save
  implementation effort on a branch that will have to rebase. The gate is best-effort by its
  own text, and the authoritative gate is the one before the merge. Under `--exec` the session
  never merges: the orchestrator does, and before it merges it trial-merges the PR's head
  against `origin/<integrationBranch>` in a detached worktree of its own
  (`sprint_exec._trial`, `exec_gates.trial_merge`), rebases on a conflict up to
  `auto_rebase_max_attempts`, and holds the run `blocked` when that fails
  (`test_exec_approve.py::test_approval_protocol_per_adapter` asserts verify < trial < merge).
  A runner fence would buy only the early stop; an engine run before launch has nothing to
  test (the branch has no commits at the first launch). So the step is dropped from the Codex
  prompt, which says why in its place.
- **`prCreatedAt`.** Nothing reads it back, in any mode: no module under `tools/adlc/` and no
  file of the exec set reads `repos[<id>].prCreatedAt`. `/manifest` and the engine read
  `createdAt` from the forge themselves. A fence or an engine read would record a value no one
  reads, so the Codex prompt records `prUrl` and `prNumber` only and says why.

Attribution: the root-cause range is `tools/adlc/exec_prompt.py` `SANDBOX_PAIRS`, which
`git blame` derives to REQ-726, the requirement that introduced the sandbox rewrites and
declared these two as its follow-up.

## Resolution

Two more `SANDBOX_PAIRS` rewrites, applied on a sandboxing harness only, so Claude's exec
prompts, its census golden and a solo `/proceed` are unchanged (REQ-726 BR-22):

- `proceed/SKILL.md`: the existing pair, which put the engine-fetch note in place of Phase 4's
  fetch, now replaces the whole overlap-gate paragraph after its heading with that note and
  `exec_prompt.OVERLAP_GATE_NOTE`: skip the gate, the orchestrator runs the authoritative one
  before it merges.
- `proceed/phase-0-setup.md`: record `prUrl` and `prNumber`, and leave `prCreatedAt` unset
  (`exec_prompt.PR_CREATED_NOTE`).

The enumeration test's two `open` rows become rows of `DROPPED`, each held to the source
sentence that asked for it, the delivered sentence in its place, and the premise LESSON-925
asks to pin. `OPEN` is empty. The README's exec residual says what changed.

## Files Changed

- `tools/adlc/exec_prompt.py` — `OVERLAP_GATE_NOTE`, `PR_CREATED_NOTE`, and the two pairs.
- `tools/adlc/tests/test_req726_outside_fence_commands.py` — `DROPPED`, its checks, and an
  empty `OPEN`.
- `tools/adlc/tests/test_exec_docs.py` — the residual's words, and the fetch-pair count.
- `tools/adlc/tests/test_req726_prompt.py` — the docstring names the two dropped steps.
- `README.md` — the exec residual.

## Deployment

n/a: the toolkit has no deploy target. The fix merged to `main` as 1ff628b (PR #378, 2026-12-02).

## Lessons Captured

NO_ENTRY: LESSON-925 already holds the transferable rule (drop an unroutable step whose result
nothing reads in that mode, and pin the premise in a test); this bug applied it.

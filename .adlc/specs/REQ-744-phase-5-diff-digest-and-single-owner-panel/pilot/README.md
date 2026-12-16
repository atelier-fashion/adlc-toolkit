# BR-10 pilot: the old and new Phase-5 panels on REQ-740

The first run of BR-10's comparison, on one REQ. **BR-10 and AC-6 stay open**: the
comparison needs 3–5 REQs, and the new-panel half is re-run against the revision this
pilot caused.

## What ran

Both panels reviewed REQ-740's squash merge, `f626aac^1..f626aac` (70 files), read-only.
Token figures are the Agent tool's per-agent totals.

| file | panel | source |
|---|---|---|
| `old-panel.json`, `old-panel.md` | the six agents and `proceed/SKILL.md` Phase 5 at `main` `a4220b2`, with the arbiter's verdicts | branch `claude/req-744-pilot-old` |
| `new-panel.json`, `new-panel.md` | this REQ at `769d6f6`: digest, slices, single-owner checklists; no arbiter | branch `claude/req-744-pilot-new` |

## What it showed

- **Cost passes.** The six reviewers used 1,299,030 tokens on the old panel and 794,344
  on the new one: −38.9%, against BR-10's 35%. With the surfaces explorer (127,400
  tokens on Haiku) counted, −29.0%.
- **No loss fails.** The arbiter upheld three blocking findings from the old panel:
  - F2, `tools/delegate/spec_attack.py:772`, a substring path test: the new panel's N3.
  - F3, unredacted adversary text in prompts: the new panel's N4.
  - **F1, with no counterpart:** `workflows/adlc-sprint.workflow.js:3311`. `attackSpec`
    ignores the recorded `specAttack.stage`, so a re-run after an `adversary-findings`
    hold re-dispatches the adversary, `propose` exits 2 past `judged`, and the REQ cannot
    leave Phase 1. The old reflector and the old correctness-reviewer raised it. The new
    correctness-reviewer, which had every hunk, did not.
- **The reflector carried real weight.** The old reflector raised 13 of the old panel's
  35 findings; the narrowed reflector (completeness and intent only, on a slice) raised 1.
  Its second look at correctness was catching defects the owner missed.

## What changed because of it

- The reflector regains a correctness pass, `Correctness (Second Look)` in
  `agents/reflector.md` (logic, edge cases, error paths, state and resume handling), and
  receives every hunk, as correctness-reviewer does (BR-3). It keeps its BR/AC coverage
  table and completeness role, and stays on Sonnet (BR-7).
- The concern-owner table names it as the panel's one deliberate second reader, a
  `second look:` row and not a second owner, and the `concern-owners` lint accepts that
  row for the reflector alone, over a concern another row owns (BR-4).
- The spec's BR-3, BR-4, BR-5 and BR-11 are amended, with these figures under "Pilot
  evidence" (LESSON-751).

## What remains

Re-run the new-panel half on REQ-740 against this revision, then the rest of BR-10's
3–5 REQs, as `../verification.md` "BR-10 — what remains to run" says. The extra full-diff
reader costs tokens, so the cost threshold must be measured again, not assumed.

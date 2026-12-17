---
id: REQ-749
title: "Architecture: /innovate sizes the bake-off before Phase 0"
status: approved
created: 2026-12-17
updated: 2026-12-17
---

# Architecture — REQ-749: sizing the bake-off before Phase 0

## Approach

Sizing is one more step inside `/innovate`'s brief step (REQ-741 BR-2 step 2), between
`begin` and `start`. As everywhere in `/innovate`, the skill text orders the steps and
dispatches the agent, and `tools/delegate/innovate.py` decides everything with a right
answer: which criteria can separate entries, whether the sizer's reply is valid, whether
a halt is asked and which answers it takes, what `apply` writes, and the record.

```
brief check ─► begin ─► size ──► sizer: dispatch ─► size-prompt ─► sizer agent ─► size-record
                          │            reuse ───────────────────────────────────────┤
                          │            limit (recorded skipped) ────────────────────┤
                          ▼                                                          ▼
                    separable list                                halt: brief | sizing | none
                                                                  offer: keep|confirm, apply?, edited, proceed-instead
   answer keep/confirm ─► start          answer apply ─► apply-sizing ─► brief check ─► size (round 2)
   answer edited ─► brief check ─► size  answer proceed-instead ─► status proceed-instead (run ends)
```

1. **The code part** (BR-2): `separable_criteria(brief)` returns the names of the brief's
   criteria whose measure kind is `benchmark` or `review`, in brief order, from the brief
   `parse_brief` returned (LESSON-716: the one parser). `test:` criteria are never
   separable.
2. **`size --state --spec`** (read-only, except the limit case): parses the brief, computes
   the brief digest (`sha256` of the `## Innovation Brief` section's visible lines, the same
   bytes `phase1-done` fingerprints as `briefSha`) and the separable list, and prints
   `separable: <names>` or `separable: none` plus the BR-3 line. Then one decision line:
   - `sizer: reuse` when `innovate.sizing.briefDigest` equals the digest (BR-9): it reprints
     the recorded sizing and the halt decision, and no sizer is dispatched;
   - `sizer: limit` when two sizings are already recorded for this brief step: it records a
     `skipped` sizing (`problem`: a third sizing is never dispatched) and prints the halt
     decision;
   - `sizer: dispatch` otherwise.
3. **`size-prompt --state --spec`** prints the one sizer prompt (ADR-2): the spec path, the
   brief section verbatim, the separable list and `SIZER_CONTRACT`, the reply contract,
   word for word. AC-13 holds the agent file's copy equal to the constant.
4. **`size-record --state --spec (--input <reply> | --skipped <reason>)`** checks the reply
   (BR-5) and records the sizing. An invalid reply, or `--skipped`, records
   `recommendation: skipped` with its first `problem` and exits 3 (an invalid reply) or 0;
   it is never sent back. It prints the sizing and the halt decision.
5. **The halt decision** (BR-3, BR-6), computed by `sizing_decision(sizing, brief)`:
   - `differs`: a `bake-off` proposal whose kept-and-added stance names differ from the
     brief's, or any `no-bake-off`;
   - `halt: sizing` on the complete-brief path when `differs`, or when no criterion is
     separable (BR-3); else `halt: none` — the benign path (LESSON-440) and a `skipped`
     sizing without BR-3;
   - on the drafting path the `brief` halt is always asked, with the sizing beside it;
   - `offer:` the answers code takes now: `apply` only for a `bake-off` proposal that
     differs and while fewer than two sizings are recorded for this brief step (BR-6, BR-9).
   The skill passes `--path drafted|complete` to `size` and `size-record` so the printed
   halt is the one to ask.
6. **Halts and answers.** `HALT_KEYS` gains `sizing`. `ANSWERS["brief"]` becomes
   `("confirm", "apply", "edited", "proceed-instead")` and `ANSWERS["sizing"]` is
   `("keep", "apply", "edited", "proceed-instead")`. `check_answer` refuses `apply` unless
   `sizing_decision` offers it, so a `no-bake-off` or `skipped` sizing, or a second
   sizing, can never be applied (adversary A4). The `sizing` halt, like `brief`, may be
   asked while the record is `drafting` or `stopped` (a new run's brief step). `answer`
   records the answer on `innovate.sizing.answer` too (`confirm` is recorded as `keep`).
7. **`apply-sizing --state --spec`** (after `answer … apply`; `--spec` must be this REQ's `requirement.md`, as `report` checks): rewrites the brief's
   `| Stance | Directive |` table in `<spec>` in place: kept stances first, in brief order,
   with their brief directives, then added stances in proposal order with the proposed
   directives. It reads the file back with `parse_brief` and refuses (rc 1, file restored)
   unless the parsed stances are exactly the proposed ones (BR-7, AC-16). It refuses when
   the last recorded answer is not `apply`.
8. **`proceed-instead`** (BR-8). `answer --value proceed-instead` sets
   `innovate.status` to the new status `proceed-instead`, clears `pending`, and writes
   nothing else: no `start`, so no mark, no worktree, branch or PR. It prints the one line
   that `/proceed REQ-xxx` runs the spec and nothing refuses it.

## The record

`innovate.sizing`, in the primary-path state beside the rest of the `innovate` object
(written only by `innovate.py`):

```json
"sizing": {
  "briefDigest": "<sha256>", "separable": ["speed", "clarity"],
  "recommendation": "bake-off | no-bake-off | skipped",
  "stances": [{"name": "minimal", "action": "keep", "reason": "…"},
              {"name": "cache", "action": "add", "reason": "…", "directive": "…"}],
  "reason": "<no-bake-off only>", "problem": "<skipped only>",
  "proposedTeams": 2, "round": 1, "forRun": 1, "rounds": [<earlier sizings, at most one>],
  "answer": "keep | apply | edited | proceed-instead", "answeredAt": "…", "at": "…"
}
```

- `round` counts the sizings recorded for the brief step that precedes run `forRun`
  (`innovate.run + 1` when it was written). A sizing for a later brief step (`forRun`
  differs) starts again at round 1, so the count resets only when `start` starts a run
  (adversary A5). Every earlier sizing of the same step, the limit's included, is kept in
  `rounds`, each with its own `answer` and `ran`, for the report, the cost and telemetry.
- `ran` is true when a sizer agent ran for that sizing (BR-10); a reuse or a `--skipped`
  record did not, and neither did a reuse that carried the sizing into a later step.
- **The advice** is the step's first sizing, and **its answer** the first answer given
  in the step. Telemetry and the cost halt report those two, so an `apply` followed by the
  re-size it requires keeps both the proposal and the answer (review finding).
- **Reuse** (BR-9): a reused sizing whose answer is `keep` asks nothing. `begin` clears
  only a `proceed-instead` answer, and sets `reask`, which asks the halt again on either
  path, so a later run never ends by itself and never starts unasked.
- `proposedTeams` is the kept-and-added count for `bake-off`, `0` for `no-bake-off`, absent
  for `skipped`.
- `answer` is absent on the benign path and until answered.

### The end state after `proceed-instead` (ADR-3)

`STATUSES` gains `proceed-instead`. It is not in `MARK_STATUSES`, so Step 0 item 1, the
exec engine's `INNOVATE_MARKS` and the workflow engine do not hold the REQ (AC-7); none of
those readers changes. It is not `drafting` either, so `preflight` no longer treats the
record as this run's own draft: the ADR-11 in-flight check, the past-Phase-1 refusal and
the `architecture.md`/`tasks` refusal all apply to a later `/innovate REQ-xxx` while
`/proceed` builds the REQ (adversary A2). `begin` on a `proceed-instead` record begins a
new brief step as it does after `released`: status `drafting`, stage `brief`, halts
cleared, and `sizing.answer` cleared and `reask` set, so `size` with the brief unchanged reuses the
recorded sizing and the halt is asked again instead of ending the run (adversary A1).
`proceed-instead` is not offered, and `answer` refuses it, while the record is `stopped`
(a new brief step behind a stopped run): that run's mark, branch and worktrees stand, and
only `release` clears them (review finding). `summary` maps the status to
`outcome: proceed-instead`, so the `/proceed` run's
run-outcome line carries it (BR-11); `record-harness --fresh` never clears `innovate`.

## Telemetry, cost and report

- **Run-outcome** (BR-11): `SUMMARY_KEYS` gains, after `outcome`, `sizing` (the
  recommendation), `proposedTeams`, `confirmedTeams` (the stance count `phase1-done`
  recorded for this run, never an earlier run's; `0` after `proceed-instead`, which builds
  no team; else `-`) and `sizingAnswer`, from the advice and its answer. Every
  value a string, `-` when not recorded, no `status` key: `check-run-outcomes.sh` reads the
  line unchanged. `test_run_outcome.py`'s `INNOVATE_KEYS` and `test_innovate.py`'s pin move
  together (AC-11).
- **Cost** (BR-10): `cmd_cost` keeps `cost_estimate` and the `cost:` line as they are (REQ-750
  owns both) and adds two lines after it: `sizing: <recommendation>, proposed <n> teams,
  answer <answer>` and `sizer: <n> agent run(s) already spent before Phase 0`, `n` the
  sizings recorded for this run's brief step. The skill puts both in the `cost` halt's
  question (AC-10). The count is derived from the record each time, never stored on `innovate.cost`.
- **Report** (BR-12): `render_report` gains a `## Sizing` section between the outcome line
  and `## Gate`: the separable criteria (or the BR-3 line), the recommendation, each
  proposed stance with its action and reason (or the no-bake-off reason, or the skip's
  problem), and the answer.

## The sizer agent (ADR-1)

`agents/sizer.md`, a new read-only agent (`tools: Read, Grep, Glob, Bash`), tier `reviewer`,
model `opus`, as `comparator`. It reads the spec, the brief and the separable list, applies
BR-4's two judgements, and replies with one JSON object by `SIZER_CONTRACT`. Its file
carries the contract word for word.

## Key decisions

- **ADR-1: a new `sizer` agent, not the comparator with a sizing prompt.** The comparator's
  file says it never recommends and its reply contract is the scorecard's; a second contract
  in one file would make AC-13's word-for-word check ambiguous and give one agent two
  incompatible "reply with exactly" rules. The census cost of an agent is known from REQ-741
  (render defaults, three rendered `agents.json`, the exec-docs hash pin, the innovate-only
  list); it is innovate-only, so no exec text names it.
- **ADR-2: code builds the sizer's prompt.** As `team-prompt` does for teams, `size-prompt`
  interpolates only data, and carries the contract from one constant, so the agent file and
  the prompt cannot drift (test-pinned).
- **ADR-3: a new status, `proceed-instead`, for the end state.** Leaving the record
  `drafting` (the validation PR's starting point) let `preflight` treat a `/proceed` run's
  phase keys as `/innovate`'s own draft, and the run-outcome object had no outcome for it.
  `released` was rejected: it means "a stopped run's mark was cleared" and `preflight`
  reads it as a new run of a run that existed. A status outside `MARK_STATUSES` changes
  none of the three mark readers (`test_innovate_mark_parity.py` still holds them equal).
- **ADR-4: `apply` is a separate verb after the answer.** `answer` records; only
  `apply-sizing` writes the spec, refuses unless the recorded answer is `apply`, and proves
  the write by reading it back with the one parser (adversary A3).
- **ADR-5: stay out of REQ-750's surfaces.** REQ-750 (in flight) changes `cost_estimate`,
  the `cost:` line, `build_scorecard`, the comparator's contract and the report's scorecard.
  This REQ adds lines after the `cost:` line, a section before `## Gate`, new keys after
  `outcome`, and its tests in a new file, `tools/delegate/tests/test_innovate_sizing.py`.
  `origin/main` is merged at each phase boundary.

## Affected files

| File | Change |
|---|---|
| `tools/delegate/innovate.py` | sizing verbs, contract, decision, halt/answer, status, cost lines, summary keys, report section |
| `tools/delegate/tests/test_innovate_sizing.py` | new: BR-1 to BR-12, AC-1 to AC-13, AC-15, AC-16 |
| `tools/delegate/tests/test_innovate.py`, `test_run_outcome.py` | `SUMMARY_KEYS` pins |
| `agents/sizer.md` | new agent |
| `tools/adlc/agents_render.py`, `harness/*/rendered/agents.json`, `tools/adlc/tests/test_exec_docs.py` | agent census |
| `tools/lint-skills/tests/test_innovate_agents.py`, `test_innovate_mark_readers.py` | the sizer parses read-only; innovate-only |
| `innovate/SKILL.md`, `innovate/references/setup-and-gate.md` | the sizing step, halts, cost halt text |
| `tools/lint-skills/tests/test_innovate_skill_text.py` | sizing order and halt text |
| `proceed/phases-state.md`, `proceed/phases-telemetry.md` | the new status, `sizing`, the object's keys |
| `README.md`, `CHANGELOG.md` | one line each |

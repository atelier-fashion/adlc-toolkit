---
id: REQ-750
title: "Architecture: benchmark and test criteria ranked by code"
created: 2026-12-16
updated: 2026-12-16
---

# Architecture — REQ-750

## Approach

REQ-741's scorecard (its ADR-12) takes every criterion's value and order from the
comparator's reply, and code checks only that each citation exists. This REQ splits the
criteria by their measure, once, where the brief is read at the gate commit:

- `benchmark:` and `test:` criteria are **measured**. Code builds their values and
  orders from the record: a benchmark's values from each survivor's
  `gateResults.benchmarks[<name>]`, grouped by exact equality and ordered by the
  benchmark's direction; a test criterion's one group of every survivor (each passed every
  acceptance test), its value the entry's `gateResults.acceptance` counts.
- `review:` criteria are **judged**. The comparator still values, cites and orders them,
  and code still checks every citation, exactly as ADR-12 does.

The totals and the recommendation (`score_totals`, `recommend`) are unchanged: they read
one order per criterion and do not care where it came from (BR-6).

Everything lives in `tools/delegate/innovate.py`. No new verb, no new stage and no new
state key outside the `scorecard` object.

## Data model (the `scorecard` object, additive)

- `scorecard.criteria[i]` gains `source`: `measured` or `judged`. A scorecard written
  before this REQ has none, and every reader treats an absent `source` as "not recorded"
  (BR-9): it is never inferred from the name or the brief.
- `scorecard.values[<stance>][<criterion>]` for a measured criterion is
  `{"value": <number or text>, "citations": [...], "checked": true}`. A benchmark's value
  is the recorded number, cited `bench:<name>`; a test criterion's is
  `"<passed> of <total> passed"` with no citation. Judged values keep ADR-12's shape.
- `scorecard.judged` is not added: "no criterion needed judgement" is derived from every
  criterion's `source` being `measured`.

## Code changes

1. **`brief_criteria(brief)`** (new, pure): from a parsed brief, the criteria with
   `name`, `weight`, `source`, and for a benchmark criterion its `benchmark` name and
   `direction` (from the brief's Benchmarks table). `_brief_criteria(repo, commit, rel)`
   keeps reading the spec at the gate commit with `parse_brief`, the one brief parser
   (LESSON-716), and returns `brief_criteria(...)`.
2. **`measured_orders(criteria, survivors, entries)`** (new, pure): for each measured
   criterion, `{"values": {stance: value}, "order": groups}`. It raises `_Refused` naming
   the entry and the benchmark when a survivor has no recorded number for a benchmark the
   brief names (BR-5). A recorded value that is not a finite number (`bool` excluded) is
   the same defect.
3. **`check_score_reply(value, criteria, measured=())`**: a `values` or `order` item
   naming a measured criterion is refused with a problem that names that criterion
   (`… scores speed, a measured criterion: code ranks it from the gate's record`). The
   criterion name printed is the brief's, already matched, so no reply text is echoed.
   With `measured` empty, behaviour is byte-for-byte ADR-12's.
4. **`build_scorecard(criteria, survivors, reply, checker, measured=None)`**: measured
   criteria take their values and orders from `measured`; every other criterion is judged
   as before. A criterion list without `source` keys (the census replay of a recorded
   scorecard) takes the old path untouched, so AC-9's replay rebuilds the dogfood
   scorecard exactly.
5. **`cmd_scorecard`**: reads the criteria and the entries, runs `measured_orders` before
   it reads any reply (a BR-5 refusal is exit 2, `UsageError`, so the comparator is not
   resent for a defect of the record). With no `review:` criterion, `--input` must be
   absent and the scorecard is built from an empty reply (BR-10); with one, `--input` is
   required as before.
6. **Display**: `scorecard_lines` prints a measured benchmark criterion as
   `criterion speed (weight 2, measured): ideal (0.022614) > invert (0.02412) > …`, a
   measured test criterion with `measured`, a judged one with `judged`, and a criterion
   with no source with `source not recorded`. `scorecard_table` shows a measured cell as
   `<value> (measured, rank n)`; judged and unrecorded cells keep ADR-12's
   `(checked|unverified, rank n)`, so a recorded scorecard prints the rows it printed
   (AC-9, the census compares them with `scorecard.txt`).
7. **Report** (`render_report`): the Scorecard section opens with one line per criterion,
   `- <name> (weight n): measured | judged | not recorded`, and, when every criterion is
   measured, `No criterion needed judgement: no comparator was dispatched.` (BR-8,
   BR-10). Each entry's `Scorecard:` line marks measured values `measured`.
8. **Cost**: `cost_estimate(teams, comparator=True)` counts the comparator only when
   `comparator` is true. `cmd_cost` reads the brief at `phase1.head` with `parse_brief`
   and passes `comparator=` whether any criterion is `review:`; when that read fails it
   counts the comparator (an estimate errs high). Keyword-only extension keeps REQ-749's
   sizing free to add its own arguments.

## Skill and agent text

- `agents/comparator.md` and `innovate/references/teams-and-pick.md` "The compare" carry
  one reply contract, between `<!-- comparator-reply-contract -->` markers, word for word
  (AC-7). It says the reply covers `review:` criteria only, and that code ranks
  `benchmark:` and `test:` criteria and refuses a reply that values or orders one.
- "The compare" dispatches the comparator with the `review:` criteria only, and skips the
  dispatch when the brief has none: `scorecard` runs without `--input`.
- `innovate/SKILL.md` step 11 and the resume table say the same in one line each;
  `setup-and-gate.md` "The cost" says the estimate counts no comparator when no criterion
  needs judgement.

## Key decisions

- **ADR-1: measured criteria are split by measure kind, not by whether the comparator
  happened to cite a number.** The brief declares the measure; the gate records the value;
  code needs neither judgement nor the comparator. Rejected: keeping the comparator's
  order and checking it against the values, which would add a second check of a ranking
  code can simply compute.
- **ADR-2: exact equality is the tie rule** (spec Assumptions). Noise margins are an open
  question that would change the Benchmarks table REQ-749 also reads.
- **ADR-3: the BR-5 refusal is exit 2, before any reply is read.** It is a defect of the
  record, not of the reply, so the compare step's resend loop (exit 1 and 3) must not
  fire on it. `entry-check` records an entry's values once per head, so the way forward
  the refusal names is to stop the bake-off; the spec's BR-5 is corrected to say so.
- **ADR-4: an absent `source` is never inferred.** A recorded scorecard is shown as
  recorded (BR-9), and inferring a source from the brief would re-label it.

## Known limit

A benchmark's value is the last line its command prints in the entry's worktree, so code an
entry wrote decides it. REQ-741's comparator saw the same value and did not check it
against the code either, so this REQ removes no check that existed; it does remove a
reader who might have noticed. With no `review:` criterion no model reads the entries
after the attack. The gate's command and harness are gate paths an entry cannot change
(`gate-files-changed`), and the adversary's diff lens attacks each survivor. A pick-time
warning when an entry changes what a benchmark exercises is left to a follow-up.

## Lessons applied

- LESSON-716: the cost estimate and the scorecard read the brief with `parse_brief`, the
  validator's own parser.
- LESSON-961 / LESSON-963: the measured values are read from the record the gate wrote
  (`innovate_gate.judge_entry` shape), and the tests build that record by running the
  gate's `entry-check`, not by hand.

## Spec correction found in design

BR-5's way forward said "run the entry's gate check again so its values are recorded".
`innovate_gate.py entry-check` reprints an entry already checked at its head and never
re-records it, so that way does not exist. BR-5 now names the stop alone.

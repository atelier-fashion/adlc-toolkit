# REQ-741 AC-1 dogfood: `/innovate` on a fixture spec

- **Date:** 2026-12-16
- **Toolkit commit:** 1d1d059 on `claude/brave-curie-2nf7mf`, the REQ-741 tree with TASK-367
  to TASK-374 committed and TASK-375 still being written.
- **Harness:** Claude Code (cloud session). Teams, the tester, the adversaries and the
  comparator ran through the Agent route (`mode: agent`), not the Workflow tool.
- **Fixture:** a throwaway git repo `textstats` (main at ffd037f) with a bare local origin.
  The package `textstats/basic.py` has `words` and `word_count` and 12 existing tests. The
  spec `requirement.md` here asks for `top_words(text, n)`, a fixed interface, with BR-1 to
  BR-5, AC-1 to AC-5 and an Innovation Brief: correctness (weight 3, test AC-1), speed
  (weight 2, benchmark `top-200k`), clarity (weight 1, review). The stances were minimal,
  ideal and invert.

## What ran

Every step of `innovate/SKILL.md` and its references, in order:

1. Preflight, brief, roster and `begin`. Phase 1 was validated inline. The fixture's config
   disables the spec attack, since REQ-740 already dogfooded it.
2. The cost halt was answered `go` by the operator.
3. The gate was cut at 5eff6cd on `innovate/REQ-001-top-words/r1/gate` and passed
   `gate-check` on the first try: 9 acceptance tests, 3 of them guards. The baseline passed
   6 of the 12 existing tests.
4. Three teams each built in their own worktree and branch, cut from that gate commit. The
   heads were minimal c141500, ideal a0f36c5 and invert dac58bc.
5. All three entries survived `entry-check`, with 9/9 acceptance tests, the existing suite
   green and the benchmark run. Then came the per-entry attack and the scorecard, with
   every value checked (`scorecard.txt`).
6. The pick halt: the scorecard recommended ideal, and the operator picked ideal (matched).
7. `ship` fast-forwarded `feat/REQ-001-top-words` to a0f36c5 and recorded Phases 2 to 4.
   Then `report` ran, the report was committed on the REQ branch (f23ed33), the REQ branch,
   the gate and every entry branch were pushed, and `cleanup` removed the four worktrees.
   `finish` cleared the mark, and `findings` handed the winner's (empty) findings to
   Phase 5.

The fixture's Phase 5 onward was not run: the evidence ends at the hand-off.

## Files

| File | What it is |
|---|---|
| `requirement.md` | The fixture spec, with its Innovation Brief |
| `innovation-report.md` | The report `innovate.py report` wrote, as committed on the REQ branch |
| `scorecard.txt` | `innovate.py scorecard --print` over the recorded state |
| `state.json` | The run's `innovate` state object, for the replay |
| `comparator.json` | The comparator's reply, for the replay |
| `run-outcome.jsonl` | The run-outcome line, with its `innovate` object |

`tools/lint-skills/tests/test_innovate_census.py::test_dogfood_evidence_scorecard_is_cited`
replays the scorecard from `state.json` and `comparator.json` and checks it against these
files.

## Deviations and observations

- **No forge.** The fixture has no PR, so the footprint step printed nothing to publish, and
  the REQ's draft PR does not exist.
- **The run-outcome line was emitted by hand** with `--terminal blocked`, because the run
  stopped at the Phase 5 hand-off and no terminal was reached. Its `innovate` object
  (`outcome: shipped`) is what the run recorded.
- **`record-harness --fresh` exited 2** on the fixture because the operator left out its
  required `--toolkit-root` argument (`proceed/phases-telemetry.md` passes it). This was a
  usage error in the run, not a toolkit defect. It was ignored, since telemetry never
  halts a run.
- **Team prompt path (fixed after the run).** The team prompt named
  `agents/pipeline-runner.md` by a path relative to the toolkit. In a project where the
  agent is not registered, the operator had to point the team at the toolkit's copy, and a
  one-line pointer was prepended here. The prompt now names the toolkit's copy by its
  absolute path on an `AGENT FILE:` line.
- **Adversary reply strictness (fixed after the run).** The ideal entry's adversary added
  a `note` key to each coverage rule. `attack` refused the reply (exit 3) and recorded
  `skipped (invalid-output)`, as designed: an invalid reply is never sent again. So the
  winner reached Phase 5 with no attack findings. The contract the attack prompt carries
  word for word now says that every object holds exactly its listed keys at every level,
  and that a reply with any other key is refused and never sent again.
- The minimal entry's attack found one minor problem (A1: an incomplete Verification
  table), and the invert entry's attack found none.

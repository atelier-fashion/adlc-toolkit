# Innovation report: REQ-001, run r1

Outcome: shipped. The REQ branch was fast-forwarded to the ideal entry at `a0f36c53509011a9e0d701b067d380197f2e7bca`. Every other branch is kept.

## Gate

- Branch: `innovate/REQ-001-top-words/r1/gate`
- Base: `ae49c062fd5aa69835a2ac463454758d91c4f42e`
- Commit: `5eff6cd507a0393c91b20672ff78b0c83fbfc53e`
- Acceptance tests: 9
- Existing suite at the gate: 6 of 12 passed

## Entry: minimal

- Directive: The smallest change that meets every criterion.
- Branch: `innovate/REQ-001-top-words/r1/minimal`
- Head: `c141500c1a12455ab4045f062a28955e7f7a89cc`
- State: runner-up
- Gate results: acceptance 9 of 9 passed; existing suite 12 passed, 0 failed twice, 0 missing; benchmark top-200k = 0.033613
- Attack: found problems: A1 minor
  - A1 minor (medium) `.adlc/specs/REQ-001-top-words/tasks/TASK-001-top-words.md:39`: The Verification table names one test per rule, and several rules have more than one clause. BR-4 (line 39) maps only to test_ac4_str_n_raises_type_error, and AC-4 (line 44) maps only to test_ac4_bool_n_raises_type_error. No row lists test_ac4_non_str_text_raises_type_error, the only test of the text -not-a- str clause. BR-5 and AC-5 (lines 40, 45) each name only half of the regression guard (words or word_count), and no row lists test_ac5_words_refuses_non_str. Suppose a later change makes top_words(3, 1) stop raising, for example by returning early on an empty or invalid text before calling words. Every test the table names for BR-4 and AC-4 still passes, so a gate that checks each rule's listed test reports BR-4 as verified while one of its three clauses is broken.
- Scorecard: total 0; correctness AC-1 acceptance test passes (9 of 9 acceptance tests pass) (checked); speed 0.033613 (top-200k, lower is better) (checked); clarity tie-break lives in one four-line _rank_key in an 18-line module, docstring names it the ranking rule; the attack's one finding concerns the task's test table, not the tie-break (checked)

## Entry: ideal

- Directive: The best design if no constraint but the brief applied.
- Branch: `innovate/REQ-001-top-words/r1/ideal`
- Head: `a0f36c53509011a9e0d701b067d380197f2e7bca`
- State: winner
- Gate results: acceptance 9 of 9 passed; existing suite 58 passed, 0 failed twice, 0 missing; benchmark top-200k = 0.022614
- Attack: skipped (invalid-output)
- Scorecard: total 6; correctness AC-1 acceptance test passes (9 of 9 acceptance tests pass) (checked); speed 0.022614 (top-200k, lower is better) (checked); clarity tie-break lives in one _rank_key, and both the module docstring and the key's docstring name it as the one place to change ties (checked)

## Entry: invert

- Directive: Remove the need for the work, or attack the problem from the opposite end.
- Branch: `innovate/REQ-001-top-words/r1/invert`
- Head: `dac58bca5171212e964190946687c3536c601b25`
- State: runner-up
- Gate results: acceptance 9 of 9 passed; existing suite 94 passed, 0 failed twice, 0 missing; benchmark top-200k = 0.02412
- Attack: could not find a problem
- Scorecard: total 2; correctness AC-1 acceptance test passes (9 of 9 acceptance tests pass) (checked); speed 0.02412 (top-200k, lower is better) (checked); clarity tie-break lives in one _rank_key whose docstring says to change its second element, but the key orders ASCII bytes that are decoded only at the end of top_words (checked)

## Scorecard

| | minimal | ideal | invert |
|---|---|---|---|
| correctness (weight 3) | AC-1 acceptance test passes (9 of 9 acceptance tests pass) (checked, rank 1) | AC-1 acceptance test passes (9 of 9 acceptance tests pass) (checked, rank 1) | AC-1 acceptance test passes (9 of 9 acceptance tests pass) (checked, rank 1) |
| speed (weight 2) | 0.033613 (top-200k, lower is better) (checked, rank 3) | 0.022614 (top-200k, lower is better) (checked, rank 1) | 0.02412 (top-200k, lower is better) (checked, rank 2) |
| clarity (weight 1) | tie-break lives in one four-line _rank_key in an 18-line module, docstring names it the ranking rule; the attack's one finding concerns the task's test table, not the tie-break (checked, rank 2) | tie-break lives in one _rank_key, and both the module docstring and the key's docstring name it as the one place to change ties (checked, rank 1) | tie-break lives in one _rank_key whose docstring says to change its second element, but the key orders ASCII bytes that are decoded only at the end of top_words (checked, rank 2) |
| Acceptance tests | 9 of 9 passed | 9 of 9 passed | 9 of 9 passed |
| Existing suite | 12 passed, 0 failed twice, 0 missing | 58 passed, 0 failed twice, 0 missing | 94 passed, 0 failed twice, 0 missing |
| Benchmark top-200k | 0.033613 | 0.022614 | 0.02412 |
| Attack | found problems: A1 minor | skipped (invalid-output) | could not find a problem |
| Total | 0 | 6 | 2 |

recommendation: ideal

## Pick

Picked: ideal (matched).

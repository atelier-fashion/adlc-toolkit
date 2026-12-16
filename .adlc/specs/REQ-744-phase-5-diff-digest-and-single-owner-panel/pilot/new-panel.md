# REQ-744 pilot: the new Phase-5 panel on REQ-740

This is one half of the REQ-742 comparison. The REQ-744 panel (diff digest, per-reviewer slices, single-owner checklists) reviewed REQ-740's squash merge `f626aac` against its parent (`f626aac^1..f626aac`, 70 files). The review was read-only, and the arbiter was not run.

- Panel source: branch `feat/REQ-744-diff-digest-single-owner-panel` at `769d6f6`.
- Digest: `tools/delegate/diff_digest.py build` gave 70 files, 18 components and 28 rules mapped. The `surfaces` pass kept 152 and dropped 2. `panel` and `render` ran for all six members.
- Phase-5 LessonSet: `adlc_lessons select --set phase5` with `--root` set to the worktree and `--spec` set to REQ-740's spec. It loaded LESSON-917, 732, 751, 934, 712, 945, 906, 891, 887, 781, 403, 404, 331, 330 and 019. All six members got the same text.
- No delegate pre-pass, no cross-family reviewer and no arbiter.

## Token usage (as the Agent tool reported it)

| agent | model | total tokens | tool uses | duration (ms) |
|---|---|---:|---:|---:|
| reflector | sonnet | 119,912 | 13 | 269,844 |
| correctness-reviewer | opus | 234,492 | 34 | 333,943 |
| quality-reviewer | sonnet | 81,001 | 6 | 17,397 |
| architecture-reviewer | sonnet | 88,674 | 9 | 38,840 |
| test-auditor | sonnet | 90,357 | 14 | 550,896 |
| security-auditor | opus | 179,908 | 19 | 106,695 |
| **sum of the six** | | **794,344** | 95 | |

Digest leaves (counted separately from the six):

| leaf | model | total tokens |
|---|---|---:|
| surfaces explorer (built-in `Explore`, 15 tool uses, 151,367 ms) | haiku | 127,400 |
| `diff_digest.py` build, surfaces, panel and render | code, no model | 0 (about 0.25 s for the build) |

## Findings

There are 17 findings after the dedupe: Critical 0, Major 2, Minor 8 and Nit 7. 2 are must-fix.

| ref | severity | must-fix | file:line | class | raised by | title |
|---|---|---|---|---|---|---|
| N1 | Major | yes | `workflows/adlc-sprint.workflow.js:3420` | `untargeted-resume-answer-bypasses-halt` | correctness-reviewer | A plain-string resume answer is applied to the adversary's open questions that were never shown, bypassing the BR-5 halt; it can also re-run the answer leaf and rewrite the spec after Phase 1 |
| N2 | Major | yes | `.adlc/specs/REQ-740-proceed-adversary-spec-attack/dogfood-spec-attack/README.md` | `non-reproducible-dogfood-evidence` | reflector | AC-1 partial: dogfood evidence is a hand-driven, non-reproducible run (adversary as a general agent, Phase 1 only); its record in the PR is unverified |
| N3 | Minor | no | `tools/delegate/spec_attack.py:772` | `substring-path-membership-check` | correctness-reviewer, security-auditor | _cites_spec uses a raw substring test (`path in spec_text`), so a cited path that is part of a longer path or word counts as a file the spec names, weakening BR-4 refutation evidence |
| N4 | Minor | no | `workflows/adlc-sprint.workflow.js:3690` | `unredacted-free-text-in-prompt` | security-auditor | attackPlanPrompt sends findings' location/breakScenario/refutationAttempt unredacted, and attackFixPrompt sends location raw, so adversary-quoted credentials reach more prompts and the journal (LESSON-917) |
| N5 | Minor | no | `workflows/adlc-sprint.workflow.js:3700` | `free-text-spoofs-parsed-status-line` | correctness-reviewer, security-auditor | The fix leaf acts on the judge leaf's self-reported `declined` list, parsed from lines whose adversary-controlled location text can spoof `declined, refuted`; an overturned critical/major decline can be recorded fixed but never fixed |
| N6 | Minor | no | `workflows/adlc-sprint.workflow.js:2587` | `truncated-list-silently-marked-done` | correctness-reviewer | attackQuestions truncates open questions to ATTACK_MAX_QUESTIONS (20), yet `answer` marks the whole record answered, passing questions the operator never saw |
| N7 | Minor | no | `workflows/adlc-sprint.workflow.js:3436` | `shared-halt-token-reruns-earlier-site` | correctness-reviewer | The BR-6 re-validation gate reuses the `spec-validation` halt token, so answering it also re-runs the first Phase-1 gate, which may edit the spec outside the attack flow |
| N8 | Minor | no | `tools/delegate/arbiter.py:667` | `derived-message-from-regex-source` | architecture-reviewer | The error text derives its ref prefix from the regex source (`ref_re.pattern.lstrip('^')[:1]`), which breaks for any pattern that does not start with one literal letter |
| N9 | Minor | no | `tools/delegate/spec_attack.py:159` | `private-sibling-reach-through` | architecture-reviewer | `CF = A.CF` / `RO = A.RO` reach through arbiter's private module handles instead of loading the siblings directly, adding a hidden run_outcome→spec_attack→arbiter→run_outcome chain |
| N10 | Minor | no | `tools/adlc/harness_adapter.py:508` | `loader-census-comment-drift` | architecture-reviewer | model_families is named as one of the six kept-alike loaders but carries no matching comment pointing to the other five |
| N11 | Nit | no | `tools/delegate/spec_attack.py:1039` | `recorded-attempt-taken-as-approval` | correctness-reviewer | `done` accepts any recorded attempt past revalidateFrom as BR-6 re-validation, though attempts are recorded before /validate runs |
| N12 | Nit | no | `tools/delegate/spec_attack.py:455` | `rule-mention-read-as-definition` | correctness-reviewer | _SPEC_RULE_RE treats any list item or heading starting with a rule id (incl. Out of Scope items, fenced examples) as a rule definition, producing spurious 'rules not accounted for' |
| N13 | Nit | no | `tools/delegate/spec_attack.py:1203` | `realpath-check-abspath-write` | security-auditor | cmd_report checks realpath(--spec) but writes adversary-report.md next to abspath(--spec), so a symlinked --spec writes elsewhere |
| N14 | Nit | no | `tools/delegate/check-run-outcomes.sh:233` | `log-value-printed-raw` | security-auditor | skip_reasons keys from the log are printed without validating them against the vocabulary |
| N15 | Nit | no | `tools/delegate/spec_attack.py:255` | `trivial-helper-wrapper` | quality-reviewer | _sha256 is a one-line wrapper over hashlib.sha256(...).hexdigest() |
| N16 | Nit | no | `tools/delegate/tests/test_spec_attack.py:210` | `source-text-assertion` | test-auditor | test_no_subprocess_import asserts on source text, not behaviour; a comment containing the word would trip it |
| N17 | Nit | no | `tools/delegate/tests/test_check_run_outcomes.py:230` | `skipped-shell-variant-test` | test-auditor | zsh-only paths of check-run-outcomes.sh are skipped when zsh is absent (:230, :245), leaving them unverified in zsh-less CI |

## Reflector coverage

The reflector marked BR-1 to BR-15 and AC-2 to AC-13 `met`, and AC-1 `partial`. The `partial` row is N2. The reflector listed it only as a Minor; here it is a must-fix Major, because the agent's own rule makes every `partial` row a Major finding.

## How the run was made and what to watch for

- **Prompt delivery.** Each subagent's prompt was its agent file's full text, verbatim and without frontmatter, followed by its Step A inputs and sentences. The rendered digest blocks run from 270 KB to 510 KB each, so they could not go into the prompt inline. Each block, followed by the LessonSet text, was written to a file under the heading `Diff digest (pre-computed, REQ-744)`. The prompt named that file as part of the prompt and told the reviewer to read it whole first. Reading it through tool calls counts toward each reviewer's tokens.
- **Surfaces explorer.** It ran as the built-in `Explore` agent with the haiku model, which is what `phases-digest.md` names, and not as `general-purpose`.
- **Dedupes.**
  - The substring check in `_cites_spec` was raised by both correctness and security, and is N3.
  - The judge leaf's `declined` list as the fix leaf's authority was raised by correctness (the spoofable status line, Minor) and security (a model-reported gate state, Nit). They are merged as N5 at the higher severity.
  - The reflector's AC-1 Minor and its `partial` row are merged as N2.
- **Line correction.** The correctness reviewer cited `workflows/adlc-sprint.workflow.js:783` for N1. The `answerFor(ans, 'adversary-questions')` call is at line 3420 at `f626aac`, and N1 uses that.
- **Depth of each review.** These are the reviewers' own statements.
  - quality-reviewer spot-checked only `spec_attack.py` and the workflow engine.
  - architecture-reviewer read only the files that carry contracts.
  - test-auditor said it found three Nits but listed two. Its `tools/adlc` exec and fence suites timed out, and it got no result for `test_check.py`.
  - The reflector ran lint, 151 node tests and 967 pytest tests, and all passed.

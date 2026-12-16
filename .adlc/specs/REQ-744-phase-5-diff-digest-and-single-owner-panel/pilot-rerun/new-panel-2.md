# Phase-5 panel rerun: new panel 2 (REQ-744 digest + single-owner) over REQ-740

Base toolkit commit `f5b98055d9b9e6e8516b663fdb4d199d9433f48f`. Diff reviewed: `f626aac^1..f626aac` (REQ-740 squash, 70 files). This was a read-only review with no arbiter, no delegate pre-pass and no cross-family reviewer.

## Reviewer usage (from each Agent task-notification)

| agent | model | total tokens | tool uses | duration (ms) |
|---|---|---:|---:|---:|
| reflector | sonnet | 207115 | 18 | 472888 |
| correctness-reviewer | opus | 188522 | 24 | 217076 |
| security-auditor | opus | 183439 | 20 | 99883 |
| quality-reviewer | sonnet | 127758 | 11 | 42924 |
| architecture-reviewer | sonnet | 139047 | 19 | 82041 |
| test-auditor | sonnet | 98350 | 9 | 35798 |
| **sum of six (includes the reflector)** | | **944231** | 101 | |

## Digest leaves

| leaf | model | total tokens | tool uses |
|---|---|---:|---:|
| surfaces explorer (Explore) | haiku | 155768 | 31 |

The Agent tool reported no usage block for the foreground explorer. Its tokens are the final turn's input, cache and output tokens, taken from the subagent transcript.

## Findings: 24 total. Critical 0, Major 3, Minor 15, Nit 6. 3 are must-fix.

| ref | sev | file:line | class | mustFix | raised by | escalation | title |
|---|---|---|---|---|---|---|---|
| F1 | Major | `workflows/adlc-sprint.workflow.js:3436` | `shared-halt-token-across-sites` | yes | correctness-reviewer |  | The re-validation gate after the adversary's fix pass reuses the `spec-validation` halt token. An answer to it also re-steers the first Phase-1 gate and replays it on the changed spec. |
| F2 | Major | `.adlc/specs/REQ-740-proceed-adversary-spec-attack/architecture.md` | `suites-not-verified-green` | yes | reflector |  | BR-15 and AC-13 are partial: the final tree is not shown green. The architecture records failing suites (18, 96, 1 and 124 failures) as environmental, with no clean-environment or CI run. |
| F3 | Major | `workflows/adlc-sprint.workflow.js:3641` | `unredacted-untrusted-text-in-leaf-prompt` | yes | security-auditor | Minor→Major (LESSON-917) | The workflow engine puts the adversary's unredacted, unbounded reply and findings into the prompts of the shell-capable record and plan leaves. The solo path redacts and cuts the same fields, and only the open questions go through `attackRedact`. |
| F4 | Minor | `tools/delegate/spec_attack.py:777` | `substring-path-match` | no | correctness-reviewer, reflector, security-auditor |  | `_cites_spec` checks `path in spec_text` as a plain substring, so evidence from an unrelated file (`a.py`, `README.md`) counts as 'a file the spec names' and lets a refutation stand. |
| F5 | Minor | `tools/delegate/spec_attack.py:973` | `answer-unverified` | no | reflector |  | `answer` moves to `answered` without checking that the spec at HEAD changed or that the `(adversary A<n>)` open-question items were removed, so BR-5 is enforced by prose only. |
| F6 | Minor | `workflows/adlc-sprint.workflow.js` | `truncated-list-treated-as-complete` | no | correctness-reviewer |  | The open-question halt and the answer prompt carry at most 20 questions (`ATTACK_MAX_QUESTIONS`), but `answer` and `binding_problems` treat every open question as answered. |
| F7 | Minor | `tools/delegate/spec_attack.py:228` | `cut-through-redaction-marker` | no | correctness-reviewer |  | `_prose` and `attackRedact` join the redacted parts and then cut to 1500 characters, so a `[REDACTED]` marker can be cut to `[REDAC…`. |
| F8 | Minor | `workflows/adlc-sprint.workflow.js:472` | `legacy-wildcard-answer-new-site` | no | correctness-reviewer |  | `answerFor` lets a legacy plain-string answer also answer the new `adversary-questions` site, so unrelated guidance can be written into the spec as decisions. |
| F9 | Minor | `workflows/adlc-sprint.workflow.js` | `infra-failure-misclassified-skip` | no | correctness-reviewer |  | `attackRecordPrompt` records every non-zero `record` exit, including exit-2 setup failures, as `skipped / invalid-output`, which hides pipeline faults as adversary bad output. |
| F10 | Minor | `tools/delegate/spec_attack.py:455` | `ac-ids-not-detected` | no | reflector |  | `spec_rules` and `missing_rules` detect only `BR-n` and `AC-n` ids. Unnumbered ordinal acceptance criteria are never reported missing, and reply AC ordinals are not bounds-checked. |
| F11 | Minor | `.adlc/specs/REQ-740-proceed-adversary-spec-attack/dogfood-spec-attack/README.md` | `dogfood-differs-from-final-tree` | no | reflector |  | The AC-1 dogfood ran Phase 1 only, at 4c149cb, through a general agent, before the later settle, done and refutation changes. The PR-body record is not in the diff. |
| F12 | Minor | `proceed/phases-adversary.md:69` | `model-decided-config-gate` | no | architecture-reviewer |  | `disabled-by-config` is self-attested: the session reads `proceed.adversary.spec` and `skip` records it with no code check. The workflow engine checks the config, and the solo, runner and exec paths do not. |
| F13 | Minor | `tools/delegate/spec_attack.py:121` | `cross-module-private-coupling` | no | architecture-reviewer |  | `spec_attack.py` depends on underscore-private helpers of arbiter, cross_family and run_outcome (`_free`, `_encode`, `_SPACE_RUN` and others) through by-path loaders, with no declared contract or existence test. |
| F14 | Minor | `tools/delegate/arbiter.py:667` | `derived-message-from-regex-source` | no | quality-reviewer, architecture-reviewer, test-auditor |  | `check_shape` builds its ref-prefix letter from `ref_re.pattern.lstrip('^')[:1]`, which breaks silently for a pattern that does not start with a literal letter. It is untested for other shapes. |
| F15 | Minor | `tools/delegate/spec_attack.py:179` | `duplicated-pattern-constant` | no | quality-reviewer |  | The ref pattern is written twice in one module (`REF_PATTERN` and `_REF_RE`), with different anchoring. |
| F16 | Minor | `tools/delegate/spec_attack.py:1181` | `untested-error-path` | no | test-auditor |  | `_write_text` has no test for its refusal branches: a missing report directory, and an OSError with temp-file cleanup. |
| F17 | Minor | `tools/delegate/spec_attack.py:327` | `untested-error-path` | no | test-auditor |  | `_spec_at_head` has no test for its branches: not a directory, not a git checkout, not a plain path, and cannot read `--spec`. |
| F18 | Minor | `tools/delegate/spec_attack.py` | `untested-error-path` | no | test-auditor |  | The `cmd_report` 'declines are not judged' refusal has no test. |
| F19 | Nit | `tools/delegate/spec_attack.py:1171` | `realpath-check-abspath-write` | no | security-auditor |  | `cmd_report` checks `--spec` by realpath but writes beside its abspath, so a symlinked `--spec` writes the report outside the worktree. |
| F20 | Nit | `tools/delegate/tests/test_arbiter.py:1623` | `implementation-detail-assertion` | no | test-auditor |  | The test asserts `check_shape.__defaults__`, which is an implementation detail. |
| F21 | Nit | `tools/delegate/spec_attack.py:195` | `magic-number-in-regex` | no | quality-reviewer |  | `_SHA256_RE` hard-codes `{64}`. |
| F22 | Nit | `proceed/phases-adversary.md` | `companion-over-line-budget` | no | quality-reviewer |  | The new companion is 501 lines, over the 500-line reading figure. |
| F23 | Nit | `workflows/adlc-sprint.workflow.js` | `mirrored-constants-parity-only` | no | quality-reviewer |  | About 10 `ATTACK_*` constants mirror Python values. Parity for `ATTACK_MAX_QUESTIONS` and `ATTACK_PROSE_LIMIT` was not confirmed. |
| F24 | Nit | `.adlc/context/architecture.md:139` | `stale-count-in-prose` | no | architecture-reviewer |  | The stale count 'the exception among the four' undercounts the companions, which now number six. |

## Notes
- **sixReviewerSumIncludesReflector**: True
- **sixReviewerTokenSum**: 944231
- **usageSource**: Each reviewer's totalTokens, toolUses and durationMs are copied from the <usage> block of its Agent task-notification.
- **coverage**: The reflector marked BR-15 and AC-13 partial, with every other BR and AC met. The two partial rows are merged into F2 (mustFix).
- **escalation**: One escalation, F3, matched LESSON-917 (confidence high). The superseded lookup found nothing, and no lesson file is in the diff. The security-auditor named LESSON-917 as the closest lesson and the consolidator applied the match. No other finding matched a LessonSet lesson.
- **lessonSet**: adlc_lessons select --set phase5 over the worktree loaded 15 lessons: LESSON-891, 917, 890, 732, 751, 934, 900, 712, 945, 920, 921, 925, 903, 906, 902.
- **digest**: diff_digest.py build: 70 files, 18 components, 28 rules mapped. The explorer surfaces kept 280 and dropped 51. validate passed. verify.panel was not recorded because there is no pipeline state file in this measurement.
- **arbiter**: not run
- **reflectorQuestions**: AC-13 and BR-15: is the record of environmental failures acceptable evidence, or should CI be attached?; Should answer verify the spec edit?; Should ACs get ids for the coverage check?

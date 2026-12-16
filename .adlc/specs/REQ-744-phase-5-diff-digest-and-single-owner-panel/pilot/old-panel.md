# Old Phase-5 panel on REQ-740 (pilot measurement)

This is the Phase-5 panel as it stands on `origin/main` before REQ-744, run read-only over REQ-740's squash-merge diff (`f626aac^1..f626aac`, 70 files). Nothing was fixed.

- Panel definitions: `agents/*.md` and `proceed/SKILL.md` Phase 5 Step A at `origin/main` `a4220b28d051a778d3ad13141f199e383794e47f`.
- Reviewed tree: a detached worktree at `f626aac`.
- Lessons: `adlc_lessons select --set phase5` with `--root` the worktree, `--spec` REQ-740's requirement.md and `--base f626aac^1`. It loaded 15 lessons: LESSON-891, 917, 890, 732, 751, 934, 900, 712, 945, 920, 921, 925, 903, 906, 902. All six reviewers got the same text.
- No delegate pre-pass and no cross-family reviewer were run.

## How the inputs were delivered

Each subagent was a `general-purpose` subagent. Its brief was a prompt file holding three things:
- the agent file verbatim, with the frontmatter dropped;
- the Step A inputs: repo id, worktree path, changed files, conventions.md and/or architecture.md inlined as Step A assigns them, the lesson set, and Step A's sentence for that agent;
- a pointer to the diff.

The diff is 720 KB (about 180k tokens), so it was **not inlined**. Each agent was pointed at a saved `diff.patch` and at `git diff` in the worktree, and read what it chose. Inlining the full diff would have added roughly 180k input tokens to each agent's count.

## Usage

| Agent | Model | Total tokens | Tool uses | Duration |
|---|---|---:|---:|---:|
| reflector | opus | 296,252 | 25 | 229.6s |
| correctness-reviewer | opus | 256,762 | 31 | 339.8s |
| quality-reviewer | sonnet | 147,934 | 10 | 52.6s |
| architecture-reviewer | sonnet | 204,851 | 28 | 559.9s |
| test-auditor | sonnet | 162,678 | 30 | 1550.2s |
| security-auditor | opus | 230,553 | 20 | 142.8s |
| **Six reviewers** | | **1,299,030** | 144 | |
| arbiter | opus | 143,383 | 17 | 85.1s |

The test-auditor's duration includes about 14 minutes it spent waiting on a background test run that it had already given up on. Its interim hand-back reported 160,440 tokens, 28 tool uses and 700.5s. The table shows the final figures.

## Findings: 35 after dedupe: 0 Critical, 4 Major, 18 Minor, 13 Nit

Step B rules applied:
- Duplicates within the repo were merged, keeping every reviewer that raised the finding.
- `/review` Step 4's lesson escalation was applied. All three cited lessons carry `confidence: high` and are not superseded. That lifted three Minors to Major: F2 (LESSON-906), F3 (LESSON-917) and F4 (LESSON-891).
- F4 is a process follow-up (record a real-actor run), not a code defect, so it was not marked must-fix.

The arbiter's scope was the three must-fix Majors (F1–F3). It upheld all three and made no observations. No decline was proposed.

| Ref | Severity | Must-fix | File:line | Class | Raised by | Verdict | Title |
|---|---|---|---|---|---|---|---|
| F1 | Major | yes | `workflows/adlc-sprint.workflow.js:3311` | `resume-ignores-recorded-stage` | reflector, correctness-reviewer | upheld | attackSpec ignores the recorded specAttack.stage: a re-run after an adversary-findings hold re-dispatches the adversary and propose exits 2 past judged, so the REQ cannot leave Phase 1 |
| F2 | Major | yes | `tools/delegate/spec_attack.py:772` | `substring-path-membership` | reflector, correctness-reviewer, security-auditor | upheld | _cites_spec uses a substring test (`path in spec_text`), so a refutation may cite a file the spec never names (escalated from Minor: LESSON-906) |
| F3 | Major | yes | `workflows/adlc-sprint.workflow.js:3799` | `unsanitized-free-text-in-prompt` | security-auditor | upheld | Adversary free text reaches the fix and plan leaf prompts unredacted and unbounded; the ATTACK schema has no maxLength (escalated from Minor: LESSON-917) |
| F4 | Major |  | `.adlc/specs/REQ-740-proceed-adversary-spec-attack/dogfood-spec-attack/README.md:56` | `LESSON-891` | reflector | — | Dogfood ran Phase 1 only with a general agent; the workflow and exec paths ran only against scripted doubles (escalated from Minor: LESSON-891; process follow-up, not a code defect) |
| F5 | Minor |  | `tools/delegate/spec_attack.py:455` | `coverage-check-misses-ordinal-acs` | reflector, correctness-reviewer | — | coverage.missing never finds ACs: spec_rules only matches explicit AC-n labels, and template ACs are unnumbered ordinals; BR matching is not limited to ## Business Rules |
| F6 | Minor |  | `workflows/adlc-sprint.workflow.js:3219` | `shared-answer-key-across-gates` | correctness-reviewer, reflector | — | The post-attack re-validation gate shares the spec-validation halt token and answer key with the first Phase-1 gate, so answering it re-runs the first gate |
| F7 | Minor |  | `tools/delegate/spec_attack.py:940` | `redaction-check-spans-appended-tag` | correctness-reviewer | — | settle redacts the open-question item including the appended (adversary A<n>) tag, so a scenario ending in an assignment prefix (MY_TOKEN:) is always refused |
| F8 | Minor |  | `tools/delegate/spec_attack.py:973` | `unverified-operator-answer` | reflector | — | answer checks nothing at HEAD: a spec still carrying an (adversary A<n>) open question passes done, check and the Phase 6 check |
| F9 | Minor |  | `tools/delegate/spec_attack.py:1024` | `binding-check-ignores-stage` | reflector | — | done accepts any /validate attempt (even NEEDS REVISION) as re-validation passed; check never looks at stage |
| F10 | Minor |  | `workflows/adlc-sprint.workflow.js:3420` | `legacy-answer-misapplied` | reflector | — | A legacy plain-string answer now also answers adversary-questions and is written into the spec as rules |
| F11 | Minor |  | `workflows/adlc-sprint.workflow.js:3434` | `engine-rederives-recorded-outcome` | reflector | — | The fix leaf works from the engine's re-derived dispositions, not the specAttack record judge wrote |
| F12 | Minor |  | `tools/delegate/spec_attack.py:705` | `truncated-arbiter-scope` | reflector | — | scope_entries cuts breakScenario and proposedDecline to 200 characters with _free, so the arbiter judges truncated scenarios |
| F13 | Minor |  | `CHANGELOG.md:52` | `doc-misstates-engine-behavior` | reflector | — | CHANGELOG says solo runs run the checklist inline and fix every proposed decline; solo dispatches the adversary and the arbiter |
| F14 | Minor |  | `tools/delegate/spec_attack.py:507` | `unverified-skip-reason-passes-gate` | security-auditor | — | skip --reason disabled-by-config\|lite-lane\|invalid-output is taken on the session's word, and check exits 0 on any skipped record |
| F15 | Minor |  | `tools/delegate/spec_attack.py:1219` | `duplicated-rule-id-filter` | quality-reviewer | — | The missing-rules filter and its report line are copy-pasted between render_report and pr_section |
| F16 | Minor |  | `tools/delegate/spec_attack.py:1171` | `duplicated-report-path-derivation` | quality-reviewer | — | The report path is derived three different ways (cmd_report, pr_section, cmd_settle) |
| F17 | Minor |  | `tools/delegate/arbiter.py:667` | `regex-source-parsed-for-message` | quality-reviewer, architecture-reviewer | — | The shape-error message recovers the ref letter by slicing the regex source (ref_re.pattern.lstrip('^')[:1]) |
| F18 | Minor |  | `tools/delegate/spec_attack.py:159` | `private-sibling-coupling` | architecture-reviewer | — | spec_attack binds many underscore-private names of arbiter, cross_family and run_outcome, and no test pins them |
| F19 | Minor |  | `proceed/phases-adversary.md` | `model-read-config-switch` | architecture-reviewer | — | Whether the attack runs is decided by a model reading .adlc/config.yml, not by stdlib code (harness_yaml) |
| F20 | Minor |  | `.adlc/specs/REQ-741-innovate-competing-teams-engine/requirement.md` | `unrelated-artifact-in-diff` | architecture-reviewer, reflector | — | An unrelated draft spec for REQ-741 ships in REQ-740's change |
| F21 | Minor |  | `tools/adlc/tests/e2e/claude-exec-live.sh:259` | `hardcoded-fence-ordinal` | test-auditor | — | Hard-coded fence ordinal phases-lite.md#3: bumped by hand; only the live E2E reads it |
| F22 | Minor |  | `tools/delegate/tests/test_spec_attack.py:1020` | `silent-skip-parity-gate` | test-auditor | — | The JS-parity tests pytest.skip when node is absent, silently dropping the only Python-to-JS drift guard |
| F23 | Nit |  | `.adlc/specs/REQ-740-proceed-adversary-spec-attack/requirement.md:4` | `premature-spec-status` | reflector | — | The feature commit sets the spec to status: complete before /wrapup |
| F24 | Nit |  | `tools/delegate/spec_attack.py:1065` | `state-trusted-without-recheck` | security-auditor | — | check trusts the state's verdict/evidence for declined findings and re-checks nothing at HEAD |
| F25 | Nit |  | `tools/delegate/spec_attack.py:610` | `unbounded-input-read` | security-auditor | — | _read_json (propose --input) reads the whole file with no size cap, unlike INPUT_LIMIT |
| F26 | Nit |  | `tools/delegate/spec_attack.py:1203` | `realpath-abspath-mismatch` | security-auditor | — | report checks realpath(--spec) but writes into dirname(abspath(--spec)); a symlink splits them |
| F27 | Nit |  | `tools/delegate/spec_attack.py:213` | `constants-mid-module` | quality-reviewer | — | Constants and _prose sit mid-module, away from the vocabularies block |
| F28 | Nit |  | `tools/delegate/spec_attack.py:245` | `trivial-wrapper` | quality-reviewer | — | _out is a trivial print wrapper, and stderr output style is mixed |
| F29 | Nit |  | `tools/delegate/spec_attack.py:179` | `constant-used-only-by-tests` | quality-reviewer | — | REF_PATTERN duplicates _REF_RE and is used only by tests |
| F30 | Nit |  | `tools/delegate/spec_attack.py:148` | `hand-maintained-parallel-comment` | quality-reviewer | — | The 'one of six by-path loaders' comment is hand-copied into five files, and harness_adapter.py may be stale |
| F31 | Nit |  | `workflows/adlc-sprint.workflow.js` | `copied-vocabulary-without-single-source` | quality-reviewer | — | ATTACK_PROSE_LIMIT is not in the parity set, and ATTACK_MAX_QUESTIONS has no Python counterpart |
| F32 | Nit |  | `workflows/adlc-sprint.workflow.js:2595` | `unpinned-twin-implementation` | test-auditor | — | attackRedact's charset step is not parity-pinned to spec_attack._prose |
| F33 | Nit |  | `workflows/adlc-sprint.workflow.js:3842` | `untested-prompt-builder` | test-auditor | — | attackAnswerPrompt has no direct test |
| F34 | Nit |  | `tools/lint-skills/tests/test_adversary_skill_text.py:61` | `prose-pinning-brittle` | test-auditor | — | FENCE_LAST_LINES pins fence text byte-for-byte (brittle, deliberate under LESSON-404) |
| F35 | Nit |  | `.adlc/context/architecture.md:46` | `stale-companion-roster` | architecture-reviewer | — | The read-and-follow companion roster omits phases-adversary.md (and cross-family/arbiter); 'among the four' at :139 is stale |

## Arbiter reasons

- **F1** (upheld): No leaf in attackSpec reads specAttack.stage; propose exits 2 at stage judged or later (spec_attack.py:670-671), and an adversary-findings hold has no answer token, so a resume replays the hold.
- **F2** (upheld): _cites_spec (spec_attack.py:772-778) accepts any path where `path in spec_text`; root README.md passes when the spec names only tools/delegate/README.md.
- **F3** (upheld): attackFixPrompt passes f.location raw (adlc-sprint.workflow.js:3799); attackPlanPrompt stringifies unredacted findings; the ATTACK schema has no maxLength.

# Adversary report

- Target: `.adlc/specs/REQ-741-innovate-competing-teams-engine/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 0 critical, 7 major, 6 minor

## Coverage

Lenses run: omissions, untestable rules, contradictory rules, unstated assumptions, scope holes

Lenses skipped:

None.

Rules:

- BR-1: attacked
- BR-2: attacked
- BR-3: attacked
- BR-4: attacked
- BR-5: attacked
- BR-6: attacked
- BR-7: attacked
- BR-8: attacked
- BR-9: attacked
- BR-10: attacked
- BR-11: attacked
- BR-12: attacked
- BR-13: attacked
- BR-14: attacked
- BR-15: attacked
- BR-16: attacked
- BR-17: attacked
- BR-18: attacked
- BR-19: attacked
- BR-20: attacked
- BR-21: attacked
- BR-22: attacked
- BR-23: attacked
- BR-24: attacked
- AC-1: attacked
- AC-2: attacked
- AC-3: attacked
- AC-4: attacked
- AC-5: attacked
- AC-6: attacked
- AC-7: attacked
- AC-8: attacked
- AC-9: attacked
- AC-10: attacked
- AC-11: attacked
- AC-12: attacked
- AC-13: attacked
- AC-14: attacked
- AC-15: attacked
- AC-16: attacked
- AC-17: attacked
- AC-18: not-attacked (restates BR-23 s /status clause the /status skill s rendering of state was not inspected)
- AC-19: not-attacked (restates BR-6 only checked that the template has a commented Provenance precedent, not /validate s section checks)
- AC-20: attacked
- AC-21: attacked
- AC-22: attacked
- AC-23: attacked
- AC-24: attacked

## Findings

### A1 major BR-10 (high confidence)

- Break scenario: The fixed interface is new code: the spec calls the entry points 'every entry must expose', and the Description's examples are a new algorithm or an unfamiliar integration. On the gate commit those entry points do not exist yet. Take a Python fixture (AC-1) whose fixed interface is from pkg.ranker import rank . Every acceptance test fails with ImportError or ModuleNotFoundError at collection or at the call, before it reaches any assertion about ranking. BR-10 and AC-3 refuse exactly that suite ('fails only because it cannot load'). The only ways out are an existence assertion, which is not 'about the behavior it tests', or interface stubs on the gate commit. No rule says whether the tester may write stubs, or whether stubs are gate paths. If they are gate paths, BR-13 eliminates every entry that implements them ( gate-files-changed ). If they are not, nothing in the spec allows the tester to write them. For any library-style interface, the gate as specified cannot be built.
- Refutation attempt (survived): Looked for a stub, scaffold or skeleton rule in BR-10, BR-13, the Gate entity (paths = 'the acceptance test and benchmark files') and the Assumptions, and found none. A CLI-command interface can reach an output assertion while the command is missing, so the rule can be met for some interfaces. For function, module or file-format interfaces it cannot. 'Reach and fail an assertion about the behavior' is also not mechanically decidable beyond an assertion-versus-error distinction, so the rule still breaks.
- Disposition: fixed
- Note: BR-10 and the Gate entity gain interface stubs: not gate paths, replaceable by entries, and a load or collection error is told apart from an assertion failure by code

### A2 major BR-10 (high confidence)

- Break scenario: The tester's suite fails BR-10's check. Either an acceptance test passes on the gate commit, because the existing code already partly meets an AC that the spec does not frame as preserved behavior, or the suite fails at import (AC-3: 'refused as a gate'). The spec never says what happens next: retry the tester (how many times, with what feedback), halt for the operator, or stop the run. BR-23's list of operator halts (brief, cost, Phase 1 questions, moved REQ branch, pick) has no gate halt. BR-15's stop covers only 'no entry survives the mechanical gate'. A refused gate therefore leaves the run with no defined state after Phase 0, Phase 1 and the cost go-ahead have already spent worktrees, a draft PR and agent runs. A resume (BR-23) has no recorded halt to re-ask.
- Refutation attempt (survived): Checked BR-2's ordering, BR-15, BR-18, BR-23's halt list and the Events table (only gate_built, no gate_refused) for a failure path. None exists. 'Teams branch from the gate commit only after it exists' blocks the teams but does not say what the run does instead.
- Disposition: fixed
- Note: BR-10 gains a refused-gate path: three tester attempts with the refusal as feedback, then an operator halt gate listed in BR-23 Events gain gate_refused

### A3 major BR-12 (medium confidence)

- Break scenario: BR-12 says a team writes only to 'its own pipeline-state.json', and each team runs /proceed Phases 2 to 4. In the toolkit, those phases' state writers target the REQ's primary-path copy, repos primary .path /.adlc/specs/REQ-xxx- /pipeline-state.json (proceed/phases-state.md, proceed/phases-telemetry.md). Phase 3's R2 fence record-validate --phase 3 and Phase 4's per-task lessons fence ( lessons.tasks ) are examples. With three teams in parallel, all three resolve the same REQ id to the same primary-path file. They overwrite each other's validateAttempts.phase3 and phase4 / lessons keys, and their read-modify-write cycles race /innovate 's own writes to the innovate object (BR-23's resume record) and BR-3's mark. The teams also start at Phase 2, and the Gate Protocol requires a state file with Phase 1 completed. No rule says who creates each team's file, where it lives, or how the primary-path writers are redirected to it.
- Refutation attempt (survived): A team's state could set repos primary .path to its own worktree so that the 'primary-path copy' resolves there. The spec does not say so, and it conflicts with Gate Protocol rule 5 and with Step 0 resolving path from config. pipeline-state.json is gitignored (.gitignore line 12), so cutting the branch does not copy it to the team. BR-12 states the guarantee but gives no mechanism.
- Disposition: fixed
- Note: BR-12 says where each team s state file lives, who seeds it with Phases 0-1 complete, and that every state write of the team s Phases 2-4 resolves to it

### A4 major BR-13 (medium confidence)

- Break scenario: An entry can neutralize the gate without touching a gate path. Under pressure to pass, a team adds a conftest.py hook that marks the acceptance tests skipped, or a pytest.ini / package.json test-script change that deselects the gate directory. BR-13's diff check passes because no gate path changed. BR-14 runs 'the gate suite ... in its own worktree' with the entry's own config, and the suite exits 0 with every acceptance test skipped. No rule requires the number of executed, passing tests to equal the gate's test count (recorded at gate_built), or counts a skipped or deselected gate test as a failure. The entry survives the 'mechanical' gate without implementing anything the gate checks, which defeats the rule the design rests on ('a suite ... which no team can change').
- Refutation attempt (survived): The Assumptions accept teams reading each other's worktrees because they are cooperating agents. That covers isolation, not gate integrity, and BR-13 explicitly wants a harness-independent mechanical check. gateResults records 'pass/fail with counts', but no BR compares those counts with the gate's test count or treats a skip as a failure.
- Disposition: fixed
- Note: BR-14: every gate test must run and pass a skipped, deselected or uncollected gate test is acceptance-failed, checked against the count recorded at gate_built

### A5 major BR-15 (medium confidence)

- Break scenario: After a stop (BR-15: every entry eliminated, or BR-18: the operator picks none), BR-3's mark lasts only 'until ... the run's stop'. The REQ is left with Phases 0 and 1 complete, completed: false , a draft PR kept open 'as the record' (BR-20), and the report committed on the REQ branch. The spec does not say what state or status the REQ is left in. Without the mark, /sprint all sees a stale run, which is exactly the case BR-3 warns about. It takes the REQ and runs single-design /proceed Phases 2 to 8 on the PR meant to be a record. If the operator instead re-runs /innovate to try again with changed stances or a fixed spec, BR-1 may refuse it as in flight, or BR-23 may treat it as a resume of a finished run. Kept branches such as innovate/REQ-xxx- slug /gate and / stance collide with the new run's identical branch names. No rule covers re-running after a stop, although 'Nothing is retried automatically' implies a manual retry.
- Refutation attempt (survived): Searched BR-3, BR-15, BR-18, BR-20, BR-23, the Events table and Out of Scope for the post-stop state, a status write, mark handling after the stop, or a retry or re-run path. None exists. 'Out of Scope' excludes only automatic retries.
- Disposition: fixed
- Note: BR-15 and BR-3: a stopped run keeps a stopped mark /proceed and /sprint still refuse the REQ until a new numbered /innovate run or /innovate --release branch names carry the run number

### A6 major BR-1 (medium confidence)

- Break scenario: A REQ whose earlier /proceed run crashed at Phase 4, with three of five tasks committed on feat/REQ-xxx- slug and a state file at currentPhase: 4 , is not active by /sprint 's definition (no recent phase movement), so BR-1 does not refuse it as in flight. /innovate then runs 'Phase 0 and Phase 1 as /proceed runs them'. /proceed's Step 0 on an existing state file resumes from currentPhase (Gate Protocol 5b), so Phase 1 and the REQ-740 attack are skipped. The gate is cut from a head that already contains one design's partial implementation, so the teams are not independent. BR-19 then appends Phases 2 to 4 to a completedPhases that already holds them.
- Refutation attempt (survived): BR-1 refuses only 'in flight' and 'complete' REQs. In-flight is defined, through BR-3 and sprint/SKILL.md, as recent phase movement, which a crashed run lacks. BR-10 might refuse the gate if some acceptance test passes on the partial implementation, but that path is itself undefined, and partial work need not make any test pass.
- Disposition: fixed
- Note: BR-1 refuses a REQ whose state records any phase above 1, unless that state is this REQ s own /innovate run being resumed

### A7 major BR-8 (medium confidence)

- Break scenario: The team count and the stance count have two sources and no precedence rule. Suppose .adlc/config.yml sets innovate.teams: 4 , and the brief either has no stances (drafted from the three-stance roster) or lists three. BR-8 makes the team count 4, but Entry.stance must be a unique Stance name and Entry.branch is keyed by stance, so a fourth team has no stance and no branch name. The reverse also breaks: innovate.teams: 2 with a confirmed brief of three stances. 'The brief may replace or extend the roster' lets the roster (3) plus brief additions (2) reach 5 stances, which breaks the InnovationBrief's '2 to 4' constraint and BR-6. AC-10 tests only an out-of-range config value.
- Refutation attempt (survived): Tried reading the team count as simply the number of stances in the brief. Then innovate.teams has no effect beyond drafting, which BR-8 does not say. No BR reconciles the config's team count with the brief's stance list.
- Disposition: fixed
- Note: BR-8: the team count is the confirmed brief s stance count innovate.teams only sizes a drafted brief a brief outside 2-4 stances is refused at confirmation

### A8 minor System Model Stance.name, Gate.branch, Entry.branch (high confidence)

- Break scenario: The Stance name pattern a-z a-z0-9- 1,30 accepts gate . A brief with a stance named gate gives Entry.branch innovate/REQ-xxx- slug /gate , the same name as Gate.branch. The team then commits onto the gate branch, so the gate ref no longer names the gate commit. BR-23's 'rerun a finished gate on an unchanged head' and any later lookup of the gate by branch read a team's work, and BR-20's push of losing branches overwrites the gate branch on the remote.
- Refutation attempt (survived): Looked for a reserved-name rule on Stance.name or a uniqueness rule spanning stance and gate branches. Uniqueness is only 'in the run' among stances, and nothing reserves gate .
- Disposition: fixed
- Note: System Model: the Stance name gate is reserved

### A9 minor BR-14 (medium confidence)

- Break scenario: BR-14 eliminates an entry on any failure of 'the target repo's existing test suite', with no baseline taken on the gate commit and no retries. If the integration branch already has a red test, or a flaky test fails once, every affected entry is eliminated with existing-tests-failed , and the run may stop under BR-15 for a failure no team caused.
- Refutation attempt (survived): A team in Phase 4 runs the suite and might fix a pre-existing break. That is not required, though, and does nothing for flakes. 'Nothing is retried automatically' rules out the usual defence, and no rule runs the existing suite on the gate commit to separate pre-existing failures.
- Disposition: fixed
- Note: BR-14: the existing suite is baselined on the gate commit only a test that passed there and fails on the entry, twice, eliminates

### A10 minor BR-14 (medium confidence)

- Break scenario: no-output is in the closed elimination vocabulary, but no rule says when it applies, for example a team that commits nothing or a team that never returns. BR-14 runs the mechanical gate only 'after every team finishes or fails'. A team whose dispatch never returns blocks the gate, the attack, the comparison and the pick for every other entry, because there is no timeout or abandonment rule.
- Refutation attempt (survived): BR-11 covers teams that halt or return blocked , not teams that hang or return nothing. No BR defines a timeout, and none maps any condition to no-output .
- Disposition: fixed
- Note: BR-11 defines no-output no commit past the gate, or no result and an abandon choice for a team still building at a resume

### A11 minor BR-20 (medium confidence)

- Break scenario: BR-19 fast-forwards the REQ branch to 'the winning entry's head' and records that head in phaseHistory. BR-20 commits innovation-report.md 'on the winning branch'. If the report is committed on innovate/REQ-xxx- slug / winner after the fast-forward, the draft PR on feat/REQ-xxx- slug does not carry it, which breaks AC-11. If it is committed before, the recorded 'head' and the head the attack and scorecard judged differ. The order is unspecified.
- Refutation attempt (survived): Read BR-19 and BR-20 for an ordering or for which branch 'the winning branch' means after shipping. Neither says, and AC-11 needs the report on the PR's branch.
- Disposition: fixed
- Note: BR-20: the report is committed on the REQ branch after BR-19 s fast-forward phaseHistory names the judged entry head

### A12 minor BR-17 (medium confidence)

- Break scenario: The comparator must recommend one entry or 'declare a tie' and 'never break a tie arbitrarily', but no rule defines a tie. Criterion values are heterogeneous: test results, benchmark numbers with a direction, reviewable properties. Weights are integers, but no aggregation or per-criterion scale is specified. Given a recorded reply that recommends entry A over B, no test can decide whether A and B were really tied and the comparator broke the tie arbitrarily, so the clause cannot be checked.
- Refutation attempt (survived): Looked for a scoring formula in the Scorecard entity, the InnovationBrief criteria and BR-17. Weights and measures are named, but nothing combines them, and no AC tests the tie clause.
- Disposition: fixed
- Note: BR-17: code computes the weighted rank totals from the comparator s per-criterion ranks, and a tie is equal top totals

### A13 minor BR-20 (medium confidence)

- Break scenario: Each team gets 'its own worktree' (BR-11), but no rule removes the two to four team worktrees, or the gate's working copy, after the pick or a stop. /proceed Phase 8 tears down only the REQ's worktree. Every bake-off therefore leaves several full checkouts on disk with gitignored pipeline-state.json files showing completed: false , and /status and later runs keep reading them.
- Refutation attempt (survived): BR-20's 'nothing deletes it automatically' covers branches, which is deliberate. It says nothing about worktrees, and no other BR or the Out of Scope section mentions their cleanup.
- Disposition: fixed
- Note: BR-20: team and gate worktrees are removed once their branches are pushed, after the pick or a stop

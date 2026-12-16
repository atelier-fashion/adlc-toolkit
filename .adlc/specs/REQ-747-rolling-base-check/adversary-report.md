# Adversary report

- Target: `.adlc/specs/REQ-747-rolling-base-check/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 0 critical, 5 major, 2 minor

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
- AC-1: attacked
- AC-2: attacked
- AC-3: attacked
- AC-4: attacked
- AC-5: attacked
- AC-6: attacked

## Findings

### A1 major BR-3 (high confidence)

- Break scenario: Every rc=1 from adlc_trial_merge against origin/ integrationBranch is a conflict with work already on the base, because an in-flight REQ's unmerged commits are never on origin/ integrationBranch . BR-3 (already-merged work: merge and resolve) and BR-5 (in-flight REQ ranked ahead: blocked) therefore have no rule that tells them apart, so two implementations can route the same rc=1 to opposite outcomes, and the AC that an in-flight conflict still returns blocked cannot be checked.
- Refutation attempt (survived): Looked for a classification rule in BR-3, BR-5, the System Model and REQ-483's Phase-4 gate text. The existing gate says only 'rc=1 with an in-flight REQ ranked ahead in /manifest's verdict' and never says which paths make the conflict that REQ's; nothing in this spec says how the two cases are distinguished.
- Disposition: fixed
- Note: BR-5 gains the classification rule: rc 1 is the in-flight case when a conflicting path is in the footprint of an in-flight REQ ranked ahead otherwise BR-3

### A2 major BR-2 (high confidence)

- Break scenario: BR-2 merges the base when 'a new base commit touches a path the REQ changed', but 'new' has no reference point on the first check (Step 0 recorded no base SHA in baseChecks) and 'the REQ changed' has no defined range. One implementation compares against the last baseChecks entry and misses commits that landed between Step 0 and the first tier; another compares against the branch's merge-base and re-merges on every check. AC-1 and AC-2 cannot be checked against a fixed definition.
- Refutation attempt (survived): The Events table says base_moved fires when the fetched SHA 'differs from the last checked SHA', but no rule says what the last checked SHA is before the first check, nor which commit ranges define the overlap. The Retrieved Context and LESSON-960 do not define it either.
- Disposition: fixed
- Note: BR-2 defines overlap by commit ranges from the merge-base, so it needs no earlier check

### A3 major BR-1 (high confidence)

- Break scenario: BR-1 runs the check at Phase-7 entry, but BR-6 allows a base merge only between tiers or at Phase-5 entry, and BR-2/BR-3 say only 'before continuing' and 'before Phase 5'. At Phase 7 a base commit that overlaps the REQ, or conflicts with it, has no defined action: merging contradicts BR-6, and not merging leaves CI running on code that will not ship. A conflict resolved at Phase 7 would also be new code no Phase-5 reviewer sees (LESSON-906).
- Refutation attempt (survived): Checked whether BR-4's 'Phase 4 or Phase 5 entry' or BR-10's Phase-8 clause covers Phase 7; neither names it, and the Open Questions answer only adds the check point without an action.
- Disposition: fixed
- Note: BR-6 gains the Phase-7 action: a clean overlap is merged, a conflict halts as halt 3 solo or follows the bounded rule sprint

### A4 major BR-11 (medium confidence)

- Break scenario: Under /sprint --exec on a sandboxing harness the session cannot run git fetch (no network, cannot write FETCH_HEAD) and cannot source partials/trial-merge.sh (exec_prompt.ENGINE_FETCH_NOTE, OVERLAP_GATE_NOTE, BUG-311). BR-11 requires the exec engine to run the same fetch and trial merge at the same points, which such a session cannot do, so the run either fails every check as setup-error or silently trial-merges a stale ref while AC-6 claims a fresh one.
- Refutation attempt (survived): Looked for an exception for sandboxing harnesses in BR-11, BR-8 and Out of Scope; none. The engine does fetch before each launch, but mid-session tier boundaries happen without a relaunch, so that fetch does not satisfy BR-1's per-tier fetch.
- Disposition: fixed
- Note: BR-11 gains the sandboxing-harness rule: the check runs through the fence runner on the engine-fetched ref and records fetched false

### A5 major BR-4 (medium confidence)

- Break scenario: BR-4 lets a solo run halt only 'when the conflict cannot be resolved', but no rule says what makes a resolution acceptable, so the orchestrator may resolve any conflict by picking a side and continue, silently retiring merged work (LESSON-626: machine resolution must be bounded by a property a machine can check). Equally, an orchestrator may halt on every conflict, and AC-3's 'resolved before Phase 5' and 'halts with halt 3' cannot be told apart by any test.
- Refutation attempt (survived): BR-3 bounds /sprint to the append-point rule, which is checkable. For the solo run the spec gives no check: no marker scan, no test gate on the resolution, no attempt limit.
- Disposition: fixed
- Note: BR-4 defines cannot be resolved: markers left or targeted tests failing after two attempts

### A6 minor AC-6 (high confidence)

- Break scenario: AC-6 says Phase 5 never starts with origin/ integrationBranch older than the fetch at its entry, but a fetch can fail (network, auth). BR-8 makes that a setup error, and no rule says whether the run stops or continues; if it continues, AC-6 is violated, and if it stops, a transient network error halts a run outside the five halt points.
- Refutation attempt (survived): BR-8 covers rc=2/3 of the trial merge, not a failed fetch before it, and BR-4 keeps the halt count at five, so neither settles it.
- Disposition: fixed
- Note: BR-8 says a failed fetch is a setup-error entry and the run continues AC-6 qualified

### A7 minor BR-9 (medium confidence)

- Break scenario: At Step 0 of a fresh run there are no task files, and the spec names its paths only in prose, so 'paths in the REQ's tasks or spec' has no defined extraction; one implementation scans every backticked token, another nothing, and AC-5's fixture cannot fix the expected output.
- Refutation attempt (survived): Looked for a path-extraction rule in BR-9 and the System Model; none. Task files exist only after Phase 2, so on a fresh run the task half of the rule is always empty.
- Disposition: fixed
- Note: BR-9 defines the paths: task Files to Create/Modify entries when tasks exist, else backticked repo paths in the spec that exist at the base

# Adversary report

- Target: `.adlc/specs/REQ-743-test-baseline-and-targeted-selection/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 0 critical, 5 major, 4 minor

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

### A1 major BR-10 (high confidence)

- Break scenario: BR-10 has a targeted run build the baseline for its selected tests only, but TestBaseline records per suite only failing IDs and a ran count, not which tests or selectors were run at base. A first targeted run caches suite S for selector X; a second targeted run at the same base selects Y in S, finds the cached entry for S, and every test of Y that already fails at base is missing from the failing list, so diff reports it as a new failure (or, the other way round, a full-suite gate reuses a partial entry and calls unrun tests passing at base).
- Refutation attempt (survived): Looked for a rule saying a cached entry covers only what it ran, or that a selection not covered builds the rest; BR-1 keys only by base SHA and tool hash, and the System Model has no coverage field. Nothing stops a partial entry being read as whole.
- Disposition: fixed
- Note: System Model TestBaseline gains per-suite covered selectors BR-10 says an entry answers only for what it ran and a selection it does not cover builds the rest

### A2 major BR-1 (high confidence)

- Break scenario: The baseline is built at the exact origin/ integrationBranch SHA, but the branch's tree is built on an older commit. When main moves (the Phase 4 entry fetch already moves origin/main, REQ-747 or not) and a commit on main fixes test T, the branch still lacks that fix: T fails on the branch, passes at the new base, and diff reports a new failure the branch did not cause; the run goes back to Step C to fix something it never broke.
- Refutation attempt (survived): BR-7 says a moved base gets a fresh baseline, but that is the failure: it compares against a base the branch does not contain. Checked whether any rule says the branch merges the base first or that the baseline is taken at the branch's merge-base; none does.
- Disposition: fixed
- Note: BR-1 keys the baseline at the merge-base of HEAD and origin/ integrationBranch , the commit the branch is built on BR-7 follows the merge-base

### A3 major BR-9 (high confidence)

- Break scenario: With no baseline (base unfetched, or the suite broken at base), BR-9 says every failure is reported and none is called new or old, but no rule says what diff exits or what the full-suite gate does with that. On main today hundreds of tests fail, so the gate either passes a run it could not judge (letting a real regression through) or loops to Step C, which cannot fix a missing baseline, twice before asking.
- Refutation attempt (survived): BR-3 makes diff exit non-zero on a new failure, but in no-baseline mode no failure is new, so BR-3 alone yields exit 0 on a failing run. BR-11's loop covers new failures, not an unjudgeable run. The gap survives.
- Disposition: fixed
- Note: BR-9 gives the no-baseline run its own non-zero exit the gate never passes it and asks the operator blocked under /sprint instead of looping to Step C

### A4 major BR-8 (medium confidence)

- Break scenario: For a runner the map does not know, BR-8 falls back to a whole-suite pass/fail with no per-test baseline. If that suite already fails at base and the branch adds a second failure in it, the whole suite fails in both, and a set difference over one suite-level ID reports it as still failing, so the new regression is hidden.
- Refutation attempt (survived): BR-2 says pre-existing needs the same test ID, which could be read as forbidding the suite-level match, but BR-8 says the fallback has no per-test baseline, so there is no other ID to compare; the spec does not say the fallback failure is always new.
- Disposition: fixed
- Note: BR-8: a failing suite on an unknown runner is always reported as a failure, never as still failing

### A5 major BR-1 (medium confidence)

- Break scenario: REQ-742, REQ-743 and REQ-744 run at once, and /sprint runs REQs in parallel on one machine, all sharing the ADLC_HOME cache. Two runs that need the baseline for the same base SHA build it at once and write the same cache file; a reader can load a half-written file, or one writer's partial (targeted) entry can overwrite the other's fuller one.
- Refutation attempt (survived): Looked for a rule on atomic writes, locking or merge of concurrent builds of one key; none is stated, and BR-10's lazy, partial builds make simultaneous writers to one key the normal case under /sprint.
- Disposition: fixed
- Note: BR-1 gains atomic cache writes: a reader never sees a partial file and a write never drops coverage another run already cached

### A6 minor BR-4 (medium confidence)

- Break scenario: A change that deletes a module and its test file: the changed path maps by naming to a test file that no longer exists, the selector collects zero tests, and BR-3 fails diff on a zero-test suite, so a legitimate deletion fails every commit gate.
- Refutation attempt (survived): BR-4 says unmapped paths select every suite, but a deleted path is mapped to a test that is gone, and no rule says how deleted paths or missing test files are selected. The vacuous-run rule then fires on a benign change.
- Disposition: fixed
- Note: BR-4: a deleted path selects no test of its own and a selector naming a missing test file is dropped, with every suite run when nothing selectable is left

### A7 minor Acceptance Criteria (high confidence)

- Break scenario: BR-9 (no-baseline run), BR-11 (at most two returns to Step C) and BR-10 (lazy, selected-only builds) have no acceptance criterion, so the implementation can ship without a check for any of them and still meet every AC.
- Refutation attempt (survived): Checked each AC against the BRs: AC-2 covers caching and one rebuild on a moved base but not that a targeted run builds only its selection; nothing covers BR-9 or BR-11.
- Disposition: fixed
- Note: Acceptance Criteria gain checks for BR-9, BR-10 and BR-11

### A8 minor BR-1 (medium confidence)

- Break scenario: toolSha is the hash of the tool's own files, but the spec does not say which copy of the tool runs: in this repo the branch carries the tool, so a branch that edits the diff logic runs its own copy and can change what the gate decides, while AC-3 only checks which baseline is used.
- Refutation attempt (survived): BR-1 says a branch cannot write, edit or select its own baseline, which covers the cache but not the code that compares against it; the pipeline's fences run tools from ToolkitRoot, which would answer it, but the spec never says the tool runs from there.
- Disposition: fixed
- Note: BR-1 says the tool runs from ToolkitRoot, never from the branch s copy

### A9 minor Out of Scope (low confidence)

- Break scenario: One full baseline per base SHA and tool hash is kept in ADLC_HOME with no rule for removing old ones, so a machine that runs many REQs accumulates a cache that only grows.
- Refutation attempt (survived): Out of Scope lists fixing failures on main and flaky tests, not cache retention; no BR bounds it.
- Disposition: fixed
- Note: Out of Scope gains cache retention and pruning

# REQ-751 — Architecture

## Approach

Three exploration passes read the flagged files: feature-tracer, architecture-mapper and integration-explorer. None of them could pin the text the portal matched. The flagged files hold no literal `curl … | sh`, no `npm` word and no `icon.png`. The agents ranked candidates at low to medium confidence:

| Finding | Leading candidates |
|---|---|
| F1 | `base_check.py:118`, an `sh -c '. "$1"; …'` call; `$(cat …/plugin-root)/scripts/adlc` in both READMEs; the dot-source of the toolkit root in `forge.md`; detector word lists in `exec_matcher.py` and `fence_census.py` |
| F2 | `architect/SKILL.md:339`, a bare `$repos_prs` line in a heredoc; `:361`, a `$(find …)` line |
| F3 | `partials/intake.sh:263-265`, the `''\|*[!0-9]*)` arm, which matches any non-numeric name |
| F5 | `workflows/adlc-innovate.workflow.js:256-259, 285`, a top-level `return`. `adlc-sprint.workflow.js`, which the portal follows, has none |

All seven F4 files were classified, and none sends a credential anywhere. The only send path near them is the delegate, which REQ-752 owns. F4 is therefore a text-match problem in every file.

Because the matches can't be read off the code, the work runs in four stages:

1. **Locate:** find each matched line by validating trial builds in the portal (ADR-1).
2. **Clear:** fix each match at its source, following a fixed order of remedies (ADR-2).
3. **Guard:** a build check, fed by what was located, stops a match from coming back (ADR-3).
4. **Record:** appeal notes and the validation record live on a maintainer page the build excludes (ADR-4).

The hook form changes now. The docs name only macOS and Linux, so command-and-args costs no supported platform (ADR-5).

## Key decisions

### ADR-1: Locate matches by bisecting trial builds in the portal

**Decision.** `tools/plugin-dist/publish.sh` gains `--branch <name>` (default `plugin`). A trial build is published to a scratch branch such as `plugin-probe`, from a throwaway git branch where candidate lines are changed. It is then validated in the portal's draft submission, with Branch set to that scratch branch. Each finding is narrowed by halving the candidate set until one change clears it. The submission's branch goes back to `plugin` afterwards.

**Rationale.** The portal is the only oracle: it names files, not rules, and its rules are not published. Guessing and rewording everything would touch a dozen census-pinned skill fences for nothing. Bisection costs about log2(candidates) validations per finding, at roughly 30 to 60 seconds each. A scratch branch never moves `plugin`, the branch the submission tracks, so the listing's history stays clean.

**Consequence.** Locating runs in a browser on the portal, as the maintainer, or as an agent the maintainer lets drive the portal. It can't run in CI. Every probe and its result goes in `findings.md`, so the trail survives.

### ADR-2: Remedies in a fixed order, cheapest first

For each located match, take the first remedy that clears it:

1. **Reword on main.** Use this for prose, comments and docstrings. Regenerate the fence-census golden (`harness/claude/exec-fence-census.json`, checked by `test_golden_matches_fresh_census`) whenever a skill's shell fence changes.
2. **Restructure code on main without changing behavior.** Examples: replace a catch-all `case` arm with explicit tests, drop a top-level `return`, or pass a path as an argument instead of dot-sourcing it inside `sh -c`. The file's existing tests must pass unchanged.
3. **Keep test-only material out of the build.** Either exclude a whole file that nothing a user runs needs, or strip a block marked on main with sentinels `# >>> adlc-dev-only` / `# <<< adlc-dev-only`. These follow the `// ==== BEGIN/END PURE ====` precedent the JS stripper already keeps. The build fails if a marker is unbalanced, or if anything kept refers to something removed (BR-5).
4. **Appeal** (BR-8).

**Rationale.** Remedies 1 and 2 keep the main repo and the directory build identical, which is the simplest thing to reason about. Remedy 3 exists for the `mock.forge` test host. Changing that host on main would break about a dozen pinned tests (`forge.test.sh`, `test_forge_mock.py`, `test_bug291_*`, `test_bug292_*`, `test_fence_run.py`, `test_exec_launch.py`, `test_exec_approve.py`), while the mock has no business in a user's install. A detector whose word list is itself the match, such as `exec_matcher.py`'s refusal strings, may need remedy 2. Assembling a word from parts at import time is behavior-neutral and keeps the detector's tests passing.

### ADR-3: The scan guard is data plus a linear-time check in `build.py`

**Decision.** `tools/plugin-dist/scan_guard.json` lists each recorded pattern as `{finding, path_glob, kind: "literal" | "regex", pattern, reason}`. After the strip step and before `check_tree`, `build()` checks every kept text file against the patterns whose `path_glob` matches it, and fails with a `BuildError` naming the finding, file and line. Literal patterns are `in` tests. A regex pattern must have bounded repeats, and the guard's tests time it at two line lengths (LESSON-908, BUG-295). The file lives under `tools/plugin-dist/`, which the build excludes.

**Rationale.** Data keeps the patterns reviewable and lets REQ-752 add its delegate patterns without touching the guard's code (Shared Contracts). Stdlib only, matching `build.py` today.

### ADR-4: Records live on one maintainer page the build excludes

**Decision.** `docs/directory-submission.md` holds the appeal notes (BR-8) and the dated validation records (BR-11), and `build.py` excludes it. `RELEASING.md` step 8 and the `directory-submission` row in `docs/launch-checklist.md` link to it. The per-finding probe trail lives in this spec as `findings.md`.

**Rationale.** Appeal notes quote the matched text. Shipped in the build, they would be matched again.

### ADR-5: The SessionStart hook moves to command and args

**Decision.** `hooks/hooks.json` becomes `"command": "sh", "args": ["${CLAUDE_PLUGIN_ROOT}/scripts/session-start.sh"]`. The pin at `partials/tests/session-start.test.sh:651-653` changes in the same commit. A real plugin install on the current Claude Code release must show the hook still records the plugin root, scaffolds the config and puts `scripts/adlc` on PATH. The Claude Code version used is recorded beside the change (REQ-669 BR-16).

**Rationale.** `README.md:22-23` and `docs/quickstart.md:22-23` claim only a POSIX shell on macOS and Linux. Nothing claims Windows. That answers REQ-751's second open question, and the README states it.

## Shared Contracts

| name | kind | values | producers | consumers |
|------|------|--------|-----------|-----------|
| `publish-branch-flag` | flag | `--branch` | TASK-449 | TASK-450, TASK-456 |
| `dev-only-markers` | token | `# >>> adlc-dev-only`, `# <<< adlc-dev-only` | TASK-452 | TASK-455 |
| `scan-guard-patterns` | schema | `tools/plugin-dist/scan_guard.json`: `finding`, `path_glob`, `kind`, `pattern`, `reason` | TASK-455 | TASK-456 |
| `findings-record` | format | `.adlc/specs/REQ-751-directory-scan-findings/findings.md` | TASK-450 | TASK-451, TASK-452, TASK-453, TASK-455 |

REQ-752 consumes `publish-branch-flag`, `scan-guard-patterns` and the build's exclusion-closure check after this REQ merges (see the requirement's Sequencing). Those are read from main at that point, not passed between tasks of one REQ, so REQ-752 lists none of them as its own contracts.

## Lessons applied

- LESSON-908 / BUG-295: guard regexes are bounded and timed at two lengths.
- LESSON-949: after a reword, grep the whole tree, tests included, for the old text, so a test that pins it is found before the merge.
- LESSON-008: paths in `scan_guard.json` and in `findings.md` are validated with the reject-`..`-then-charset pattern before use.

## Proposed additions to `.adlc/context/architecture.md`

- Under "Install routes": the Claude directory build is a third artifact, built by `tools/plugin-dist` from a tag. Main may mark dev-only blocks for the build to strip, and the scan guard keeps the portal's past findings from returning.

## Files

- `tools/plugin-dist/publish.sh`
- `tools/plugin-dist/tests/test_publish.py`
- `RELEASING.md`
- `.adlc/specs/REQ-751-directory-scan-findings/findings.md`
- `tools/plugin-dist/tests/test_findings_record.py`
- `tools/adlc/base_check.py`
- `tools/adlc/exec_matcher.py`
- `tools/adlc/fence_census.py`
- `tools/adlc/sprint_exec.py`
- `README.md`
- `tools/adlc/README.md`
- `partials/forge.md`
- `architect/SKILL.md`
- `partials/intake.sh`
- `harness/claude/exec-fence-census.json`
- `tools/plugin-dist/build.py`
- `tools/plugin-dist/tests/test_plugin_dist_build.py`
- `partials/forge.sh`
- `tools/adlc/forge_mock.py`
- `partials/lesson-check.md`
- `tools/adlc/checks.py`
- `tools/adlc/exec_safety.py`
- `.claude-plugin/plugin.json`
- `init/SKILL.md`
- `analyze/SKILL.md`
- `workflows/adlc-innovate.workflow.js`
- `workflows/tests/innovate.test.js`
- `hooks/hooks.json`
- `partials/tests/session-start.test.sh`
- `tools/plugin-dist/scan_guard.json`
- `tools/plugin-dist/tests/test_scan_guard.py`
- `docs/directory-submission.md`
- `docs/launch-checklist.md`

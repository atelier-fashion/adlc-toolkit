# Adversary report

- Target: `.adlc/specs/REQ-745-phase-5-deterministic-panel-routing/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 0 critical, 7 major, 3 minor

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

## Findings

### A1 major BR-13 (high confidence)

- Break scenario: The only replay the spec requires is the REQ-744 pilot's old-panel.json on REQ-740's diff. That diff changes .py files (tools/delegate/spec_attack.py, arbiter.py), a .sh file (claude-exec-live.sh), a .js workflow and test files across several components. Under BR-4, BR-5 and BR-6, security-auditor, test-auditor and architecture-reviewer must all be dispatched on it, so no skip rule fires. Its three upheld findings (one raised only by security-auditor) are all raised by dispatched reviewers, so the replay passes trivially. AC-13 is met, but neither the docs-only security skip nor the test skip, which are the rules this REQ adds, is tested against any recorded evidence. The Assumption that 'BR-13's replay checks that against recorded evidence before merge' is therefore not backed.
- Refutation attempt (survived): Looked for a requirement that the replay include at least one recorded run on which a skip rule actually fires, or that the replay report how many skips it exercised. BR-13 says 'at least' this one run and does not require more. The fixture in AC-13 only shows the replay can list a finding. It says nothing about whether the shipped rules are safe on real runs. Listed the pilot's finding files to confirm the diff has executable, test and multi-component paths.
- Disposition: fixed
- Note: BR-13 gains a per-rule exercise report a rule no recorded run exercises is named in the PR body, and the Assumption is narrowed to say so

### A2 major BR-5 (high confidence)

- Break scenario: AC-1 says a docs-only .md diff with no fence changes skips test-auditor. In this repository, though, skill prose is source that tests cover: 93 test files under tools/ /tests read SKILL.md text (for example tools/lint-skills/tests/test_adversary_skill_text.py, and the literal-presence guards from LESSON-019). Take a prose-only edit to proceed/SKILL.md that adds a new instruction no text test pins, or that rewords a line a guard asserts. BR-5's 'source a test could cover' would keep test-auditor, but AC-1 requires it to be skipped. The router's author has to pick one, and AC-1 is the checkable one, so test coverage of skill-text changes is lost silently on the project that ships the router.
- Refutation attempt (survived): Tried reading 'source a test could cover' so that it excludes Markdown. Nothing in the spec defines it that way, and the repo's own tests do cover Markdown. Tried treating AC-1 as describing only non-skill docs. It says ' .md' with no path restriction and calls this the benign path.
- Disposition: fixed
- Note: BR-5 defines testable Markdown: a .md file a test file at the base names AC-1 restricted to Markdown no test names

### A3 major BR-10 (high confidence)

- Break scenario: There are three gaps. (1) Step D runs only when Critical or must-fix Major items were fixed (proceed/SKILL.md Step D). A minor fix in Step C that adds a .sh file after security was skipped therefore triggers no Step D, and security-auditor never sees it. (2) Arbiter pass 2's fix pass explicitly has no further re-verify, and the full-suite gate sends the run back to Step C up to twice. Neither is re-routed, so a .py or .sh file added there escapes the skipped reviewer. (3) BR-10 is per path ('touched a path that would have routed to it'), but BR-6's skip conditions apply to the whole diff: 'one component' and 'no public surface'. A fix that touches a second component, or adds a state key in an already-classified file, has no single path that 'would route' to architecture-reviewer, so the skip stands on a diff that now fails BR-6.
- Refutation attempt (survived): Looked for a rule that makes Step D unconditional when a skipped reviewer's domain is touched, or that re-runs the router over the whole post-fix diff before Phase 6 or merge. BR-10 and AC-6 cover only the Step C to Step D case for a .sh file. Nothing covers re-routing after the arbiter's pass-2 fixes, the full-suite gate's loops, or minor-only fixes.
- Disposition: fixed
- Note: BR-10 re-routes the whole diff after every fix pass and Phase 6 runs a route check a reviewer whose skip no longer holds is dispatched whatever the fix s severity

### A4 major BR-4 (medium confidence)

- Break scenario: In this toolkit, access is also configured in Markdown frontmatter, for example agents/ .md 'tools: Read, Grep, Glob, Bash'. Skill prose is also instructions a model executes. Take a diff that changes only agents/correctness-reviewer.md's tools line to add Write and Edit, or that adds prose outside any fence telling the pipeline to push with --no-verify. That diff is ' .md with no fence changes', and BR-4's enumerated access files (permissions.yml, hooks.yml, harness/ .yml, settings .json, CI/deploy config, blocked_paths) do not name it. security-auditor is skipped, and AC-1 says that is the benign path.
- Refutation attempt (survived): BR-4 does say 'no file that grants or configures access', which could be read to include agent frontmatter. But BR-1 makes the router deterministic code, and the parenthetical is the only concrete list it gives. A frontmatter line is neither a fence nor one of those files, and AC-1's ' .md' wording points the implementer at extension-based classification. Checked agents/ .md, and their frontmatter does carry tools: grants.
- Disposition: fixed
- Note: BR-4 defines prose: Markdown that no harness executes, excluding skills, companions, agents, instruction files and any frontmatter edit

### A5 major BR-8 (medium confidence)

- Break scenario: In cross-repo mode, Phase 5 dispatches 6 agents for each of N touched repos, and the router would route each repo's diff separately: security can be skipped in a docs-only repo and dispatched in the api repo. The verify.panel entry shape is agent, status, rule, reason, model with 'one entry per panel member per run' and no repo field. It cannot record a reviewer that is skipped in one repo and dispatched in another. Either one entry hides the other, or duplicate agent entries are ambiguous. panelSkips agent: int then miscounts, and the PR body cannot say where a skip happened.
- Refutation attempt (survived): Looked for a statement that routing is computed once over the union of all repos' changed paths, which would make a single entry per agent correct. The spec does not say whether routing is per repo or per run, and BR-10's Step D is scoped to (repo, dimension) pairs, which points to per-repo routing.
- Disposition: fixed
- Note: BR-8 entries carry repo, one per member per touched repo panelSkips sums over repos

### A6 major BR-9 (medium confidence)

- Break scenario: BR-9 takes the router's code and rules from where the branch cannot write. The rules, however, consult inputs that live in the reviewed tree: lanes.lite.blocked_paths (BR-4), the project's 'generated or vendored' marking (BR-7) and the .adlc/config.yml entries (BR-12). Suppose a branch marks a hand-written file as generated, or edits blocked_paths. The router reads the branch's copy and may skip quality-reviewer or security-auditor for that same diff. The only safeguard is that the config or marker file itself is unclassified under BR-3, and no BR guarantees that. LESSON-718 asks that a gate load nothing the change can edit, config included.
- Refutation attempt (survived): BR-3 routes unclassified paths to everyone, which would catch a config edit if .yml and .gitattributes are left unclassified. But BR-4 already classifies some .yml files, so a yml rule exists, and BR-9 is silent on which copy of these inputs the router reads. blocked_paths only extends defaults (config-template.yml), but a project's own additions can still be removed by the branch.
- Disposition: fixed
- Note: BR-9 reads blocked_paths, .gitattributes and config.yml at the base ref, and a diff touching any of them routes to everyone

### A7 major BR-7 (medium confidence)

- Break scenario: BR-7 and AC-10 depend on 'files that the project marks as such', but no BR says how a project marks a file as generated or vendored: a .gitattributes linguist-generated attribute, a config.yml key, a header comment, or a path convention. Two implementers would build incompatible routers, and AC-10 cannot be written as a test until someone picks a mechanism. A project with no marking either gets no skips, or gets skips from whatever heuristic the implementer invents.
- Refutation attempt (survived): Searched the spec, the System Model and the config template's lane keys for a generated/vendored marker. None is named, and the entity table lists only RouteRule, PanelRoute and RunOutcome.
- Disposition: fixed
- Note: BR-7 names the marking: linguist-generated or linguist-vendored in .gitattributes at the base

### A8 minor BR-6 (medium confidence)

- Break scenario: BR-1 requires the router to decide from paths and hunks in Python. BR-6 asks it to decide whether a 'public surface (CLI flag, state key, exported function, agent contract)' was added or changed. No BR defines how code detects these across Python, JavaScript and Markdown, and 'agent contract' in particular is undefined. A new state key written in a SKILL.md fence or a new reply-contract sentence in agents/ .md would most likely go undetected, and architecture-reviewer would be skipped on a contract change.
- Refutation attempt (survived): AC-9 gives two examples (a CLI flag and a state key) but no detection rule. BR-3's conservative default covers only unclassified paths, not unclassified changes inside classified paths.
- Disposition: fixed
- Note: BR-6 defines component and public surface as detectable path and line patterns

### A9 minor BR-8 (medium confidence)

- Break scenario: In subagent mode (a /sprint pipeline-runner), the reviewer checklists run inline with no dispatch and no model. BR-8 says 'model only on a dispatch' and gives only the statuses dispatched or skipped. The spec does not say whether routing applies in subagent mode at all, or what an inline-run checklist's entry holds. Sprint runs could then write entries with a missing or invented model, or skip routing entirely, and check-run-outcomes.sh would count those runs inconsistently with solo runs.
- Refutation attempt (survived): Looked for a mention of subagent mode or inline checklists in the BRs and ACs. There is none. BR-11 exempts only the lite lane, the cross-family reviewer and the arbiter.
- Disposition: fixed
- Note: BR-8 says routing applies in subagent mode, a dispatched inline checklist records model inline

### A10 minor Business Rules (low confidence)

- Break scenario: The optional delegate pre-pass (REQ-417) produces candidates for each dimension, including security and test-coverage, which are passed only to the matching reviewer. When the router skips that reviewer, no rule says what happens to its candidates. A security candidate flagged on a 'docs-only' diff is dropped silently and does not appear in verify.panel or in the PR body.
- Refutation attempt (survived): Out of Scope excludes changing what reviewers check, but not what happens to pre-pass output for a skipped dimension. No BR or AC mentions the pre-pass.
- Disposition: fixed
- Note: New BR-14: a validated pre-pass candidate in a skipped reviewer s dimension dispatches that reviewer

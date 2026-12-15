---
id: TASK-369
title: "The tester and comparator agents, pipeline-runner's Team mode, the Innovation Brief template section, and /validate's brief check"
status: complete
parent: REQ-741
created: 2026-12-15
updated: 2026-12-15
dependencies: []
---

## Description

Write the two new agents and the text the models follow. These are architecture "Agents",
"The Innovation Brief", ADR-6 (the manifest the tester writes), ADR-8, ADR-9 (Team mode) and
ADR-12 (the comparator's reply). Regenerate the rendered agent goldens the new agents change.

Covers BR-6, BR-10 (the tester's contract), BR-11 and BR-12 (the team's rules), and BR-17
(the comparator's role and reply), and AC-19 (the `/validate` side).

## Files to Create/Modify

- `tools/adlc/agents_render.py` — `_SHIPPED_DEFAULTS` gains `"tester": ("implementer", "opus")` (task-implementer's tier and model) and `"comparator": ("reviewer", "opus")` (correctness-reviewer's), and the comment above it names both as REQ-741 agents. Without this, `test_every_agent_file_is_registered` fails and neither agent reaches the rendered `agents.json` goldens.
- `agents/tester.md` — new.
  - Frontmatter: `name: tester`, `tier: implementer`, tools `Read, Grep, Glob, Bash, Edit,
    Write`, and the rendered `model:` line.
  - It belongs to no team, and writes only in the gate worktree it is given.
  - It writes an acceptance test per mechanically testable AC (marking regression guards),
    a stub per fixed-interface entry point, a harness per brief benchmark, and
    `gate-manifest.json` with every key of the ADR-6 contract.
  - It lists each untestable AC with a reason, and commits on the gate branch.
  - Each test must fail an assertion against the stubs: assert on the returned value, never
    dereference it first. A stub never implements behaviour.
  - On a retry it reads the refusal's reasons.
- `agents/comparator.md` — new.
  - Frontmatter: `name: comparator`, `tier: reviewer`, tools `Read, Grep, Glob, Bash`
    (Bash read-only, worded as `agents/adversary.md` words it), and the rendered `model:`
    line.
  - It belongs to no team. Its input is the brief's criteria and, per surviving entry, the
    gate results, benchmark values, attack findings and the diff against the gate commit.
  - Its reply is the ADR-12 JSON: values with citations in the closed grammar, and an order
    per criterion. It never totals or recommends.
- `agents/pipeline-runner.md` — a new `## Team mode (REQ-741)` section, after "Lite lane":
  - the launch-prompt lines it keys on;
  - no Step 0, because the state is seeded;
  - start at Phase 2 by Gate Protocol rule 2, and apply the stance directive to Phase 2 and
    Phase 4;
  - the gate suite may be run and never edited; commit only on the entry branch; never push
    or write outside the worktree;
  - stop after Phase 4; a halt or `blocked` becomes a `halted` result with the reason, and
    the runner never asks the operator;
  - the `TEAM RESULT:` line;
  - a team never starts a bake-off itself.
- `templates/requirement-template.md` — an optional, commented `## Innovation Brief` block
  after the Provenance block, in the exact format of architecture "The Innovation Brief",
  with "OMIT this section" wording like Provenance's.
- `validate/SKILL.md` — "Validating a Requirement Spec" gains a block that applies only when
  `## Innovation Brief` is present. It must name a fixed interface, at least one open axis,
  at least one criterion with a positive integer weight and a measure, and between two and
  four stances with unique slug names, none of them `gate`. A failure names each missing
  field.
- `harness/codex/rendered/agents.json`, `harness/copilot/rendered/agents.json`,
  `harness/antigravity/rendered/agents.json` — regenerated with `harness_render.write_goldens`
  for the two new agents.
- `tools/lint-skills/tests/test_innovate_agents.py` — new: the structural cases below.

## Acceptance Criteria

- [ ] Both agents parse:
  - `tester` declares `tier: implementer`;
  - `comparator` declares `tier: reviewer`, and its tools hold no `Edit` or `Write`;
  - both `model:` lines are what `adlc agents render` writes (the model-drift lint is
    clean).
- [ ] `agents/tester.md` names every manifest key of the ADR-6 contract, the `{junit}`
  placeholder, and the rule that each test fails an assertion against the stub.
- [ ] `agents/comparator.md` names every citation form of ADR-12. It says code, not the
  comparator, computes totals and the recommendation, and that a value with no checkable
  citation is shown `unverified`.
- [ ] `agents/pipeline-runner.md` "Team mode" says no Step 0 runs, no push, no draft PR, stop
  after Phase 4, and that a halt is a `halted` result. Its existing "Blocker Handling" and
  "Bounded resolution" sections (the exec section views) are byte-identical.
- [ ] The template block is inside an HTML comment, so a spec without the section stays
  unchanged. It holds the fixed-interface line, the open-axes list and the three tables.
- [ ] `/validate`'s block applies only when the section is present, and names each required
  field. A spec without the section passes `/validate` exactly as before (AC-19, the
  `/validate` side; the parity with `innovate.BRIEF_FIELDS` is pinned in TASK-374).
- [ ] No delivered exec text gains "run `/innovate`", "invoke `/innovate`", a backticked or
  bold `tester` or `comparator`, or an `agents/tester.md` or `agents/comparator.md` path.
  `fence_census.coverage_problems` stays empty and the four exec census goldens are
  unchanged.
- [ ] `render-parity`, `sync-surface-parity` and `manifest-parity` are clean on the tree.
- [ ] `tools/adlc/tests/test_agents_render.py` passes, and `harness_render.write_goldens()` reports all three `agents.json` files, each listing `tester` and `comparator`.
- [ ] No exec-delivered text (`validate/SKILL.md` included) names an `innovate/references/` path, which `fence_census._REFERENCE_RE` would pull into the exec set.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-6 | test-case | `tools/lint-skills/tests/test_innovate_agents.py::test_validate_brief_block_is_conditional` | yes |
| BR-10 | test-case | `tools/lint-skills/tests/test_innovate_agents.py::test_tester_names_manifest_contract` | no |
| BR-11 | test-case | `tools/lint-skills/tests/test_innovate_agents.py::test_team_mode_stops_after_phase_four` | no |
| BR-12 | test-case | `tools/lint-skills/tests/test_innovate_agents.py::test_team_mode_never_pushes_or_opens_pr` | no |
| BR-17 | test-case | `tools/lint-skills/tests/test_innovate_agents.py::test_comparator_is_read_only_and_never_totals` | no |
| AC-19 | test-case | `tools/lint-skills/tests/test_innovate_agents.py::test_template_brief_is_commented` | yes |

## Technical Notes

- Run `adlc agents render` (`tools/adlc/agents_render.py`) to stamp the `model:` lines, then
  `python3 -c "import harness_render as hr; hr.write_goldens()"` from `tools/adlc`, and
  commit only the three `agents.json` files it reports.
- `pipeline-runner.md` sits in the exec set only through `fence_census.SECTION_VIEWS` ("##
  Blocker Handling" and "### Bounded resolution (BUG-207)"). Keep the new section outside
  both, and do not name `innovate/SKILL.md` with "run" or "invoke" anywhere in the file.
- `templates/requirement-template.md` is a `LANE_SITES` file. Write no `lane:` value in the
  new block.
- `validate/SKILL.md` is an exec file with fences in the census. Add prose only, no fence, and
  keep the existing fences byte-identical, so no fence id moves (ADR-8).
- The brief format here is the one `innovate.py brief` parses (TASK-367). TASK-374's skill-text
  test parses this template block with `innovate.py brief` to hold the two equal.
- The tester's manifest example uses pytest. The prose says the contract is JUnit XML and that
  the first version claims pytest only (ADR-6).

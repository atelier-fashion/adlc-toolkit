---
id: TASK-363
title: "Lite lane skip and reset, PR section and Phase-6 check, legacy runner, config template and gitignore"
status: complete
parent: REQ-740
created: 2026-12-15
updated: 2026-12-15
dependencies: [TASK-362]
---

## Description

Carry the attack into the surfaces around Phase 1 (architecture "Skill text"): the lite
lane's skip and escalation reset, the PR body and Phase 6's binding check, the legacy
`/sprint` runner's inline arm, the config template, and the ignore rules for the reply
files.

## Files to Create/Modify

- `proceed/phases-lite.md` — Step 0 item 5 runs `spec_attack.py skip --reason lite-lane`; escalation runs `spec_attack.py reset --reason lite-lane`; the lite PR body's one-line `## Adversary`. No mention of the arbiter
- `proceed/phases-6-8-ship.md` — `## Adversary` before `## Cross-family review`, from `pr-section`
- `proceed/phases-adversary.md` — a "Phase 6" section with the `spec_attack.py check` fence, as `phases-arbiter.md` holds the arbiter's
- `proceed/SKILL.md` — the full-lane Phase-6 list that names `check-dispositions` and the arbiter's check names `spec_attack.py check`
- `agents/pipeline-runner.md` — Phase 1 runs the adversary checklist inline; the arbiter is skipped as `subagent-mode`, so every proposed decline of a critical or major finding is fixed; open questions report `blocked` / `adversary-questions`
- `templates/config-template.yml` — commented `adversary:` / `spec: true` under `proceed:`, after the pinned `ci` lines
- `.gitignore` — `.adlc/specs/*/adversary-*.json`
- `init/SKILL.md` — the same gitignore line in the block `/init` writes
- `tools/lint-skills/tests/test_adversary_skill_text.py` — lite skip and reset fences, the PR section order, the runner text
- `tools/adlc/tests/test_phase7_text.py` — the config-template pin still passes with the new lines after it

## Acceptance Criteria

- [ ] A lite run's Step 0 records `skipped`/`lite-lane`, and its escalation removes that record so Phase 1's attack runs and records `ran`
- [ ] The lite text never matches `(?i)arbiter`
- [ ] The full PR template orders `## Adversary`, `## Cross-family review`, `## Arbiter`, `## Reflection Notes`
- [ ] Phase 6 refuses to push while `spec_attack.py check` exits non-zero
- [ ] With `proceed.adversary.spec: false`, the attack is recorded `skipped`/`disabled-by-config` and the PR section says so in one line
- [ ] The config template still contains the pinned `proceed.ci` substring once, in its place
- [ ] `adversary-*.json` is ignored; `adversary-report.md` is tracked

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-7 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_lite_skip_then_escalation_runs` | yes |
| BR-8 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_config_template_documents_switch` | no |
| BR-11 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_pr_section_order` | no |
| BR-13 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_runner_runs_adversary_inline` | no |
| AC-4 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_runner_refuses_declines_without_arbiter` | yes |
| AC-7 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_lite_skip_then_escalation_runs` | no |
| AC-8 | test-case | `tools/lint-skills/tests/test_adversary_skill_text.py::test_config_off_pr_line` | no |

## Technical Notes

- `test_arbiter_skill_text.py:356-371` forbids the arbiter in the lite companion, SKILL.md's Phase-5 lite note and the runner's lite paragraph; the runner's Phase-1 paragraph is a different section, so check the test's section bounds before writing it.
- `_LITE_PAIRS` and `_SHIP_PAIRS` in `exec_prompt.py` anchor text in these files; insert beside them.
- The lite skip fence comes before the lane check, so the lane check becomes `phases-lite.md#3`; TASK-364 regenerates the goldens and updates the e2e live script's fence id.

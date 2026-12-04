---
id: BUG-314
title: "Copilot's printed read allows name the resolved toolkit path, but Copilot asks with the `~/.agents/skills` path, so none of them match"
status: resolved
severity: low
created: 2026-12-04
updated: 2026-12-04
component: "tools/adlc/harness_render"
domain: "harness"
stack: ["python", "yaml"]
concerns: ["usability", "correctness"]
tags: [copilot, harness, read-allow, printed-read-roots, symlink, skills-view, permission-prompts, dogfood]
introduced_by: [REQ-732]
attribution: derived
---

## Description

REQ-732 ADR-9 added `read(...)` allows to Copilot's printed line so that a multi-file skill's companion reads stop prompting. `harness_render.read_paths` resolves each `printed_read_roots` name (`skills`, `partials`, `templates`) under `harness_adapter.toolkit_dir()`, which is the real path of the clone. The line therefore carries entries such as `read(~/GitHub/adlc-toolkit/proceed/**)`.

On the symlink route, Copilot loads skills from `~/.agents/skills`, a symlink into `~/.claude/adlc/skills-view`, and opens their companion files by that path: `~/.agents/skills/proceed/phases-lite.md`. It asks for permission with that path and does not resolve the link before matching. None of the 19 read allows matched.

This was seen in the REQ-656 Copilot dogfood, 2026-12-03, on Copilot CLI 1.0.120, session `cb5c7fba-94f1-45a6-a9d1-6f535fcd21d5`:
- All 16 read prompts in the session were for toolkit files under `~/.agents/skills/`: `spec/references/retrieval-body-read.md`, the `proceed/` companions and `wrapup/`.
- The operator approved each one.
- The 2026-12-02 run, before the read allows existed, paid 7 such prompts. The allows changed nothing.

Evidence: `.adlc/specs/REQ-656-copilot-and-cursor-harness-adapters/dogfood.md`, record "Copilot CLI, 2026-12-03", Finding B.

## Reproduction Steps

1. Install the toolkit on the symlink route, so that `~/.agents/skills/<skill>` resolves into the clone.
2. Run `adlc harness render --harness copilot`, and launch Copilot with the printed line in a trusted test-bed folder outside the clone.
3. Run `/proceed` on any REQ. Each companion file the skill opens (`proceed/phases-state.md`, `phase-0-setup.md`, …) raises a "Read file: ~/.agents/skills/proceed/…" prompt, although `read(~/GitHub/adlc-toolkit/proceed/**)` is on the line.

## Expected Behavior

A read of a toolkit skill file through the path the harness loaded the skill from is matched by the line's read allows, and does not prompt.

## Actual Behavior

Every read of a skill companion file prompts. That is fail-closed, so it is not a security gap, but REQ-732's prompt reduction does not happen.

## Environment

- Copilot CLI 1.0.120
- Toolkit `356ae7d`, symlink route: `~/.agents/skills` → `~/.claude/adlc/skills-view` → per-skill links into `~/GitHub/adlc-toolkit`
- Line rendered 2026-12-03, 81 allows including 19 `read(...)` roots

## Root Cause

Prior lessons consulted:
- LESSON-615 — One interpreter rule must check the package, not the interpreter, and must reach every call site (score 6)
- LESSON-844 — A tool rule with no path in it admits every path: scope a harness's file tools by root, and spell each root the way the model will write it (score 5)
- LESSON-891 — A test double written from the system's side supplies what the real actor cannot (score 4)
- LESSON-868 — Measure a deny rule's spelling against the harness (score 4)
- LESSON-796 — An engine's allowlist is not the harness's policy (score 4)

LESSON-844 describes this failure: the read roots were spelled the way the toolkit resolves them, not the way the model writes them.

`printed_text` passes `ha.toolkit_dir()`, the clone's real path, as the read root. Copilot matches a read rule against the unresolved path it opened. The two spellings differ whenever skills are mounted through a link: the REQ-654 `~/.agents/skills` view, or `~/.claude/skills`.

The probe did not catch this because `fence-vs-allowlist` and the read checks run against paths under the clone itself, not through the skills view.

## Candidate fix (to weigh in `/bugfix`)

- Render each read root in every spelling the harness can open it by: the clone path, plus the skills-view mount (`~/.agents/skills/<skill>/**`) for the `skills` root.
- Partials and templates are read through `$ADLC_TOOLKIT_ROOT` in shell fences, not through the read tool, so check which spellings they actually need before adding them.
- Add a `harness probe` variant that reads a file through a symlinked root under a read allow naming the resolved path. Its expected reading is `fail` on 1.0.120, which makes the gap visible.
- Keep the golden placeholder rule (LESSON-769), so no committed file holds a home path.

## Resolution

`harness_render.read_paths` takes a `mount`, and `printed_text` passes the adapter's skills mount (`paths.skills.user` when its `mode` is `mounted`, `$HOME` expanded). Each skill is then named a second time, after the clone's paths: `read(<home>/.agents/skills/<skill>/**)`. Only skills: partials and templates are reached through `$ADLC_TOOLKIT_ROOT` in fences, not through the view, and the view itself is never named whole. A home holding a pattern character is refused like a clone path holding one. The golden holds `<skills view>` (LESSON-769). Copilot's line now carries 36 read allows: 17 skills under the clone, partials, templates, and 17 skills under the view.

Not verified on a live run: no probe checks a read rule. The path spelling is the one the dogfood transcript recorded for every read prompt (`<home>/.agents/skills/proceed/phases-lite.md`). The next Copilot dogfood run shows whether the prompts stop. A `harness probe` variant reading through a symlinked root is still worth adding.

## Files Changed

- `tools/adlc/harness_render.py` — `read_paths(..., mount)`, `skills_mount`, `printed_text(..., mount_root)`, golden placeholder
- `harness/copilot/rendered/printed-permissions.txt` — re-rendered
- `harness/copilot.yml`, `README.md` — the second spelling described
- `tools/adlc/tests/test_harness_copilot_render.py` — `test_skills_are_also_allowed_through_the_skills_view`, and the live and golden lines checked for both spellings
- `tools/adlc/tests/test_harness_adapters.py` — the printed-line read check passes the mount

## Deployment

No deploy target: the toolkit ships from `main`. Resolved when the fix PR merges. Consumers pick it up by re-rendering their harness files (CHANGELOG, "Re-sync vendored copies").

## Lessons

NO_ENTRY: LESSON-844 already says to spell each root the way the model writes it; this bug is an instance of it.

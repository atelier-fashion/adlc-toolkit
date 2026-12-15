# REQ-740 AC-1 dogfood run

AC-1 asks for one full-lane `/proceed` run on a fixture spec with a deliberately omitted
rule: its BRs never say who may perform its one destructive action. The run must leave an
`adversary-report.md` with a finding that names the omission, and the spec must gain a
rule, or an open question, for it before Phase 2 starts.

## The fixture

A throwaway git repository for a made-up note-taking service, Notely, built in this
session's scratch space. Its spec, REQ-001, adds a permanent purge of an archived
workspace (`requirement-before.md`). Its context says users hold `owner`, `editor` or
`viewer` roles and that `roleIn(userId, workspaceId)` exists, but no BR or AC says which
role may request or cancel a purge.

## What ran

Phase 1 of a full-lane `/proceed`, following `proceed/phases-adversary.md` from this
branch at commit 4c149cb, step by step:

1. **`/validate`** approved the fixture on attempt 1 (R2 recorded). Nothing on its
   checklist asks who may perform an action.
2. **Step 1, the config switch:** the fixture has no `.adlc/config.yml`, so the attack ran.
3. **Step 2, the attack:** one fresh agent followed `agents/adversary.md` with the
   companion's prompt and reply contract. Its reply, unedited, is `reply.json`.
   `spec_attack.py record` accepted it and numbered the findings A1 to A10.
4. **Step 3, dispositions:** `dispositions.json` has 9 `fixed` and 1 `deferred` minor,
   and no declines. `propose` accepted it.
5. **Step 4, the arbiter:** `scope` printed an empty scope, so no arbiter was needed.
6. **Step 5, the fix:**
   - The spec was fixed (`requirement-after.md`).
   - `report` rendered `adversary-report.md`.
   - The spec and the report were committed together.
   - `settle` recorded stage `fixed`, with the spec changed.
7. **Step 7, re-validation:** `/validate` ran again as attempt 2, numbered on from the
   pre-attack attempt, and approved.
8. **Step 8:** `done` and `check` exited 0, and the spec was marked `approved` with Phase
   1 complete. `state-excerpt.json` is the resulting `specAttack` record.

`pr-section.md` is what `spec_attack.py pr-section` prints for this record.

## The result

- **The omission was found first.** A1 is `critical`, at BR-2: "No rule says who may
  request or cancel a purge."
- **It was fixed before Phase 2.** The spec gained BR-6: only an `owner` may request or
  cancel a purge, and anyone else gets 404. It also gained an AC for an editor, a viewer
  and a non-member.
- **The attack found more than the planted omission.** It also found a cancel that races
  the nightly job, a purge that would delete a workspace unarchived in the meantime,
  memberships left out of the cascade, and no record of who requested the purge. Each of
  these is now a rule or an AC.

## Departures from a real run

- **The adversary was dispatched as a general agent told to follow
  `agents/adversary.md`.** This session's Agent tool lists neither `adversary` nor
  `adlc:adversary`, so the companion's dispatch paragraph would send the attack inline.
  The session wrote the fixture, though, so attacking it in its own context would not
  have been independent.
- **The `/validate` runs were done by the orchestrating session against
  `validate/SKILL.md`'s checklist**, as in the rest of this run.
- **Only Phase 1 ran.** AC-1's criterion is decided before Phase 2 starts, so Phases 2 to
  8 were not run on the fixture.
- **The fixture lives outside this repository.** Its files are copied here as evidence.

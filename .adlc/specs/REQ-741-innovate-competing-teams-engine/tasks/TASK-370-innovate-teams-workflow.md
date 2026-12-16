---
id: TASK-370
title: "adlc-innovate.workflow.js: the parallel team fan-out with an isolation check and a team-result schema"
status: complete
parent: REQ-741
created: 2026-12-15
updated: 2026-12-15
dependencies: []
---

## Description

Write the Dynamic Workflow script `/innovate` uses when the Workflow tool is invocable
(BR-22, architecture ADR-9). It takes the teams `innovate.py team-prompt` rendered, checks
their isolation again in pure JS, and dispatches one `pipeline-runner` leaf per team in
parallel. It returns one result per team. It does no git, file or state work: `/innovate`
records each result with `innovate.py team-done`.

Covers BR-11 (one team's halt never stops another, prompts isolated), BR-22 (parallel
dispatch through the Workflow tool) and BR-23 (a resume dispatches only the teams it is
given), and AC-6 (the engine side) and AC-12 (the engine side).

## Files to Create/Modify

- `workflows/adlc-innovate.workflow.js` — new, one self-contained file:
  - `export const meta` first (name `adlc-innovate`, one phase "Teams — Phases 2 to 4 per
    stance");
  - a `// ==== BEGIN PURE ====` / `// ==== END PURE ====` section holding:
    - `TEAM_RESULT` (schema: `stance`, `outcome` `built` or `halted`, optional `reason`);
    - `agentTypeFor(name, ns)` with the `normalizeAgentNamespace` and `AGENT_NAMESPACES` it calls, copied from `adlc-sprint.workflow.js`; the byte-identity test compares all three;
    - `checkIsolation(teams)`: every prompt free of every other team's `worktree` and
      `branch`, matched only at a boundary (followed by `/`, whitespace, a quote or the end), as `innovate.py check-prompts` matches; the stances unique and matching `^[a-z][a-z0-9-]{1,30}$`;
    - `normalizeResult(stance, value)`: null or a thrown leaf → `{stance, outcome:
      'error'}`; a result whose `stance` differs → `error`;
    - a guarded `module.exports`;
  - the runtime body:
    - `args.teams` (`[{stance, worktree, branch, prompt}]`) and `args.agentNamespace`;
    - refuse with `{refused: <reason>}` before any `agent()` when `checkIsolation` fails;
    - otherwise `parallel` over the teams with `agent(prompt, {agentType:
      agentTypeFor('pipeline-runner', ns), schema: TEAM_RESULT, label: 'team-' + stance})`,
      each wrapped so one rejection cannot reject the others;
    - return `{results}`.
- `workflows/tests/innovate.test.js` — new `node:test` file through `_load-pure.js`:
  - the schema accepts and rejects the right shapes;
  - `checkIsolation` refuses a prompt that holds another team's worktree or branch, and
    passes clean prompts; stances `ideal` and `ideal-x` with clean prompts pass (benign), and a prompt holding `…/r1/ideal/` for the `ideal-x` team is refused;
  - `normalizeResult` covers null, a throw and a mismatched stance;
  - a scripted run with stub `agent`/`parallel` globals, in which one team returns `halted`
    and the others `built`, returns all three results;
  - a run given one team dispatches one leaf.
- `workflows/README.md` — the second script: what it does, its args, its return, and that
  `/init` vendors it by the existing `*.workflow.js` glob.
- `workflows/tests/README.md` — the coverage table row for `innovate.test.js`.

## Acceptance Criteria

- [ ] `meta` is the first statement. The file has no `require`, `import` or `fs`, and its pure
  section evaluates under `_load-pure.js` with the runtime globals absent.
- [ ] `checkIsolation` refuses when any team's prompt contains another team's worktree path or
  branch name, and the script then dispatches nothing (AC-12). Clean prompts pass (benign).
- [ ] With three teams, one returning `halted` with a reason and two returning `built`, the
  run returns three results and the `halted` one does not stop the others (AC-6).
- [ ] A leaf that throws, or returns null, gives `outcome: 'error'` for that team only.
- [ ] Every `agentType` goes through `agentTypeFor`, so `adlc:pipeline-runner` is used on the
  plugin route and `pipeline-runner` on the symlink route.
- [ ] `agentTypeFor` here is byte-identical to `adlc-sprint.workflow.js`'s (a test reads both
  files).
- [ ] `node --test workflows/tests/` passes, the existing `helpers.test.js` included.

## Verification

| rule | kind | artifact | benign_path |
|------|------|----------|-------------|
| BR-11 | test-case | `workflows/tests/innovate.test.js` "checkIsolation refuses a prompt naming another team" | yes |
| BR-11 | test-case | `workflows/tests/innovate.test.js` "a halted team does not stop the others" | no |
| BR-22 | test-case | `workflows/tests/innovate.test.js` "teams are dispatched in parallel through agentTypeFor" | no |
| BR-23 | test-case | `workflows/tests/innovate.test.js` "a run given one team dispatches one leaf" | no |
| AC-6 | test-case | `workflows/tests/innovate.test.js` "a halted team does not stop the others" | no |
| AC-12 | test-case | `workflows/tests/innovate.test.js` "checkIsolation refuses a prompt naming another team" | yes |

## Technical Notes

- Copy the shape of `workflows/adlc-sprint.workflow.js`: `meta` first, the PURE sentinels, and
  the guarded export at the end of the pure section (see its banner, lines 58 to 2656).
- The Workflow runtime has no shell or filesystem. Every prompt arrives rendered in
  `args.teams`, because Python's `innovate.py team-prompt` is the single prompt builder
  (ADR-9). The JS check is a second guard, not a second builder.
- `/init` copies `workflows/*.workflow.js`, so the file is vendored with no `/init` change.
  `/template-drift` Step 3d names only `adlc-sprint.workflow.js` today, and TASK-375 widens it.
- Keep the file free of `tester` and `comparator` agent names. It dispatches only
  `pipeline-runner`.

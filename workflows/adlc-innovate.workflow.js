export const meta = {
  name: 'adlc-innovate',
  description: 'The /innovate team fan-out: one pipeline-runner leaf per stance, in parallel, each running /proceed Phases 2 to 4 from the gate commit in its own worktree. Returns one result per team; does no git, file or state work.',
  phases: [
    { title: 'Teams — Phases 2 to 4 per stance' },
  ],
};

// workflows/adlc-innovate.workflow.js — the `adlc-innovate` Dynamic Workflows script
// (REQ-741, BR-11, BR-22, BR-23, ADR-9).
//
// This is a Claude Code DYNAMIC WORKFLOWS script, NOT a normal Node program. The
// Workflow runtime has no filesystem, no shell and no module system, so this is
// ONE self-contained file, shaped like adlc-sprint.workflow.js: `export const meta`
// is the FIRST statement, the pure logic sits behind the `// ==== BEGIN/END PURE
// ====` sentinels (unit-tested through workflows/tests/_load-pure.js), and the
// orchestration below the sentinels dispatches the leaves.
//
// What it does. `/innovate` has already cut every entry branch and worktree from the
// gate commit and rendered every team's prompt with `innovate.py team-prompt`, the
// one prompt builder (ADR-9). Those prompts arrive in `args.teams`. This script:
//   1. checks their isolation again in pure JS (`checkIsolation`): a second guard,
//      not a second builder. On a refusal it dispatches nothing and returns
//      `{refused: <reason>}`.
//   2. otherwise fans out one `pipeline-runner` leaf per team (Team mode) through
//      `parallel`, each with the `TEAM_RESULT` schema. Every leaf is wrapped so a
//      throw becomes that team's `error` result and cannot reject the others: one
//      team's `halted` or failure never stops another (BR-11).
//   3. returns `{results}`, one `normalizeResult` value per team, in the order of
//      `args.teams`.
// It does no git, file or state work: `/innovate` records each result with
// `innovate.py team-done`. A resume passes only the unfinished teams (BR-23), so a
// run given one team dispatches one leaf.
//
// Runtime globals available here (do NOT import them): agent(prompt, opts?),
// parallel(thunks), pipeline(...), phase(title), log(msg), args, budget. The
// runtime forbids Date.now(), Math.random() and new Date(); none is used.

// ==== BEGIN PURE ====
// Everything between the BEGIN/END PURE sentinels is pure, deterministic logic. It
// is in normal file scope, so the orchestration below references these names
// directly. The `if (typeof module !== 'undefined')` guard at the end is
// load-bearing: in the Workflow runtime `module` is undefined, so the export line is
// skipped; under the test loader it is defined, so the exports populate.

// The stance slug, `innovate.py` STANCE_RE and the requirement's System Model.
const TEAM_STANCE_PATTERN = '^[a-z][a-z0-9-]{1,30}$';
const TEAM_STANCE_RE = new RegExp(TEAM_STANCE_PATTERN);
// `innovate.py` RESERVED_STANCES: `gate` names the gate worktree and branch.
const RESERVED_STANCES = Object.freeze(['gate']);
// A brief holds 2 to 4 stances (BR-8); a resume passes fewer (BR-23), never more.
const MAX_TEAMS = 4;
// What a Team-mode pipeline-runner may report (ADR-9: its `TEAM RESULT:` line).
const TEAM_OUTCOMES = Object.freeze(['built', 'halted']);
// The outcome this script reports for a leaf it could not use. `innovate.py
// team-done --outcome error` records it as `no-output`.
const TEAM_ERROR_OUTCOME = 'error';
// Why a result is `error`, so a leaf that returned nothing is told apart from one
// that answered for another team (LESSON-571: distinct signals for distinct causes).
const TEAM_ERROR_REASONS = Object.freeze(['no-result', 'stance-mismatch', 'bad-outcome']);

// TEAM_RESULT — the schema every team leaf is dispatched with. Closed: a leaf cannot
// smuggle another key past it.
const TEAM_RESULT = {
  type: 'object',
  additionalProperties: false,
  required: ['stance', 'outcome'],
  properties: {
    stance: { type: 'string', pattern: TEAM_STANCE_PATTERN },
    outcome: { type: 'string', enum: [...TEAM_OUTCOMES] },
    reason: { type: 'string' },
  },
};

// AGENT_NAMESPACES / normalizeAgentNamespace / agentTypeFor — copied byte for byte
// from adlc-sprint.workflow.js (REQ-669 ADR-6); workflows/tests/innovate.test.js
// holds the three equal. `args.agentNamespace` is untrusted input: only "" (or an
// absent value) and "adlc:" are accepted, anything else yields bare names.
const AGENT_NAMESPACES = Object.freeze(['', 'adlc:']);

function normalizeAgentNamespace(raw) {
  if (raw === undefined || raw === null || raw === '') return { ns: '', rejected: false };
  if (typeof raw === 'string' && AGENT_NAMESPACES.includes(raw)) return { ns: raw, rejected: false };
  return { ns: '', rejected: true };
}

function agentTypeFor(name, ns) {
  return normalizeAgentNamespace(ns).ns + name;
}

// A character that ends a path or branch name: `/`, whitespace or a quote. A match
// followed by anything else (`-`, a letter, a digit) is a longer name, so the
// `ideal` team's path is not found inside the `ideal-x` team's (benign case).
function isNameBoundary(ch) {
  return ch === '/' || ch === '"' || ch === "'" || ch === '`' || /\s/.test(ch);
}

// namesAt — true when `name` occurs in `text` followed by a boundary or the end,
// as `innovate.py check-prompts` matches. A trailing `/` on the name is dropped
// first, so `/r/.worktrees/x/` is still found in `/r/.worktrees/x/src`.
function namesAt(text, name) {
  const needle = String(name).replace(/\/+$/, '');
  if (needle === '') return false;
  for (let i = text.indexOf(needle); i >= 0; i = text.indexOf(needle, i + 1)) {
    const end = i + needle.length;
    if (end === text.length || isNameBoundary(text[end])) return true;
  }
  return false;
}

function isNonEmptyString(v) {
  return typeof v === 'string' && v.trim() !== '';
}

// checkIsolation — the second guard on BR-11 / AC-12. Returns `{ok: true}` or
// `{ok: false, reasons: [...], reason: <the reasons joined>}`. It refuses:
//   - a `teams` value that is not a list of 1 to MAX_TEAMS teams;
//   - a team that is not an object with a non-empty `stance`, `worktree`, `branch`
//     and `prompt`;
//   - a stance that fails the slug pattern, is reserved, or repeats;
//   - two teams sharing a worktree or a branch;
//   - any team's prompt that names another team's worktree or branch at a boundary.
// A reason names a team by its stance only once that stance passed the slug check,
// and by its position otherwise, so no untrusted text is echoed (LESSON-008).
function checkIsolation(teams) {
  const reasons = [];
  if (!Array.isArray(teams) || teams.length === 0) {
    return refusal(['no teams were given']);
  }
  if (teams.length > MAX_TEAMS) {
    return refusal([`${teams.length} teams were given; at most ${MAX_TEAMS} run`]);
  }
  const names = [];
  const seen = new Set();
  teams.forEach((t, i) => {
    const pos = `team ${i + 1}`;
    if (!t || typeof t !== 'object' || Array.isArray(t)) {
      reasons.push(`${pos} is not an object`);
      names.push(pos);
      return;
    }
    let name = pos;
    if (typeof t.stance !== 'string' || !TEAM_STANCE_RE.test(t.stance)) {
      reasons.push(`${pos}: the stance is not a slug matching ${TEAM_STANCE_PATTERN}`);
    } else if (RESERVED_STANCES.includes(t.stance)) {
      reasons.push(`${pos}: the stance "${t.stance}" is reserved`);
    } else if (seen.has(t.stance)) {
      reasons.push(`${pos}: the stance "${t.stance}" repeats`);
    } else {
      seen.add(t.stance);
      name = `the "${t.stance}" team`;
    }
    names.push(name);
    for (const key of ['worktree', 'branch', 'prompt']) {
      if (!isNonEmptyString(t[key])) reasons.push(`${name} has no ${key}`);
    }
  });
  if (reasons.length > 0) return refusal(reasons);

  for (const key of ['worktree', 'branch']) {
    const owner = new Map();
    teams.forEach((t, i) => {
      const v = t[key].replace(/\/+$/, '');
      if (owner.has(v)) reasons.push(`${names[owner.get(v)]} and ${names[i]} share a ${key}`);
      else owner.set(v, i);
    });
  }
  teams.forEach((t, i) => {
    teams.forEach((other, j) => {
      if (i === j) return;
      for (const key of ['worktree', 'branch']) {
        if (namesAt(t.prompt, other[key])) {
          reasons.push(`${names[i]}'s prompt names ${names[j]}'s ${key}`);
        }
      }
    });
  });
  return reasons.length > 0 ? refusal(reasons) : { ok: true };
}

function refusal(reasons) {
  return { ok: false, reasons, reason: `isolation check refused: ${reasons.join('; ')}` };
}

// normalizeResult — one team's result as `/innovate` records it. The leaf's value
// passed the TEAM_RESULT schema in the runtime, but it is checked again here:
//   - null or undefined (a leaf that threw, returned nothing or failed the schema)
//     → `{stance, outcome: 'error', reason: 'no-result'}`;
//   - a value whose `stance` is not the dispatched team's → `error` /
//     `stance-mismatch` (a leaf cannot report for another team);
//   - an outcome outside `built` / `halted` → `error` / `bad-outcome`;
//   - `built` → `{stance, outcome: 'built'}`;
//   - `halted` → `{stance, outcome: 'halted'}` with its `reason` when it gave one.
// The `stance` returned is always the dispatched one.
function normalizeResult(stance, value) {
  const [NO_RESULT, STANCE_MISMATCH, BAD_OUTCOME] = TEAM_ERROR_REASONS;
  const error = (reason) => ({ stance, outcome: TEAM_ERROR_OUTCOME, reason });
  if (value === null || value === undefined || typeof value !== 'object' || Array.isArray(value)) {
    return error(NO_RESULT);
  }
  if (value.stance !== stance) return error(STANCE_MISMATCH);
  if (!TEAM_OUTCOMES.includes(value.outcome)) return error(BAD_OUTCOME);
  if (value.outcome === 'halted' && typeof value.reason === 'string' && value.reason !== '') {
    return { stance, outcome: 'halted', reason: value.reason };
  }
  return { stance, outcome: value.outcome };
}

// teamLabel — the leaf label, `team-<stance>`.
function teamLabel(stance) {
  return `team-${stance}`;
}

// Guarded export — load-bearing (see the BEGIN PURE banner).
if (typeof module !== 'undefined') module.exports = {
  TEAM_STANCE_PATTERN, RESERVED_STANCES, MAX_TEAMS, TEAM_OUTCOMES, TEAM_ERROR_OUTCOME,
  TEAM_ERROR_REASONS, TEAM_RESULT,
  AGENT_NAMESPACES, normalizeAgentNamespace, agentTypeFor,
  isNameBoundary, namesAt, checkIsolation, normalizeResult, teamLabel,
};
// ==== END PURE ====

// ---------------------------------------------------------------------------
// Orchestration.
//
// Inputs (`args`):
//   args.teams          — [{stance, worktree, branch, prompt}], one per team to
//                         dispatch, each prompt rendered by `innovate.py
//                         team-prompt`. A resume passes only the unfinished teams.
//   args.agentNamespace — string, default "". `adlc:` when `/innovate` runs from the
//                         plugin install, "" on the symlink install. Read ONCE,
//                         just below, and validated there.
// Returns `{refused: <reason>}` before any agent() when the isolation check fails,
// and otherwise `{results: [{stance, outcome, reason?}]}`, one per team in order.
// ---------------------------------------------------------------------------

phase('Teams — Phases 2 to 4 per stance');

// `args` itself may be absent; every input is read through INPUT.
const INPUT = args && typeof args === 'object' ? args : {};

// The one read site of args.agentNamespace (REQ-669 ADR-6). A rejected value is
// logged by its type only, never echoed (LESSON-008), and replaced by "".
const AGENT_NAMESPACE_ARG = INPUT.agentNamespace;
const AGENT_NAMESPACE = normalizeAgentNamespace(AGENT_NAMESPACE_ARG);
if (AGENT_NAMESPACE.rejected) {
  log(
    `agentNamespace rejected: a ${typeof AGENT_NAMESPACE_ARG} that is not "" or ` +
    '"adlc:" — dispatching every agent by its bare name.',
  );
}
const AGENT_NS = AGENT_NAMESPACE.ns;

const TEAMS = INPUT.teams;
const ISOLATION = checkIsolation(TEAMS);
if (!ISOLATION.ok) {
  log(ISOLATION.reason);
  return { refused: ISOLATION.reason };
}

// One leaf per team, all at once (BR-22). Each thunk catches its own throw, so
// parallel() never sees a rejection and one team cannot take another down (BR-11).
const settled = await parallel(
  TEAMS.map((t) => async () => {
    let value = null;
    try {
      value = await agent(t.prompt, {
        label: teamLabel(t.stance),
        schema: TEAM_RESULT,
        agentType: agentTypeFor('pipeline-runner', AGENT_NS),
      });
    } catch (e) {
      value = null; // the leaf threw: reported as `error` / `no-result`
    }
    return normalizeResult(t.stance, value);
  }),
);

// parallel() yields null for a thunk that failed anyway; that team is `error` too.
const results = TEAMS.map((t, i) => (settled && settled[i]) || normalizeResult(t.stance, null));
for (const r of results) {
  log(`${teamLabel(r.stance)}: ${r.outcome}${r.outcome === 'error' ? ` (${r.reason})` : ''}`);
}

return { results: results };

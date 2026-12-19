// workflows/tests/innovate.test.js — deterministic tests for the `adlc-innovate`
// Workflow script (`workflows/adlc-innovate.workflow.js`, REQ-741 TASK-370).
//
// The pure section (TEAM_RESULT, checkIsolation, normalizeResult, agentTypeFor) is
// loaded through the shared `vm` loader (./_load-pure.js) with the runtime globals
// absent. The orchestration is run from the script's own source, as the Workflow
// runtime runs it: the module body as an async function of the runtime globals, with
// a scripted `agent` and `parallel` (BR-11, BR-22, BR-23, AC-6, AC-12).
//
// Runner: Node's built-in `node:test` + `node:assert`. From the toolkit root:
//
//     node --test 'workflows/tests/*.test.js'

'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SCRIPT_PATH = path.join(__dirname, '..', 'adlc-innovate.workflow.js');
const SPRINT_PATH = path.join(__dirname, '..', 'adlc-sprint.workflow.js');
const SRC = fs.readFileSync(SCRIPT_PATH, 'utf8');
const SPRINT_SRC = fs.readFileSync(SPRINT_PATH, 'utf8');

const pure = require('./_load-pure.js')(SCRIPT_PATH);
const {
  TEAM_RESULT, TEAM_OUTCOMES, TEAM_ERROR_REASONS, RESERVED_STANCES,
  AGENT_NAMESPACES, normalizeAgentNamespace, agentTypeFor,
  namesAt, checkIsolation, normalizeResult, teamLabel,
} = pure;

// --- fixtures ---------------------------------------------------------------------

const ROOT = '/home/dev/api';
// Names as innovate.py builds them: worktree `<repo>/.worktrees/<REQ>-r<n>-<stance>`,
// branch `innovate/<REQ>-<slug>/r<n>/<stance>`.
function team(stance, extra = '') {
  const worktree = `${ROOT}/.worktrees/REQ-741-r1-${stance}`;
  const branch = `innovate/REQ-741-reset-flow/r1/${stance}`;
  const prompt = [
    `INNOVATE TEAM (mandatory): ${stance}`,
    `WORKTREE PATH (mandatory): ${worktree}`,
    `BRANCH: ${branch}`,
    `STATE: ${worktree}/.adlc/specs/REQ-741-reset-flow/pipeline-state.json`,
    'Run /proceed Phases 2 to 4 under your stance directive, then stop.',
    extra,
  ].join('\n');
  return { stance, worktree, branch, prompt };
}
const THREE = () => [team('minimal'), team('ideal'), team('invert')];

// --- a test-local checker for the JSON-Schema subset TEAM_RESULT uses -------------

function validates(schema, value) {
  if (schema.type === 'object') {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    for (const k of schema.required || []) if (!(k in value)) return false;
    for (const k of Object.keys(value)) {
      if (!(k in schema.properties)) {
        if (schema.additionalProperties === false) return false;
        continue;
      }
      if (!validates(schema.properties[k], value[k])) return false;
    }
    return true;
  }
  if (schema.type === 'string') {
    if (typeof value !== 'string') return false;
    if (schema.enum && !schema.enum.includes(value)) return false;
    if (schema.pattern && !new RegExp(schema.pattern).test(value)) return false;
    return true;
  }
  throw new Error(`checker does not know type ${schema.type}`);
}

// --- the runtime, scripted --------------------------------------------------------

// Runs the whole script as the Workflow runtime does. `answer(label, prompt, opts)`
// scripts each leaf; it may return a value, a promise, or throw. `parallel` runs every
// thunk at once and yields null for a failed one, as the runtime does.
const AsyncFunction = (async () => {}).constructor;
const BODY = SRC.replace(/^export const meta/m, 'const meta');
async function run(args, answer) {
  const calls = [];
  const logs = [];
  const parallelCalls = [];
  let inFlight = 0;
  let maxInFlight = 0;
  const agent = async (prompt, opts) => {
    calls.push({ prompt, opts });
    inFlight += 1;
    maxInFlight = Math.max(maxInFlight, inFlight);
    try {
      // Yield first, so every leaf that parallel() started is in flight together.
      await new Promise((r) => setImmediate(r));
      return await answer(opts.label, prompt, opts);
    } finally {
      inFlight -= 1;
    }
  };
  const parallel = async (thunks) => {
    parallelCalls.push(thunks.length);
    return Promise.all(thunks.map((t) => t().catch(() => null)));
  };
  const pipeline = async () => { throw new Error('pipeline is not used by this script'); };
  const script = new AsyncFunction('agent', 'parallel', 'pipeline', 'log', 'phase', 'args', 'budget', BODY);
  const out = await script(agent, parallel, pipeline, (m) => logs.push(m), () => {}, args, undefined);
  return { out, calls, logs, parallelCalls, maxInFlight };
}

// Every team builds, except those named in `halts` (stance → reason), `throws`
// and `nulls`.
function leaves({ halts = {}, throws = [], nulls = [] } = {}) {
  return (label) => {
    const stance = label.replace(/^team-/, '');
    if (throws.includes(stance)) throw new Error('leaf crashed');
    if (nulls.includes(stance)) return null;
    if (stance in halts) return { stance, outcome: 'halted', reason: halts[stance] };
    return { stance, outcome: 'built' };
  };
}

// --- the file's shape ---------------------------------------------------------------

// Source lines that are not `//` comments.
const CODE = SRC.split('\n').filter((line) => !/^\s*\/\//.test(line));

test('meta is the first statement, named adlc-innovate with one phase', () => {
  assert.ok(SRC.startsWith('export const meta = {\n'), 'the file must open with `export const meta`');
  const literal = SRC.slice('export const meta = '.length, SRC.indexOf('\n};\n') + 2);
  const meta = vm.runInNewContext(`(${literal})`);
  assert.equal(meta.name, 'adlc-innovate');
  assert.equal(meta.phases.length, 1);
  assert.equal(meta.phases[0].title, 'Teams — Phases 2 to 4 per stance');
});

test('the file has no require, import or fs, and its pure section loads with the runtime globals absent', () => {
  const code = CODE.join('\n');
  assert.doesNotMatch(code, /\brequire\s*\(/);
  assert.doesNotMatch(code, /^\s*import\b|\bimport\s*\(/m);
  assert.doesNotMatch(code, /\bfs\b/);
  for (const name of ['TEAM_RESULT', 'checkIsolation', 'normalizeResult', 'agentTypeFor']) {
    assert.ok(name in pure, `${name} is exported from the pure section`);
  }
  // The guarded export: the runtime has no `module`, so the line must be guarded.
  assert.match(SRC, /^if \(typeof module !== 'undefined'\) module\.exports = \{$/m);
});

test('the file names no agent but pipeline-runner (no tester, no comparator)', () => {
  assert.doesNotMatch(SRC, /\btester\b|\bcomparator\b/);
});

test('agentTypeFor, normalizeAgentNamespace and AGENT_NAMESPACES are byte-identical to adlc-sprint.workflow.js', () => {
  const pieces = [
    /^const AGENT_NAMESPACES = .*\n/m,
    /^function normalizeAgentNamespace\(raw\) \{\n[\s\S]*?\n\}\n/m,
    /^function agentTypeFor\(name, ns\) \{\n[\s\S]*?\n\}\n/m,
  ];
  for (const re of pieces) {
    const mine = SRC.match(re);
    const sprint = SPRINT_SRC.match(re);
    assert.ok(mine, `adlc-innovate.workflow.js holds ${re}`);
    assert.ok(sprint, `adlc-sprint.workflow.js holds ${re}`);
    assert.equal(mine[0], sprint[0]);
  }
});

test('every agentType goes through agentTypeFor(\'pipeline-runner\', AGENT_NS), and agentNamespace is read once', () => {
  const sites = CODE.filter((line) => /\bagentType\s*:/.test(line));
  assert.equal(sites.length, 1, sites.join('\n'));
  assert.match(sites[0], /\bagentType: agentTypeFor\('pipeline-runner', AGENT_NS\),?\s*$/);
  const reads = CODE.filter((line) => /\.agentNamespace\b/.test(line));
  assert.equal(reads.length, 1, reads.join('\n'));
  assert.match(reads[0], /^const AGENT_NAMESPACE_ARG = INPUT\.agentNamespace;$/);
  assert.equal(CODE.filter((line) => /\bagent\(/.test(line)).length, 1, 'one dispatch site');
});

// --- TEAM_RESULT --------------------------------------------------------------------

test('TEAM_RESULT accepts built and halted results', () => {
  assert.ok(validates(TEAM_RESULT, { stance: 'ideal', outcome: 'built' }));
  assert.ok(validates(TEAM_RESULT, { stance: 'minimal', outcome: 'halted', reason: 'validation failed 3 times at Phase 3' }));
  assert.ok(validates(TEAM_RESULT, { stance: 'invert', outcome: 'halted' }));
  assert.deepEqual([...TEAM_OUTCOMES], ['built', 'halted']);
});

test('TEAM_RESULT rejects an unknown outcome, an extra key, a missing field and a bad stance', () => {
  assert.equal(validates(TEAM_RESULT, { stance: 'ideal', outcome: 'error' }), false);
  assert.equal(validates(TEAM_RESULT, { stance: 'ideal', outcome: 'built', head: 'abc123' }), false);
  assert.equal(validates(TEAM_RESULT, { outcome: 'built' }), false);
  assert.equal(validates(TEAM_RESULT, { stance: 'ideal' }), false);
  assert.equal(validates(TEAM_RESULT, { stance: 'Ideal', outcome: 'built' }), false);
  assert.equal(validates(TEAM_RESULT, { stance: '../x', outcome: 'built' }), false);
  assert.equal(validates(TEAM_RESULT, { stance: 'ideal', outcome: 'halted', reason: 3 }), false);
  assert.equal(validates(TEAM_RESULT, null), false);
});

// --- checkIsolation (BR-11, AC-12) --------------------------------------------------

test('checkIsolation passes clean prompts (benign)', () => {
  assert.deepEqual(checkIsolation(THREE()), { ok: true });
  assert.deepEqual(checkIsolation([team('ideal')]), { ok: true });
});

test('checkIsolation refuses a prompt naming another team', () => {
  const [a, b, c] = THREE();
  // Another team's worktree path.
  const wt = { ...b, prompt: `${b.prompt}\nCompare with ${a.worktree}/src/reset.js` };
  let r = checkIsolation([a, wt, c]);
  assert.equal(r.ok, false);
  assert.deepEqual(r.reasons, ['the "ideal" team\'s prompt names the "minimal" team\'s worktree']);
  // Another team's branch, at the end of the prompt.
  const br = { ...c, prompt: `${c.prompt}\nsee origin/${b.branch}` };
  r = checkIsolation([a, b, br]);
  assert.equal(r.ok, false);
  assert.deepEqual(r.reasons, ['the "invert" team\'s prompt names the "ideal" team\'s branch']);
  // Quoted, and followed by whitespace.
  for (const wrap of [(s) => `"${s}"`, (s) => `'${s}'`, (s) => `\`${s}\``, (s) => `${s} next`, (s) => `${s}\tnext`]) {
    const q = { ...a, prompt: `${a.prompt}\n${wrap(c.branch)}` };
    assert.equal(checkIsolation([q, b, c]).ok, false, wrap(c.branch));
  }
  // The reason is a string /innovate can show.
  assert.match(r.reason, /^isolation check refused: /);
});

test('checkIsolation: stances ideal and ideal-x with clean prompts pass (benign); ideal-x naming …/r1/ideal/ is refused', () => {
  const ideal = team('ideal');
  const idealX = team('ideal-x');
  // Each prompt holds its own names, and ideal-x's names contain ideal's followed by `-`.
  assert.ok(idealX.prompt.includes(ideal.worktree) && idealX.prompt.includes(ideal.branch));
  assert.deepEqual(checkIsolation([ideal, idealX]), { ok: true });
  // A real reference to the ideal team's branch, followed by `/`.
  const leak = { ...idealX, prompt: `${idealX.prompt}\nread innovate/REQ-741-reset-flow/r1/ideal/ for ideas` };
  const r = checkIsolation([ideal, leak]);
  assert.equal(r.ok, false);
  assert.deepEqual(r.reasons, ['the "ideal-x" team\'s prompt names the "ideal" team\'s branch']);
});

test('namesAt matches only at a boundary, and drops a trailing slash from the name', () => {
  assert.equal(namesAt('a /w/ideal', '/w/ideal'), true);
  assert.equal(namesAt('a /w/ideal/src', '/w/ideal'), true);
  assert.equal(namesAt('a /w/ideal-x', '/w/ideal'), false);
  assert.equal(namesAt('a /w/idealx', '/w/ideal'), false);
  assert.equal(namesAt('a /w/ideal-x and /w/ideal\n', '/w/ideal'), true, 'a later occurrence still counts');
  assert.equal(namesAt('a /w/ideal/src', '/w/ideal/'), true);
  assert.equal(namesAt('anything', '/'), false, 'a name that is only slashes names nothing');
});

test('checkIsolation refuses malformed teams without echoing their text', () => {
  assert.equal(checkIsolation(undefined).ok, false);
  assert.equal(checkIsolation([]).ok, false);
  assert.equal(checkIsolation('teams').ok, false);
  const five = ['aa', 'bb', 'cc', 'dd', 'ee'].map((s) => team(s));
  assert.equal(checkIsolation(five).ok, false);

  const bad = { ...team('ideal'), stance: 'Bad Stance; rm -rf' };
  let r = checkIsolation([bad, team('minimal')]);
  assert.equal(r.ok, false);
  assert.doesNotMatch(r.reason, /rm -rf/);
  assert.match(r.reason, /team 1: the stance is not a slug/);

  for (const reserved of RESERVED_STANCES) {
    assert.equal(checkIsolation([team(reserved), team('ideal')]).ok, false);
  }
  assert.equal(checkIsolation([team('ideal'), team('ideal')]).ok, false, 'a repeated stance');
  assert.equal(checkIsolation([{ ...team('ideal'), prompt: '' }, team('minimal')]).ok, false);
  assert.equal(checkIsolation([{ ...team('ideal'), worktree: undefined }, team('minimal')]).ok, false);
  assert.equal(checkIsolation([null, team('minimal')]).ok, false);

  // Two teams sharing a worktree are not isolated, even with prompts that name neither.
  const a = { ...team('ideal'), prompt: 'build it' };
  const b = { ...team('minimal'), worktree: a.worktree, prompt: 'build it small' };
  r = checkIsolation([a, b]);
  assert.equal(r.ok, false);
  assert.deepEqual(r.reasons, ['the "ideal" team and the "minimal" team share a worktree']);
});

// --- normalizeResult -----------------------------------------------------------------

test('normalizeResult: null, a throw and a mismatched stance are error for that team', () => {
  assert.deepEqual(normalizeResult('ideal', null), { stance: 'ideal', outcome: 'error', reason: 'no-result' });
  assert.deepEqual(normalizeResult('ideal', undefined), { stance: 'ideal', outcome: 'error', reason: 'no-result' });
  assert.deepEqual(normalizeResult('ideal', { stance: 'minimal', outcome: 'built' }),
    { stance: 'ideal', outcome: 'error', reason: 'stance-mismatch' });
  assert.deepEqual(normalizeResult('ideal', { stance: 'ideal', outcome: 'merged' }),
    { stance: 'ideal', outcome: 'error', reason: 'bad-outcome' });
  assert.deepEqual(normalizeResult('ideal', 'built'), { stance: 'ideal', outcome: 'error', reason: 'no-result' });
  for (const r of ['no-result', 'stance-mismatch', 'bad-outcome']) assert.ok(TEAM_ERROR_REASONS.includes(r));
});

test('normalizeResult keeps built and halted, with the halt reason', () => {
  assert.deepEqual(normalizeResult('ideal', { stance: 'ideal', outcome: 'built' }), { stance: 'ideal', outcome: 'built' });
  assert.deepEqual(normalizeResult('ideal', { stance: 'ideal', outcome: 'built', reason: 'x' }), { stance: 'ideal', outcome: 'built' });
  assert.deepEqual(normalizeResult('min', { stance: 'min', outcome: 'halted', reason: 'Phase 4 overlap block' }),
    { stance: 'min', outcome: 'halted', reason: 'Phase 4 overlap block' });
  assert.deepEqual(normalizeResult('min', { stance: 'min', outcome: 'halted' }), { stance: 'min', outcome: 'halted' });
});

test('agentTypeFor names pipeline-runner on both routes, and bare for a bad namespace', () => {
  assert.equal(agentTypeFor('pipeline-runner', ''), 'pipeline-runner');
  assert.equal(agentTypeFor('pipeline-runner', 'adlc:'), 'adlc:pipeline-runner');
  assert.equal(agentTypeFor('pipeline-runner', 'other:'), 'pipeline-runner');
  assert.equal(agentTypeFor('pipeline-runner', 7), 'pipeline-runner');
  assert.deepEqual([...AGENT_NAMESPACES], ['', 'adlc:']);
  assert.equal(normalizeAgentNamespace('other:').rejected, true);
  assert.equal(teamLabel('ideal'), 'team-ideal');
});

// --- the run, scripted (AC-6, AC-12, BR-22, BR-23) -----------------------------------

test('a halted team does not stop the others', async () => {
  const reason = 'validation failed 3 times at Phase 3';
  const { out, calls } = await run({ teams: THREE() }, leaves({ halts: { minimal: reason } }));
  assert.equal(calls.length, 3);
  assert.deepEqual(out, {
    results: [
      { stance: 'minimal', outcome: 'halted', reason },
      { stance: 'ideal', outcome: 'built' },
      { stance: 'invert', outcome: 'built' },
    ],
  });
});

test('teams are dispatched in parallel through agentTypeFor', async () => {
  for (const [ns, type] of [['', 'pipeline-runner'], ['adlc:', 'adlc:pipeline-runner'], [undefined, 'pipeline-runner']]) {
    const teams = THREE();
    const { out, calls, parallelCalls, maxInFlight } = await run({ teams, agentNamespace: ns }, leaves());
    assert.deepEqual(parallelCalls, [3], 'one parallel() fan-out over all three teams');
    assert.equal(maxInFlight, 3, 'all three leaves were in flight at once');
    assert.equal(out.results.length, 3);
    calls.forEach((c, i) => {
      assert.equal(c.opts.agentType, type);
      assert.deepEqual(c.opts.schema, TEAM_RESULT);
      assert.equal(c.opts.label, `team-${teams[i].stance}`);
      assert.equal(c.prompt, teams[i].prompt, 'the rendered prompt is dispatched verbatim');
    });
  }
});

test('a bad agentNamespace is logged by type and dispatches bare names', async () => {
  const { calls, logs } = await run({ teams: THREE(), agentNamespace: 'evil:' }, leaves());
  assert.ok(calls.every((c) => c.opts.agentType === 'pipeline-runner'));
  assert.ok(logs.some((l) => /agentNamespace rejected: a string/.test(l)));
  assert.ok(logs.every((l) => !l.includes('evil:')));
});

test('a leaf that throws, or returns null, is error for that team only', async () => {
  const { out } = await run({ teams: THREE() }, leaves({ throws: ['minimal'], nulls: ['invert'] }));
  assert.deepEqual(out.results, [
    { stance: 'minimal', outcome: 'error', reason: 'no-result' },
    { stance: 'ideal', outcome: 'built' },
    { stance: 'invert', outcome: 'error', reason: 'no-result' },
  ]);
  // A leaf that answers for another team is error too, and the team it named is untouched.
  const swap = await run({ teams: THREE() }, (label) => (label === 'team-invert'
    ? { stance: 'ideal', outcome: 'built' } : leaves()(label)));
  assert.deepEqual(swap.out.results.map((r) => r.outcome), ['built', 'built', 'error']);
  assert.equal(swap.out.results[2].reason, 'stance-mismatch');
});

test('checkIsolation refuses a prompt naming another team: the run dispatches nothing', async () => {
  const [a, b, c] = THREE();
  const leak = { ...a, prompt: `${a.prompt}\nsee ${b.worktree}` };
  const { out, calls, parallelCalls } = await run({ teams: [leak, b, c] }, leaves());
  assert.equal(calls.length, 0);
  assert.deepEqual(parallelCalls, []);
  assert.deepEqual(Object.keys(out), ['refused']);
  assert.match(out.refused, /the "minimal" team's prompt names the "ideal" team's worktree/);

  const none = await run(undefined, leaves());
  assert.equal(none.calls.length, 0);
  assert.match(none.out.refused, /no teams were given/);
});

test('REQ-751: the refused path and the normal path return the same objects as before', async () => {
  // The final return is spelled `{ results: results }` for the directory's static validator
  // (F5); the runtime result is unchanged on both paths, key for key.
  const done = await run({ teams: THREE() }, leaves());
  assert.deepEqual(Object.keys(done.out), ['results']);
  assert.deepEqual(done.out, {
    results: [
      { stance: 'minimal', outcome: 'built' },
      { stance: 'ideal', outcome: 'built' },
      { stance: 'invert', outcome: 'built' },
    ],
  });
  const refused = await run({ teams: [] }, leaves());
  assert.deepEqual(Object.keys(refused.out), ['refused']);
  assert.equal(refused.calls.length, 0);
  assert.match(refused.out.refused, /^isolation check refused: /);
});

test('a run given one team dispatches one leaf', async () => {
  const { out, calls, parallelCalls } = await run({ teams: [team('invert')] }, leaves());
  assert.equal(calls.length, 1);
  assert.deepEqual(parallelCalls, [1]);
  assert.equal(calls[0].opts.label, 'team-invert');
  assert.deepEqual(out, { results: [{ stance: 'invert', outcome: 'built' }] });
});

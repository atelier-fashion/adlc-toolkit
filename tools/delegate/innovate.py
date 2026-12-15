#!/usr/bin/env python3
"""innovate.py — the bake-off record and its lifecycle, decided by code (REQ-741).

``/innovate REQ-xxx`` runs competing teams on one validated spec. Everything about
the run with a right answer lives here (architecture "``tools/delegate/innovate.py``",
"State", ADR-2, ADR-3, ADR-4, ADR-9, ADR-10, ADR-11, ADR-13): which REQs and which
callers may start a bake-off, whether a brief is complete, the halt record and
which answer it takes, the run number, the Phase-1 fingerprint and rewind, the
gate and team branches and worktrees, each team's seeded state, the team prompts
and their isolation, each team's outcome, the mark ``/proceed`` and ``/sprint``
read, and the run-outcome object. Judging, the pick and the ship are TASK-371's
verbs; ``innovate_gate.py`` is the only code that runs a test.

Every subcommand but ``preflight``, ``brief`` and ``roster`` takes ``--state <the
primary-path pipeline-state.json>``, the copy at
``<repo>/.adlc/specs/<REQ dir>/pipeline-state.json`` that holds the ``innovate``
object (ADR-2). ``--phase-state`` is the REQ worktree's copy, which holds the phase
keys; when omitted it is read from ``repos[<primary>].worktree`` in the
primary-path copy, and is the primary-path copy itself when that names none.

    preflight --req R --repo P [--caller interactive|subagent|workflow-leaf]
              [--workflow yes|no] [--agent yes|no] [--now ISO]
        Refuse, one reason per line, before anything is built (BR-1, BR-7, BR-22):
        an id that fails ``^REQ-[0-9]{3,6}$`` (checked before any path is built), a
        non-interactive caller (ADR-13), a harness with neither dispatch route, a
        malformed or cross-repo ``.adlc/config.yml``, spec status ``complete``, a REQ
        in flight (ADR-11), phases past 1 in either state copy, and an
        ``architecture.md`` or ``tasks/`` in the spec directory. The last three are
        lifted under the mark. Prints ``mode: workflow|agent`` and ``run:
        fresh|resume|new-run``. ``--now`` is for tests.
    brief --spec S [--config C]
        Parse ``## Innovation Brief`` and name every missing or bad field (BR-4,
        BR-5, BR-8). Prints the team count, which is the confirmed brief's stance
        count whatever ``innovate.teams`` says.
    roster [--config C] [--repo P]
        The stances a drafted brief gets: ``innovate.teams`` (default 3; outside 2
        to 4, or not an integer, refused, never clamped), the roster in order, then
        ``draft-<k>`` placeholders the session replaces.
    begin --req R, halt --key K --question Q, answer --key K --value V, resume
        The halt record (BR-23, LESSON-959). ``begin`` writes the ``drafting``
        record, the only write before Phase 0. ``answer`` exits 2 unless ``pending``
        is K, and checks V against K's grammar (:data:`HALT_KEYS`).
    start [--phase-state W]
        Phase 0 begins: ``in-progress``, the next run number (``r1`` first, never
        reset), and a previous run's entries archived into ``history``.
    phase1-plan [--phase-state W] [--worktree T]
        ``reuse`` when the SHA-256 of ``requirement.md`` at the REQ head equals
        ``phase1.specSha``, else ``rerun`` (ADR-3).
    rewind --reason spec-changed|brief-changed [--phase-state W]
        Gate Protocol rule 3b, only while ``in-progress``.
    phase1-done --worktree T --spec S [--phase-state W]
        Refuse unless Phase 1 ran on the full lane (BR-9), then record
        ``phase1: {specSha, stancesSha, head, at}`` and the confirmed stances.
    cost
        The estimate in agent runs (BR-7).
    prepare-gate [--recut] [--phase-state W]
        Cut the gate branch and worktree from the REQ head; record ``base``.
    prepare-teams [--phase-state W]
        Refuse unless ``gate.commit`` is recorded (AC-22); cut every entry from it
        and seed each team's state (ADR-4). Idempotent.
    team-prompt --stance N, check-prompts [--prompt N=FILE ...]
        The one prompt builder (ADR-9) and the isolation check (AC-12).
    teams-todo, team-done --stance N --outcome built|halted|error|abandoned [--reason R]
        Each team's outcome (BR-11, AC-13).
    guard, stop --reason no-survivors|no-pick|operator, release, status, branches
        The mark (BR-3), the stop (BR-15), the ``/status`` block (AC-18) and the
        branch list for the push fence.

Exit codes follow ``spec_attack.py``: 0 ok; 1 a refusal or a check failure, one
reason per line; 2 usage, a state file that cannot be read or written, or a step
out of order; 3 an invalid reply (TASK-371's verbs).

Every state write goes through ``run_outcome.write_state`` (``_update``) before
anything is printed. The only command this module runs is ``git``, always as an
argv list with no shell (:func:`_git`). The REQ id, every stance name and every
branch name is checked before it reaches a path, a glob or git (LESSON-008).

Stdlib only, and importable by path with nothing on ``sys.path``: it loads
``run_outcome.py``, ``spec_attack.py`` and ``_machine_config.py`` beside it by
path (:func:`_sibling`), the last two only when a verb needs them.
"""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile


class UsageError(Exception):
    """A bad argument, an unreadable record, or a step out of order (rc 2)."""


_SIBLINGS = {}


def _sibling(name):
    """``tools/delegate/<name>.py``, loaded by path on first use and cached, never
    by ``import``, so nothing on ``sys.path`` can shadow it."""
    # One of eight by-path loaders, kept alike: cross_family._load_sibling,
    # _machine_config._model_family, run_outcome._sibling, arbiter._sibling,
    # spec_attack._sibling, innovate._sibling, innovate_gate._sibling and
    # tools/adlc/harness_adapter.py's model_families. A fix to how one loads (or
    # fails to) belongs in all eight.
    if name not in _SIBLINGS:
        path = os.path.join(os.path.dirname(os.path.realpath(__file__)), name + ".py")
        try:
            spec = importlib.util.spec_from_file_location("adlc_innovate_" + name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except (OSError, ImportError, SyntaxError) as exc:
            raise UsageError("cannot load %s: %s" % (path, exc)) from exc
        _SIBLINGS[name] = module
    return _SIBLINGS[name]


RO = _sibling("run_outcome")

# --- vocabularies ------------------------------------------------------------

#: The state key. Absent means no bake-off.
KEY = "innovate"
STATUSES = ("drafting", "in-progress", "stopped", "released", "shipped")
#: The mark (BR-3): ``/proceed`` and every ``/sprint`` engine treat it as in flight.
MARK_STATUSES = ("in-progress", "stopped")
STAGES = ("brief", "setup", "phase1", "cost", "gate", "teams", "mechanical", "attack",
          "compare", "pick", "ship", "report", "done")
#: Each operator halt, with its answer grammar (BR-23). A tuple is a closed set; the
#: other three grammars are checked by :func:`check_answer`.
HALT_KEYS = ("brief", "cost", "phase1-questions", "gate-refused", "unfinished-teams",
             "req-branch-moved", "pick")
ANSWERS = {
    "brief": ("confirm", "edited"),
    "cost": ("go", "stop"),
    "phase1-questions": "free text, cut to 1500 characters and redacted",
    "gate-refused": ("retry", "edited", "stop"),
    "unfinished-teams": "<stance>=redispatch|abandon, comma-joined, every unfinished stance once",
    "req-branch-moved": ("retry", "stop"),
    "pick": "a surviving stance, or none",
}
UNFINISHED_CHOICES = ("redispatch", "abandon")
ENTRY_STATES = ("building", "eliminated", "surviving", "winner", "runner-up")
ELIMINATION_REASONS = ("build-failed", "acceptance-failed", "existing-tests-failed",
                       "benchmark-failed", "gate-files-changed", "no-output")
PICK_MATCHES = ("matched", "overridden", "no-recommendation")
TEAM_OUTCOMES = ("built", "halted", "error", "abandoned")
STOP_REASONS = ("no-survivors", "no-pick", "operator")
REWIND_REASONS = ("spec-changed", "brief-changed")
CALLERS = ("interactive", "subagent", "workflow-leaf")
#: The default stances (BR-8), in order: ``(name, directive)``.
ROSTER = (
    ("minimal", "Build the smallest change that meets every criterion of the brief. Prefer "
                "deleting or reusing code to adding it, add no abstraction the acceptance tests "
                "do not need, and stop as soon as the gate suite and the existing tests pass."),
    ("ideal", "Build the best design you would choose if no constraint but the brief applied: "
              "the clearest structure, the strongest guarantees and the best measured "
              "performance, even when that costs a larger change."),
    ("invert", "Remove the need for the work, or attack the problem from the opposite end: "
               "question the obvious approach, look for a representation or an inversion of "
               "control that makes the hard part disappear, and build that."),
)
RESERVED_STANCES = ("gate",)
#: The brief's fields (System Model "InnovationBrief"), in order. ``benchmarks`` is
#: the one optional field (:data:`BRIEF_OPTIONAL`).
BRIEF_FIELDS = ("fixedInterface", "openAxes", "criteria", "benchmarks", "stances")
BRIEF_OPTIONAL = ("benchmarks",)
BENCHMARK_DIRECTIONS = ("lower-is-better", "higher-is-better")
MEASURE_KINDS = ("test", "benchmark", "review")
MIN_TEAMS, MAX_TEAMS, DEFAULT_TEAMS = 2, 4, 3
#: Every key a seeded team state may hold (ADR-4). :data:`SEED_OPTIONAL` are copied
#: only when the REQ's state holds them; every other key is always written.
SEED_KEYS = ("req", "integrationBranch", "harness", "lane", "specAttack", "validateAttempts",
             "lessons", "branch", "startedAt", "completed", "currentPhase", "completedPhases",
             "phaseHistory", "repos", "mergeOrder", "phase4")
SEED_OPTIONAL = ("harness", "lane", "specAttack", "validateAttempts", "lessons")
#: ADR-11's quiet window: a REQ with phase keys and no ``innovate`` object whose
#: newest timestamp is younger than this is in flight.
IN_FLIGHT_SECONDS = 7200
#: ``sprint_exec.TERMINAL``, read against the top-level ``status`` when an ``exec``
#: object is present; a test holds the two equal.
EXEC_TERMINAL = ("merged", "rejected", "failed")
#: The run-outcome object's keys, in order (ADR-10).
SUMMARY_KEYS = ("run", "stances", "entries", "recommendation", "pick", "match", "outcome")

REQ_RE = re.compile(r"^REQ-[0-9]{3,6}$")
STANCE_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
_SPEC_DIR_RE = re.compile(r"^(REQ-[0-9]{3,6})(?:-([A-Za-z0-9][A-Za-z0-9._-]*))?$")
_BENCH_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_WEIGHT_RE = re.compile(r"^[0-9]{1,6}$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
_INNOVATE_BRANCH_RE = re.compile(r"^innovate/REQ-[0-9]{3,6}-[a-z0-9][a-z0-9-]*/r[0-9]{1,4}/[a-z][a-z0-9-]{1,30}$")

EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_INVALID_OUTPUT = 0, 1, 2, 3

STATE_NAME = "pipeline-state.json"
SPEC_NAME = "requirement.md"
MANIFEST_NAME = "gate-manifest.json"
QUESTION_LIMIT = 4000
REASON_LIMIT = 200
GIT_TIMEOUT = 120
TEAM_AGENT_DOC = 'agents/pipeline-runner.md, section "Team mode (REQ-741)"'

#: The one team prompt (ADR-9). It interpolates only that team's values, and every
#: path and branch ends its line, so :func:`isolation_problems`' boundary is a newline.
TEAM_PROMPT = """You are one team in an /innovate bake-off for {req}, run r{run}. Follow {agent_doc}.

INNOVATE TEAM (mandatory): {stance}
WORKTREE PATH (mandatory): {worktree}
BRANCH (mandatory): {branch}
STATE FILE (mandatory): {state}
SPEC: {spec}

Stance directive. Apply it to Phase 2's design and to Phase 4's implementation:
{directive}

Your state is seeded at Phase 2, so Step 0 does not run: no worktree add, no fetch, no draft PR, no manifest and no Step-0 lessons. Run /proceed Phases 2, 3 and 4 in the worktree above, then stop.

The gate suite is fixed. You may run it while you build, and you never edit a gate path:
{gate_paths}

The gate's acceptance command, run from the worktree:
{gate_command}

Commit only on the branch above. Never push, never open or edit a PR, and never write outside the worktree. Where /proceed would halt or return blocked in Phases 2 to 4, stop and return halted with the reason; never ask the operator.

Your last line is exactly one line of this form:
TEAM RESULT: {{"stance": "{stance}", "outcome": "built" or "halted", "reason": "<why, when halted>"}}
"""

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


# --- small helpers -----------------------------------------------------------

def _out(line):
    """Every stdout line goes through here, after the state write."""
    print(line)


def _err(line):
    print(line, file=sys.stderr)


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(moment=None):
    return (moment or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _cut(text, limit, newlines=False):
    """Free text as the record stores it and a line prints it: redacted, control
    characters removed (newlines kept only when asked), cut, and redacted again."""
    if not isinstance(text, str):
        return ""
    text = RO.redact_reason(text).replace("\r\n", "\n").replace("\r", "\n")
    if newlines:
        text = "\n".join(re.sub(r"[ \t]+", " ", line).rstrip() for line in text.split("\n"))
        text = re.sub(r"\n{3,}", "\n\n", text)
    else:
        text = re.sub(r"\s+", " ", text)
    text = _CONTROL.sub(" ", text).strip()[:limit].rstrip()
    return RO.redact_reason(text)


def _shown(value, limit=60):
    """A value from a file or an argument, safe to print in one line."""
    if not isinstance(value, str):
        return repr(value)[:limit]
    return repr(_cut(value, limit))


def stance_ok(name):
    return isinstance(name, str) and bool(STANCE_RE.fullmatch(name)) and name not in RESERVED_STANCES


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class _Unchanged(Exception):
    """Raised inside a state mutation to leave the file as it is."""

    def __init__(self, payload=None):
        super().__init__("unchanged")
        self.payload = payload


class _Refused(Exception):
    """Raised inside a state mutation: exit 1 with these reasons, nothing written."""

    def __init__(self, reasons):
        super().__init__("refused")
        self.reasons = list(reasons)


def _update(path, mutate):
    """``run_outcome._update``, with :class:`_Refused` and :class:`_Unchanged`
    leaving the file untouched."""
    return RO._update(path, mutate)


# --- git: the one command this module runs -----------------------------------

def _git(cwd, *args, check=True, binary=False, timeout=GIT_TIMEOUT):
    """``git -C <cwd> <args>``: an argv list, never a shell."""
    argv = ["git", "-C", str(cwd)] + [str(a) for a in args]
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    try:
        proc = subprocess.run(argv, capture_output=True, text=not binary, shell=False,
                              timeout=timeout, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UsageError("git %s failed: %s" % (args[0] if args else "", exc)) from exc
    if check and proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", "replace") if binary else proc.stderr
        raise UsageError("git %s failed: %s" % (" ".join(str(a) for a in args[:2]),
                                                _cut(stderr, 200) or "exit %d" % proc.returncode))
    return proc


def _rev(cwd, ref):
    """The commit ``ref`` names in the repository at ``cwd``, or None."""
    proc = _git(cwd, "rev-parse", "--verify", "--quiet", ref + "^{commit}", check=False)
    sha = proc.stdout.strip() if proc.returncode == 0 else ""
    return sha if _SHA_RE.fullmatch(sha) else None


def _current_branch(cwd):
    proc = _git(cwd, "symbolic-ref", "--quiet", "--short", "HEAD", check=False)
    return proc.stdout.strip() if proc.returncode == 0 else None


def _check_branch_name(cwd, name):
    """Every branch this module makes passes the innovate charset and git's own check."""
    if not isinstance(name, str) or not _INNOVATE_BRANCH_RE.fullmatch(name) or name.startswith("feat/"):
        raise UsageError("not an innovate branch name: %s" % _shown(name, 120))
    if _git(cwd, "check-ref-format", "--branch", name, check=False).returncode != 0:
        raise UsageError("git refuses the branch name %s" % name)
    return name


# --- names (pure) ------------------------------------------------------------

def branch_name(req, slug, run, stance):
    """``innovate/<REQ>-<slug>/r<n>/<stance>``, or ``…/gate``. Never under ``feat/``."""
    if not REQ_RE.fullmatch(req or "") or not SLUG_RE.fullmatch(slug or ""):
        raise UsageError("cannot name a branch from %s and slug %s" % (_shown(req), _shown(slug)))
    if not _is_int(run) or run < 1:
        raise UsageError("the run number is not a positive integer")
    if stance != "gate" and not stance_ok(stance):
        raise UsageError("not a stance name: %s" % _shown(stance))
    return "innovate/%s-%s/r%d/%s" % (req, slug, run, stance)


def worktree_path(repo, req, run, stance):
    """``<repo>/.worktrees/<REQ>-r<n>-<stance>``, or ``…-gate``."""
    if not REQ_RE.fullmatch(req or "") or not _is_int(run) or run < 1:
        raise UsageError("cannot name a worktree from %s" % _shown(req))
    if stance != "gate" and not stance_ok(stance):
        raise UsageError("not a stance name: %s" % _shown(stance))
    return os.path.join(repo, ".worktrees", "%s-r%d-%s" % (req, run, stance))


# --- config ------------------------------------------------------------------

def _config_path(config, repo):
    if config:
        return config
    return os.path.join(repo or os.getcwd(), ".adlc", "config.yml")


def read_config(path):
    """``(document, problems)`` for the project's ``.adlc/config.yml``. A missing
    file is the default (one repo, three teams) and needs no PyYAML."""
    if not os.path.lexists(path):
        return {}, []
    outcome = _sibling("_machine_config").load_machine_config(path)
    if outcome.kind == "absent":
        return {}, []
    if outcome.kind != "parsed":
        return None, ["the project config %s is malformed (%s): fix it first" % (path, outcome.reason_class)]
    return outcome.document, []


def config_teams(document):
    """``(teams, problems)``: ``innovate.teams`` (BR-8), default 3, refused outside
    2 to 4 or when not an integer, never clamped."""
    section = document.get("innovate") if isinstance(document, dict) else None
    if section is None:
        return DEFAULT_TEAMS, []
    if not isinstance(section, dict):
        return None, ["config: innovate is not a mapping"]
    unknown = sorted(str(k) for k in section if k != "teams")
    if unknown:
        return None, ["config: innovate has unknown key(s) %s; it takes only teams" % ", ".join(
            _shown(k, 30) for k in unknown)]
    if "teams" not in section:
        return DEFAULT_TEAMS, []
    teams = section["teams"]
    if not _is_int(teams):
        return None, ["config: innovate.teams is %s, not an integer from %d to %d (it is refused, "
                      "never clamped)" % (_shown(teams, 30), MIN_TEAMS, MAX_TEAMS)]
    if not MIN_TEAMS <= teams <= MAX_TEAMS:
        return None, ["config: innovate.teams is %d, outside %d to %d (it is refused, never "
                      "clamped)" % (teams, MIN_TEAMS, MAX_TEAMS)]
    return teams, []


def config_repos(document):
    """Problems with ``repos:``: more than one entry is a cross-repo REQ (BR-1)."""
    repos = document.get("repos") if isinstance(document, dict) else None
    if repos is None:
        return []
    if not isinstance(repos, dict):
        return ["config: repos is not a mapping"]
    if len(repos) > 1:
        return ["the project config lists %d repos: a cross-repo REQ is out of scope for a "
                "bake-off (BR-1)" % len(repos)]
    return []


def roster_for(teams):
    """The ``(name, directive)`` a drafted brief of ``teams`` stances starts from."""
    stances = list(ROSTER[:teams])
    for k in range(len(stances) + 1, teams + 1):
        stances.append(("draft-%d" % k, "(the draft proposes this stance from the spec)"))
    return stances


# --- the brief ---------------------------------------------------------------

_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t#]*$")
_FENCE_RE = re.compile(r"^[ \t]{0,3}(```|~~~)")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_LABEL_RE = re.compile(r"^\*\*([A-Za-z ]+?):?\*\*:?[ \t]*(.*)$")
_ITEM_RE = re.compile(r"^[ \t]*[-*+][ \t]+(.*)$")
_TABLE_SEP_RE = re.compile(r"^\|?[ \t]*:?-{3,}:?[ \t]*(\|[ \t]*:?-{3,}:?[ \t]*)*\|?[ \t]*$")
#: BR-5's reason, given whenever the brief names no fixed interface.
NO_INTERFACE = ("the brief names no fixed interface. Entries with different interfaces cannot share "
                "one test suite, and without a shared suite the gate is a model's opinion: a spec "
                "whose innovation is the interface goes through /proceed (BR-5)")
_TABLE_KINDS = {"criterion": ("criteria", ("criterion", "weight", "measure")),
                "benchmark": ("benchmarks", ("benchmark", "command", "direction")),
                "stance": ("stances", ("stance", "directive"))}


def _visible_lines(text):
    """The spec's lines with HTML comments and fenced blocks removed: a brief inside
    either is not a brief."""
    out = []
    fence = None
    for line in _COMMENT_RE.sub("", text).splitlines():
        match = _FENCE_RE.match(line)
        if fence is not None:
            if match and match.group(1) == fence:
                fence = None
            continue
        if match:
            fence = match.group(1)
            continue
        out.append(line)
    return out


def brief_section(text):
    """The lines of the ``## Innovation Brief`` section, or None when there is none."""
    lines = _visible_lines(text)
    section = None
    for line in lines:
        heading = _HEADING_RE.match(line)
        if heading and len(heading.group(1)) <= 2:
            if section is not None:
                break
            if len(heading.group(1)) == 2 and heading.group(2).strip().lower() == "innovation brief":
                section = []
            continue
        if section is not None:
            section.append(line)
    return section


def _cells(line):
    """A table row's cells: ``|`` inside a backtick span or escaped as ``\\|`` does not split."""
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    cells, current, tick = [], [], False
    i = 0
    while i < len(row):
        ch = row[i]
        if ch == "\\" and i + 1 < len(row) and row[i + 1] == "|":
            current.append("|")
            i += 2
            continue
        if ch == "`":
            tick = not tick
        if ch == "|" and not tick:
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
        i += 1
    cells.append("".join(current).strip())
    return cells


def _tables(lines):
    """Every table in the section: ``[(header cells, [row cells])]``."""
    tables = []
    i = 0
    while i < len(lines):
        if lines[i].strip().startswith("|") and i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1].strip()):
            header = [c.lower() for c in _cells(lines[i])]
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            tables.append((header, rows))
            continue
        i += 1
    return tables


def _unticked(value):
    value = value.strip()
    if len(value) >= 2 and value.startswith("`") and value.endswith("`"):
        value = value[1:-1].strip()
    return value


def parse_brief(text):
    """``(brief, problems)`` for a spec's text. ``brief`` holds every field read, and
    ``problems`` names each missing or bad one (BR-4, BR-5, BR-8); the brief is
    complete exactly when ``problems`` is empty."""
    section = brief_section(text)
    if section is None:
        problems = ["the spec has no ## Innovation Brief section: draft one and confirm it (BR-4)"]
        problems += ["brief field %s: missing" % f for f in BRIEF_FIELDS if f not in BRIEF_OPTIONAL]
        return None, problems
    problems = []
    brief = {"fixedInterface": None, "openAxes": [], "criteria": [], "benchmarks": [], "stances": []}
    labels = {}
    i = 0
    while i < len(section):
        label = _LABEL_RE.match(section[i].strip())
        if not label:
            i += 1
            continue
        name = label.group(1).strip().lower()
        if name in labels:
            problems.append("brief: the **%s:** label appears twice" % label.group(1).strip())
        value = [label.group(2).strip()] if label.group(2).strip() else []
        items = []
        i += 1
        while i < len(section):
            line = section[i]
            if _LABEL_RE.match(line.strip()) or line.strip().startswith("|"):
                break
            item = _ITEM_RE.match(line)
            if item:
                items.append(item.group(1).strip())
            elif line.strip():
                if items:
                    break
                value.append(line.strip())
            elif value or items:
                # A blank line ends a label's prose, and a list ends at the first
                # blank line that no further item follows.
                nxt = next((s for s in section[i + 1:] if s.strip()), "")
                if not (items and _ITEM_RE.match(nxt)):
                    i += 1
                    break
            i += 1
        labels.setdefault(name, (" ".join(value).strip(), items))
    fixed, _ = labels.get("fixed interface", ("", []))
    if not fixed:
        problems.append("brief field fixedInterface: missing (a **Fixed interface:** line): " + NO_INTERFACE)
    elif re.sub(r"[`*_.\s]", "", fixed).lower() == "none":
        problems.append("brief field fixedInterface: it reads none: " + NO_INTERFACE)
    else:
        brief["fixedInterface"] = fixed
    axes_text, axes_items = labels.get("open axes", ("", []))
    axes = [a for a in axes_items if a] + ([axes_text] if axes_text else [])
    if not axes:
        problems.append("brief field openAxes: missing (an **Open axes:** list with at least one axis)")
    brief["openAxes"] = axes
    found = {}
    for header, rows in _tables(section):
        kind = _TABLE_KINDS.get(header[0] if header else "")
        if kind is None:
            continue
        field, columns = kind
        if field in found:
            problems.append("brief field %s: two %s tables" % (field, header[0]))
            continue
        found[field] = True
        if tuple(header) != columns:
            problems.append("brief field %s: the table's columns are not %s" % (
                field, " | ".join(c.capitalize() for c in columns)))
            continue
        for number, cells in enumerate(rows, 1):
            if len(cells) != len(columns):
                problems.append("brief field %s: row %d does not have %d cells" % (field, number, len(columns)))
                continue
            problems += _brief_row(brief, field, number, cells)
    if "criteria" not in found or not brief["criteria"] and not any(
            p.startswith("brief field criteria") for p in problems):
        problems.append("brief field criteria: missing (a Criterion | Weight | Measure table with at "
                        "least one row)")
    if "stances" not in found:
        problems.append("brief field stances: missing (a Stance | Directive table of %d to %d rows)"
                        % (MIN_TEAMS, MAX_TEAMS))
    problems += _brief_cross_checks(brief, "stances" in found)
    return brief, problems


def _brief_row(brief, field, number, cells):
    problems = []
    if field == "criteria":
        name, weight, measure = cells
        where = "brief field criteria: row %d" % number
        if not name:
            problems.append(where + " has no name")
        if not _WEIGHT_RE.fullmatch(weight) or int(weight) < 1:
            problems.append(where + " (%s) has weight %s, not a positive integer" % (_shown(name, 40), _shown(weight, 20)))
        kind, _, what = measure.partition(":")
        if not measure:
            problems.append(where + " (%s) has no measure" % _shown(name, 40))
        elif kind.strip().lower() not in MEASURE_KINDS or not what.strip():
            problems.append(where + " (%s) has measure %s, not test: <id>, benchmark: <name> or "
                            "review: <property>" % (_shown(name, 40), _shown(measure, 60)))
        else:
            brief["criteria"].append({"name": name, "weight": int(weight) if _WEIGHT_RE.fullmatch(weight) else 0,
                                      "measure": "%s: %s" % (kind.strip().lower(), what.strip())})
    elif field == "benchmarks":
        name, command, direction = cells[0], _unticked(cells[1]), cells[2].strip().lower()
        where = "brief field benchmarks: row %d" % number
        if not _BENCH_NAME_RE.fullmatch(name):
            problems.append(where + " has name %s, not a plain name" % _shown(name, 40))
        if not command:
            problems.append(where + " (%s) has no command" % _shown(name, 40))
        if direction not in BENCHMARK_DIRECTIONS:
            problems.append(where + " (%s) has direction %s, not %s" % (
                _shown(name, 40), _shown(cells[2], 30), " or ".join(BENCHMARK_DIRECTIONS)))
        brief["benchmarks"].append({"name": name, "command": command, "direction": direction})
    else:
        name, directive = cells
        where = "brief field stances: row %d" % number
        if name in RESERVED_STANCES:
            problems.append(where + " names the reserved stance %s" % name)
        elif not STANCE_RE.fullmatch(name):
            problems.append(where + " has name %s, not a slug matching ^[a-z][a-z0-9-]{1,30}$" % _shown(name, 40))
        if not directive:
            problems.append(where + " (%s) has no directive" % _shown(name, 40))
        brief["stances"].append({"name": name, "directive": directive})
    return problems


def _brief_cross_checks(brief, have_stances):
    problems = []
    names = [c["name"] for c in brief["criteria"]]
    for name in sorted({n for n in names if names.count(n) > 1}):
        problems.append("brief field criteria: %s appears twice" % _shown(name, 40))
    benches = [b["name"] for b in brief["benchmarks"]]
    for name in sorted({n for n in benches if benches.count(n) > 1}):
        problems.append("brief field benchmarks: %s appears twice" % _shown(name, 40))
    for criterion in brief["criteria"]:
        kind, _, what = criterion["measure"].partition(": ")
        if kind == "benchmark" and what not in benches:
            problems.append("brief field criteria: %s's measure names benchmark %s, which the "
                            "benchmark table does not have" % (_shown(criterion["name"], 40), _shown(what, 40)))
    stances = [s["name"] for s in brief["stances"]]
    for name in sorted({n for n in stances if stances.count(n) > 1}):
        problems.append("brief field stances: %s appears twice" % _shown(name, 40))
    if have_stances and not MIN_TEAMS <= len(stances) <= MAX_TEAMS:
        problems.append("brief field stances: %d stances, outside %d to %d (the team count is the "
                        "stance count, and it is refused, never clamped: BR-8)" % (len(stances), MIN_TEAMS, MAX_TEAMS))
    return problems


def stances_sha(stances):
    """The fingerprint of the stance list (ADR-3): decides whether a rerun asks the cost again."""
    canonical = [{"name": s["name"], "directive": s["directive"]} for s in stances]
    return _sha256(json.dumps(canonical, sort_keys=True, ensure_ascii=True, separators=(",", ":")))


# --- the record and the state paths ------------------------------------------

def _new_record():
    return {"version": 1, "status": "drafting", "stage": "brief", "run": 0, "pending": None,
            "halts": {}, "rewinds": [], "history": []}


def _record(data):
    """``data["innovate"]``, checked, or None when absent. A malformed record is a
    usage error, never repaired."""
    record = data.get(KEY) if isinstance(data, dict) else None
    if record is None:
        return None
    bad = UsageError("state '%s' is not an innovate record (it is never repaired)" % KEY)
    if (not isinstance(record, dict) or record.get("status") not in STATUSES
            or record.get("stage") not in STAGES or not _is_int(record.get("run"))
            or record["run"] < 0 or not isinstance(record.get("halts", {}), dict)
            or (record.get("pending") is not None and record.get("pending") not in HALT_KEYS)):
        raise bad
    entries = record.get("entries", {})
    if not isinstance(entries, dict):
        raise bad
    for stance, entry in entries.items():
        if not stance_ok(stance) or not isinstance(entry, dict) or entry.get("state") not in ENTRY_STATES:
            raise bad
    stances = record.get("stances", [])
    if not isinstance(stances, list) or not all(
            isinstance(s, dict) and stance_ok(s.get("name")) and isinstance(s.get("directive"), str)
            for s in stances):
        raise bad
    for key in ("gate", "cost", "phase1"):
        if key in record and not isinstance(record[key], dict):
            raise bad
    return record


def _need(data, *statuses):
    record = _record(data)
    if record is None:
        raise UsageError("no innovate run is recorded: run begin first")
    if statuses and record["status"] not in statuses:
        raise UsageError("the innovate run is %s, not %s" % (record["status"], " or ".join(statuses)))
    return record


def _layout(state_path):
    """``(repo, spec_dir_rel, req, dir_slug)`` from the primary-path state's path,
    ``<repo>/.adlc/specs/<REQ dir>/pipeline-state.json``."""
    path = os.path.abspath(state_path)
    spec_dir = os.path.dirname(path)
    name = os.path.basename(spec_dir)
    specs = os.path.dirname(spec_dir)
    adlc = os.path.dirname(specs)
    match = _SPEC_DIR_RE.fullmatch(name)
    if (os.path.basename(path) != STATE_NAME or os.path.basename(specs) != "specs"
            or os.path.basename(adlc) != ".adlc" or not match):
        raise UsageError("--state is not <repo>/.adlc/specs/REQ-xxx-<slug>/%s: %s" % (STATE_NAME, state_path))
    return os.path.dirname(adlc), ".adlc/specs/" + name, match.group(1), (match.group(2) or "").lower()


def _req_of(data, state_path):
    _, _, req, _ = _layout(state_path)
    named = data.get("req") if isinstance(data, dict) else None
    if named is not None and named != req:
        raise UsageError("the state names %s, but it lives in %s's spec directory" % (_shown(named, 20), req))
    return req


def _primary(data):
    """``(id, entry)`` of the primary repo in a state's ``repos``, or ``(None, {})``."""
    repos = data.get("repos") if isinstance(data, dict) else None
    if not isinstance(repos, dict):
        return None, {}
    for rid, entry in repos.items():
        if isinstance(entry, dict) and entry.get("primary") is True:
            return rid, entry
    return None, {}


def _phase_state_path(args, primary_data):
    """The REQ worktree's copy: ``--phase-state``, else the one ``repos[<primary>].worktree``
    in the primary-path copy names, else the primary-path copy itself."""
    if getattr(args, "phase_state", None):
        return args.phase_state
    _, rel, _, _ = _layout(args.state)
    _, entry = _primary(primary_data)
    worktree = entry.get("worktree")
    if isinstance(worktree, str) and worktree:
        candidate = os.path.join(worktree, rel, STATE_NAME)
        if os.path.isfile(candidate):
            return candidate
    return args.state


def _req_worktree(args, phase_data, phase_path):
    """The REQ worktree: ``--worktree``, else ``repos[<primary>].worktree`` in the
    phase-state copy, else the checkout that copy lives in."""
    if getattr(args, "worktree", None):
        return args.worktree
    _, entry = _primary(phase_data)
    worktree = entry.get("worktree")
    if isinstance(worktree, str) and os.path.isdir(worktree):
        return worktree
    return _layout(phase_path)[0]


def _same_file(a, b):
    return os.path.realpath(a) == os.path.realpath(b)


def _read_optional(path):
    return RO.read_state(path, missing_ok=True) or {}


def _spec_at_head(worktree, rel):
    """``requirement.md``'s bytes at the worktree's ``HEAD``."""
    proc = _git(worktree, "cat-file", "blob", "HEAD:" + rel + "/" + SPEC_NAME, check=False, binary=True)
    if proc.returncode != 0:
        raise UsageError("%s/%s has no blob at HEAD in %s: commit it first" % (rel, SPEC_NAME, worktree))
    return proc.stdout


# --- preflight ---------------------------------------------------------------

def _truthy(value):
    return value is not None and value.strip().lower() not in ("", "0", "false", "no", "off")


def _frontmatter_status(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"^status:\s*(.*?)\s*$", line)
        if match:
            return match.group(1).strip("'\"").strip().lower()
    return None


def _timestamps(data, path):
    moments = []
    history = data.get("phaseHistory")
    for item in history if isinstance(history, list) else []:
        if isinstance(item, dict):
            moments.append(RO._parse_iso(item.get("completedAt")))
    moments.append(RO._parse_iso(data.get("startedAt")))
    try:
        moments.append(datetime.datetime.fromtimestamp(os.stat(path).st_mtime, datetime.timezone.utc))
    except OSError:
        pass
    return [m for m in moments if m is not None]


def _has_phase_keys(data):
    return "currentPhase" in data or "completedPhases" in data


def _phase_past_one(data):
    done = data.get("completedPhases")
    done = done if isinstance(done, list) else []
    current = data.get("currentPhase")
    past = sorted({p for p in done if _is_int(p) and p > 1})
    return past, (current if _is_int(current) and current > 2 else None)


def preflight(req, repo, caller="interactive", workflow="no", agent="no", environ=None, now=None):
    """``(problems, info)``: every refusal of BR-1, BR-7 and BR-22, and on a pass
    ``{mode, run, spec, state}``."""
    environ = os.environ if environ is None else environ
    now = now or _now()
    if not isinstance(req, str) or not REQ_RE.fullmatch(req):
        # Before any path is built from it (LESSON-008).
        return ["the REQ id %s does not match ^REQ-[0-9]{3,6}$" % _shown(req, 40)], None
    problems = []
    if environ.get("ADLC_EXEC_RUN") is not None:
        problems.append("ADLC_EXEC_RUN is set: the exec engine runs this session, and a bake-off is "
                        "interactive only (BR-7)")
    if _truthy(environ.get("CI")):
        problems.append("CI is set to a true value: a bake-off is interactive only (BR-7)")
    if caller != "interactive":
        problems.append("the caller is %s, not interactive: a bake-off cannot be started under "
                        "/sprint or by another non-interactive caller (BR-7)" % caller)
    if workflow != "yes" and agent != "yes":
        problems.append("this harness can dispatch no subagent (neither the Workflow tool nor the "
                        "Agent tool): teams are never run one after another in one context (BR-22)")
    if not os.path.isdir(repo):
        raise UsageError("--repo is not a directory: %s" % repo)
    document, config_problems = read_config(os.path.join(repo, ".adlc", "config.yml"))
    problems += config_problems
    if document is not None:
        problems += config_repos(document)
    specs = os.path.join(repo, ".adlc", "specs")
    try:
        names = sorted(n for n in os.listdir(specs) if (n == req or n.startswith(req + "-"))
                       and os.path.isdir(os.path.join(specs, n)))
    except OSError:
        names = []
    if len(names) != 1:
        problems.append("%s spec directory for %s under %s" % (
            "no" if not names else "more than one", req, specs))
        return problems, None
    spec_dir = os.path.join(specs, names[0])
    rel = ".adlc/specs/" + names[0]
    try:
        with open(os.path.join(spec_dir, SPEC_NAME), encoding="utf-8") as handle:
            status = _frontmatter_status(handle.read())
    except (OSError, UnicodeDecodeError):
        problems.append("%s/%s is not readable" % (rel, SPEC_NAME))
        status = None
    if status == "complete":
        problems.append("%s's spec status is complete: there is nothing to build" % req)
    primary_path = os.path.join(spec_dir, STATE_NAME)
    copies = []
    record = None
    try:
        primary = RO.read_state(primary_path, missing_ok=True)
    except RO.RunOutcomeError as exc:
        problems.append("the state file is not readable (%s): fix it first" % _cut(str(exc), 120))
        primary = None
    if primary is not None:
        copies.append((primary_path, primary))
        try:
            record = _record(primary)
        except UsageError as exc:
            problems.append(str(exc))
        _, entry = _primary(primary)
        worktree = entry.get("worktree")
        if isinstance(worktree, str) and worktree:
            other = os.path.join(worktree, rel, STATE_NAME)
            if os.path.isfile(other) and not _same_file(other, primary_path):
                try:
                    copies.append((other, RO.read_state(other)))
                except RO.RunOutcomeError as exc:
                    problems.append("the worktree's state file is not readable (%s)" % _cut(str(exc), 120))
    held = record is not None and record["status"] in MARK_STATUSES
    for path, data in copies:
        exec_record = data.get("exec")
        if isinstance(exec_record, dict) and data.get("status") not in EXEC_TERMINAL:
            problems.append("%s is in flight under the /sprint exec engine (status %s)" % (
                req, _shown(data.get("status"), 30)))
        if record is None and _has_phase_keys(data) and data.get("completed") is not True:
            moments = _timestamps(data, path)
            if moments:
                age = (now - max(moments)).total_seconds()
                if age < IN_FLIGHT_SECONDS:
                    problems.append("%s may be in flight under /proceed or /sprint: its state moved %d "
                                    "minutes ago, inside the %d-minute window (ADR-11); wait or finish "
                                    "that run" % (req, max(int(age // 60), 0), IN_FLIGHT_SECONDS // 60))
        past, current = _phase_past_one(data)
        if not held and (past or current is not None):
            what = []
            if past:
                what.append("completedPhases holds %s" % ", ".join(str(p) for p in past))
            if current is not None:
                what.append("currentPhase is %d" % current)
            problems.append("%s has single-design work past Phase 1 (%s): a bake-off would start from "
                            "a head that already holds one design (BR-1)" % (req, "; ".join(what)))
    if not held:
        dirs = [spec_dir]
        _, entry = _primary(primary or {})
        worktree = entry.get("worktree")
        if isinstance(worktree, str) and worktree:
            other = os.path.join(worktree, rel)
            if os.path.isdir(other) and not _same_file(other, spec_dir):
                dirs.append(other)
        for directory in dirs:
            for name in ("architecture.md", "tasks"):
                if os.path.exists(os.path.join(directory, name)):
                    problems.append("%s holds %s: single-design work has begun (BR-1)" % (directory, name))
    if problems:
        return problems, None
    run = "fresh"
    if record is not None and record["status"] == "in-progress":
        run = "resume"
    elif record is not None and record["status"] == "stopped":
        run = "new-run"
    return [], {"mode": "workflow" if workflow == "yes" else "agent", "run": run,
                "spec": spec_dir, "state": primary_path}


def _parse_now(value):
    if value is None:
        return None
    moment = RO._parse_iso(value)
    if moment is None:
        raise UsageError("--now is not an ISO-8601 time")
    return moment


def cmd_preflight(args):
    problems, info = preflight(args.req, args.repo, args.caller, args.workflow, args.agent,
                               now=_parse_now(args.now))
    if problems:
        for problem in problems:
            _out("innovate refused: %s" % problem)
        return EXIT_FAIL
    for key in ("mode", "run", "spec", "state"):
        _out("%s: %s" % (key, info[key]))
    return EXIT_OK


# --- brief, roster -----------------------------------------------------------

def _config_teams_checked(path):
    document, problems = read_config(path)
    if problems:
        return None, problems
    return config_teams(document)


def cmd_brief(args):
    try:
        with open(args.spec, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise UsageError("cannot read --spec %s: %s" % (args.spec, exc)) from exc
    problems = []
    configured = None
    if args.config:
        configured, config_problems = _config_teams_checked(args.config)
        problems += config_problems
    brief, brief_problems = parse_brief(text)
    problems += brief_problems
    if problems:
        for problem in problems:
            _out("innovate brief refused: %s" % problem)
        return EXIT_FAIL
    names = [s["name"] for s in brief["stances"]]
    _out("brief: complete")
    _out("teams: %d" % len(names))
    _out("stances: %s" % ",".join(names))
    if configured is not None and configured != len(names):
        _out("note: innovate.teams is %d; it sized the draft, and the confirmed brief's %d stances "
             "set the team count" % (configured, len(names)))
    return EXIT_OK


def cmd_roster(args):
    teams, problems = _config_teams_checked(_config_path(args.config, args.repo))
    if problems:
        for problem in problems:
            _out("innovate roster refused: %s" % problem)
        return EXIT_FAIL
    stances = roster_for(teams)
    _out("teams: %d" % teams)
    _out("stances: %s" % ",".join(name for name, _ in stances))
    for name, directive in stances:
        _out("%s: %s" % (name, directive))
    return EXIT_OK


# --- the halt record ---------------------------------------------------------

def _unfinished(record):
    entries = record.get("entries") or {}
    return [s for s in _stance_names(record) if s in entries and not entries[s].get("finishedAt")]


def _stance_names(record):
    names = [s["name"] for s in record.get("stances") or []]
    names += [s for s in (record.get("entries") or {}) if s not in names]
    return names


def check_answer(record, key, value):
    """``(normalised value, None)`` or ``(None, problem)`` for an answer to ``key``."""
    grammar = ANSWERS[key]
    if not isinstance(value, str):
        return None, "the answer is not text"
    if isinstance(grammar, tuple):
        word = value.strip().lower()
        if word not in grammar:
            return None, "the %s halt takes %s, not %s" % (key, " | ".join(grammar), _shown(value, 40))
        return word, None
    if key == "phase1-questions":
        text = _cut(value, _sibling("spec_attack").PROSE_LIMIT, newlines=True)
        if not text:
            return None, "the phase1-questions halt takes the operator's answers as text, and this is empty"
        return text, None
    if key == "unfinished-teams":
        want = _unfinished(record)
        if not want:
            return None, "no team is unfinished: there is nothing to answer"
        chosen = {}
        for part in value.split(","):
            stance, sep, choice = part.strip().partition("=")
            stance, choice = stance.strip(), choice.strip().lower()
            if not sep or not stance_ok(stance) or choice not in UNFINISHED_CHOICES:
                return None, "each part is <stance>=redispatch|abandon, not %s" % _shown(part.strip(), 40)
            if stance in chosen:
                return None, "%s is answered twice" % stance
            chosen[stance] = choice
        if set(chosen) != set(want):
            return None, "the answer must cover exactly the unfinished stances: %s" % ", ".join(want)
        return ",".join("%s=%s" % (s, chosen[s]) for s in want), None
    # pick
    word = value.strip()
    if word.lower() == "none":
        return "none", None
    entries = record.get("entries") or {}
    if not stance_ok(word) or (entries.get(word) or {}).get("state") != "surviving":
        survivors = [s for s in _stance_names(record) if (entries.get(s) or {}).get("state") == "surviving"]
        return None, "the pick halt takes a surviving stance (%s) or none, not %s" % (
            ", ".join(survivors) or "none survive", _shown(value, 40))
    return word, None


def cmd_begin(args):
    if not REQ_RE.fullmatch(args.req or ""):
        raise UsageError("--req %s does not match ^REQ-[0-9]{3,6}$" % _shown(args.req, 40))
    _, _, req, _ = _layout(args.state)
    if req != args.req:
        raise UsageError("--state is %s's state file, not %s's" % (req, args.req))
    result = {}

    def mutate(data):
        _req_of(data, args.state)
        record = _record(data)
        if record is None:
            data.setdefault("req", req)
            data[KEY] = _new_record()
            result["what"] = "begun"
        elif record["status"] in ("released", "shipped") or (
                record["status"] == "stopped" and record["stage"] != "brief"):
            # A new run's drafting. A stopped run keeps its mark until start (BR-3).
            if record["status"] != "stopped":
                record["status"] = "drafting"
            record.update(stage="brief", pending=None, halts={})
            result["what"] = "begun"
        else:
            raise _Unchanged(record)
        result["record"] = data[KEY]

    path = os.path.abspath(args.state)
    if not os.path.exists(path):
        # The primary-path copy is created by the first writer; before Phase 0 that
        # is this record (ADR-2).
        RO.write_state(path, {})
    try:
        _update(path, mutate)
    except _Unchanged as unchanged:
        result["record"] = unchanged.payload
        result["what"] = "already recorded"
    record = result["record"]
    _out("innovate: %s (%s, stage %s)" % (result["what"], record["status"], record["stage"]))
    return EXIT_OK


def cmd_halt(args):
    question = _cut(args.question, QUESTION_LIMIT, newlines=True)
    if not question:
        raise UsageError("--question is empty")
    result = {}

    def mutate(data):
        record = _need(data, "drafting", "in-progress", "stopped")
        if args.key != "brief" and record["status"] != "in-progress":
            raise UsageError("the %s halt is asked only while the run is in-progress (it is %s)"
                             % (args.key, record["status"]))
        pending = record.get("pending")
        if pending == args.key:
            raise _Unchanged(record)
        if pending is not None:
            raise UsageError("the %s halt is pending: answer it with answer --key %s first" % (pending, pending))
        record.setdefault("halts", {})[args.key] = {"question": question, "at": RO._iso_now()}
        record["pending"] = args.key
        result["record"] = record

    try:
        _update(args.state, mutate)
    except _Unchanged as unchanged:
        result["record"] = unchanged.payload
    record = result["record"]
    _out("halt: %s" % args.key)
    _out("question: %s" % record["halts"][args.key]["question"])
    return EXIT_OK


def cmd_answer(args):
    result = {}

    def mutate(data):
        record = _need(data)
        pending = record.get("pending")
        if pending != args.key:
            # LESSON-959: an answer is applied only to the halt that asked.
            raise UsageError("the answer is keyed %s, but %s: nothing is applied" % (
                args.key, "the %s halt is pending; answer it with answer --key %s" % (pending, pending)
                if pending else "no halt is pending"))
        value, problem = check_answer(record, args.key, args.value)
        if problem:
            raise _Refused([problem])
        if args.key == "cost" and value == "go":
            cost = record.get("cost")
            if not isinstance(cost, dict):
                raise UsageError("no cost estimate is recorded: run cost before the cost halt")
            cost["confirmedAt"] = RO._iso_now()
            if record["stage"] == "cost":
                record["stage"] = "gate"
        if args.key == "gate-refused" and value == "retry":
            gate = record.get("gate")
            if not isinstance(gate, dict):
                raise UsageError("no gate is recorded: there is nothing to retry")
            gate["round"] = (RO.as_int(gate.get("round")) or 1) + 1
        halt = record.setdefault("halts", {}).setdefault(args.key, {"question": "", "at": RO._iso_now()})
        halt["answer"] = value
        halt["answeredAt"] = RO._iso_now()
        record["pending"] = None
        result["value"] = value
        result["record"] = record

    try:
        _update(args.state, mutate)
    except _Refused as refused:
        for reason in refused.reasons:
            _out("innovate answer refused: %s" % reason)
        return EXIT_FAIL
    _out("answered: %s = %s" % (args.key, result["value"]))
    if args.key == "gate-refused" and result["value"] == "retry":
        _out("gate round: %d" % result["record"]["gate"]["round"])
    return EXIT_OK


def cmd_resume(args):
    record = _need(RO.read_state(args.state))
    _out("run: r%d" % record["run"] if record["run"] else "run: -")
    _out("status: %s" % record["status"])
    _out("stage: %s" % record["stage"])
    pending = record.get("pending")
    if pending:
        halt = (record.get("halts") or {}).get(pending) or {}
        _out("pending: %s" % pending)
        _out("question: %s" % (_cut(halt.get("question"), QUESTION_LIMIT, newlines=True) or "(none recorded)"))
        _out("answer with: answer --key %s --value <%s>" % (pending, " | ".join(ANSWERS[pending])
                                                            if isinstance(ANSWERS[pending], tuple)
                                                            else ANSWERS[pending]))
    else:
        _out("pending: none")
    return EXIT_OK


# --- start, the Phase-1 plan, rewind and done --------------------------------

def _slug_from(branch, req, dir_slug=None):
    """The slug of the REQ branch ``feat/<REQ>-<slug>``, else the spec directory's."""
    prefix = "feat/%s-" % req
    if isinstance(branch, str) and branch.startswith(prefix) and SLUG_RE.fullmatch(branch[len(prefix):]):
        return branch[len(prefix):]
    return dir_slug if SLUG_RE.fullmatch(dir_slug or "") else None


def _archive(record):
    entries = {}
    for stance, entry in (record.get("entries") or {}).items():
        kept = {"state": entry.get("state")}
        if entry.get("eliminationReason") in ELIMINATION_REASONS:
            kept["reason"] = entry["eliminationReason"]
        entries[stance] = kept
    outcome = record.get("outcome") if record.get("outcome") in ("stopped", "released", "shipped") \
        else record["status"]
    return {"run": record["run"], "outcome": outcome, "entries": entries, "at": RO._iso_now()}


def cmd_start(args):
    result = {}
    phase_data = None

    def mutate(data):
        nonlocal phase_data
        req = _req_of(data, args.state)
        record = _need(data)
        if record["status"] == "in-progress":
            raise _Unchanged(record)
        if record.get("pending"):
            raise UsageError("the %s halt is pending: answer it first" % record["pending"])
        if record["run"]:
            # A previous run (stopped, released or shipped): its entries go to history,
            # and nothing of it but the Phase-1 fingerprint carries into this one.
            record.setdefault("history", []).append(_archive(record))
            for key in ("entries", "gate", "cost", "scorecard", "pick", "ship", "outcome", "stopReason",
                        "stoppedAt", "releasedAt"):
                record.pop(key, None)
        phase_path = _phase_state_path(args, data)
        phase_data = data if _same_file(phase_path, args.state) else _read_optional(phase_path)
        _, entry = _primary(phase_data)
        branch = entry.get("branch") or phase_data.get("branch")
        if isinstance(branch, str) and branch:
            record["reqBranch"] = branch
        slug = _slug_from(branch, req, _layout(args.state)[3])
        if slug and not record.get("slug"):
            record["slug"] = slug
        record["status"] = "in-progress"
        record["stage"] = "setup"
        record["run"] = record["run"] + 1
        record["startedAt"] = RO._iso_now()
        result["record"] = record

    try:
        _update(args.state, mutate)
    except _Unchanged as unchanged:
        record = unchanged.payload
        _out("innovate: r%d is already in progress (stage %s)" % (record["run"], record["stage"]))
        return EXIT_OK
    _out("innovate: r%d started (stage setup)" % result["record"]["run"])
    return EXIT_OK


def _phase1_head(args, primary):
    phase_path = _phase_state_path(args, primary)
    phase_data = primary if _same_file(phase_path, args.state) else _read_optional(phase_path)
    worktree = _req_worktree(args, phase_data, phase_path)
    _, rel, _, _ = _layout(args.state)
    return worktree, rel


def cmd_phase1_plan(args):
    primary = RO.read_state(args.state)
    record = _need(primary)
    worktree, rel = _phase1_head(args, primary)
    sha = _sha256(_spec_at_head(worktree, rel))
    recorded = (record.get("phase1") or {}).get("specSha")
    if recorded == sha:
        _out("reuse")
        _err("innovate: %s/%s at the REQ head is the spec Phase 1 last passed: reuse it" % (rel, SPEC_NAME))
    else:
        _out("rerun")
        _err("innovate: %s" % ("no Phase 1 is recorded" if not recorded else
                               "the spec or the brief changed since Phase 1 last passed"))
    return EXIT_OK


def cmd_rewind(args):
    primary = RO.read_state(args.state)
    record = _need(primary)
    if record["status"] != "in-progress":
        raise UsageError("a rewind is written only while the run is in-progress (it is %s)" % record["status"])
    phase_path = _phase_state_path(args, primary)
    same = _same_file(phase_path, args.state)
    at = RO._iso_now()
    result = {}

    def rewind_phases(data):
        history = data.get("phaseHistory")
        if not isinstance(history, list):
            history = []
        history.append({"event": "innovate-rewind", "run": result["run"], "reason": args.reason, "at": at})
        data["phaseHistory"] = history
        data["completedPhases"] = [0]
        data["currentPhase"] = 1

    def mutate(data):
        record = _need(data, "in-progress")
        if record.get("pending"):
            raise UsageError("the %s halt is pending: answer it first" % record["pending"])
        result["run"] = record["run"]
        entry = {"run": record["run"], "reason": args.reason, "at": at}
        if "specAttack" in data:
            entry["specAttack"] = data.pop("specAttack")
        attempts = data.get("validateAttempts")
        if isinstance(attempts, dict) and "phase1" in attempts:
            entry["validatePhase1"] = attempts.pop("phase1")
        record.setdefault("rewinds", []).append(entry)
        record.pop("phase1", None)
        record["stage"] = "phase1"
        if same:
            rewind_phases(data)

    _update(args.state, mutate)
    if not same:
        _update(phase_path, rewind_phases)
    _out("innovate: Phase 1 rewound for r%d (%s): completedPhases [0], currentPhase 1" % (result["run"], args.reason))
    return EXIT_OK


def _spec_attack_problems(data):
    SA = _sibling("spec_attack")
    attack = data.get(SA.KEY)
    if not isinstance(attack, dict):
        return ["no spec attack is recorded: Phase 1 ends on the adversary's attack (REQ-740)"]
    if attack.get("status") == "ran":
        if attack.get("stage") != "done":
            return ["the spec attack is at stage %s, not done" % _shown(attack.get("stage"), 20)]
        return []
    if attack.get("status") == "skipped" and attack.get("skipReason") == "disabled-by-config":
        return []
    reason = attack.get("skipReason") if attack.get("skipReason") in SA.SKIP_REASONS else "unknown"
    if reason == "lite-lane":
        return ["the spec attack is recorded skipped / lite-lane: a bake-off runs the full lane, so "
                "Phase 1 must run the attack (BR-9)"]
    return ["the spec attack is recorded skipped (%s): Phase 1 must run it (BR-9)" % reason]


def cmd_phase1_done(args):
    primary = RO.read_state(args.state)
    record = _need(primary, "in-progress")
    if record["stage"] not in ("setup", "phase1", "cost"):
        raise UsageError("Phase 1 is done already (stage %s)" % record["stage"])
    phase_path = _phase_state_path(args, primary)
    phase_data = primary if _same_file(phase_path, args.state) else RO.read_state(phase_path)
    _, rel, req, _ = _layout(args.state)
    root = os.path.realpath(args.worktree)
    if os.path.realpath(args.spec) != os.path.join(root, rel, SPEC_NAME):
        raise UsageError("--spec is not %s/%s inside --worktree" % (rel, SPEC_NAME))
    problems = []
    done = phase_data.get("completedPhases")
    if done != [0, 1] or phase_data.get("currentPhase") != 2:
        problems.append("the REQ state has completedPhases %s and currentPhase %s, not [0, 1] and 2"
                        % (_shown(json.dumps(done), 40), _shown(json.dumps(phase_data.get("currentPhase")), 10)))
    history = phase_data.get("phaseHistory")
    for item in history if isinstance(history, list) else []:
        if isinstance(item, dict) and "skipped" in item:
            problems.append("phaseHistory records phase %s as skipped: a bake-off runs every phase on the "
                            "full lane (BR-9)" % _shown(item.get("phase"), 10))
    problems += _spec_attack_problems(primary if "specAttack" in primary else phase_data)
    try:
        with open(args.spec, "rb") as handle:
            disk = handle.read()
    except OSError as exc:
        raise UsageError("cannot read --spec %s: %s" % (args.spec, exc)) from exc
    head_bytes = _spec_at_head(args.worktree, rel)
    if disk != head_bytes:
        raise UsageError("%s/%s differs from HEAD: commit it first (the fingerprint is the committed spec)"
                         % (rel, SPEC_NAME))
    brief, brief_problems = parse_brief(head_bytes.decode("utf-8", "replace"))
    problems += brief_problems
    if problems:
        for problem in problems:
            _out("innovate phase1-done refused: %s" % problem)
        return EXIT_FAIL
    head = _rev(args.worktree, "HEAD")
    branch = _current_branch(args.worktree)
    stances = [{"name": s["name"], "directive": _cut(s["directive"], 1500)} for s in brief["stances"]]
    section = "\n".join(brief_section(head_bytes.decode("utf-8", "replace")) or [])
    result = {}

    def mutate(data):
        record = _need(data, "in-progress")
        new = {"specSha": _sha256(head_bytes), "stancesSha": stances_sha(stances), "head": head,
               "at": RO._iso_now()}
        old = record.get("phase1") or {}
        if old.get("stancesSha") != new["stancesSha"]:
            record.pop("cost", None)
        record["phase1"] = new
        record["stances"] = stances
        record["briefSha"] = _sha256(section)
        slug = _slug_from(branch, req, _layout(args.state)[3])
        if branch:
            record["reqBranch"] = branch
        if slug:
            record["slug"] = slug
        record["stage"] = "cost"
        result["phase1"] = new

    _update(args.state, mutate)
    _out("phase1: specSha %s, stancesSha %s, head %s" % (result["phase1"]["specSha"][:12],
                                                         result["phase1"]["stancesSha"][:12], head))
    _out("stances: %s" % ",".join(s["name"] for s in stances))
    return EXIT_OK


def cost_estimate(teams):
    """``(low, high)`` agent runs (BR-7): each team is one agent, the tester runs one
    to three times a round, each survivor is attacked once, and one comparator."""
    return teams + 1 + 0 + 1, teams + 3 + teams + 1


def cmd_cost(args):
    result = {}

    def mutate(data):
        record = _need(data, "in-progress")
        if record["stage"] not in ("cost", "gate"):
            raise UsageError("the cost is estimated after Phase 1 (stage %s)" % record["stage"])
        teams = len(record.get("stances") or [])
        if not MIN_TEAMS <= teams <= MAX_TEAMS:
            raise UsageError("no confirmed stances are recorded: run phase1-done first")
        low, high = cost_estimate(teams)
        cost = record.get("cost") if isinstance(record.get("cost"), dict) else {}
        if (cost.get("teams"), cost.get("low"), cost.get("high")) != (teams, low, high):
            cost = {"teams": teams, "low": low, "high": high}
        record["cost"] = cost
        result["cost"] = cost
        result["stances"] = [s["name"] for s in record["stances"]]

    _update(args.state, mutate)
    cost = result["cost"]
    _out("stances: %s" % ",".join(result["stances"]))
    _out("teams: %d" % cost["teams"])
    _out("cost: %d to %d agent runs (%d teams, each running Phases 2 to 4; the tester 1 to 3 times "
         "a round; one attack per surviving entry, 0 to %d; one comparator)" % (
             cost["low"], cost["high"], cost["teams"], cost["teams"]))
    return EXIT_OK


# --- the gate and the teams --------------------------------------------------

def _names_for(record, req, stance):
    slug = record.get("slug")
    if not SLUG_RE.fullmatch(slug or ""):
        raise UsageError("no REQ branch slug is recorded: run phase1-done first")
    return branch_name(req, slug, record["run"], stance)


def _worktree_on(path, branch):
    """True when ``path`` is a checkout of ``branch``; False when it does not exist.
    A checkout of another branch is a usage error, never reused."""
    if not os.path.exists(path):
        return False
    current = _current_branch(path) if os.path.isdir(path) else None
    if current != branch:
        raise UsageError("%s exists and is not a worktree on %s" % (path, branch))
    return True


def _add_worktree(repo, path, branch, start):
    """Create ``path`` on ``branch`` from ``start``, or on the existing ``branch``."""
    _check_branch_name(repo, branch)
    if _worktree_on(path, branch):
        return "kept"
    if _rev(repo, "refs/heads/" + branch):
        _git(repo, "worktree", "add", "--quiet", path, branch)
        return "added"
    _git(repo, "worktree", "add", "--quiet", "-b", branch, path, start)
    return "created"


def _pushed(repo, branch):
    """True when ``origin`` has ``branch``. No ``origin`` is False; a remote that
    cannot be read is a refusal, never a guess."""
    if _git(repo, "config", "--get", "remote.origin.url", check=False).returncode != 0:
        return False
    proc = _git(repo, "ls-remote", "--heads", "origin", "refs/heads/" + branch, check=False)
    if proc.returncode != 0:
        raise UsageError("cannot read origin to tell whether %s is pushed" % branch)
    return bool(proc.stdout.strip())


def cmd_prepare_gate(args):
    primary = RO.read_state(args.state)
    record = _need(primary, "in-progress")
    repo, rel, req, _ = _layout(args.state)
    if record.get("pending"):
        raise UsageError("the %s halt is pending: answer it first" % record["pending"])
    if not isinstance(record.get("phase1"), dict):
        raise UsageError("Phase 1 is not recorded: run phase1-done first")
    if not (record.get("cost") or {}).get("confirmedAt"):
        raise UsageError("the cost is not confirmed: ask the cost halt first (BR-7)")
    if record["stage"] not in ("cost", "gate"):
        raise UsageError("the gate is cut before the teams (stage %s)" % record["stage"])
    phase_path = _phase_state_path(args, primary)
    phase_data = primary if _same_file(phase_path, args.state) else _read_optional(phase_path)
    req_worktree = _req_worktree(args, phase_data, phase_path)
    branch = _names_for(record, req, "gate")
    path = worktree_path(repo, req, record["run"], "gate")
    gate = record.get("gate") if isinstance(record.get("gate"), dict) else None
    if gate is not None and (gate.get("branch") != branch or gate.get("worktree") != path):
        raise UsageError("the recorded gate is not this run's (%s): it is never reused or removed"
                         % _shown(gate.get("branch"), 80))
    if args.recut:
        if gate is None:
            raise UsageError("no gate is recorded: there is nothing to recut")
        _check_branch_name(repo, branch)
        if _pushed(repo, branch):
            raise UsageError("%s is on origin: a pushed gate is never recut" % branch)
        if os.path.exists(path):
            _git(repo, "worktree", "remove", "--force", path)
        if _rev(repo, "refs/heads/" + branch):
            _git(repo, "branch", "-D", branch)
    elif gate is not None:
        # A resume: the gate and its base stand, and a removed worktree is added back.
        _out("gate: %s (%s)" % (branch, "kept" if _add_worktree(repo, path, branch, gate["base"]) == "kept"
                                else "worktree added back"))
        _out("worktree: %s" % path)
        _out("base: %s" % gate.get("base"))
        return EXIT_OK
    reqbranch = record.get("reqBranch")
    if reqbranch and _current_branch(req_worktree) != reqbranch:
        raise UsageError("the REQ worktree %s is not on %s" % (req_worktree, reqbranch))
    base = _rev(req_worktree, "HEAD")
    if base is None:
        raise UsageError("the REQ worktree %s has no HEAD commit" % req_worktree)
    what = _add_worktree(repo, path, branch, base)
    if what != "created" and _rev(path, "HEAD") != base:
        raise UsageError("%s exists and is not at the REQ head %s" % (branch, base))
    result = {}

    def mutate(data):
        record = _need(data, "in-progress")
        old = record.get("gate") if isinstance(record.get("gate"), dict) else {}
        round_ = RO.as_int(old.get("round")) or 1
        if args.recut:
            round_ += 1
        record["gate"] = {"branch": branch, "worktree": path, "base": base, "round": round_,
                          "attempts": old.get("attempts") if isinstance(old.get("attempts"), list) else []}
        record["stage"] = "gate"
        result["gate"] = record["gate"]

    _update(args.state, mutate)
    _out("gate: %s (%s)" % (branch, "recut, round %d" % result["gate"]["round"] if args.recut else what))
    _out("worktree: %s" % path)
    _out("base: %s" % base)
    return EXIT_OK


def _merged_req_state(primary, phase_data):
    """The REQ's state after Phase 1 as one view: phase keys from the worktree copy,
    the primary-owned keys from the primary-path copy (ADR-2)."""
    view = dict(phase_data)
    for key in ("harness", "validateAttempts", "specAttack", "lessons"):
        if key in primary:
            view[key] = primary[key]
    return view


def seed_state(req_state, req, run, stance, entry_branch, team_worktree, gate_commit, now=None):
    """A team's ``pipeline-state.json`` (ADR-4): exactly the :data:`SEED_KEYS` the
    REQ's state supports, with no ``prNumber``, ``prUrl``, ``prCreatedAt`` or ``innovate``."""
    rid, entry = _primary(req_state)
    rid = rid or "primary"
    integration = req_state.get("integrationBranch") or entry.get("integrationBranch")
    if not isinstance(integration, str) or not integration:
        raise UsageError("the REQ state has no integrationBranch")
    at = _iso(now)
    history = req_state.get("phaseHistory")
    history = [dict(h) for h in history if isinstance(h, dict)] if isinstance(history, list) else []
    history.append({"event": "innovate-seeded", "run": run, "stance": stance, "gateCommit": gate_commit,
                    "at": at})
    seed = {
        "req": req,
        "integrationBranch": integration,
        "branch": entry_branch,
        "startedAt": at,
        "completed": False,
        "currentPhase": 2,
        "completedPhases": [0, 1],
        "phaseHistory": history,
        "repos": {rid: {"primary": True, "touched": True, "path": team_worktree, "worktree": team_worktree,
                        "branch": entry_branch, "integrationBranch": integration, "merged": False}},
        "mergeOrder": [rid],
        "phase4": {"currentTask": None, "completedTasks": [], "failedTasks": []},
    }
    for key in SEED_OPTIONAL:
        if key not in req_state:
            continue
        value = req_state[key]
        if key == "lessons":
            if not (isinstance(value, dict) and "step0" in value):
                continue
            value = {"step0": value["step0"]}
        seed[key] = json.loads(json.dumps(value))
    return {k: seed[k] for k in SEED_KEYS if k in seed}


def cmd_prepare_teams(args):
    primary = RO.read_state(args.state)
    record = _need(primary, "in-progress")
    repo, rel, req, _ = _layout(args.state)
    gate = record.get("gate") if isinstance(record.get("gate"), dict) else {}
    commit = gate.get("commit")
    if not (isinstance(commit, str) and _SHA_RE.fullmatch(commit)):
        _out("innovate prepare-teams refused: no gate commit is recorded, so no team is cut: the gate is "
             "built first, and a refused gate dispatches no team (BR-10, AC-22)")
        return EXIT_FAIL
    if record.get("pending"):
        raise UsageError("the %s halt is pending: answer it first" % record["pending"])
    if record["stage"] not in ("gate", "teams"):
        raise UsageError("the teams are cut after the gate (stage %s)" % record["stage"])
    if _rev(repo, commit) != commit:
        raise UsageError("the gate commit %s is not in %s" % (commit, repo))
    stances = [s["name"] for s in record.get("stances") or []]
    if not MIN_TEAMS <= len(stances) <= MAX_TEAMS:
        raise UsageError("no confirmed stances are recorded")
    phase_path = _phase_state_path(args, primary)
    phase_data = primary if _same_file(phase_path, args.state) else RO.read_state(phase_path)
    req_state = _merged_req_state(primary, phase_data)
    made = {}
    for stance in stances:
        branch = _names_for(record, req, stance)
        path = worktree_path(repo, req, record["run"], stance)
        what = _add_worktree(repo, path, branch, commit)
        state_path = os.path.join(path, rel, STATE_NAME)
        if not os.path.isdir(os.path.dirname(state_path)):
            raise UsageError("%s has no %s: the gate commit does not carry the spec" % (path, rel))
        if not os.path.exists(state_path):
            RO.write_state(state_path, seed_state(req_state, req, record["run"], stance, branch, path, commit))
            what += ", seeded"
        made[stance] = {"branch": branch, "worktree": path, "statePath": state_path, "what": what}

    def mutate(data):
        record = _need(data, "in-progress")
        entries = record.setdefault("entries", {})
        for stance in stances:
            if stance not in entries:
                info = made[stance]
                entries[stance] = {"branch": info["branch"], "worktree": info["worktree"],
                                   "statePath": info["statePath"], "state": "building"}
        record["stage"] = "teams"

    _update(args.state, mutate)
    for stance in stances:
        _out("team %s: %s (%s)" % (stance, made[stance]["branch"], made[stance]["what"]))
    return EXIT_OK


# --- prompts -----------------------------------------------------------------

def _manifest(repo, commit, rel):
    proc = _git(repo, "cat-file", "blob", "%s:%s/%s" % (commit, rel, MANIFEST_NAME), check=False)
    if proc.returncode != 0:
        return None
    try:
        value = json.loads(proc.stdout)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _gate_command(manifest, req, run, stance):
    acceptance = manifest.get("acceptance") if isinstance(manifest, dict) else None
    command = acceptance.get("command") if isinstance(acceptance, dict) else None
    if not (isinstance(command, list) and command and all(isinstance(a, str) for a in command)
            and sum("{junit}" in a for a in command) == 1):
        return None
    junit = os.path.join(tempfile.gettempdir(), "adlc-innovate-%s-r%d-%s" % (req, run, stance), "junit.xml")
    return shlex.join(a.replace("{junit}", junit) for a in command)


def render_prompt(record, req, rel, stance, manifest):
    """The one prompt for ``stance``'s team (ADR-9)."""
    entry = (record.get("entries") or {}).get(stance)
    directive = next((s["directive"] for s in record.get("stances") or [] if s["name"] == stance), None)
    if entry is None or directive is None:
        raise UsageError("no team %s is recorded: run prepare-teams first" % _shown(stance, 40))
    command = _gate_command(manifest, req, record["run"], stance)
    if command is None:
        raise UsageError("the gate manifest at gate.commit has no acceptance command with one {junit}")
    paths = (record.get("gate") or {}).get("paths")
    if not (isinstance(paths, list) and paths):
        paths = [p for p in manifest.get("paths") or [] if isinstance(p, str)] + [rel + "/" + MANIFEST_NAME]
    return TEAM_PROMPT.format(
        req=req, run=record["run"], agent_doc=TEAM_AGENT_DOC, stance=stance,
        worktree=entry["worktree"], branch=entry["branch"], state=entry["statePath"],
        spec=os.path.join(entry["worktree"], rel, SPEC_NAME),
        directive=_cut(directive, 1500), gate_paths="\n".join("- " + _cut(p, 300) for p in paths),
        gate_command=command)


def _prompts(args):
    data = RO.read_state(args.state)
    record = _need(data)
    repo, rel, req, _ = _layout(args.state)
    commit = (record.get("gate") or {}).get("commit")
    if not (isinstance(commit, str) and _SHA_RE.fullmatch(commit)):
        raise UsageError("no gate commit is recorded: the prompts name the gate's command")
    manifest = _manifest(repo, commit, rel)
    if manifest is None:
        raise UsageError("the gate manifest is not readable at %s" % commit)
    return record, req, rel, manifest


def cmd_team_prompt(args):
    record, req, rel, manifest = _prompts(args)
    sys.stdout.write(render_prompt(record, req, rel, args.stance, manifest))
    return EXIT_OK


#: What may follow a path or branch for it to count as named: ``/``, whitespace,
#: a quote (``"``, ``'`` or a backtick) or the end. ``ideal`` never matches inside
#: ``ideal-x``. ``checkIsolation`` in ``workflows/adlc-innovate.workflow.js`` mirrors
#: this rule as a second guard (ADR-9): a change here belongs there too (LESSON-712).
_BOUNDARY = "/\"'`"


def names_at_boundary(text, needle):
    """True when ``needle`` occurs in ``text`` followed by a boundary."""
    if not needle:
        return False
    start = text.find(needle)
    while start != -1:
        end = start + len(needle)
        if end == len(text) or text[end].isspace() or text[end] in _BOUNDARY:
            return True
        start = text.find(needle, start + 1)
    return False


def isolation_problems(teams):
    """``teams`` is ``[{stance, worktree, branch, prompt}]``: one problem for each
    prompt that names another team's worktree or branch (BR-11, AC-12)."""
    problems = []
    for team in teams:
        for other in teams:
            if other["stance"] == team["stance"]:
                continue
            for what in ("worktree", "branch"):
                if names_at_boundary(team["prompt"], other[what]):
                    problems.append("team %s's prompt names team %s's %s %s" % (
                        team["stance"], other["stance"], what, other[what]))
    return problems


def cmd_check_prompts(args):
    record, req, rel, manifest = _prompts(args)
    overrides = {}
    for item in args.prompt or []:
        stance, sep, path = item.partition("=")
        if not sep or not stance_ok(stance):
            raise UsageError("--prompt takes <stance>=<file>, not %s" % _shown(item, 60))
        try:
            with open(path, encoding="utf-8") as handle:
                overrides[stance] = handle.read()
        except (OSError, UnicodeDecodeError) as exc:
            raise UsageError("cannot read --prompt %s: %s" % (path, exc)) from exc
    teams = []
    for stance in _stance_names(record):
        entry = (record.get("entries") or {}).get(stance)
        if entry is None:
            raise UsageError("no team %s is recorded: run prepare-teams first" % stance)
        prompt = overrides.pop(stance, None)
        if prompt is None:
            prompt = render_prompt(record, req, rel, stance, manifest)
        teams.append({"stance": stance, "worktree": entry["worktree"], "branch": entry["branch"],
                      "prompt": prompt})
    if overrides:
        raise UsageError("--prompt names no recorded team: %s" % ", ".join(sorted(overrides)))
    problems = isolation_problems(teams)
    if problems:
        for problem in problems:
            _out("innovate isolation refused: %s" % problem)
        return EXIT_FAIL
    _out("prompts: %d isolated" % len(teams))
    return EXIT_OK


# --- team outcomes -----------------------------------------------------------

def cmd_teams_todo(args):
    record = _need(RO.read_state(args.state))
    todo = _unfinished(record)
    for stance in todo:
        _out(stance)
    if not todo:
        _err("innovate: %s" % ("every team has finished" if record.get("entries")
                               else "no team is recorded: run prepare-teams first"))
    return EXIT_OK


def cmd_team_done(args):
    primary = RO.read_state(args.state)
    record = _need(primary, "in-progress")
    repo = _layout(args.state)[0]
    entry = (record.get("entries") or {}).get(args.stance)
    if entry is None:
        raise UsageError("no team %s is recorded" % _shown(args.stance, 40))
    if args.reason is not None and args.outcome != "halted":
        raise UsageError("--reason goes with --outcome halted")
    gate_commit = (record.get("gate") or {}).get("commit")
    head = _rev(repo, "refs/heads/" + entry["branch"]) if _INNOVATE_BRANCH_RE.fullmatch(entry["branch"]) else None
    past = 0
    if head and gate_commit:
        count = _git(repo, "rev-list", "--count", "%s..%s" % (gate_commit, head), check=False)
        past = int(count.stdout.strip()) if count.returncode == 0 and count.stdout.strip().isdigit() else 0
    result = {}

    def mutate(data):
        record = _need(data, "in-progress")
        if record["stage"] not in ("teams", "mechanical"):
            raise UsageError("team outcomes are recorded while the teams run (stage %s)" % record["stage"])
        entry = record["entries"][args.stance]
        if entry.get("finishedAt"):
            raise _Unchanged(entry)
        if args.outcome == "halted":
            entry.update(state="eliminated", eliminationReason="build-failed",
                         haltReason=_cut(args.reason, REASON_LIMIT) or "no reason given")
        elif args.outcome in ("error", "abandoned") or not past:
            entry.update(state="eliminated", eliminationReason="no-output")
        if head:
            entry["head"] = head
        entry["finishedAt"] = RO._iso_now()
        if not _unfinished(record):
            record["stage"] = "mechanical"
        result["entry"] = entry

    try:
        _update(args.state, mutate)
    except _Unchanged as unchanged:
        result["entry"] = unchanged.payload
        _err("innovate: team %s has finished already; its outcome stands" % args.stance)
    entry = result["entry"]
    if entry["state"] == "eliminated":
        _out("team %s: eliminated (%s)%s" % (args.stance, entry["eliminationReason"],
                                             ": " + entry["haltReason"] if entry.get("haltReason") else ""))
    else:
        _out("team %s: built at %s" % (args.stance, entry.get("head")))
    return EXIT_OK


# --- the mark ----------------------------------------------------------------

def _ways_forward(req, status):
    if status == "in-progress":
        return "resume it with /innovate %s" % req
    return ("start the next run with /innovate %s, or clear the mark with /innovate %s --release, after "
            "which /proceed %s continues from Phase 2" % (req, req, req))


def cmd_guard(args):
    data = RO.read_state(args.state, missing_ok=True)
    if data is None:
        _out("innovate guard: no state file, no bake-off")
        return EXIT_OK
    try:
        record = _record(data)
    except UsageError:
        _out("innovate guard: the innovate record is not readable, so the REQ is held: repair the state "
             "by hand")
        return EXIT_FAIL
    _, _, req, _ = _layout(args.state)
    if record is None or record["status"] not in MARK_STATUSES:
        _out("innovate guard: not held (%s)" % (record["status"] if record else "no bake-off"))
        return EXIT_OK
    _out("innovate guard: %s is held by an innovate run, %s (r%d, stage %s), whatever its phase's age (BR-3): %s"
         % (req, record["status"], record["run"], record["stage"], _ways_forward(req, record["status"])))
    return EXIT_FAIL


def cmd_stop(args):
    result = {}

    def mutate(data):
        record = _need(data)
        if record["status"] == "stopped":
            raise _Unchanged(record)
        if record["status"] != "in-progress":
            raise UsageError("only an in-progress run is stopped (it is %s)" % record["status"])
        if record.get("pending"):
            raise UsageError("the %s halt is pending: answer it first" % record["pending"])
        record.update(status="stopped", outcome="stopped", stopReason=args.reason, stoppedAt=RO._iso_now())
        result["record"] = record

    try:
        _update(args.state, mutate)
    except _Unchanged as unchanged:
        result["record"] = unchanged.payload
    record = result["record"]
    _out("innovate: r%d stopped (%s); every branch is kept, and the REQ stays at Phase 1" % (
        record["run"], record.get("stopReason", args.reason)))
    return EXIT_OK


def cmd_release(args):
    result = {}

    def mutate(data):
        record = _need(data)
        if record["status"] == "released":
            raise _Unchanged(record)
        if record["status"] != "stopped":
            raise UsageError("only a stopped run is released (it is %s)" % record["status"])
        record.update(status="released", outcome="released", releasedAt=RO._iso_now())
        result["record"] = record

    try:
        _update(args.state, mutate)
    except _Unchanged:
        pass
    _, _, req, _ = _layout(args.state)
    _out("innovate: released; /proceed %s continues from Phase 2 on the REQ branch" % req)
    return EXIT_OK


# --- status, branches, summary -----------------------------------------------

def status_lines(record, req):
    """The ``/status`` block (AC-18): the run, the stage, and each stance's state."""
    run = "r%d" % record["run"] if record["run"] else "-"
    lines = ["%s %s %s, stage %s%s" % (req, run, record["status"], record["stage"],
                                        ", pending %s" % record["pending"] if record.get("pending") else "")]
    entries = record.get("entries") or {}
    for stance in _stance_names(record):
        entry = entries.get(stance)
        if entry is None:
            lines.append("  %s: not started" % stance)
            continue
        state = entry.get("state") if entry.get("state") in ENTRY_STATES else "-"
        reason = entry.get("eliminationReason")
        detail = " (%s)" % reason if state == "eliminated" and reason in ELIMINATION_REASONS else ""
        lines.append("  %s: %s%s" % (stance, state, detail))
    return lines


def cmd_status(args):
    data = RO.read_state(args.state)
    _, _, req, _ = _layout(args.state)
    try:
        record = _record(data)
    except UsageError:
        _out("%s: the innovate record is not readable" % req)
        return EXIT_OK
    if record is None:
        _out("%s: no bake-off recorded" % req)
        return EXIT_OK
    for line in status_lines(record, req):
        _out(line)
    return EXIT_OK


def cmd_branches(args):
    data = RO.read_state(args.state)
    record = _need(data)
    repo = _layout(args.state)[0]
    names = []
    gate = record.get("gate") if isinstance(record.get("gate"), dict) else {}
    if gate.get("branch"):
        names.append(gate["branch"])
    for stance in _stance_names(record):
        entry = (record.get("entries") or {}).get(stance)
        if entry is not None:
            names.append(entry.get("branch"))
    bad = []
    for name in names:
        try:
            _check_branch_name(repo, name)
        except UsageError as exc:
            bad.append(str(exc))
    if bad:
        for problem in bad:
            _out("innovate branches refused: %s" % problem)
        return EXIT_FAIL
    for name in names:
        _out(name)
    if not names:
        _err("innovate: no gate or team branch is recorded for this run")
    return EXIT_OK


def summary(state):
    """The run-outcome line's ``innovate`` object (ADR-10), or None when the state
    has no ``innovate`` key. Every value is a string, ``-`` for what is not recorded
    yet; it has no ``status`` key and no key that is a run-outcome top-level key name."""
    if not isinstance(state, dict) or KEY not in state:
        return None
    out = dict.fromkeys(SUMMARY_KEYS, "-")
    try:
        record = _record(state)
    except UsageError:
        return out
    if record is None:
        return out
    if record["run"]:
        out["run"] = "r%d" % record["run"]
    names = _stance_names(record)
    if names:
        out["stances"] = ",".join(names)
    entries = record.get("entries") or {}
    parts = []
    for stance in names:
        entry = entries.get(stance)
        if entry is None:
            continue
        part = "%s:%s" % (stance, entry["state"])
        if entry["state"] == "eliminated" and entry.get("eliminationReason") in ELIMINATION_REASONS:
            part += ":" + entry["eliminationReason"]
        parts.append(part)
    if parts:
        out["entries"] = ";".join(parts)
    scorecard = record.get("scorecard") if isinstance(record.get("scorecard"), dict) else {}
    recommendation = scorecard.get("recommendation")
    tie = scorecard.get("tie")
    if recommendation == "tie" and isinstance(tie, list) and tie and all(stance_ok(t) for t in tie):
        out["recommendation"] = "tie:" + ",".join(tie)
    elif stance_ok(recommendation):
        out["recommendation"] = recommendation
    pick = record.get("pick") if isinstance(record.get("pick"), dict) else None
    if pick is not None:
        if pick.get("stance") is None:
            out["pick"] = "none"
        elif stance_ok(pick.get("stance")):
            out["pick"] = pick["stance"]
        if pick.get("match") in PICK_MATCHES:
            out["match"] = pick["match"]
    if record["status"] in ("in-progress", "shipped", "stopped", "released"):
        out["outcome"] = record["status"]
    return out


# --- CLI ---------------------------------------------------------------------

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _parser():
    p = _Parser(prog="innovate.py", add_help=False)
    sub = p.add_subparsers(dest="command", parser_class=_Parser)

    def command(name, state=True):
        c = sub.add_parser(name, add_help=False)
        if state:
            c.add_argument("--state", required=True)
        return c

    c = command("preflight", state=False)
    c.add_argument("--req", required=True)
    c.add_argument("--repo", required=True)
    c.add_argument("--caller", choices=CALLERS, default="interactive")
    c.add_argument("--workflow", choices=("yes", "no"), default="no")
    c.add_argument("--agent", choices=("yes", "no"), default="no")
    c.add_argument("--now")
    c = command("brief", state=False)
    c.add_argument("--spec", required=True)
    c.add_argument("--config")
    c = command("roster", state=False)
    c.add_argument("--config")
    c.add_argument("--repo")
    command("begin").add_argument("--req", required=True)
    c = command("halt")
    c.add_argument("--key", required=True, choices=HALT_KEYS)
    c.add_argument("--question", required=True)
    c = command("answer")
    c.add_argument("--key", required=True, choices=HALT_KEYS)
    c.add_argument("--value", required=True)
    command("resume")
    command("start").add_argument("--phase-state")
    c = command("phase1-plan")
    c.add_argument("--phase-state")
    c.add_argument("--worktree")
    c = command("rewind")
    c.add_argument("--reason", required=True, choices=REWIND_REASONS)
    c.add_argument("--phase-state")
    c = command("phase1-done")
    c.add_argument("--worktree", required=True)
    c.add_argument("--spec", required=True)
    c.add_argument("--phase-state")
    command("cost")
    c = command("prepare-gate")
    c.add_argument("--recut", action="store_true")
    c.add_argument("--phase-state")
    c.add_argument("--worktree")
    c = command("prepare-teams")
    c.add_argument("--phase-state")
    command("team-prompt").add_argument("--stance", required=True)
    command("check-prompts").add_argument("--prompt", action="append")
    command("teams-todo")
    c = command("team-done")
    c.add_argument("--stance", required=True)
    c.add_argument("--outcome", required=True, choices=TEAM_OUTCOMES)
    c.add_argument("--reason")
    command("guard")
    command("stop").add_argument("--reason", required=True, choices=STOP_REASONS)
    command("release")
    command("status")
    command("branches")
    return p


COMMANDS = {
    "preflight": cmd_preflight,
    "brief": cmd_brief,
    "roster": cmd_roster,
    "begin": cmd_begin,
    "halt": cmd_halt,
    "answer": cmd_answer,
    "resume": cmd_resume,
    "start": cmd_start,
    "phase1-plan": cmd_phase1_plan,
    "rewind": cmd_rewind,
    "phase1-done": cmd_phase1_done,
    "cost": cmd_cost,
    "prepare-gate": cmd_prepare_gate,
    "prepare-teams": cmd_prepare_teams,
    "team-prompt": cmd_team_prompt,
    "check-prompts": cmd_check_prompts,
    "teams-todo": cmd_teams_todo,
    "team-done": cmd_team_done,
    "guard": cmd_guard,
    "stop": cmd_stop,
    "release": cmd_release,
    "status": cmd_status,
    "branches": cmd_branches,
}


def main(argv=None):
    try:
        args = _parser().parse_args(argv)
        if args.command not in COMMANDS:
            raise UsageError("usage: innovate.py %s ..." % "|".join(COMMANDS))
        return COMMANDS[args.command](args)
    except (UsageError, RO.UsageError, RO.RunOutcomeError) as exc:
        print("innovate: %s" % exc, file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())

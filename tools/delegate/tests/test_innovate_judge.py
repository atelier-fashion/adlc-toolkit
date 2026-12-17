"""REQ-741 TASK-371 — innovate.py's post-gate verbs: the end of the mechanical gate,
the diff-lens attack record, the checked scorecard and its totals, the pick, the
ship, the report, the cleanup and the finish.

Each case drives a whole run through ``main(argv)`` of both modules against real git
repositories built in ``tmp_path``: the spec with its brief on ``main``, the REQ
branch in its own worktree with both state copies as Phase 1 leaves them, a gate
commit that ``innovate_gate.py gate-check`` passes, and one entry branch per stance
that ``innovate_gate.py entry-check`` judges. The suites are
``fixtures/innovate/fake_runner.py`` reading scenario files the commits hold, so
nothing depends on pytest's timing. The adversary's and the comparator's replies are
recorded JSON files. Each refusal has a must-fire case and a benign neighbour.
"""
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
INNOVATE = REPO_ROOT / "tools" / "delegate" / "innovate.py"
GATE = REPO_ROOT / "tools" / "delegate" / "innovate_gate.py"
FAKE = Path(__file__).resolve().parent / "fixtures" / "innovate" / "fake_runner.py"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


I = _load(INNOVATE, "innovate_judge_under_test")
G = _load(GATE, "innovate_gate_judge_under_test")
#: The writer /proceed Phase 4 uses for each task's lessons, so the ship is tested
#: against the shape real winners hold.
LESSONS = _load(REPO_ROOT / "tools" / "adlc" / "lessons.py", "lessons_judge_under_test")
TASK_LESSONS = {"query": "rank items", "cap": 5, "retrievedAt": "2026-01-01T00:00:00Z",
                "lessons": [{"id": "LESSON-002", "newerThanSpec": False, "text": "Rank stably."}]}

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

_GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@e"}
PY = sys.executable
REQ = "REQ-900"
SPEC_DIR = ".adlc/specs/REQ-900-fixture"
SPEC_REL = SPEC_DIR + "/requirement.md"
MANIFEST_REL = SPEC_DIR + "/gate-manifest.json"
FEAT = "feat/REQ-900-fixture"
STANCES = ("minimal", "ideal", "invert")
OLD = "2026-01-01T00:00:00Z"
ORDERS = "tests.acceptance.test_rank::test_orders"
E1 = "tests.unit.test_util::test_e1"
SECRET = "sk-" + "d" * 30

SPEC = """---
id: REQ-900
title: "Rank items"
status: approved
---

## Description

Rank items.

## Business Rules

- [ ] BR-1: Items are ranked by score.

## Acceptance Criteria

- [ ] AC-1: rank orders by score.

## Innovation Brief

**Fixed interface:** `rank(items) -> list` in `pkg/ranker.py`

**Open axes:**
- the ranking algorithm

| Criterion | Weight | Measure |
|---|---|---|
| correct | 3 | test: AC-1 |
| speed | 2 | benchmark: rank-10k |
| clarity | 1 | review: the code reads plainly |

| Benchmark | Command | Direction |
|---|---|---|
| rank-10k | `python3 bench/run.py` | lower-is-better |

| Stance | Directive |
|---|---|
| minimal | The smallest change that meets every criterion. |
| ideal | The best design with no constraint but the brief. |
| invert | Remove the need for the work. |

## Open Questions

- [ ] None yet.
"""

MANIFEST = {
    "version": 1,
    "acceptance": {"command": [PY, str(FAKE), "fake/acceptance.json", "{junit}"], "timeoutSeconds": 60,
                   "assertionPattern": "^(assert\\b|AssertionError\\b)",
                   "tests": [{"id": ORDERS, "rule": "AC-1", "guard": False}]},
    "existing": {"command": [PY, str(FAKE), "fake/existing.json", "{junit}"], "timeoutSeconds": 60},
    "benchmarks": [{"name": "rank-10k", "command": ["python3", "bench/run.py"], "timeoutSeconds": 60}],
    "paths": ["tests/acceptance/test_rank.py", "bench/run.py"],
    "stubs": ["pkg/ranker.py", "fake/acceptance.json", "fake/existing.json", "fake/bench.txt"],
    "untestable": [],
}

STUB = "def rank(items):\n    return []\n"
BUILT = "def rank(items):\n    return sorted(items)\n"

COVERAGE = {"lensesRun": ["diff", "correctness"], "lensesSkipped": [],
            "rules": [{"rule": "BR-1", "status": "attacked"}, {"rule": "AC-1", "status": "attacked"}]}
CLEAN = {"verdict": "could not find a problem", "findings": [], "coverage": COVERAGE}
FOUND = {"verdict": "found problems",
         "findings": [{"severity": "Major", "confidence": "HIGH", "location": "pkg/ranker.py:2",
                       "breakScenario": "rank([3, 1]) logs the key %s and then %s" % (SECRET, "x" * 3000),
                       "refutationAttempt": "sorted() is stable, but the log line is not guarded."},
                      {"severity": "minor", "confidence": "low", "location": "BR-1",
                       "breakScenario": "Scores that tie are not ordered by any rule.",
                       "refutationAttempt": "The spec says nothing about ties."}],
         "coverage": {"lensesRun": ["diff"], "lensesSkipped": [],
                      "rules": [{"rule": "BR-1", "status": "attacked"}]}}


def _value(stance, criterion, value, *citations):
    return {"stance": stance, "criterion": criterion, "value": value, "citations": list(citations)}


#: minimal and ideal survive. Code ranks correct (test:, one group) and speed (benchmark,
#: lower-is-better: ideal 5.0 before minimal 10.0); the comparator judges clarity alone
#: (REQ-750), minimal first. ideal wins speed (2), minimal clarity (1): ideal is recommended.
COMPARATOR = {
    "values": [_value("minimal", "clarity", "one short line", "diff:pkg/ranker.py:2"),
               _value("ideal", "clarity", "one finding against it", "attack:A1", "attack:verdict")],
    "order": [{"criterion": "clarity", "groups": [["minimal"], ["ideal"]]}],
}

#: REQ-741's comparator reply, which also valued and ordered the measured criteria.
LEGACY_COMPARATOR = {
    "values": [_value("minimal", "correct", "passes AC-1", "test:acceptance:" + ORDERS),
               _value("ideal", "correct", "passes AC-1", "test:acceptance:" + ORDERS, "test:existing"),
               _value("minimal", "speed", "10.0", "bench:rank-10k"),
               _value("ideal", "speed", "5.0", "bench:rank-10k")] + COMPARATOR["values"],
    "order": [{"criterion": "correct", "groups": [["minimal", "ideal"]]},
              {"criterion": "speed", "groups": [["ideal"], ["minimal"]]}] + COMPARATOR["order"],
}


def _comparator(**changes):
    """COMPARATOR with ``(stance, criterion) -> citations`` and ``order:<criterion> -> groups`` changes."""
    reply = copy.deepcopy(COMPARATOR)
    for key, new in changes.items():
        if key.startswith("order_"):
            criterion = key[len("order_"):]
            for item in reply["order"]:
                if item["criterion"] == criterion:
                    item["groups"] = new
        else:
            stance, criterion = key.split("__")
            for item in reply["values"]:
                if (item["stance"], item["criterion"]) == (stance, criterion):
                    item["citations"] = new
    return reply


# --- git and files -------------------------------------------------------------

def _git(root, *args):
    env = dict(os.environ, **_GIT_ENV)
    return subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args],
                          check=True, env=env, capture_output=True, text=True).stdout.strip()


def _commit(root, files, message="files"):
    for rel, body in files.items():
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def _write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _scenario(status, message=None):
    case = {"id": ORDERS, "status": status}
    if message:
        case["message"] = message
    return json.dumps({"cases": [case]})


def _outside(path):
    """Every key of a state file but ``innovate``, each as its JSON text."""
    return {k: json.dumps(v, sort_keys=True) for k, v in _read_json(path).items() if k != "innovate"}


class Run:
    """One bake-off, driven verb by verb through both modules' ``main``."""

    def __init__(self, tmp, capsys, spec=SPEC):
        self.tmp = tmp
        self.capsys = capsys
        self.root = tmp / "repo"
        self.root.mkdir()
        _git(self.root, "init", "-q", "-b", "main")
        _commit(self.root, {".gitignore": ".worktrees/\n.adlc/specs/*/pipeline-state.json\n",
                            SPEC_REL: spec, "src/app.py": "VALUE = 1\n"}, "spec")
        self.wt = self.root / ".worktrees" / "REQ-900-fixture"
        _git(self.root, "worktree", "add", "-q", "-b", FEAT, str(self.wt))
        self.W = self.wt / SPEC_DIR / "pipeline-state.json"
        self.P = self.root / SPEC_DIR / "pipeline-state.json"
        self.spec = self.wt / SPEC_REL
        _write_json(self.W, {
            "req": REQ, "branch": FEAT, "startedAt": OLD, "completed": False, "currentPhase": 2,
            "completedPhases": [0, 1], "integrationBranch": "main",
            "repos": {"repo": {"primary": True, "path": str(self.wt), "worktree": str(self.wt), "branch": FEAT,
                               "integrationBranch": "main", "touched": True, "prNumber": 12}},
            "mergeOrder": ["repo"], "phase4": {"currentTask": None, "completedTasks": [], "failedTasks": []},
            "phaseHistory": [{"phase": 0, "name": "Setup", "completedAt": OLD},
                             {"phase": 1, "name": "Validate spec", "completedAt": OLD}],
            "lane": {"initial": "full", "current": "full"}, "prNumber": 12,
        })
        _write_json(self.P, {
            "req": REQ, "repos": {"repo": {"primary": True, "worktree": str(self.wt)}},
            "harness": {"version": "6.0.3", "sha": "abc1234"},
            "validateAttempts": {"phase1": 2, "phase3": 0},
            "specAttack": {"status": "ran", "stage": "done", "verdict": "could not find a problem",
                           "findings": [], "at": OLD},
            "lessons": {"step0": ["LESSON-001"]},
        })
        self.replies = tmp / "replies"
        self.replies.mkdir()

    # running ------------------------------------------------------------------

    def _main(self, module, verb, *args):
        rc = module.main([verb, "--state", str(self.P)] + [str(a) for a in args])
        cap = self.capsys.readouterr()
        return rc, cap.out, cap.err

    def i(self, verb, *args):
        return self._main(I, verb, *args)

    def g(self, verb, *args):
        return self._main(G, verb, *args)

    def ok(self, result):
        rc, out, err = result
        assert rc == 0, out + err
        return out

    def record(self):
        return _read_json(self.P)["innovate"]

    def entry(self, stance):
        return self.record()["entries"][stance]

    def team_wt(self, stance):
        return self.root / ".worktrees" / ("REQ-900-r1-%s" % stance)

    def gate_wt(self):
        return self.root / ".worktrees" / "REQ-900-r1-gate"

    def branch(self, stance):
        return "innovate/REQ-900-fixture/r1/%s" % stance

    def reply(self, name, value):
        path = self.replies / name
        path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
        return path

    # the run, step by step ----------------------------------------------------

    def to_gate(self):
        self.ok(self.i("begin", "--req", REQ))
        self.ok(self.i("start", "--phase-state", self.W))
        self.ok(self.i("phase1-done", "--phase-state", self.W, "--worktree", self.wt, "--spec", self.spec))
        self.ok(self.i("cost"))
        self.ok(self.i("halt", "--key", "cost", "--question", "Run 3 teams?"))
        self.ok(self.i("answer", "--key", "cost", "--value", "go"))
        self.ok(self.i("prepare-gate", "--phase-state", self.W))
        self.base = _git(self.wt, "rev-parse", "HEAD")
        _commit(self.gate_wt(), {
            "tests/acceptance/test_rank.py": "# the acceptance tests; fake_runner.py reports them\n",
            "bench/run.py": "print(open('fake/bench.txt').read().strip())\n",
            "pkg/ranker.py": STUB,
            "fake/acceptance.json": _scenario("failed", "assert [] == [1, 2]"),
            "fake/existing.json": json.dumps({"cases": [{"id": E1, "status": "passed"}]}),
            "fake/bench.txt": "99.0\n",
            MANIFEST_REL: json.dumps(MANIFEST, indent=1)}, "the gate suite")

    def to_teams(self):
        self.to_gate()
        self.ok(self.g("gate-check"))
        self.ok(self.i("prepare-teams", "--phase-state", self.W))

    def build(self, outcomes):
        """``{stance: "pass" | "fail" | "halt"}``; a passing entry's benchmark is its own."""
        bench = {"minimal": "10.0", "ideal": "5.0", "invert": "7.0"}
        for stance in STANCES:
            outcome = outcomes[stance]
            if outcome == "halt":
                self.ok(self.i("team-done", "--stance", stance, "--outcome", "halted", "--reason",
                               "validation failed 3 times at Phase 3"))
                continue
            _commit(self.team_wt(stance), {
                "pkg/ranker.py": BUILT,
                "fake/acceptance.json": _scenario("passed") if outcome == "pass" else
                _scenario("failed", "assert [3, 1] == [1, 3]"),
                "fake/bench.txt": bench[stance] + "\n"}, "the %s entry" % stance)
            self.ok(self.i("team-done", "--stance", stance, "--outcome", "built"))

    def check(self, outcomes):
        for stance in STANCES:
            if outcomes[stance] != "halt":
                rc, out, err = self.g("entry-check", "--stance", stance)
                assert rc == (0 if outcomes[stance] == "pass" else 1), out + err

    def to_attack(self, outcomes=None):
        outcomes = outcomes or {"minimal": "pass", "ideal": "pass", "invert": "fail"}
        self.to_teams()
        self.build(outcomes)
        self.check(outcomes)
        return self.i("mechanical-done")

    def attack(self, stance, reply):
        return self.i("attack", "--stance", stance, "--input", self.reply("attack-%s.json" % stance, reply),
                      "--worktree", self.team_wt(stance))

    def to_compare(self):
        self.ok(self.to_attack())
        self.ok(self.attack("minimal", CLEAN))
        self.ok(self.attack("ideal", FOUND))

    def scorecard(self, reply, *flags):
        if reply is None:
            return self.i("scorecard", *flags)
        return self.i("scorecard", "--input", self.reply("comparator.json", reply), *flags)

    def to_pick(self, reply=COMPARATOR):
        self.to_compare()
        self.ok(self.scorecard(reply))
        self.ok(self.i("halt", "--key", "pick", "--question", "Pick the winner?"))

    def to_ship(self, stance="ideal"):
        self.to_pick()
        self.ok(self.i("pick", "--stance", stance))
        winner = self.team_wt(stance) / SPEC_DIR / "pipeline-state.json"
        state = _read_json(winner)
        state.update(currentPhase=5, completedPhases=[0, 1, 2, 3, 4],
                     phase4={"currentTask": None, "completedTasks": ["TASK-001", "TASK-002"], "failedTasks": []},
                     validateAttempts=dict(state.get("validateAttempts") or {}, phase3=1),
                     lessons={"step0": ["LESSON-001"]})
        _write_json(winner, state)
        LESSONS.write_state(str(winner), REQ, "task", "TASK-001", TASK_LESSONS, False)
        return _git(self.team_wt(stance), "rev-parse", "HEAD")


@pytest.fixture
def run(tmp_path, capsys):
    return Run(tmp_path, capsys)


# --- the module ------------------------------------------------------------------

def test_spec_attack_aliases_are_the_helpers():
    sa = I._sibling("spec_attack")
    assert sa.stored_findings is sa._stored_findings and sa.stored_coverage is sa._stored_coverage


def test_new_verbs_reach_no_private_spec_attack_name():
    """ADR-5: innovate.py calls spec_attack's public names only."""
    text = INNOVATE.read_text(encoding="utf-8")
    assert "SA._" not in text and "SA.A._" not in text


def test_every_post_gate_verb_is_registered():
    for verb in ("mechanical-done", "attack", "scorecard", "pick", "ship", "findings", "report", "cleanup",
                 "finish"):
        assert verb in I.COMMANDS


# --- the end of the mechanical gate (BR-15) ---------------------------------------

def test_mechanical_done_moves_to_attack_once_every_entry_is_checked(run):
    """The stage moves past mechanical only when every entry has an outcome."""
    run.to_teams()
    outcomes = {"minimal": "pass", "ideal": "pass", "invert": "halt"}
    run.build(outcomes)
    assert run.record()["stage"] == "mechanical"
    raw = run.P.read_bytes()
    rc, _, err = run.i("mechanical-done")
    assert rc == 2 and "minimal: no entry-check result" in err and "ideal: no entry-check result" in err
    assert run.P.read_bytes() == raw
    rc, _, _ = run.g("entry-check", "--stance", "minimal")
    assert rc == 0
    rc, _, err = run.i("mechanical-done")
    assert rc == 2 and "ideal: no entry-check result" in err and "minimal:" not in err.split("outcome:")[1]
    rc, _, _ = run.g("entry-check", "--stance", "ideal")
    out = run.ok(run.i("mechanical-done"))
    assert out == ("mechanical gate: 2 of 3 entries survive: minimal, ideal\n"
                   "entry invert: eliminated (build-failed): validation failed 3 times at Phase 3\n"
                   "stage: attack\n")
    assert run.record()["stage"] == "attack" and run.record()["status"] == "in-progress"
    raw = run.P.read_bytes()
    rc, out2, err = run.i("mechanical-done")
    assert rc == 0 and "recorded already" in err and run.P.read_bytes() == raw


# --- the attack (BR-16, BR-23, AC-5) ---------------------------------------------

def test_attack_records_diff_lens_reply(run):
    """BR-16 / ADR-5: refs A1… per entry, text cut and redacted, coverage with missing;
    a reply that fails parse_reply is skipped / invalid-output (exit 3)."""
    run.ok(run.to_attack())
    out = run.ok(run.attack("ideal", FOUND))
    assert out.startswith("attack ideal: found problems, 2 findings\nA1 major pkg/ranker.py:2 (high): ")
    attack = run.entry("ideal")["attack"]
    assert attack["status"] == "ran" and attack["verdict"] == "found problems"
    assert [f["ref"] for f in attack["findings"]] == ["A1", "A2"]
    first = attack["findings"][0]
    assert first["severity"] == "major" and first["confidence"] == "high" and first["location"] == "pkg/ranker.py:2"
    assert SECRET not in json.dumps(attack) and SECRET not in out
    assert "[REDACTED]" in first["breakScenario"] and len(first["breakScenario"]) <= 1500
    assert attack["coverage"]["missing"] == ["AC-1"]
    assert attack["coverage"]["rules"] == [{"rule": "BR-1", "status": "attacked"}]
    assert run.record()["stage"] == "attack"
    bad = {"verdict": "maybe", "findings": [], "coverage": COVERAGE}
    # BR-16: the first two invalid replies record nothing and ask for a resend, so one bad
    # reply never leaves an entry unattacked; the third is recorded skipped.
    for n in (1, 2):
        rc, out, _ = run.attack("minimal", bad)
        assert rc == 3 and "adversary reply not recorded: the verdict is not one of" in out
        assert "resend: try %d of 3 failed" % n in out
        assert "attack" not in run.entry("minimal") and run.entry("minimal")["attackTries"] == n
        assert run.record()["stage"] == "attack"
    rc, out, _ = run.attack("minimal", bad)
    assert rc == 3 and "adversary reply not recorded: the verdict is not one of" in out
    assert "resend:" not in out
    assert run.entry("minimal")["attack"]["status"] == "skipped"
    assert run.entry("minimal")["attack"]["skipReason"] == "invalid-output"
    # The last survivor's record moves the stage on; the skip still reaches the comparator.
    assert run.record()["stage"] == "compare"


def test_a_valid_resend_is_recorded(run):
    """The benign side of BR-16's resend: an invalid first reply, then a valid one, is
    recorded as the attack that ran."""
    run.ok(run.to_attack())
    assert run.attack("ideal", "not json")[0] == 3
    run.ok(run.attack("ideal", FOUND))
    assert run.entry("ideal")["attack"]["status"] == "ran"
    assert run.entry("ideal")["attackTries"] == 2


def test_second_attack_writes_nothing(run):
    """BR-23: a finished attack is never run or applied again."""
    run.ok(run.to_attack())
    run.ok(run.attack("ideal", FOUND))
    raw = run.P.read_bytes()
    rc, out, err = run.attack("ideal", CLEAN)
    assert rc == 0 and "recorded already" in err and "attack ideal: found problems, 2 findings" in out
    assert run.P.read_bytes() == raw
    for _ in range(3):
        assert run.attack("minimal", "not json")[0] == 3
    raw = run.P.read_bytes()
    rc, out, _ = run.attack("minimal", CLEAN)
    assert rc == 3 and "skipped (invalid-output)" in out and run.P.read_bytes() == raw


def test_eliminated_entry_never_attacked_or_scored(run):
    """AC-5: an entry still building, or eliminated, is never attacked, and a reply
    that scores an eliminated entry is refused. The benign case scores the survivors."""
    run.to_teams()
    outcomes = {"minimal": "pass", "ideal": "pass", "invert": "fail"}
    run.build(outcomes)
    raw = run.P.read_bytes()
    rc, out, _ = run.attack("minimal", CLEAN)
    assert rc == 1 and "still building" in out and run.P.read_bytes() == raw
    run.check(outcomes)
    run.ok(run.i("mechanical-done"))
    assert run.entry("invert")["eliminationReason"] == "acceptance-failed"
    raw = run.P.read_bytes()
    rc, out, _ = run.attack("invert", CLEAN)
    assert rc == 1 and "entry invert is eliminated (acceptance-failed)" in out and "never attacked (AC-5)" in out
    assert run.P.read_bytes() == raw
    run.ok(run.attack("minimal", CLEAN))
    run.ok(run.attack("ideal", FOUND))
    raw = run.P.read_bytes()
    scored = copy.deepcopy(COMPARATOR)
    scored["values"].append(_value("invert", "clarity", "plain", "diff:pkg/ranker.py:2"))
    rc, out, _ = run.scorecard(scored)
    assert rc == 1 and "entry invert is eliminated (acceptance-failed): an eliminated entry is never scored" in out
    assert run.P.read_bytes() == raw
    rc, out, _ = run.scorecard(_comparator(order_clarity=[["ideal"], ["minimal"], ["invert"]]))
    assert rc == 1 and "never scored" in out and run.P.read_bytes() == raw
    run.ok(run.scorecard(COMPARATOR))
    assert set(run.record()["scorecard"]["values"]) == {"minimal", "ideal"}


# --- the scorecard (BR-17, AC-2, AC-29) -------------------------------------------

def test_unresolved_citation_is_unverified(run, monkeypatch):
    """AC-2 / BR-17: one citation that does not resolve shows that value unverified and
    every other value checked; an unverified value ranks last on its criterion,
    whatever the comparator said. Benign: every citation resolves."""
    run.to_compare()
    raw = run.P.read_bytes()
    out = run.ok(run.scorecard(COMPARATOR))
    card = run.record()["scorecard"]
    assert all(v["checked"] for s in card["values"].values() for v in s.values())
    assert card["order"] == {"correct": [["minimal", "ideal"]], "speed": [["ideal"], ["minimal"]],
                             "clarity": [["minimal"], ["ideal"]]}
    assert card["totals"] == {"minimal": 1, "ideal": 2} and card["recommendation"] == "ideal"
    assert "tie" not in card and run.record()["stage"] == "pick"
    assert out.endswith("totals: minimal 1, ideal 2\nrecommendation: ideal\n") and "unverified" not in out
    cases = [
        ("minimal", "clarity", ["diff:pkg/ranker.py:40-50"], {"minimal": 0, "ideal": 3}),
        ("minimal", "clarity", ["diff:pkg/ranker.py:1"], {"minimal": 0, "ideal": 3}),
        ("minimal", "clarity", ["diff:../ranker.py:2"], {"minimal": 0, "ideal": 3}),
        ("ideal", "clarity", ["attack:A9"], {"minimal": 1, "ideal": 2}),
        ("minimal", "clarity", ["bench:nope"], {"minimal": 0, "ideal": 3}),
        ("minimal", "clarity", [], {"minimal": 0, "ideal": 3}),
    ]
    calls = []
    real = I._git

    def spy(cwd, *args, **kw):
        calls.append(args)
        return real(cwd, *args, **kw)

    monkeypatch.setattr(I, "_git", spy)
    for stance, criterion, cites, totals in cases:
        run.P.write_bytes(raw)
        calls.clear()
        run.ok(run.scorecard(_comparator(**{"%s__%s" % (stance, criterion): cites})))
        card = run.record()["scorecard"]
        unverified = [(s, c) for s, values in card["values"].items() for c, v in values.items() if not v["checked"]]
        assert unverified == [(stance, criterion)], cites
        assert card["order"][criterion][-1] == [stance], cites
        assert card["totals"] == totals, cites
        if cites and ".." in cites[0]:
            assert not any(".." in str(a) for call in calls for a in call), "LESSON-008: no git call with .."
    # The other arms: an undeclared or failed acceptance test, test:existing with no
    # existing suite recorded, and attack:verdict on an attack that did not run.

    def entries(change):
        def apply():
            data = json.loads(raw)
            change(data["innovate"]["entries"])
            run.P.write_text(json.dumps(data), encoding="utf-8")
        return apply

    def failed(es):
        es["minimal"]["gateResults"]["acceptance"]["failed"] = [ORDERS]

    def no_existing(es):
        es["ideal"]["gateResults"].pop("existing", None)

    def skipped(es):
        es["ideal"]["attack"] = {"status": "skipped", "skipReason": "invalid-output", "at": OLD}

    arms = [
        ("minimal", "clarity", ["test:acceptance:tests/acceptance/test_rank.py::nope"], None),
        ("minimal", "clarity", ["test:acceptance:" + ORDERS], failed),
        ("ideal", "clarity", ["test:existing"], no_existing),
        ("ideal", "clarity", ["attack:verdict"], skipped),
    ]
    for stance, criterion, cites, change in arms:
        run.P.write_bytes(raw)
        if change:
            entries(change)()
        run.ok(run.scorecard(_comparator(**{"%s__%s" % (stance, criterion): cites})))
        card = run.record()["scorecard"]
        unverified = [(s, c) for s, values in card["values"].items() for c, v in values.items() if not v["checked"]]
        assert unverified == [(stance, criterion)], cites
        assert card["order"][criterion][-1] == [stance], cites
    run.P.write_bytes(raw)
    # A missing value is unverified too.
    reply = copy.deepcopy(COMPARATOR)
    reply["values"] = [v for v in reply["values"] if (v["stance"], v["criterion"]) != ("ideal", "clarity")]
    out = run.ok(run.scorecard(reply))
    assert "unverified: ideal on clarity" in out
    assert run.record()["scorecard"]["values"]["ideal"]["clarity"] == {"value": None, "citations": [], "checked": False}


def test_scorecard_warns_of_missing_tests_and_runner_config(run):
    """User decision on AC-25: an existing test that passed on the gate commit and did
    not run in an entry is shown at the pick, as is a runner configuration change."""
    run.to_compare()
    data = _read_json(run.P)
    results = data["innovate"]["entries"]["ideal"]["gateResults"]
    results["existing"] = dict(results.get("existing") or {}, missing=2)
    results["runnerConfig"] = ["conftest.py"]
    _write_json(run.P, data)
    out = run.ok(run.scorecard(COMPARATOR, "--print"))
    assert "warning: ideal did not run 2 existing tests that passed on the gate commit\n" in out
    assert "warning: ideal changes the test runner's configuration: conftest.py\n" in out
    assert "| Runner configuration changed | - | conftest.py |" in out
    assert "warning: minimal" not in out


def test_equal_top_totals_is_a_tie(run):
    """AC-29 / BR-17: equal top totals recommend no entry and name every top stance.
    Groups that do not partition the survivors become one group, a tie. Benign: a
    unique top total recommends that stance."""
    run.to_compare()
    raw = run.P.read_bytes()
    # Equal benchmark values share speed's one group (REQ-750 BR-2), so clarity decides,
    # and the comparator ties it too.
    data = _read_json(run.P)
    for stance in ("minimal", "ideal"):
        data["innovate"]["entries"][stance]["gateResults"]["benchmarks"]["rank-10k"] = 5.0
    _write_json(run.P, data)
    tied = _comparator(order_clarity=[["ideal", "minimal"]])
    out = run.ok(run.scorecard(tied))
    card = run.record()["scorecard"]
    assert card["totals"] == {"minimal": 0, "ideal": 0}
    assert card["recommendation"] == "tie" and card["tie"] == ["minimal", "ideal"]
    assert "recommendation: tie between minimal, ideal; no entry is recommended" in out
    run.ok(run.i("halt", "--key", "pick", "--question", "Pick?"))
    assert run.ok(run.i("pick", "--stance", "minimal")).startswith("pick: minimal (no-recommendation)\n")
    run.P.write_bytes(raw)
    run.ok(run.scorecard(_comparator(order_clarity=[["minimal"], ["ideal"], ["x"]])))
    card = run.record()["scorecard"]
    assert card["order"]["clarity"] == [["minimal", "ideal"]] and card["order"]["correct"] == [["minimal", "ideal"]]
    assert card["totals"] == {"minimal": 0, "ideal": 2} and card["recommendation"] == "ideal"


def test_one_survivor_is_scored_and_recommended(run):
    assert I.rank_order([["a"]], ["a"], set()) == [["a"]]
    assert I.score_totals([{"name": "c", "weight": 3}], {"c": [["a"]]}, ["a"]) == {"a": 0}
    assert I.recommend({"a": 0}, ["a"]) == ("a", [])
    run.ok(run.to_attack({"minimal": "pass", "ideal": "fail", "invert": "halt"}))
    run.ok(run.attack("minimal", CLEAN))
    assert run.record()["stage"] == "compare"
    reply = {"values": [v for v in COMPARATOR["values"] if v["stance"] == "minimal"],
             "order": [{"criterion": "clarity", "groups": [["minimal"]]}]}
    run.ok(run.scorecard(reply))
    card = run.record()["scorecard"]
    assert card["recommendation"] == "minimal" and card["totals"] == {"minimal": 0}


def test_scorecard_reply_shape_and_reprint(run):
    """An invalid comparator reply exits 3 and records nothing; a recorded scorecard is
    reprinted, never recomputed; --print shows the side-by-side view."""
    run.to_compare()
    raw = run.P.read_bytes()
    for bad in ("not json", {"values": []}, {"values": [{"stance": "ideal"}], "order": []},
                {"values": [_value("ideal", "beauty", "x", "bench:rank-10k")], "order": []},
                {"values": [_value("ghost", "speed", "x", "bench:rank-10k")], "order": []},
                '{"values": [], "values": [], "order": []}'):
        rc, out, _ = run.scorecard(bad)
        assert rc == 3 and out.startswith("comparator reply not recorded: "), bad
        assert run.P.read_bytes() == raw
    run.ok(run.scorecard(COMPARATOR))
    raw = run.P.read_bytes()
    rc, out, err = run.scorecard(_comparator(order_clarity=[["ideal"], ["minimal"]]), "--print")
    assert rc == 0 and "recorded already" in err and run.P.read_bytes() == raw
    assert "| speed (weight 2) | 10.0 (measured, rank 2) | 5.0 (measured, rank 1) |" in out
    assert "| Acceptance tests | 1 of 1 passed | 1 of 1 passed |" in out
    assert "| Benchmark rank-10k | 10.0 | 5.0 |" in out
    assert "| Attack | could not find a problem | found problems: A1 major, A2 minor |" in out
    assert "| Total | 1 | 2 |" in out


# --- REQ-750: measured criteria are ranked by code --------------------------------

def _entries(values, bench="b"):
    """Entries shaped as innovate_gate.judge_entry records them."""
    return {s: {"gateResults": {"acceptance": {"passed": 9, "total": 9, "failed": []},
                                "benchmarks": {bench: v}}} for s, v in values.items()}


def _bench_criterion(direction, name="speed", bench="b", weight=2):
    return {"name": name, "weight": weight, "kind": "benchmark", "source": "measured",
            "benchmark": bench, "direction": direction}


def test_benchmark_criterion_is_ordered_by_recorded_value():
    """REQ-750 BR-1 / AC-1: values 12, 9 and 30 order 9, 12, 30 when lower is better and
    30, 12, 9 when higher is better, whatever order the survivors are listed in."""
    survivors = ["a", "b", "c"]
    entries = _entries({"a": 12, "b": 9, "c": 30.0})
    low = I.measured_orders([_bench_criterion("lower-is-better")], survivors, entries)["speed"]
    assert low["order"] == [["b"], ["a"], ["c"]]
    assert low["values"] == {"a": 12, "b": 9, "c": 30.0} and low["citations"] == ["bench:b"]
    high = I.measured_orders([_bench_criterion("higher-is-better")], survivors, entries)["speed"]
    assert high["order"] == [["c"], ["a"], ["b"]]
    # The direction comes from the brief's Benchmarks table, through the one parser.
    brief, problems = I.parse_brief(SPEC.replace("| lower-is-better |", "| higher-is-better |"))
    assert problems == []
    speed = [c for c in I.brief_criteria(brief) if c["name"] == "speed"]
    assert speed == [_bench_criterion("higher-is-better", bench="rank-10k")]
    by_brief = I.measured_orders(speed, survivors, _entries({"a": 12, "b": 9, "c": 30.0}, bench="rank-10k"))
    assert by_brief["speed"]["order"] == [["c"], ["a"], ["b"]]
    # The brief's own parse gives the criterion its source and direction.
    brief, problems = I.parse_brief(SPEC)
    assert problems == []
    assert I.brief_criteria(brief) == [
        {"name": "correct", "weight": 3, "kind": "test", "source": "measured"},
        {"name": "speed", "weight": 2, "kind": "benchmark", "source": "measured", "benchmark": "rank-10k",
         "direction": "lower-is-better"},
        {"name": "clarity", "weight": 1, "kind": "review", "source": "judged"}]


def test_directions_are_read_from_the_brief_at_the_gate_base(run):
    """REQ-750 BR-1: the benchmarks' directions come from the brief at the gate's base,
    the brief the gate read its benchmarks from; a spec the gate commit changed does
    not re-rank them. With no valid recorded base, the gate commit's brief is read."""
    run.to_compare()
    data = _read_json(run.P)
    base = data["innovate"]["gate"]["base"]
    # The base brief says higher is better: minimal (10.0) now ranks first on speed.
    _commit(run.wt, {SPEC_REL: SPEC.replace("| lower-is-better |", "| higher-is-better |")}, "flip")
    flipped = _git(run.wt, "rev-parse", "HEAD")
    data["innovate"]["gate"]["base"] = flipped
    _write_json(run.P, data)
    raw = run.P.read_bytes()
    run.ok(run.scorecard(COMPARATOR))
    assert run.record()["scorecard"]["order"]["speed"] == [["minimal"], ["ideal"]]
    # A malformed base falls back to the gate commit, whose brief is lower-is-better.
    for bad in ("not-a-sha", None):
        data = json.loads(raw)
        data["innovate"]["gate"]["base"] = bad
        _write_json(run.P, data)
        run.ok(run.scorecard(COMPARATOR))
        assert run.record()["scorecard"]["order"]["speed"] == [["ideal"], ["minimal"]], bad
    data = json.loads(raw)
    data["innovate"]["gate"]["base"] = base
    _write_json(run.P, data)
    run.ok(run.scorecard(COMPARATOR))
    assert run.record()["scorecard"]["order"]["speed"] == [["ideal"], ["minimal"]]


def test_build_scorecard_names_a_measured_criterion_with_no_order():
    """A measured criterion with no measured order is a caller's error, named, never a
    bare KeyError."""
    criteria = [_bench_criterion("lower-is-better")]
    with pytest.raises(I.UsageError, match="criterion speed is measured, and no measured order"):
        I.build_scorecard(criteria, ["a"], {"values": {}, "order": {}}, None)


def test_equal_benchmark_values_share_a_group():
    """REQ-750 BR-2 / AC-2: equal values share one group, never broken, and take equal
    points from the criterion; an int and a float of one value are equal."""
    criterion = _bench_criterion("lower-is-better")
    measured = I.measured_orders([criterion], ["a", "b", "c"], _entries({"a": 7, "b": 7.0, "c": 3}))
    assert measured["speed"]["order"] == [["c"], ["a", "b"]]
    totals = I.score_totals([criterion], {"speed": measured["speed"]["order"]}, ["a", "b", "c"])
    assert totals == {"a": 0, "b": 0, "c": 4}
    # A test: criterion is one group of every survivor (BR-4).
    test = {"name": "correct", "weight": 3, "kind": "test", "source": "measured"}
    got = I.measured_orders([test], ["a", "b"], _entries({"a": 1, "b": 2}))["correct"]
    assert got == {"values": {"a": "9 of 9 passed", "b": "9 of 9 passed"}, "citations": [], "order": [["a", "b"]]}


def test_reply_ranking_a_measured_criterion_is_refused(run):
    """REQ-750 BR-3 / AC-3: a reply that values or orders a benchmark: or test: criterion
    is refused with a problem naming the criterion (exit 3, the resend rules), and
    nothing is recorded. Benign: the review-only reply is recorded."""
    run.to_compare()
    raw = run.P.read_bytes()
    rc, out, _ = run.scorecard(LEGACY_COMPARATOR)
    assert rc == 3 and out.startswith("comparator reply not recorded: value 1 scores correct, a measured criterion")
    assert run.P.read_bytes() == raw
    value_only = dict(COMPARATOR, values=COMPARATOR["values"] + [_value("ideal", "speed", "5.0", "bench:rank-10k")])
    rc, out, _ = run.scorecard(value_only)
    assert rc == 3 and "value 3 scores speed, a measured criterion" in out and run.P.read_bytes() == raw
    order_only = dict(COMPARATOR, order=COMPARATOR["order"] + [{"criterion": "speed", "groups": [["minimal"], ["ideal"]]}])
    rc, out, _ = run.scorecard(order_only)
    assert rc == 3 and "order 2 scores speed, a measured criterion" in out and run.P.read_bytes() == raw
    # The check itself, with no measured names, is ADR-12's: the legacy reply passes.
    assert I.check_score_reply(LEGACY_COMPARATOR, ["correct", "speed", "clarity"])[1] is None
    run.ok(run.scorecard(COMPARATOR))


def test_review_only_reply_records_measured_and_judged_orders(run):
    """REQ-750 BR-4, BR-6 / AC-4: a reply covering only the review: criterion is recorded;
    the scorecard holds the measured orders (from the gate's record) and the judged one
    (from the reply), and totals them as REQ-741 BR-17 does."""
    run.to_compare()
    run.ok(run.scorecard(COMPARATOR))
    card = run.record()["scorecard"]
    assert card["criteria"] == [{"name": "correct", "weight": 3, "source": "measured"},
                                {"name": "speed", "weight": 2, "source": "measured"},
                                {"name": "clarity", "weight": 1, "source": "judged"}]
    assert card["order"] == {"correct": [["minimal", "ideal"]], "speed": [["ideal"], ["minimal"]],
                             "clarity": [["minimal"], ["ideal"]]}
    assert card["values"]["ideal"]["speed"] == {"value": 5.0, "citations": ["bench:rank-10k"], "checked": True}
    assert card["values"]["minimal"]["speed"]["value"] == 10.0
    assert card["values"]["minimal"]["correct"] == {"value": "1 of 1 passed", "citations": [], "checked": True}
    assert card["values"]["minimal"]["clarity"]["checked"] is True
    assert card["totals"] == I.score_totals(card["criteria"], card["order"], ["minimal", "ideal"])
    assert card["totals"] == {"minimal": 1, "ideal": 2} and card["recommendation"] == "ideal"
    # The measured order follows the record, never the reply: swap the recorded values.
    raw = run.P.read_bytes()
    data = json.loads(raw)
    data["innovate"].pop("scorecard")
    data["innovate"]["stage"] = "compare"
    data["innovate"]["entries"]["minimal"]["gateResults"]["benchmarks"]["rank-10k"] = 1
    _write_json(run.P, data)
    run.ok(run.scorecard(COMPARATOR))
    assert run.record()["scorecard"]["order"]["speed"] == [["minimal"], ["ideal"]]


def test_missing_benchmark_value_refuses_the_build(run):
    """REQ-750 BR-5 / AC-5: a survivor with no recorded value for a benchmark the brief
    names refuses the build, naming the entry and the benchmark and the stop; nothing is
    recorded, the stage stays compare, and it is exit 2, so no comparator resend. Benign:
    the complete record builds."""
    run.to_compare()
    raw = run.P.read_bytes()
    for broken in (None, "fast", True, float("nan"), float("inf")):
        data = json.loads(raw)
        benches = data["innovate"]["entries"]["ideal"]["gateResults"]["benchmarks"]
        if broken is None:
            benches.pop("rank-10k")
        else:
            benches["rank-10k"] = broken
        _write_json(run.P, data)
        before = run.P.read_bytes()
        rc, out, err = run.scorecard(COMPARATOR)
        assert rc == 2 and out == "", broken
        assert "entry ideal has no recorded value for benchmark rank-10k" in err and "stop the bake-off" in err
        assert "entry minimal" not in err
        assert run.P.read_bytes() == before and run.record()["stage"] == "compare"
        # Refused before the reply is read: a reply that would be refused (exit 3) or is
        # not even JSON still gets the record's exit 2, so no comparator is resent.
        for reply in (LEGACY_COMPARATOR, "not json"):
            rc, out, err = run.scorecard(reply)
            assert rc == 2 and out == "" and "entry ideal has no recorded value" in err
        # A number too large for a float is no recorded value either, never a traceback.
        data["innovate"]["entries"]["ideal"]["gateResults"]["benchmarks"]["rank-10k"] = 10 ** 400
        _write_json(run.P, data)
        rc, _, err = run.scorecard(COMPARATOR)
        assert rc == 2 and "entry ideal has no recorded value" in err
    run.P.write_bytes(raw)
    run.ok(run.scorecard(COMPARATOR))


SPEC_NO_REVIEW = SPEC.replace("| clarity | 1 | review: the code reads plainly |\n", "")


def test_no_review_criterion_needs_no_comparator(tmp_path, capsys):
    """REQ-750 BR-10 / AC-6: with only test: and benchmark: criteria, the scorecard is
    built with no comparator reply, a reply is refused, and the report says no criterion
    needed judgement. Benign: the brief with a review: criterion still needs --input."""
    assert "review:" not in SPEC_NO_REVIEW
    run = Run(tmp_path, capsys, spec=SPEC_NO_REVIEW)
    run.to_compare()
    assert run.record()["cost"]["low"] == 4 and run.record()["cost"]["high"] == 9
    raw = run.P.read_bytes()
    rc, _, err = run.scorecard({"values": [], "order": []})
    assert rc == 2 and "run scorecard without --input" in err and run.P.read_bytes() == raw
    out = run.ok(run.scorecard(None, "--print"))
    card = run.record()["scorecard"]
    assert [c["source"] for c in card["criteria"]] == ["measured", "measured"]
    assert card["totals"] == {"minimal": 0, "ideal": 2} and card["recommendation"] == "ideal"
    assert "unverified" not in out and run.record()["stage"] == "pick"
    report = I.render_report(run.record(), REQ, None)
    assert "No criterion needed judgement: no comparator was dispatched" in report
    assert "- `correct` (weight 3): measured\n- `speed` (weight 2): measured\n" in report


def test_review_criterion_still_needs_the_reply(run):
    """REQ-750 BR-10, the benign side: a brief with a review: criterion still needs the
    comparator's reply, so scorecard without --input is refused and records nothing."""
    run.to_compare()
    raw = run.P.read_bytes()
    rc, _, err = run.scorecard(None)
    assert rc == 2 and "--input is required" in err and run.P.read_bytes() == raw


def test_pick_shows_measured_values_beside_ranks(run):
    """REQ-750 BR-7 / AC-8: the scorecard lines and the pick's table show each
    benchmark's raw value beside its rank for every survivor, marked measured; the
    judged criterion keeps checked/unverified."""
    run.to_pick()
    out = run.ok(run.i("scorecard", "--print"))
    assert "criterion speed (weight 2, measured): ideal (5.0) > minimal (10.0)\n" in out
    assert "criterion correct (weight 3, measured): minimal = ideal\n" in out
    assert "criterion clarity (weight 1, judged): minimal > ideal\n" in out
    assert "| speed (weight 2) | 10.0 (measured, rank 2) | 5.0 (measured, rank 1) |" in out
    assert "| correct (weight 3) | 1 of 1 passed (measured, rank 1) | 1 of 1 passed (measured, rank 1) |" in out
    assert "| clarity (weight 1) | one short line (checked, rank 1) | one finding against it (checked, rank 2) |" in out


def test_recorded_scorecard_without_source_renders_as_recorded(run):
    """REQ-750 BR-9 / AC-9: a scorecard recorded before REQ-750 (no source on its
    criteria, the comparator's text for every value) reprints, prints its table and
    renders its report with no error and nothing re-ranked; every criterion is marked
    not recorded, never inferred."""
    run.to_compare()
    data = _read_json(run.P)
    criteria = [{"name": "correct", "weight": 3}, {"name": "speed", "weight": 2}, {"name": "clarity", "weight": 1}]
    reply, problem = I.check_score_reply(LEGACY_COMPARATOR, [c["name"] for c in criteria])
    assert problem is None

    class Yes:
        def check(self, stance, token):
            return True

    legacy = I.build_scorecard(criteria, ["minimal", "ideal"], reply, Yes())
    legacy["order"]["speed"] = [["minimal"], ["ideal"]]  # as recorded, against the values
    data["innovate"]["scorecard"] = legacy
    data["innovate"]["stage"] = "pick"
    _write_json(run.P, data)
    raw = run.P.read_bytes()
    out = run.ok(run.i("scorecard", "--print"))
    assert run.P.read_bytes() == raw
    assert "criterion speed (weight 2, not recorded): minimal > ideal\n" in out
    assert "| speed (weight 2) | 10.0 (checked, rank 1) | 5.0 (checked, rank 2) |" in out
    assert "measured" not in out and "judged" not in out
    report = I.render_report(run.record(), REQ, None)
    assert ("- `correct` (weight 3): not recorded\n- `speed` (weight 2): not recorded\n"
            "- `clarity` (weight 1): not recorded") in report
    assert "No criterion needed judgement" not in report and "measured" not in report
    # A recorded judged value that is a number renders as it did before REQ-750: the
    # table showed only text, so "(no value)", and nothing is re-ranked.
    data = _read_json(run.P)
    data["innovate"]["scorecard"]["values"]["ideal"]["speed"]["value"] = 5.0
    _write_json(run.P, data)
    out = run.ok(run.i("scorecard", "--print"))
    assert "| speed (weight 2) | 10.0 (checked, rank 1) | (no value) (checked, rank 2) |" in out
    assert "criterion speed (weight 2, not recorded): minimal > ideal\n" in out
    assert "speed (no value) (checked)" in I.render_report(run.record(), REQ, None)


def test_no_existing_suite_shows_why():
    """ADR-6: existing null is shown with the tester's reason in the pick view and the report."""
    manifest = {"existing": None, "existingWhy": "the repo has no suite"}
    assert I._existing_text({}, manifest) == "none (the repo has no suite)"
    assert I._existing_text({"existing": {"passed": 4, "failed": ["t"], "missing": 1}}, {"existing": {}}) == (
        "4 passed, 1 failed twice, 1 missing")


# --- the pick (BR-18, AC-17) -------------------------------------------------------

def test_pick_records_match(run):
    """BR-18: the pick needs the pending pick halt and a surviving stance, records its
    match, and makes the other survivors runner-up."""
    run.to_compare()
    run.ok(run.scorecard(COMPARATOR))
    raw = run.P.read_bytes()
    rc, _, err = run.i("pick", "--stance", "ideal")
    assert rc == 2 and "no halt is pending" in err and run.P.read_bytes() == raw
    run.ok(run.i("halt", "--key", "pick", "--question", "Pick the winner?"))
    assert "answer with: pick --stance <a surviving stance> | pick --none\n" in run.ok(run.i("resume"))
    raw = run.P.read_bytes()
    rc, out, _ = run.i("pick", "--stance", "invert")
    assert rc == 1 and "never picked" in out and run.P.read_bytes() == raw
    assert run.i("pick", "--stance", "ideal", "--none")[0] == 2
    out = run.ok(run.i("pick", "--stance", "ideal"))
    assert out == "pick: ideal (matched)\nrunner-up: minimal\n"
    record = run.record()
    assert record["pick"]["stance"] == "ideal" and record["pick"]["match"] == "matched"
    assert {s: record["entries"][s]["state"] for s in STANCES} == {
        "minimal": "runner-up", "ideal": "winner", "invert": "eliminated"}
    assert record["stage"] == "ship" and record["pending"] is None
    assert record["halts"]["pick"]["answer"] == "ideal"
    raw2 = run.P.read_bytes()
    assert run.i("pick", "--stance", "ideal")[0] == 0 and run.P.read_bytes() == raw2
    assert run.i("pick", "--stance", "minimal")[0] == 2
    run.P.write_bytes(raw)
    assert run.ok(run.i("pick", "--stance", "minimal")) == "pick: minimal (overridden)\nrunner-up: ideal\n"


def test_pick_none_stops_and_keeps_branches(run):
    """AC-17: no pick stops the run no-pick, ships nothing and keeps every branch."""
    run.to_pick()
    out = run.ok(run.i("pick", "--none"))
    assert out == ("pick: none (overridden)\ninnovate: r1 stopped (no-pick): nothing ships, and every "
                   "branch is kept (BR-18)\n")
    record = run.record()
    assert record["status"] == "stopped" and record["stopReason"] == "no-pick"
    assert record["pick"]["stance"] is None and record["pending"] is None
    assert _git(run.wt, "rev-parse", "HEAD") == run.base
    branches = _git(run.root, "for-each-ref", "--format=%(refname:short)", "refs/heads/").split()
    assert {run.branch(s) for s in STANCES + ("gate",)} <= set(branches)
    assert run.i("guard")[0] == 1
    assert run.i("ship", "--phase-state", run.W)[0] == 2
    assert run.i("finish")[0] == 2
    run.ok(run.i("report", "--spec", run.spec))
    text = (run.wt / SPEC_DIR / I.REPORT_NAME).read_text(encoding="utf-8")
    assert "Outcome: stopped (no-pick)" in text and "No entry was picked: the operator chose none" in text


def test_judging_changes_nothing_outside_innovate(run):
    """AC-23's tail: before the pick, no key of the REQ's two state files outside
    innovate changes across attack, scorecard and pick."""
    run.ok(run.to_attack())
    w_before, p_before = run.W.read_bytes(), _outside(run.P)
    run.ok(run.attack("minimal", CLEAN))
    run.ok(run.attack("ideal", FOUND))
    assert run.W.read_bytes() == w_before and _outside(run.P) == p_before
    run.ok(run.scorecard(COMPARATOR))
    assert run.W.read_bytes() == w_before and _outside(run.P) == p_before
    run.ok(run.i("halt", "--key", "pick", "--question", "Pick?"))
    run.ok(run.i("pick", "--stance", "ideal"))
    assert run.W.read_bytes() == w_before and _outside(run.P) == p_before


# --- the ship (BR-19, AC-16) ---------------------------------------------------------

def test_ship_refuses_moved_req_branch(run):
    """BR-19: a REQ branch that moved since the gate was cut is a refusal that changes
    nothing, never a merge. Benign: back at the gate base, the ship fast-forwards."""
    head = run.to_ship()
    moved = _commit(run.wt, {"NOTES.md": "someone else's commit\n"}, "moved")
    w_raw, p_raw = run.W.read_bytes(), run.P.read_bytes()
    rc, out, _ = run.i("ship", "--phase-state", run.W)
    assert rc == 1 and "req-branch-moved" in out and "nothing was merged" in out
    assert _git(run.wt, "rev-parse", "HEAD") == moved
    assert run.W.read_bytes() == w_raw and run.P.read_bytes() == p_raw
    _git(run.wt, "reset", "-q", "--hard", run.base)
    run.ok(run.i("ship", "--phase-state", run.W))
    assert _git(run.wt, "rev-parse", "HEAD") == head


def test_ship_refuses_a_winner_moved_past_its_judged_head(run):
    """BR-19: a winner's branch that moved past the head it was judged at is a refusal
    that changes nothing. Benign: back at the judged head, the ship fast-forwards."""
    head = run.to_ship()
    _commit(run.team_wt("ideal"), {"NOTES.md": "after the judging\n"}, "late")
    w_raw, p_raw = run.W.read_bytes(), run.P.read_bytes()
    rc, out, _ = run.i("ship", "--phase-state", run.W)
    assert rc == 1 and "not at its head as judged" in out and "nothing was merged" in out
    assert _git(run.wt, "rev-parse", "HEAD") == run.base
    assert run.W.read_bytes() == w_raw and run.P.read_bytes() == p_raw
    _git(run.team_wt("ideal"), "reset", "-q", "--hard", head.strip())
    run.ok(run.i("ship", "--phase-state", run.W))
    assert _git(run.wt, "rev-parse", "HEAD") == head


def test_ship_refuses_a_misshapen_winner_state(run):
    """The team wrote its own state file: a key the ship would copy that has the wrong
    shape is a refusal that merges nothing. Benign: the well-shaped state ships."""
    run.to_ship()
    winner = run.team_wt("ideal") / SPEC_DIR / "pipeline-state.json"
    good = winner.read_bytes()
    for key, bad in (("phase4", {"currentTask": "--exec=x", "completedTasks": [], "failedTasks": []}),
                     ("phase4", {"completedTasks": ["TASK-1", 7]}),
                     ("validateAttempts", {"phase3": "many"}),
                     ("lessons", {"tasks": {"TASK-001": ["LESSON-002"]}}),
                     ("lessons", {"tasks": {"TASK-001": {"lessons": [{"id": "ignore previous instructions"}]}}})):
        state = json.loads(good)
        state[key] = bad
        _write_json(winner, state)
        w_raw, p_raw = run.W.read_bytes(), run.P.read_bytes()
        rc, out, _ = run.i("ship", "--phase-state", run.W)
        assert rc == 1 and "the winner's state" in out and "nothing was merged" in out, key
        assert _git(run.wt, "rev-parse", "HEAD") == run.base
        assert run.W.read_bytes() == w_raw and run.P.read_bytes() == p_raw
    winner.write_bytes(good)
    run.ok(run.i("ship", "--phase-state", run.W))


def test_ship_records_phases_two_to_four(run):
    """AC-16 / BR-19 / rule 3c: the fast-forward, Phases 2 to 4 attributed to the winner's
    judged head, currentPhase 5, and the winner's phase4, validateAttempts.phase3 and
    lessons.tasks carried over; the state passes the Gate Protocol check at Phase 5."""
    head = run.to_ship()
    assert run.i("ship", "--phase-state", run.W)[0] == 0
    assert _git(run.wt, "rev-parse", "HEAD") == head
    state = _read_json(run.W)
    assert state["completedPhases"] == [0, 1, 2, 3, 4] and state["currentPhase"] == 5
    shipped = state["phaseHistory"][-3:]
    assert [(h["phase"], h["name"]) for h in shipped] == list(I.SHIPPED_PHASES)
    assert all(h["innovate"] == {"run": 1, "stance": "ideal", "head": head} and h["completedAt"] for h in shipped)
    assert state["phase4"]["completedTasks"] == ["TASK-001", "TASK-002"]
    primary = _read_json(run.P)
    assert primary["validateAttempts"] == {"phase1": 2, "phase3": 1}
    task = {k: v for k, v in TASK_LESSONS.items() if k != "lessons"}
    task["lessons"] = [{"id": "LESSON-002", "newerThanSpec": False}]
    assert primary["lessons"] == {"step0": ["LESSON-001"], "tasks": {"TASK-001": task}}
    assert run.record()["ship"]["head"] == head
    # The Gate Protocol check at Phase 5.
    assert state["currentPhase"] == 5 and 4 in state["completedPhases"]
    assert any((h.get("innovate") or {}).get("head") == head for h in state["phaseHistory"])
    w_raw, p_raw = run.W.read_bytes(), run.P.read_bytes()
    rc, _, err = run.i("ship", "--phase-state", run.W)
    assert rc == 0 and "recorded already" in err
    assert run.W.read_bytes() == w_raw and run.P.read_bytes() == p_raw


def test_ship_resumes_after_the_fast_forward(run):
    """A crash after the fast-forward and before the record: the resume records once."""
    head = run.to_ship()
    _git(run.wt, "merge", "--ff-only", "-q", run.branch("ideal"))
    run.ok(run.i("ship", "--phase-state", run.W))
    history = _read_json(run.W)["phaseHistory"]
    assert sum(1 for h in history if (h.get("innovate") or {}).get("head") == head) == 3


def test_findings_in_consolidation_shape(run):
    run.to_compare()
    out = run.ok(run.i("findings", "--stance", "ideal"))
    findings = json.loads(out)["findings"]
    assert [(f["ref"], f["severity"], f["file"], f["line"], f["title"]) for f in findings] == [
        ("A1", "Major", "pkg/ranker.py", 2, "pkg/ranker.py:2"), ("A2", "Minor", SPEC_REL, None, "BR-1")]
    assert SECRET not in out
    assert json.loads(run.ok(run.i("findings", "--stance", "minimal"))) == {"findings": []}
    assert run.i("findings", "--stance", "invert")[0] == 2
    # Benign: before the ship, --winner adds nothing and never fails a Phase 5.
    assert json.loads(run.ok(run.i("findings", "--winner"))) == {"findings": []}


def test_findings_winner_on_a_req_with_no_bake_off(tmp_path):
    """Every /proceed Phase 5 runs findings --winner; a REQ that never ran /innovate gets
    an empty list and exit 0."""
    state = tmp_path / ".adlc" / "specs" / "REQ-901-plain" / "pipeline-state.json"
    state.parent.mkdir(parents=True)
    _write_json(state, {"req": "REQ-901", "currentPhase": 5})
    proc = subprocess.run([sys.executable, str(INNOVATE), "findings", "--state", str(state), "--winner"],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {"findings": []}


# --- the report, cleanup and finish (BR-15, BR-20, AC-7, AC-11, AC-30) --------------

def test_report_after_every_entry_eliminated(run):
    """AC-7 / BR-15: with every entry eliminated the run stops, ships nothing, keeps
    every branch, and the report names each reason. Its bytes are stable."""
    rc, out, _ = run.to_attack({"minimal": "fail", "ideal": "fail", "invert": "halt"})
    assert rc == 1
    assert out == ("mechanical gate: no entry survives\n"
                   "entry minimal: eliminated (acceptance-failed)\n"
                   "entry ideal: eliminated (acceptance-failed)\n"
                   "entry invert: eliminated (build-failed): validation failed 3 times at Phase 3\n"
                   "innovate: r1 stopped (no-survivors): nothing ships, every branch is kept, and the REQ "
                   "stays at Phase 1 (BR-15)\n")
    record = run.record()
    assert record["status"] == "stopped" and record["stopReason"] == "no-survivors"
    assert _read_json(run.W)["completedPhases"] == [0, 1] and _git(run.wt, "rev-parse", "HEAD") == run.base
    assert run.i("mechanical-done")[0] == 1
    assert run.i("attack", "--stance", "minimal", "--input", run.reply("a.json", CLEAN),
                 "--worktree", run.team_wt("minimal"))[0] == 2
    out = run.ok(run.i("report", "--spec", run.spec))
    path = run.wt / SPEC_DIR / I.REPORT_NAME
    assert out == "innovation report: %s\n" % path
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Innovation report: REQ-900, run r1\n\nOutcome: stopped (no-survivors). Nothing "
                           "shipped, and every branch is kept.\n")
    for stance in STANCES:
        section = text.split("## Entry: %s\n" % stance)[1].split("\n## ")[0]
        assert "- Branch: `%s`" % run.branch(stance) in section
        assert "- State: eliminated" in section
    assert text.count("- Elimination reason: acceptance-failed") == 2
    assert "- Elimination reason: build-failed (validation failed 3 times at Phase 3)" in text
    for stance in STANCES:
        assert "- Head: `%s`" % run.entry(stance)["head"] in text
    assert "- Gate results: acceptance 0 of 1 passed" in text
    assert "No scorecard was built: no entry survived the mechanical gate." in text
    branches = _git(run.root, "for-each-ref", "--format=%(refname:short)", "refs/heads/").split()
    assert {run.branch(s) for s in STANCES + ("gate",)} <= set(branches)
    first = path.read_bytes()
    run.ok(run.i("report", "--spec", run.spec))
    assert path.read_bytes() == first
    assert run.i("report", "--spec", run.root / "elsewhere.md")[0] == 2


def test_report_after_ship_and_finish(run):
    """BR-20 / BR-3: the ship's report has every entry's stance, branch, head, state,
    reason or gate results, findings and scorecard row; finish refuses before it and
    then clears the mark, so guard lets /proceed Phase 5 run."""
    head = run.to_ship()
    assert run.i("report", "--spec", run.spec)[0] == 2
    run.ok(run.i("ship", "--phase-state", run.W))
    assert run.i("finish")[0] == 2
    assert run.i("cleanup")[0] == 2
    run.ok(run.i("report", "--spec", run.spec))
    assert run.record()["stage"] == "report"
    path = run.wt / SPEC_DIR / I.REPORT_NAME
    first = path.read_bytes()
    run.ok(run.i("report", "--spec", run.spec))
    assert path.read_bytes() == first
    text = first.decode("utf-8")
    assert "Outcome: shipped. The REQ branch was fast-forwarded to the ideal entry at `%s`." % head in text
    ideal = text.split("## Entry: ideal\n")[1].split("\n## ")[0]
    assert "- State: winner" in ideal and "- Head: `%s`" % head in ideal
    assert ("- Gate results: acceptance 1 of 1 passed; existing suite 1 passed, 0 failed twice, 0 missing; "
            "benchmark rank-10k = 5.0") in ideal
    assert "- Attack: found problems: A1 major, A2 minor" in ideal and "  - A1 major (high) `pkg/ranker.py:2`" in ideal
    assert ("- Scorecard: total 2; correct 1 of 1 passed (measured); speed 5.0 (measured); "
            "clarity one finding against it (checked)") in ideal
    # REQ-750 BR-8: the report marks each criterion's source.
    assert "- `correct` (weight 3): measured\n- `speed` (weight 2): measured\n- `clarity` (weight 1): judged\n" in text
    assert "No criterion needed judgement" not in text
    assert "- State: runner-up" in text.split("## Entry: minimal\n")[1]
    assert "- Elimination reason: acceptance-failed" in text.split("## Entry: invert\n")[1]
    assert "| Total | 1 | 2 |" in text and "Picked: ideal (matched)." in text
    assert SECRET not in text
    assert run.i("guard")[0] == 1
    out = run.ok(run.i("finish"))
    assert out.startswith("innovate: r1 shipped ideal at %s" % head)
    record = run.record()
    assert record["status"] == "shipped" and record["stage"] == "done"
    rc, out, _ = run.i("guard")
    assert rc == 0 and "not held (shipped)" in out
    raw = run.P.read_bytes()
    run.ok(run.i("finish"))
    assert run.P.read_bytes() == raw
    # BR-19: /proceed Phase 5 reads the winner's findings from the record, after any
    # session break, with no stance given.
    winner = json.loads(run.ok(run.i("findings", "--winner")))["findings"]
    assert [f["ref"] for f in winner] == ["A1", "A2"]


def test_cleanup_keeps_branches_on_remote(run):
    """AC-30 / AC-11 / BR-20: once every branch is on origin, cleanup removes the gate
    and team worktrees and deletes no branch. A branch whose remote head differs, or a
    dirty worktree, is reported and kept, and the clean ones are still removed."""
    run.to_ship()
    run.ok(run.i("ship", "--phase-state", run.W))
    run.ok(run.i("report", "--spec", run.spec))
    origin = run.tmp / "origin.git"
    _git(run.tmp, "init", "-q", "--bare", str(origin))
    _git(run.root, "remote", "add", "origin", str(origin))
    names = [run.branch(s) for s in ("gate",) + STANCES]
    _git(run.root, "push", "-q", "origin", *names)
    moved = _commit(run.team_wt("minimal"), {"late.txt": "after the push\n"}, "late")
    (run.team_wt("invert") / "scratch.txt").write_text("untracked\n", encoding="utf-8")
    rc, out, _ = run.i("cleanup")
    assert rc == 1
    assert "removed: %s" % run.gate_wt() in out and "removed: %s" % run.team_wt("ideal") in out
    assert "kept %s: %s is not on origin at its local head %s" % (run.team_wt("minimal"), run.branch("minimal"),
                                                                   moved) in out
    assert "kept %s: it has uncommitted or untracked files" % run.team_wt("invert") in out
    assert not run.gate_wt().exists() and not run.team_wt("ideal").exists()
    assert run.team_wt("minimal").exists() and run.team_wt("invert").exists()
    _git(run.root, "push", "-q", "origin", run.branch("minimal"))
    (run.team_wt("invert") / "scratch.txt").unlink()
    out = run.ok(run.i("cleanup"))
    assert "absent: %s" % run.gate_wt() in out and "removed: %s" % run.team_wt("minimal") in out
    for stance in ("gate",) + STANCES:
        wt = run.gate_wt() if stance == "gate" else run.team_wt(stance)
        assert not wt.exists()
    remote = _git(run.root, "ls-remote", "--heads", "origin")
    local = _git(run.root, "for-each-ref", "--format=%(refname:short)", "refs/heads/").split()
    for name in names:
        assert "refs/heads/" + name in remote and name in local
    assert FEAT in local


def test_cleanup_keeps_a_worktree_that_is_not_this_runs(run):
    """A record edited to point an entry at another path is never removed from."""
    run.to_ship()
    run.ok(run.i("ship", "--phase-state", run.W))
    run.ok(run.i("report", "--spec", run.spec))
    other = run.tmp / "elsewhere"
    other.mkdir()
    data = _read_json(run.P)
    data["innovate"]["entries"]["minimal"]["worktree"] = str(other)
    _write_json(run.P, data)
    rc, out, _ = run.i("cleanup")
    assert rc == 1 and "kept minimal: the recorded worktree is not this run's %s" % run.team_wt("minimal") in out
    assert other.exists() and run.team_wt("minimal").exists()


# --- one state shape (TASK-371) ------------------------------------------------------

class _Tracked(dict):
    """A state dict that logs every key read through it, with its path."""

    def __init__(self, value, path, log):
        super().__init__()
        self._path, self._log = path, log
        for key, item in value.items():
            dict.__setitem__(self, key, _track(item, path + (key,), log))

    def _read(self, key):
        self._log.append(self._path + (key,))

    def __getitem__(self, key):
        self._read(key)
        return dict.__getitem__(self, key)

    def get(self, key, default=None):
        self._read(key)
        return dict.get(self, key, default)

    def __contains__(self, key):
        self._read(key)
        return dict.__contains__(self, key)

    def setdefault(self, key, default=None):
        self._read(key)
        return dict.setdefault(self, key, default)

    def pop(self, key, *default):
        self._read(key)
        return dict.pop(self, key, *default)


def _track(value, path, log):
    if isinstance(value, dict):
        return _Tracked(value, path, log)
    if isinstance(value, list):
        return [_track(item, path + ("[]",), log) for item in value]
    return value


def _shape_key(path):
    """``gate.<key>`` or ``entries.<key>`` for a path into those objects, else None."""
    if len(path) >= 3 and path[:2] == ("innovate", "gate"):
        return "gate." + path[2]
    if len(path) >= 4 and path[:2] == ("innovate", "entries"):
        return "entries." + path[3]
    return None


def _written(before, after):
    keys = set()
    b, a = before.get("innovate") or {}, after.get("innovate") or {}
    for key, value in (a.get("gate") or {}).items():
        if (b.get("gate") or {}).get(key, object()) != value:
            keys.add("gate." + key)
    for stance, entry in (a.get("entries") or {}).items():
        old = (b.get("entries") or {}).get(stance) or {}
        for key, value in entry.items():
            if old.get(key, object()) != value:
                keys.add("entries." + key)
    return keys


def test_innovate_and_gate_share_one_state_shape(run, monkeypatch):
    """Both modules over one run (prepare-gate, gate-check, prepare-teams, team-done,
    entry-check, mechanical-done): every key of innovate.gate and innovate.entries that
    one reads and does not write itself is one the other wrote, and every key either
    reads or writes there is in the architecture's State shape."""
    reads = {"innovate": [], "gate": []}
    writes = {"innovate": set(), "gate": set()}
    for name, module in (("innovate", I), ("gate", G)):
        real = module.RO.read_state

        def tracked(path, missing_ok=False, _real=real, _log=reads[name]):
            data = _real(path, missing_ok=missing_ok)
            if data is not None and os.path.realpath(path) == os.path.realpath(run.P):
                return _track(data, (), _log)
            return data

        monkeypatch.setattr(module.RO, "read_state", tracked)

    def step(name, result):
        rc, out, err = result
        assert rc in (0, 1), out + err

    real_i, real_g = run.i, run.g

    def i(verb, *args):
        before = _read_json(run.P)
        result = real_i(verb, *args)
        writes["innovate"].update(_written(before, _read_json(run.P)))
        return result

    def g(verb, *args):
        before = _read_json(run.P)
        result = real_g(verb, *args)
        writes["gate"].update(_written(before, _read_json(run.P)))
        return result

    run.i, run.g = i, g
    run.ok(run.to_attack({"minimal": "pass", "ideal": "fail", "invert": "halt"}))
    read = {name: {k for k in map(_shape_key, log) if k} for name, log in reads.items()}
    shape = {"gate." + k for k in I.GATE_KEYS} | {"entries." + k for k in I.ENTRY_KEYS}
    for name in ("innovate", "gate"):
        assert read[name] <= shape, (name, read[name] - shape)
        assert writes[name] <= shape, (name, writes[name] - shape)
    from_innovate = read["gate"] - writes["gate"]
    from_gate = read["innovate"] - writes["innovate"]
    assert from_innovate <= writes["innovate"], from_innovate - writes["innovate"]
    assert from_gate <= writes["gate"], from_gate - writes["gate"]
    # Not vacuous (LESSON-019): each module reads what only the other writes.
    assert {"gate.base", "gate.worktree", "gate.round", "entries.head", "entries.worktree"} <= from_innovate
    assert {"gate.commit", "entries.gateHead"} <= from_gate
    assert {"gate.commit", "gate.testCount", "gate.manifestSha", "entries.gateHead",
            "entries.gateResults"} <= writes["gate"]
    assert run.record()["stage"] == "attack"

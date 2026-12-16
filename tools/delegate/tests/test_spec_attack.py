"""REQ-740 TASK-359 — tools/delegate/spec_attack.py, what the Phase-1 adversary attack may do.

Every subcommand runs through ``main(argv)`` against a real git checkout built in
``tmp_path``, with a committed spec, so the spec, the report and the arbiter's
evidence are read at a real ``HEAD``. The adversary's and the arbiter's replies
are recorded fixtures, never live ones. Each refusal has a must-fire case and a
benign neighbour that passes.
"""
import ast
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "tools" / "delegate" / "spec_attack.py"


def _load():
    spec = importlib.util.spec_from_file_location("spec_attack_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S = _load()

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

_GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@e"}

SPEC_DIR = ".adlc/specs/REQ-900-fixture"
SPEC_REL = SPEC_DIR + "/requirement.md"
REPORT_REL = SPEC_DIR + "/adversary-report.md"
SPEC_TEXT = """---
id: REQ-900
---

## Business Rules

- [ ] BR-1: An operator may delete a record.
- [ ] BR-2: A deleted record is gone.

## Acceptance Criteria

- [ ] A delete removes the record.

## Open Questions

- [ ] Should a delete be undoable?
"""
#: A line of the spec at HEAD that exists (BR-1).
SPEC_CITE = SPEC_REL + ":7"


def _git(root, *args):
    env = dict(os.environ, **_GIT_ENV)
    return subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args],
                          check=True, env=env, capture_output=True, text=True).stdout


def _commit(root, files, message="files"):
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)


@pytest.fixture
def ctx(tmp_path):
    """A checkout with the spec committed; the state file and reply files live in
    the spec directory, as they do in a run."""
    root = tmp_path / "wt"
    root.mkdir()
    _git(root, "init", "-q")
    _commit(root, {SPEC_REL: SPEC_TEXT, "src/app.py": "".join("line %d\n" % i for i in range(1, 11))})
    spec_dir = root / SPEC_DIR
    state = spec_dir / "pipeline-state.json"
    state.write_text(json.dumps({
        "req": "REQ-900",
        "repos": {"wt": {"primary": True, "worktree": str(root), "touched": True}},
        "validateAttempts": {"phase1": 2, "phase3": 0},
    }, indent=2), encoding="utf-8")
    return {"root": root, "tmp": tmp_path, "dir": spec_dir, "spec": root / SPEC_REL, "state": state}


def _state(ctx):
    return json.loads(ctx["state"].read_text(encoding="utf-8"))


def _record_of(ctx):
    return _state(ctx).get("specAttack")


def _bytes(ctx):
    return ctx["state"].read_bytes()


def _set_state(ctx, **keys):
    data = _state(ctx)
    data.update(keys)
    ctx["state"].write_text(json.dumps(data, indent=2), encoding="utf-8")


def _main(capsys, *args):
    rc = S.main([str(a) for a in args])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def _write(ctx, name, value):
    path = ctx["dir"] / name
    if isinstance(value, bytes):
        path.write_bytes(value)
    else:
        path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
    return path


def _finding(severity="major", location="BR-1", scenario="nothing says who may delete",
             confidence="high", refutation="looked for a permission rule; none"):
    return {"severity": severity, "confidence": confidence, "location": location,
            "breakScenario": scenario, "refutationAttempt": refutation}


def _coverage():
    return {"lensesRun": ["omissions", "untestable rules"],
            "lensesSkipped": [{"lens": "contradictory rules", "reason": "two rules only"}],
            "rules": [{"rule": "BR-1", "status": "attacked"},
                      {"rule": "BR-2", "status": "not-attacked", "reason": "restates BR-1"},
                      {"rule": "AC-1", "status": "attacked"}]}


def _reply(*findings):
    return {"verdict": "found problems" if findings else "could not find a problem",
            "findings": list(findings), "coverage": _coverage()}


def _record(capsys, ctx, reply):
    path = _write(ctx, "adversary-reply.json", reply)
    return _main(capsys, "record", "--state", ctx["state"], "--input", path, "--spec", ctx["spec"],
                 "--worktree", ctx["root"])


def _propose(capsys, ctx, proposals):
    path = _write(ctx, "adversary-dispositions.json", proposals)
    return _main(capsys, "propose", "--state", ctx["state"], "--input", path)


def _p(ref, disposition, note=""):
    entry = {"ref": ref, "disposition": disposition}
    if note is not None:
        entry["note"] = note
    return entry


def _v(ref, verdict, evidence=(), severity="Major", reason="the spec covers it"):
    return {"ref": ref, "verdict": verdict, "severity": severity, "evidence": list(evidence), "reason": reason}


def _judge(capsys, ctx, reply):
    path = _write(ctx, "adversary-verdicts.json", reply)
    return _main(capsys, "judge", "--state", ctx["state"], "--worktree", ctx["root"], "--input", path)


def _report_and_commit(capsys, ctx, spec_text=None):
    rc, _, err = _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])
    assert rc == 0, err
    files = {} if spec_text is None else {SPEC_REL: spec_text}
    _commit(ctx["root"], files, "fix pass")


def _settle(capsys, ctx):
    return _main(capsys, "settle", "--state", ctx["state"], "--spec", ctx["spec"], "--worktree", ctx["root"])


def _to_judged(capsys, ctx, findings, proposals):
    assert _record(capsys, ctx, _reply(*findings))[0] == 0
    assert _propose(capsys, ctx, proposals)[0] == 0
    _main(capsys, "scope", "--state", ctx["state"])


def _check(capsys, ctx):
    return _main(capsys, "check", "--state", ctx["state"])


# --- the module itself --------------------------------------------------------

def test_vocabularies_are_closed():
    assert S.STATUSES == ("ran", "skipped")
    assert S.SKIP_REASONS == ("disabled-by-config", "lite-lane", "invalid-output")
    assert S.STAGES == ("attacked", "proposed", "judged", "fixed", "questions", "answered", "done")
    assert S.SEVERITIES == ("critical", "major", "minor")
    assert S.CONFIDENCES == ("high", "medium", "low")
    assert S.DISPOSITIONS == ("fixed", "declined", "deferred", "open-question")
    assert S.REF_PATTERN == "^A[0-9]{1,4}$"
    assert set(S.JUDGE_SKIP_REASONS) <= set(S.A.SKIP_REASONS)
    assert S.CF is S.A.CF and S.RO is S.A.RO


def test_no_subprocess_import(tmp_path):
    """BR-14 / LESSON-718: stdlib only, loads by path with nothing on sys.path, and
    imports no subprocess: every git read is cross_family.Tree's."""
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert imported == {"argparse", "hashlib", "importlib", "json", "os", "posixpath", "re", "sys",
                        "tempfile"}
    assert "subprocess" not in SCRIPT.read_text(encoding="utf-8").split('"""', 2)[2]
    probe = ("import importlib.util, sys\n"
             "s = importlib.util.spec_from_file_location('sa', sys.argv[1])\n"
             "m = importlib.util.module_from_spec(s); s.loader.exec_module(m)\n"
             "print(m.STAGES[0], m.summary({}))\n")
    proc = subprocess.run([sys.executable, "-I", "-c", probe, str(SCRIPT)], cwd=str(tmp_path),
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.split() == ["attacked", "None"]


def test_unknown_or_missing_subcommand_is_usage(capsys):
    assert _main(capsys)[0] == 2
    assert _main(capsys, "attack")[0] == 2


def test_nothing_runs_in_the_worktree(ctx):
    """A planted json.py, conftest.py and pytest.py in the tree under review are never imported."""
    marker = ctx["tmp"] / "executed"
    payload = "open(%r, 'a').write(__name__ + '\\n')\n" % str(marker)
    _commit(ctx["root"], {"json.py": payload, "conftest.py": payload, "pytest.py": payload}, "hostile")
    reply = _write(ctx, "adversary-reply.json", _reply(_finding()))
    proc = subprocess.run([sys.executable, str(SCRIPT), "record", "--state", str(ctx["state"]),
                           "--input", str(reply), "--spec", str(ctx["spec"]), "--worktree", str(ctx["root"])],
                          cwd=str(ctx["root"]), capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert not marker.exists(), marker.read_text()


# --- skip, reset ---------------------------------------------------------------

def test_skip_disabled_by_config(capsys, ctx):
    """AC-8 / BR-8: the skip is recorded with its reason, and the PR section says so in one line."""
    rc, out, err = _main(capsys, "skip", "--state", ctx["state"], "--reason", "disabled-by-config")
    assert (rc, out, err) == (0, "", "/proceed: spec attack skipped: disabled-by-config\n")
    record = _record_of(ctx)
    assert record["status"] == "skipped" and record["skipReason"] == "disabled-by-config"
    assert set(record) == {"status", "skipReason", "at"}
    before = _bytes(ctx)
    rc, _, err = _main(capsys, "skip", "--state", ctx["state"], "--reason", "lite-lane")
    assert rc == 0 and err.endswith("disabled-by-config\n"), "a skip keeps its one recorded reason"
    assert _bytes(ctx) == before
    rc, out, _ = _main(capsys, "pr-section", "--state", ctx["state"])
    assert out == "## Adversary\n\nThe adversary did not attack the spec: skipped (disabled-by-config).\n"
    assert _check(capsys, ctx)[:2] == (0, "spec attack: skipped (disabled-by-config); nothing to check\n")
    assert S.summary(_state(ctx))["attack"] == "skipped:disabled-by-config"


def test_skip_refuses_when_an_attack_ran(capsys, ctx):
    _record(capsys, ctx, _reply())
    before = _bytes(ctx)
    for reason in S.SKIP_REASONS:
        rc, _, err = _main(capsys, "skip", "--state", ctx["state"], "--reason", reason)
        assert rc == 2 and "never replaces" in err
    assert _bytes(ctx) == before


def test_skip_takes_only_its_reasons(capsys, ctx):
    assert _main(capsys, "skip", "--state", ctx["state"], "--reason", "subagent-mode")[0] == 2
    assert "specAttack" not in _state(ctx)


def test_reset_clears_only_lite_skip(capsys, ctx):
    """BR-7: escalation removes a lite-lane skip, so the attack runs; any other record stays."""
    _main(capsys, "skip", "--state", ctx["state"], "--reason", "lite-lane")
    rc, out, _ = _main(capsys, "reset", "--state", ctx["state"], "--reason", "lite-lane")
    assert rc == 0 and "cleared" in out
    assert "specAttack" not in _state(ctx)
    assert _record(capsys, ctx, _reply(_finding()))[0] == 0
    assert _record_of(ctx)["status"] == "ran"
    before = _bytes(ctx)
    rc, out, _ = _main(capsys, "reset", "--state", ctx["state"], "--reason", "lite-lane")
    assert rc == 0 and "nothing to reset (the record is ran)" in out
    assert _bytes(ctx) == before
    _set_state(ctx, specAttack={"status": "skipped", "skipReason": "disabled-by-config", "at": "x"})
    before = _bytes(ctx)
    assert _main(capsys, "reset", "--state", ctx["state"], "--reason", "lite-lane")[0] == 0
    assert _bytes(ctx) == before
    assert _main(capsys, "reset", "--state", ctx["state"], "--reason", "disabled-by-config")[0] == 2


def test_record_after_a_lite_skip_says_reset_first(capsys, ctx):
    _main(capsys, "skip", "--state", ctx["state"], "--reason", "lite-lane")
    rc, _, err = _record(capsys, ctx, _reply(_finding()))
    assert rc == 2 and "reset it first" in err


# --- record ------------------------------------------------------------------

def test_record_stores_base_and_refs_in_order(capsys, ctx):
    rc, out, err = _record(capsys, ctx, _reply(_finding("Critical", "BR-1"), _finding("minor", "AC-1", "x"),
                                               _finding("MAJOR", "BR-2", confidence="Low")))
    assert rc == 0 and err == ""
    record = _record_of(ctx)
    assert record["status"] == "ran" and record["stage"] == "attacked"
    assert record["spec"] == SPEC_REL
    assert record["base"] == hashlib.sha256(SPEC_TEXT.encode()).hexdigest()
    assert record["verdict"] == "found problems"
    assert [(f["ref"], f["severity"], f["confidence"]) for f in record["findings"]] == [
        ("A1", "critical", "high"), ("A2", "minor", "high"), ("A3", "major", "low")]
    assert record["coverage"]["rules"][1] == {"rule": "BR-2", "status": "not-attacked", "reason": "restates BR-1"}
    assert out.splitlines() == [
        "adversary: found problems, 3 findings",
        "A1 critical BR-1 (high): nothing says who may delete",
        "A2 minor AC-1 (high): x",
        "A3 major BR-2 (low): nothing says who may delete",
    ]


def test_record_refuses_a_spec_that_differs_from_head(capsys, ctx):
    """The arbiter judges the spec at HEAD, so an uncommitted edit is refused (exit 2)."""
    ctx["spec"].write_text(SPEC_TEXT + "- [ ] BR-3: added after the commit.\n", encoding="utf-8")
    rc, _, err = _record(capsys, ctx, _reply(_finding()))
    assert rc == 2 and "differs from HEAD" in err
    assert "specAttack" not in _state(ctx)
    _commit(ctx["root"], {}, "commit the edit")
    assert _record(capsys, ctx, _reply(_finding()))[0] == 0


def test_record_refuses_an_uncommitted_or_outside_spec(capsys, ctx):
    other = ctx["root"] / SPEC_DIR / "draft.md"
    other.write_text("x\n", encoding="utf-8")
    path = _write(ctx, "adversary-reply.json", _reply())
    rc, _, err = _main(capsys, "record", "--state", ctx["state"], "--input", path, "--spec", other,
                       "--worktree", ctx["root"])
    assert rc == 2 and "no blob at HEAD" in err
    outside = ctx["tmp"] / "requirement.md"
    outside.write_text(SPEC_TEXT, encoding="utf-8")
    rc, _, err = _main(capsys, "record", "--state", ctx["state"], "--input", path, "--spec", outside,
                       "--worktree", ctx["root"])
    assert rc == 2 and "not inside the worktree" in err
    assert "specAttack" not in _state(ctx)


def test_could_not_find_a_problem_records_no_findings(capsys, ctx):
    """AC-2: the verdict is recorded with no findings, the spec is not changed, so no
    re-validation is asked for, Phase 1 can end, and the PR section says so."""
    rc, out, _ = _record(capsys, ctx, _reply())
    assert rc == 0 and out == "adversary: could not find a problem, 0 findings\n"
    record = _record_of(ctx)
    assert (record["status"], record["stage"], record["verdict"], record["findings"]) == (
        "ran", "attacked", "could not find a problem", [])
    assert _propose(capsys, ctx, [])[0] == 0
    rc, out, _ = _main(capsys, "scope", "--state", ctx["state"])
    assert (rc, out) == (0, '{"findings":[]}\n') and _record_of(ctx)["stage"] == "judged"
    _report_and_commit(capsys, ctx)
    rc, out, _ = _settle(capsys, ctx)
    assert rc == 0 and "the spec is unchanged" in out
    record = _record_of(ctx)
    assert record["stage"] == "fixed" and record["specChanged"] is False and "revalidateFrom" not in record
    assert _main(capsys, "done", "--state", ctx["state"])[:2] == (0, "spec attack: done\n")
    assert _check(capsys, ctx)[:2] == (0, "spec attack findings: none outstanding\n")
    rc, out, _ = _main(capsys, "pr-section", "--state", ctx["state"])
    assert out == ("## Adversary\n\nVerdict: could not find a problem. No findings.\n\n"
                   "Report: `%s`\n" % REPORT_REL)
    assert S.summary(_state(ctx)) == {
        "attack": "ran", "verdict": "could not find a problem", "critical": "0", "major": "0", "minor": "0",
        "fixed": "0", "declined": "0", "deferred": "0", "openQuestions": "0", "revalidations": "0"}


@pytest.mark.parametrize("reply", [
    "not json",
    json.dumps([]),
    json.dumps({"verdict": "found problems", "findings": []}),
    json.dumps(dict(_reply(), extra=1)),
    json.dumps(dict(_reply(), verdict="there is no problem")),
    json.dumps({"verdict": "found problems", "findings": [], "coverage": _coverage()}),
    json.dumps({"verdict": "could not find a problem", "findings": [_finding()], "coverage": _coverage()}),
    json.dumps(_reply(_finding(severity="high"))),
    json.dumps(_reply(_finding(severity="nit"))),
    json.dumps(_reply(_finding(confidence="certain"))),
    json.dumps(_reply(dict(_finding(), title="a title"))),
    json.dumps(_reply(_finding(scenario=""))),
    json.dumps(_reply(_finding(location="   "))),
    json.dumps(_reply(dict(_finding(), refutationAttempt=None))),
    json.dumps(_reply(*[_finding()] * 101)),
    json.dumps(dict(_reply(), coverage={"lensesRun": []})),
    json.dumps(dict(_reply(), coverage=dict(_coverage(), lensesRun=[""]))),
    json.dumps(dict(_reply(), coverage=dict(_coverage(), lensesSkipped=[{"lens": "x"}]))),
    json.dumps(dict(_reply(), coverage=dict(_coverage(), rules=[{"rule": "BR-0", "status": "attacked"}]))),
    json.dumps(dict(_reply(), coverage=dict(_coverage(), rules=[{"rule": "BR-1", "status": "skipped"}]))),
    json.dumps(dict(_reply(), coverage=dict(_coverage(), rules=[{"rule": "BR-1", "status": "not-attacked"}]))),
    '{"verdict": "could not find a problem", "verdict": "found problems", "findings": [], "coverage": {}}',
    b"\xff\xfe not utf-8",
    "x" * (1024 * 1024 + 1),
], ids=lambda reply: "reply-%d" % len(reply))
def test_invalid_output_is_skipped(capsys, ctx, reply):
    """ADR-3 / BR-9: a reply that does not parse or fails the shape (a 'found problems'
    verdict with no findings, a severity outside the vocabulary, ...) records skipped /
    invalid-output and exits 3; a second record applies nothing."""
    rc, out, err = _record(capsys, ctx, reply)
    assert rc == 3
    assert err == "/proceed: spec attack skipped: invalid-output\n"
    assert out.startswith("adversary reply not recorded: ") and out.count("\n") == 1
    record = _record_of(ctx)
    assert (record["status"], record["skipReason"]) == ("skipped", "invalid-output")
    before = _bytes(ctx)
    rc, _, err = _record(capsys, ctx, _reply(_finding()))
    assert (rc, err) == (3, "/proceed: spec attack skipped: invalid-output\n"), "no retry until a reply suits"
    assert _bytes(ctx) == before
    assert _check(capsys, ctx)[0] == 0


@pytest.mark.parametrize("reply", [
    "```json\n%s\n```\n" % json.dumps(_reply(_finding())),
    "\n  %s  \n" % json.dumps(_reply(_finding("Critical", confidence="MEDIUM"))),
    json.dumps(dict(_reply(), coverage={"lensesRun": [], "lensesSkipped": [], "rules": []})),
    json.dumps(dict(_reply(), coverage=dict(_coverage(), rules=[{"rule": "AC-12", "status": "attacked",
                                                                 "reason": "read in full"}]))),
])
def test_valid_reply_shapes_are_accepted(capsys, ctx, reply):
    """Benign neighbours: one enclosing fence, surrounding space, any case of a
    severity or confidence, empty coverage lists, a reason on an attacked rule."""
    rc, _, err = _record(capsys, ctx, reply)
    assert rc == 0 and err == ""
    assert _record_of(ctx)["status"] == "ran"


def test_record_is_idempotent_on_resume(capsys, ctx):
    """BR-2 / AC-9: a resume after the attack prints the recorded findings again,
    writes nothing and never applies a second reply, at every later stage too."""
    rc, first, _ = _record(capsys, ctx, _reply(_finding("major"), _finding("minor", "AC-1")))
    assert rc == 0
    before = _bytes(ctx)
    rc, again, err = _record(capsys, ctx, _reply())
    assert (rc, again) == (0, first) and "already recorded" in err
    assert _bytes(ctx) == before
    assert _propose(capsys, ctx, [_p("A1", "fixed"), _p("A2", "deferred", "cosmetic")])[0] == 0
    before = _bytes(ctx)
    ctx["spec"].write_text("edited on disk\n", encoding="utf-8")
    rc, again, _ = _record(capsys, ctx, _reply(_finding("critical")))
    assert (rc, again) == (0, first)
    assert _bytes(ctx) == before
    assert _record_of(ctx)["stage"] == "proposed"


def test_record_redacts_and_cuts_free_text_only(capsys, ctx):
    """Free text is redacted, cut, redacted; refs, severities and rule ids are not touched."""
    secret = "sk-" + "b" * 24
    rc, out, _ = _record(capsys, ctx, _reply(_finding(
        location="`BR-1`", scenario="<script>alert(1)</script> token %s\x1b[2J and on" % secret,
        refutation="x" * 2000)))
    assert rc == 0
    finding = _record_of(ctx)["findings"][0]
    assert finding["location"] == "BR-1"
    assert finding["breakScenario"] == "script alert(1) /script token [REDACTED] 2J and on"
    assert finding["refutationAttempt"] == "x" * S.PROSE_LIMIT
    assert secret not in out and "\x1b" not in out


def test_state_is_written_before_anything_is_printed(capsys, ctx, monkeypatch):
    writes = []
    write_state = S.RO.write_state
    monkeypatch.setattr(S.RO, "write_state", lambda path, data: (writes.append(path), write_state(path, data)))
    seen = []
    out = S._out
    monkeypatch.setattr(S, "_out", lambda line: (seen.append(_record_of(ctx)), out(line)))
    assert _record(capsys, ctx, _reply(_finding()))[0] == 0
    assert len(writes) == 1 and seen[0]["stage"] == "attacked"
    seen.clear()
    assert _propose(capsys, ctx, [_p("A1", "fixed")])[0] == 0
    assert seen[0]["stage"] == "proposed"


# --- propose -----------------------------------------------------------------

def test_propose_refuses_deferred_major(capsys, ctx):
    """BR-3: a major finding is fixed, declined for the arbiter or asked; never deferred.
    A minor one may be deferred with a reason."""
    _record(capsys, ctx, _reply(_finding("major"), _finding("minor", "AC-1")))
    before = _bytes(ctx)
    rc, out, _ = _propose(capsys, ctx, [_p("A1", "deferred", "later"), _p("A2", "deferred", "cosmetic")])
    assert rc == 1
    assert out == ("spec attack proposal refused: A1 is major and cannot be deferred: fix it, propose a "
                   "decline for the arbiter, or make it an open question\n")
    assert _bytes(ctx) == before
    rc, out, _ = _propose(capsys, ctx, [_p("A1", "fixed", "BR-1 names the operator role"),
                                        _p("A2", "deferred", "cosmetic")])
    assert rc == 0
    record = _record_of(ctx)
    assert record["stage"] == "proposed"
    assert [(f["disposition"], f.get("note")) for f in record["findings"]] == [
        ("fixed", "BR-1 names the operator role"), ("deferred", "cosmetic")]
    assert out.splitlines() == ["A1 major BR-1: fixed", "A2 minor AC-1: deferred"]


@pytest.mark.parametrize("proposals,problem", [
    ([_p("A1", "fixed"), _p("A2", "fixed"), _p("A9", "fixed")], "proposal 3 names an unknown ref A9"),
    ([_p("A1", "fixed"), _p("A2", "fixed"), _p("../x", "fixed")], "proposal 3 names an unknown ref -"),
    ([_p("A1", "fixed")], "A2 has no proposed disposition"),
    ([_p("A1", "fixed"), _p("A2", "fixed"), _p("A2", "fixed")], "proposal 3 repeats A2"),
    ([_p("A1", "declined", ""), _p("A2", "fixed")], "A1 is declined with an empty note"),
    ([_p("A1", "open-question", None), _p("A2", "fixed")], "A1 is open-question with an empty note"),
    ([_p("A1", "declined", "!!!"), _p("A2", "fixed")], "A1 is declined with an empty note"),
    ([_p("A1", "wontfix", "x"), _p("A2", "fixed")], "A1: the disposition is not one of"),
    ([_p("A1", "fixed"), _p("A2", "declined", "not a problem")], "A2 is minor: fix it or defer it"),
    ([_p("A1", "fixed"), dict(_p("A2", "fixed"), extra=1)], "proposal 2 is not {ref, disposition, note}"),
    ([_p("A1", "fixed"), _p("A2", "fixed", 3)], "A2 has a note that is not a string"),
    ({"A1": "fixed"}, "the proposals are not a JSON list"),
])
def test_propose_refuses_each_bad_proposal(capsys, ctx, proposals, problem):
    _record(capsys, ctx, _reply(_finding("major"), _finding("minor", "AC-1")))
    before = _bytes(ctx)
    rc, out, _ = _propose(capsys, ctx, proposals)
    assert rc == 1 and problem in out
    assert all(line.startswith("spec attack proposal refused: ") for line in out.splitlines())
    assert _bytes(ctx) == before


@pytest.mark.parametrize("disposition", ["fixed", "declined", "open-question"])
def test_propose_accepts_every_allowed_disposition_for_a_major(capsys, ctx, disposition):
    _record(capsys, ctx, _reply(_finding("major")))
    assert _propose(capsys, ctx, [_p("A1", disposition, "a reason")])[0] == 0


def test_propose_is_ordered(capsys, ctx):
    assert _propose(capsys, ctx, [])[0] == 2, "no record"
    _record(capsys, ctx, _reply(_finding("major")))
    assert _propose(capsys, ctx, [_p("A1", "declined", "covered")])[0] == 0
    assert _propose(capsys, ctx, [_p("A1", "fixed")])[0] == 0, "re-proposing before judge is allowed"
    assert _record_of(ctx)["findings"][0] == dict(_record_of(ctx)["findings"][0], disposition="fixed")
    assert "note" not in _record_of(ctx)["findings"][0]
    _main(capsys, "scope", "--state", ctx["state"])
    before = _bytes(ctx)
    rc, _, err = _propose(capsys, ctx, [_p("A1", "fixed")])
    assert rc == 2 and "they stand" in err
    assert _bytes(ctx) == before


# --- scope -------------------------------------------------------------------

def test_scope_prints_spec_mode_declines(capsys, ctx):
    _record(capsys, ctx, _reply(_finding("critical", "BR-1"), _finding("major", "BR-2"), _finding("minor")))
    _propose(capsys, ctx, [_p("A1", "declined", "BR-1 names the operator: %s" % SPEC_CITE),
                           _p("A2", "fixed"), _p("A3", "deferred", "minor")])
    before = _bytes(ctx)
    rc, out, _ = _main(capsys, "scope", "--state", ctx["state"])
    assert rc == 0
    assert json.loads(out) == {"mode": "spec", "findings": [{
        "ref": "A1", "file": SPEC_REL, "severity": "Critical", "location": "BR-1",
        "breakScenario": "nothing says who may delete",
        "proposedDecline": "BR-1 names the operator: %s" % SPEC_CITE}]}
    assert _bytes(ctx) == before, "a non-empty scope is printed, not recorded"
    assert _record_of(ctx)["stage"] == "proposed"


def test_scope_is_ordered(capsys, ctx):
    _record(capsys, ctx, _reply(_finding()))
    rc, _, err = _main(capsys, "scope", "--state", ctx["state"])
    assert rc == 2 and "propose first" in err


# --- judge -------------------------------------------------------------------

def _two_declines(capsys, ctx):
    _record(capsys, ctx, _reply(_finding("critical", "BR-1"), _finding("major", "BR-2")))
    _propose(capsys, ctx, [_p("A1", "declined", "BR-1 says who"), _p("A2", "declined", "BR-2 covers it")])


def test_judge_keeps_only_refuted_declines(capsys, ctx):
    """BR-4: a refuted verdict whose every evidence entry checks out at HEAD keeps the
    decline; a refuted verdict with one entry that does not becomes a fix."""
    _two_declines(capsys, ctx)
    rc, out, err = _judge(capsys, ctx, {"verdicts": [
        _v("A1", "refuted", [SPEC_CITE, "src/app.py:3"], severity="Critical"),
        _v("A2", "refuted", [SPEC_CITE, SPEC_REL + ":400"]),
    ]})
    assert rc == 0 and err == ""
    a1, a2 = _record_of(ctx)["findings"]
    assert (a1["disposition"], a1["verdict"], a1["evidence"]) == ("declined", "refuted", [SPEC_CITE, "src/app.py:3"])
    assert "rejected" not in a1 and "proposed" not in a1
    assert (a2["disposition"], a2["proposed"], a2["verdict"]) == ("fixed", "declined", "refuted")
    assert a2["rejected"] == "evidence entry 2 of 2 does not check out at HEAD"
    assert a2["evidence"] == [SPEC_CITE] and a2["note"] == "BR-2 covers it"
    assert _record_of(ctx)["stage"] == "judged"
    assert out.splitlines() == [
        "A1 critical BR-1: declined, refuted; evidence: %s, src/app.py:3" % SPEC_CITE,
        "A2 major BR-2: fixed, the decline did not stand (evidence entry 2 of 2 does not check out at HEAD)",
    ]
    assert _check(capsys, ctx)[0] == 0


@pytest.mark.parametrize("verdicts,why", [
    ([_v("A1", "upheld")], "upheld: the spec covers it"),
    ([_v("A1", "cannot-decide")], "cannot-decide: the spec covers it"),
    ([_v("A1", "downgraded", [SPEC_CITE], severity="Minor")], "downgraded is not used in spec mode"),
    ([], "no verdict for this finding in the reply"),
    ([_v("A1", "refuted", [SPEC_CITE]), _v("A1", "refuted", [SPEC_CITE])], "the reply gave 2 verdicts"),
    ([_v("A1", "refuted", [])], "no evidence"),
    ([_v("A1", "refuted", ["src/app.py:3 and more"])], "evidence entry 1 of 1"),
    ([_v("A1", "refuted", ["untracked.md:1"])], "evidence entry 1 of 1"),
    ([_v("A2", "refuted", [SPEC_CITE])], "no verdict for this finding in the reply"),
])
def test_decline_without_refuted_becomes_fixed(capsys, ctx, verdicts, why):
    """AC-3: a proposed decline of a major finding with no refuted verdict that stands
    is refused, and the finding is fixed instead."""
    (ctx["root"] / "untracked.md").write_text("x\n", encoding="utf-8")
    _record(capsys, ctx, _reply(_finding("major")))
    _propose(capsys, ctx, [_p("A1", "declined", "the spec covers it")])
    rc, out, _ = _judge(capsys, ctx, {"verdicts": verdicts})
    assert rc == 0
    finding = _record_of(ctx)["findings"][0]
    assert (finding["disposition"], finding["proposed"]) == ("fixed", "declined")
    assert why in finding["rejected"]
    assert out.startswith("A1 major BR-1: fixed, the decline did not stand (")
    assert _check(capsys, ctx)[0] == 0


@pytest.mark.parametrize("reason", S.JUDGE_SKIP_REASONS)
def test_judge_skipped_turns_declines_into_fixes(capsys, ctx, reason):
    """AC-4 / BR-4: an arbiter that is skipped for any reason, subagent mode included,
    declines nothing: every proposed decline is fixed, and the run goes on (exit 0)."""
    _record(capsys, ctx, _reply(_finding("critical"), _finding("major", "BR-2"), _finding("minor", "AC-1")))
    _propose(capsys, ctx, [_p("A1", "declined", "covered"), _p("A2", "declined", "covered"),
                           _p("A3", "deferred", "later")])
    rc, out, _ = _main(capsys, "judge", "--state", ctx["state"], "--skipped", reason)
    assert rc == 0
    a1, a2, a3 = _record_of(ctx)["findings"]
    for finding in (a1, a2):
        assert (finding["disposition"], finding["proposed"]) == ("fixed", "declined")
        assert finding["rejected"] == "the arbiter was skipped: %s" % reason
        assert "verdict" not in finding
    assert a3["disposition"] == "deferred" and "proposed" not in a3
    assert _record_of(ctx)["stage"] == "judged"
    assert len(out.splitlines()) == 2


def test_judge_invalid_reply_fixes_every_decline(capsys, ctx):
    _two_declines(capsys, ctx)
    rc, out, err = _judge(capsys, ctx, {"verdicts": [_v("F1", "refuted", [SPEC_CITE])]})
    assert rc == 3
    assert "invalid-output" in err
    assert out.splitlines()[0] == "arbiter reply not applied: verdict 1 has a ref that is not A<number>"
    assert all(f["disposition"] == "fixed" for f in _record_of(ctx)["findings"])
    assert _record_of(ctx)["stage"] == "judged"


def test_judge_refuses_a_spec_changed_since_record(capsys, ctx):
    """The decline is judged on the spec the adversary attacked: a spec committed since
    could carry text written to win the decline (LESSON-930)."""
    _two_declines(capsys, ctx)
    _commit(ctx["root"], {SPEC_REL: SPEC_TEXT + "- [ ] BR-3: operators only.\n"}, "edit")
    before = _bytes(ctx)
    rc, _, err = _judge(capsys, ctx, {"verdicts": [_v("A1", "refuted", [SPEC_REL + ":17"])]})
    assert rc == 2 and "not the spec the adversary attacked" in err
    assert _bytes(ctx) == before
    rc, _, _ = _main(capsys, "judge", "--state", ctx["state"], "--skipped", "no-subagents")
    assert rc == 0, "a skipped judge declines nothing, so it needs no tree"


def test_judge_replays_and_writes_nothing(capsys, ctx):
    _two_declines(capsys, ctx)
    rc, first, _ = _judge(capsys, ctx, {"verdicts": [_v("A1", "upheld"), _v("A2", "upheld")]})
    assert rc == 0
    before = _bytes(ctx)
    rc, again, err = _judge(capsys, ctx, {"verdicts": [_v("A1", "refuted", [SPEC_CITE]),
                                                        _v("A2", "refuted", [SPEC_CITE])]})
    assert (rc, again) == (0, first) and "already judged" in err
    rc, again, _ = _main(capsys, "judge", "--state", ctx["state"], "--skipped", "subagent-mode")
    assert (rc, again) == (0, first)
    assert _bytes(ctx) == before
    rc, out, _ = _main(capsys, "scope", "--state", ctx["state"])
    assert (rc, out) == (0, '{"findings":[]}\n')


def test_judge_usage(capsys, ctx):
    _two_declines(capsys, ctx)
    assert _main(capsys, "judge", "--state", ctx["state"])[0] == 2
    assert _main(capsys, "judge", "--state", ctx["state"], "--skipped", "subagent-mode",
                 "--worktree", ctx["root"])[0] == 2
    assert _main(capsys, "judge", "--state", ctx["state"], "--skipped", "no-blocking-findings")[0] == 2
    assert _record_of(ctx)["stage"] == "proposed"


# --- settle, answer, done ----------------------------------------------------

def _with_question(ref, text="Who may delete a record? %s"):
    return SPEC_TEXT + "- [ ] " + (text % S.tag(ref)) + "\n"


def test_settle_records_questions(capsys, ctx):
    """BR-5: an open-question finding settles at stage questions only when the spec's
    ## Open Questions at HEAD carries an item tagged for it; specChanged compares the
    spec at HEAD with base, and revalidateFrom continues the Phase-1 attempt count."""
    _to_judged(capsys, ctx, [_finding("major"), _finding("minor", "AC-1")],
               [_p("A1", "open-question", "a product choice"), _p("A2", "fixed")])
    _report_and_commit(capsys, ctx, SPEC_TEXT + "\n## Notes\n\n- [ ] Who may delete? (adversary A1)\n")
    before = _bytes(ctx)
    rc, out, _ = _settle(capsys, ctx)
    assert rc == 1
    assert out == ("spec attack not settled: A1 is an open question, and the spec's ## Open Questions at "
                   "HEAD has no item tagged (adversary A1)\n")
    assert _bytes(ctx) == before
    _commit(ctx["root"], {SPEC_REL: _with_question("A10")}, "wrong ref")
    assert _settle(capsys, ctx)[0] == 1, "(adversary A10) is not A1's tag"
    _commit(ctx["root"], {SPEC_REL: SPEC_TEXT + "- [ ] Who may delete a record? The spec\n"
                                                "  never says. (adversary A1)\n"}, "question")
    rc, out, _ = _settle(capsys, ctx)
    assert rc == 0
    record = _record_of(ctx)
    assert record["stage"] == "questions"
    assert record["specChanged"] is True and record["revalidateFrom"] == 2
    assert "attempts numbered on from 2" in out
    assert "open question A1 major BR-1: nothing says who may delete" in out
    rc, out, _ = _check(capsys, ctx)
    assert rc == 1 and "not answered" in out
    rc, _, err = _main(capsys, "done", "--state", ctx["state"])
    assert rc == 2 and "stage questions" in err


def test_settle_needs_a_committed_spec_and_report(capsys, ctx):
    _to_judged(capsys, ctx, [_finding("major")], [_p("A1", "fixed", "BR-1 names the role")])
    rc, out, _ = _settle(capsys, ctx)
    assert rc == 1 and "%s at HEAD is not the report rendered from this record" % REPORT_REL in out
    _report_and_commit(capsys, ctx, SPEC_TEXT.replace("An operator", "An admin"))
    ctx["spec"].write_text("uncommitted\n", encoding="utf-8")
    rc, _, err = _settle(capsys, ctx)
    assert rc == 2 and "differs from HEAD" in err
    _git(ctx["root"], "checkout", "--", SPEC_REL)
    (ctx["dir"] / "adversary-report.md").write_text("# edited by hand\n", encoding="utf-8")
    _commit(ctx["root"], {}, "hand edit")
    assert _settle(capsys, ctx)[0] == 1, "a hand-edited report is not the rendered one"
    _report_and_commit(capsys, ctx)
    rc, out, _ = _settle(capsys, ctx)
    assert rc == 0 and _record_of(ctx)["stage"] == "fixed"
    assert _record_of(ctx)["specChanged"] is True and _record_of(ctx)["revalidateFrom"] == 2


def test_settle_is_ordered(capsys, ctx):
    _record(capsys, ctx, _reply(_finding()))
    rc, _, err = _settle(capsys, ctx)
    assert rc == 2 and "not judged" in err


def test_answer_then_done(capsys, ctx):
    _to_judged(capsys, ctx, [_finding("critical")], [_p("A1", "open-question", "a product choice")])
    assert _main(capsys, "answer", "--state", ctx["state"])[0] == 2, "no questions recorded yet"
    _report_and_commit(capsys, ctx, _with_question("A1"))
    assert _settle(capsys, ctx)[0] == 0
    _set_state(ctx, validateAttempts={"phase1": 5, "phase3": 0})
    rc, out, _ = _main(capsys, "answer", "--state", ctx["state"])
    assert rc == 0 and "attempts numbered on from 2" in out
    record = _record_of(ctx)
    assert record["stage"] == "answered" and record["revalidateFrom"] == 2
    assert S.summary(_state(ctx))["revalidations"] == "3"
    before = _bytes(ctx)
    assert _main(capsys, "answer", "--state", ctx["state"])[0] == 0
    assert _bytes(ctx) == before
    assert _settle(capsys, ctx)[0] == 2, "an answered attack is not settled again"
    assert _check(capsys, ctx)[0] == 0
    assert _main(capsys, "done", "--state", ctx["state"])[:2] == (0, "spec attack: done\n")
    assert _record_of(ctx)["stage"] == "done"
    before = _bytes(ctx)
    assert _main(capsys, "done", "--state", ctx["state"])[0] == 0
    assert _bytes(ctx) == before


def test_done_requires_a_record(capsys, ctx):
    """BR-9: Phase 1 cannot end with no record; nor out of order; nor while check fails."""
    rc, _, err = _main(capsys, "done", "--state", ctx["state"])
    assert rc == 2 and "no spec attack is recorded" in err
    assert "specAttack" not in _state(ctx)
    _record(capsys, ctx, _reply(_finding("major")))
    rc, _, err = _main(capsys, "done", "--state", ctx["state"])
    assert rc == 2 and "stage attacked" in err
    _set_state(ctx, specAttack=dict(_record_of(ctx), stage="fixed"))
    before = _bytes(ctx)
    rc, out, _ = _main(capsys, "done", "--state", ctx["state"])
    assert rc == 1 and out == "spec attack finding A1 major BR-1: has no disposition\n"
    assert _bytes(ctx) == before
    _set_state(ctx, specAttack={"status": "skipped", "skipReason": "lite-lane", "at": "x"})
    before = _bytes(ctx)
    rc, out, _ = _main(capsys, "done", "--state", ctx["state"])
    assert rc == 0 and "skipped (lite-lane)" in out
    assert _bytes(ctx) == before


# --- check -------------------------------------------------------------------

def _hand_record(ctx, findings, stage="fixed"):
    _set_state(ctx, specAttack={"status": "ran", "stage": stage, "spec": SPEC_REL, "base": "0" * 64,
                                "verdict": "found problems", "findings": findings,
                                "coverage": _coverage(), "at": "2026-12-15T00:00:00Z"})


def _f(ref, severity, **extra):
    base = {"ref": ref, "severity": severity, "confidence": "high", "location": "BR-1",
            "breakScenario": "b", "refutationAttempt": "r"}
    base.update(extra)
    return base


@pytest.mark.parametrize("finding,problem", [
    (_f("A1", "major"), "has no disposition"),
    (_f("A1", "minor"), "has no disposition"),
    (_f("A1", "critical", disposition="deferred", note="x"), "deferred, but a critical finding"),
    (_f("A1", "major", disposition="declined", note="x"), "declined without an arbiter refutation"),
    (_f("A1", "major", disposition="declined", note="x", verdict="upheld", evidence=[SPEC_CITE]),
     "declined without an arbiter refutation"),
    (_f("A1", "major", disposition="declined", note="x", verdict="refuted", evidence=[]),
     "declined without an arbiter refutation"),
    (_f("A1", "major", disposition="declined", verdict="refuted", evidence=[SPEC_CITE], rejected="r"),
     "declined without an arbiter refutation"),
    (_f("A1", "minor", disposition="declined", note="x"), "declined without an arbiter refutation"),
    (_f("A1", "major", disposition="open-question", note="x"), "not answered"),
    (_f("A1", "major", disposition="wontfix"), "has no disposition"),
])
def test_check_fails_on_an_unbound_finding(capsys, ctx, finding, problem):
    _hand_record(ctx, [finding])
    rc, out, _ = _check(capsys, ctx)
    assert rc == 1 and out.startswith("spec attack finding A1 ") and problem in out


@pytest.mark.parametrize("finding,stage", [
    (_f("A1", "critical", disposition="fixed"), "fixed"),
    (_f("A1", "major", disposition="declined", note="x", verdict="refuted", evidence=[SPEC_CITE]), "fixed"),
    (_f("A1", "major", disposition="open-question", note="x"), "answered"),
    (_f("A1", "major", disposition="open-question", note="x"), "done"),
    (_f("A1", "minor", disposition="deferred", note="later"), "fixed"),
    (_f("A1", "minor", disposition="open-question", note="ask"), "fixed"),
])
def test_check_passes_a_bound_finding(capsys, ctx, finding, stage):
    _hand_record(ctx, [finding], stage)
    assert _check(capsys, ctx)[:2] == (0, "spec attack findings: none outstanding\n")


def test_check_passes_absent_and_skipped_records(capsys, ctx):
    rc, out, _ = _check(capsys, ctx)
    assert (rc, out) == (0, S.NOT_RECORDED_CHECK + "\n") and "not recorded" in out
    _main(capsys, "skip", "--state", ctx["state"], "--reason", "invalid-output")
    assert _check(capsys, ctx)[0] == 0


@pytest.mark.parametrize("record", [
    "ran", [], {"status": "maybe"}, {"status": "skipped", "skipReason": "bored"},
    {"status": "ran", "stage": "fixed", "spec": SPEC_REL, "base": "0" * 64, "verdict": "found problems",
     "findings": [{"ref": "F1", "severity": "major"}]},
    {"status": "ran", "stage": "fixed", "spec": "../x.md", "base": "0" * 64, "verdict": "found problems",
     "findings": []},
])
def test_a_malformed_record_is_usage_never_repaired(capsys, ctx, record):
    _set_state(ctx, specAttack=record)
    before = _bytes(ctx)
    assert _check(capsys, ctx)[0] == 2
    assert _main(capsys, "done", "--state", ctx["state"])[0] == 2
    assert _main(capsys, "skip", "--state", ctx["state"], "--reason", "lite-lane")[0] == 2
    assert _bytes(ctx) == before
    rc, out, _ = _main(capsys, "pr-section", "--state", ctx["state"])
    assert rc == 0 and out == "## Adversary\n\n%s\n" % S.UNREADABLE_LINE
    assert S.summary(_state(ctx))["attack"] == "-"


# --- report, pr-section, summary --------------------------------------------

def _full_flow(capsys, ctx):
    """Three findings to stage judged: a refuted decline, a deferred minor and a fix."""
    _record(capsys, ctx, _reply(_finding("critical", "BR-1"), _finding("major", "BR-2", "a token sk-" + "c" * 24),
                                _finding("minor", "AC-1", "wording")))
    _propose(capsys, ctx, [_p("A1", "declined", "BR-1 names the operator"),
                           _p("A2", "fixed", "BR-2 now says how"), _p("A3", "deferred", "wording only")])
    _judge(capsys, ctx, {"verdicts": [_v("A1", "refuted", [SPEC_CITE], severity="Critical")]})


def test_report_writes_beside_the_spec(capsys, ctx):
    """BR-10: the report is written beside the spec from the record, with each
    finding's disposition and note."""
    _full_flow(capsys, ctx)
    rc, out, _ = _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])
    assert rc == 0 and out == "adversary report: %s\n" % (ctx["dir"] / "adversary-report.md")
    text = (ctx["dir"] / "adversary-report.md").read_text(encoding="utf-8")
    assert text.startswith("# Adversary report\n\n- Target: `%s`\n- Lens: spec\n- Verdict: found problems\n"
                           "- Findings: 1 critical, 1 major, 1 minor\n" % SPEC_REL)
    assert "- BR-2: not-attacked (restates BR-1)\n" in text
    assert "- contradictory rules: two rules only\n" in text
    assert ("### A1 critical BR-1 (high confidence)\n\n- Break scenario: nothing says who may delete\n"
            "- Refutation attempt (survived): looked for a permission rule; none\n- Disposition: declined\n"
            "- Note: BR-1 names the operator\n- Arbiter: refuted; the decline stands. Evidence: %s\n"
            % SPEC_CITE) in text
    assert "- Disposition: deferred\n- Note: wording only\n" in text
    assert "sk-" + "c" * 24 not in text and "[REDACTED]" in text
    assert text.endswith("\n") and not text.endswith("\n\n")


def test_report_is_byte_stable(capsys, ctx):
    """BR-10: one record renders one report, before and after settle and done, so a
    resume that renders it again changes nothing; pr-section likewise."""
    _full_flow(capsys, ctx)
    path = ctx["dir"] / "adversary-report.md"
    _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])
    first = path.read_bytes()
    _, section, _ = _main(capsys, "pr-section", "--state", ctx["state"])
    _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])
    assert path.read_bytes() == first
    assert _main(capsys, "pr-section", "--state", ctx["state"])[1] == section
    _commit(ctx["root"], {SPEC_REL: SPEC_TEXT.replace("A deleted record is gone.",
                                                      "A deleted record is gone within one second.")}, "fix")
    assert _settle(capsys, ctx)[0] == 0
    _set_state(ctx, validateAttempts={"phase1": 3, "phase3": 0})
    assert _main(capsys, "done", "--state", ctx["state"])[0] == 0
    _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])
    assert path.read_bytes() == first
    assert _git(ctx["root"], "status", "--porcelain", "--", REPORT_REL) == ""
    assert _main(capsys, "pr-section", "--state", ctx["state"])[1] == section


def test_report_is_ordered_and_names_its_spec(capsys, ctx):
    assert _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])[0] == 2, "no record"
    _record(capsys, ctx, _reply(_finding()))
    rc, _, err = _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])
    assert rc == 2 and "not judged" in err
    _set_state(ctx, specAttack=dict(_record_of(ctx), stage="judged"))
    other = ctx["tmp"] / "elsewhere" / "requirement.md"
    other.parent.mkdir()
    other.write_text("x\n", encoding="utf-8")
    rc, _, err = _main(capsys, "report", "--state", ctx["state"], "--spec", other)
    assert rc == 2 and "not the spec this attack recorded" in err
    assert not (other.parent / "adversary-report.md").exists()


def test_pr_section_skip_line(capsys, ctx):
    """BR-11: a skip renders as one line naming its reason; an absent record as a
    'not recorded' line."""
    rc, out, _ = _main(capsys, "pr-section", "--state", ctx["state"])
    assert (rc, out) == (0, "## Adversary\n\n%s\n" % S.NOT_RECORDED_LINE)
    for reason in S.SKIP_REASONS:
        _set_state(ctx, specAttack={"status": "skipped", "skipReason": reason, "at": "x"})
        rc, out, _ = _main(capsys, "pr-section", "--state", ctx["state"])
        assert rc == 0
        heading, blank, line = out.splitlines()
        assert (heading, blank) == ("## Adversary", "")
        assert line == "The adversary did not attack the spec: skipped (%s)." % reason


def test_pr_section_lists_what_was_not_fixed(capsys, ctx):
    _full_flow(capsys, ctx)
    rc, out, _ = _main(capsys, "pr-section", "--state", ctx["state"])
    assert rc == 0
    assert out == (
        "## Adversary\n\nVerdict: found problems.\n\n"
        "- By severity: 1 critical, 1 major, 1 minor\n"
        "- By disposition: 1 fixed, 1 declined, 1 deferred, 0 open questions\n\n"
        "Not fixed:\n\n"
        "- A1 critical BR-1: declined; the arbiter refuted it. Evidence: %s. Note: BR-1 names the operator\n"
        "- A3 minor AC-1: deferred. Note: wording only\n\n"
        "Report: `%s`\n" % (SPEC_CITE, REPORT_REL))


def test_printed_surfaces_hold_one_printable_line_per_field(capsys, ctx):
    """LESSON-917: a hand-written state's free text reaches no surface raw."""
    hostile = "evil\x1b[2J\nsecond line ghp_" + "a" * 36
    _hand_record(ctx, [_f("A1", "major", location=hostile, breakScenario=hostile, disposition="deferred",
                          note=hostile)], stage="judged")
    outputs = [_check(capsys, ctx)[1], _main(capsys, "pr-section", "--state", ctx["state"])[1],
               S.render_report(_record_of(ctx))]
    for text in outputs:
        assert "\x1b" not in text and "ghp_" not in text and "evil 2J second line" in text


def test_summary_object(capsys, ctx):
    """The run-outcome object: every leaf a string, no status key; None with no record."""
    assert S.summary(_state(ctx)) is None
    assert _main(capsys, "summary", "--state", ctx["state"])[1] == "null\n"
    _full_flow(capsys, ctx)
    summary = S.summary(_state(ctx))
    assert summary == {"attack": "ran", "verdict": "found problems", "critical": "1", "major": "1", "minor": "1",
                       "fixed": "1", "declined": "1", "deferred": "1", "openQuestions": "0",
                       "revalidations": "0"}
    assert tuple(summary) == S.SUMMARY_KEYS and "status" not in summary
    assert all(isinstance(v, str) for v in summary.values())
    assert json.loads(_main(capsys, "summary", "--state", ctx["state"])[1]) == summary
    _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])
    _commit(ctx["root"], {SPEC_REL: SPEC_TEXT + "\nchanged\n"}, "fix")
    assert _settle(capsys, ctx)[0] == 0
    _set_state(ctx, validateAttempts={"phase1": 4, "phase3": 1})
    assert S.summary(_state(ctx))["revalidations"] == "2"


def test_arbiter_passes_are_never_read_or_written(capsys, ctx):
    """ADR-4: nothing in Phase 1 touches arbiter.passes or verify, so Phase 5 sees no Phase-1 data."""
    arbiter = {"passes": [{"pass": 1, "status": "skipped", "reason": "subagent-mode"}], "observations": []}
    verify = {"findings": [{"severity": "Critical", "file": "src/app.py", "title": "t"}]}
    _set_state(ctx, arbiter=arbiter, verify=verify)
    _full_flow(capsys, ctx)
    _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])
    _commit(ctx["root"], {SPEC_REL: SPEC_TEXT.replace("gone.", "gone within a second.")}, "fix pass")
    assert _settle(capsys, ctx)[0] == 0
    _set_state(ctx, validateAttempts={"phase1": 3, "phase3": 0})
    assert _main(capsys, "done", "--state", ctx["state"])[0] == 0
    state = _state(ctx)
    assert state["arbiter"] == arbiter and state["verify"] == verify
    assert "specAttack" not in json.dumps(state["arbiter"])
    source = SCRIPT.read_text(encoding="utf-8")
    assert '["arbiter"]' not in source and '.get("arbiter")' not in source and '"passes"' not in source


# --- TASK-365: the workflow engine holds the same vocabularies and rules (BR-12) ---

def _engine(script, *args):
    """Run ``script`` under node with the engine's PURE exports bound to ``h``; its
    stdout is JSON. Skips when node is not installed (``test_arbiter._engine``)."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed: the engine half needs it")
    loader = REPO_ROOT / "workflows" / "tests" / "_load-pure.js"
    workflow = REPO_ROOT / "workflows" / "adlc-sprint.workflow.js"
    out = subprocess.run([node, "-e", "const h = require(process.argv[1])(process.argv[2]);" + script,
                          str(loader), str(workflow), *args], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_workflow_vocabulary_parity():
    """The engine's ``ATTACK_*`` mirrors are this module's tuples (LESSON-712), its
    ``ATTACK`` schema and ``SPEC_VERDICTS`` read refs and rule ids with the same
    patterns, and :data:`REF_PATTERN` is what ``arbiter.check_shape`` is given."""
    got = _engine("process.stdout.write(JSON.stringify({"
                  "skip: h.ATTACK_SKIP_REASONS, dispositions: h.ATTACK_DISPOSITIONS, severities: h.ATTACK_SEVERITIES,"
                  "confidences: h.ATTACK_CONFIDENCES, verdicts: h.ATTACK_VERDICTS, ruleStatuses: h.ATTACK_RULE_STATUSES,"
                  "stages: h.ATTACK_STAGES, ref: h.ATTACK_REF_PATTERN, rule: h.ATTACK_RULE_PATTERN,"
                  "blocking: h.ATTACK_BLOCKING, maxFindings: h.ATTACK_MAX_FINDINGS, maxLenses: h.ATTACK_MAX_LENSES,"
                  "maxRules: h.ATTACK_MAX_RULES,"
                  "verdictsRef: h.SPEC_VERDICTS.properties.verdicts.items.properties.ref.pattern,"
                  "phase5Ref: h.VERDICTS.properties.verdicts.items.properties.ref.pattern,"
                  "schemaRule: h.ATTACK.properties.coverage.properties.rules.items.properties.rule.pattern,"
                  "schemaVerdicts: h.ATTACK.properties.verdict.enum,"
                  "schemaStatuses: h.ATTACK.properties.coverage.properties.rules.items.properties.status.enum,"
                  "planDispositions: h.DISPOSITIONS_PLAN.properties.proposals.items.properties.disposition.enum,"
                  "planRef: h.DISPOSITIONS_PLAN.properties.proposals.items.properties.ref.pattern,"
                  "findingKeys: h.ATTACK.properties.findings.items.required,"
                  "coverageKeys: h.ATTACK.properties.coverage.required,"
                  "replyKeys: h.ATTACK.required}));")
    assert got["skip"] == list(S.SKIP_REASONS)
    assert got["dispositions"] == list(S.DISPOSITIONS)
    assert got["severities"] == list(S.SEVERITIES)
    assert got["confidences"] == list(S.CONFIDENCES)
    assert got["verdicts"] == got["schemaVerdicts"] == list(S.VERDICTS)
    assert got["ruleStatuses"] == got["schemaStatuses"] == list(S.RULE_STATUSES)
    assert got["stages"] == list(S.STAGES)
    assert got["blocking"] == list(S.BLOCKING)
    assert (got["maxFindings"], got["maxLenses"], got["maxRules"]) == (S.MAX_FINDINGS, S.MAX_LENSES, S.MAX_RULES)
    assert got["ref"] == got["verdictsRef"] == got["planRef"] == S.REF_PATTERN
    assert S.REF_PATTERN == "^%s$" % S._REF_RE.pattern
    assert got["phase5Ref"] == S.A.REF_PATTERN, "VERDICTS is unchanged"
    assert got["rule"] == got["schemaRule"] == "^%s$" % S.CF._RULE_ID_RE.pattern
    assert got["planDispositions"] == list(S.DISPOSITIONS)
    assert set(got["findingKeys"]) == S._FINDING_KEYS
    assert set(got["coverageKeys"]) == S._COVERAGE_KEYS
    assert set(got["replyKeys"]) == S._REPLY_KEYS


def _reply_cases():
    good = _reply(_finding("Critical", confidence="Medium"), _finding("minor", "AC-1"))
    cov = _coverage()
    return [
        good, _reply(), dict(good, verdict="could not find a problem"), dict(_reply(), verdict="found problems"),
        dict(good, title="t"), {"verdict": good["verdict"], "findings": good["findings"]}, [], None, "x",
        _reply(dict(_finding(), title="t")), _reply(_finding("blocker")), _reply(_finding(confidence="sure")),
        _reply(_finding(scenario="  ")), _reply(_finding(location=3)), _reply(dict(_finding(), severity=None)),
        dict(good, coverage=dict(cov, rules=[{"rule": "NFR-1", "status": "attacked"}])),
        dict(good, coverage=dict(cov, rules=[{"rule": "BR-0", "status": "attacked"}])),
        dict(good, coverage=dict(cov, rules=[{"rule": "AC-2", "status": "not-attacked"}])),
        dict(good, coverage=dict(cov, rules=[{"rule": "AC-2", "status": "not-attacked", "reason": 3}])),
        dict(good, coverage=dict(cov, rules=[{"rule": "AC-2", "status": "attacked", "extra": 1}])),
        dict(good, coverage=dict(cov, lensesSkipped=[{"lens": "plan"}])),
        dict(good, coverage=dict(cov, lensesRun=[""])),
        dict(good, coverage=dict(cov, lensesRun=["x"] * 21)),
        dict(good, coverage=dict(cov, extra=[])),
        dict(good, findings=[_finding()] * 101),
    ]


def test_workflow_reply_check_parity():
    """``attackReply`` accepts exactly the replies :func:`check_reply` accepts, and
    returns them with the same lowercased severity and confidence, so a reply the
    engine writes is one ``record`` records (ADR-2)."""
    cases = _reply_cases()
    got = _engine("const t = JSON.parse(process.argv[3]);"
                  "process.stdout.write(JSON.stringify(t.map((x) => h.attackReply(x))));", json.dumps(cases))
    want = [S.check_reply(json.loads(json.dumps(c)))[0] for c in cases]
    assert [g is not None for g in got] == [w is not None for w in want]
    assert any(w is not None for w in want) and any(w is None for w in want)
    for g, w in zip(got, want):
        if w is not None:
            assert [(f["severity"], f["confidence"]) for f in g["findings"]] == [
                (f["severity"], f["confidence"]) for f in w["findings"]]


def test_workflow_prose_parity():
    """BUG-335: the engine's ``attackProse`` is :func:`_prose` with no checker, as
    ``arbiterFreeText`` is ``_free`` with none, so what the engine puts in a prompt is
    what ``record`` stores. The credentials are made up (LESSON-949)."""
    texts = ["Two owners (Ana and Ben) share a workspace; Ana's purge isn't checked? 50% + 1 = 2",
             "STRIPE_API_KEY=fixture0value1not2real", 'GITHUB_TOKEN="gho_abc" and more', "Bearer " + "a" * 30,
             "AKIA" + "B" * 16 + "!", "ghp_" + "c" * 40, "x" * 1600 + " sk-" + "d" * 30, "y" * 1490 + " sk-" + "e" * 30,
             "plain <title> & `code` | **bold** # [link](u) ![img](u)", "a  b\tc\nd", "", "[REDACTED] kept",
             "sk-" + "f" * 19, "caf\u00e9 \u2014 na\u00efve"]
    got = _engine("const t = JSON.parse(process.argv[3]);"
                  "process.stdout.write(JSON.stringify(t.map((x) => h.attackProse(x))));", json.dumps(texts))
    assert got == [S._prose(t) for t in texts]
    # Idempotent, so record stores the same text from the engine's copy, except where
    # the cut split a marker: then only the split marker's bracket goes.
    for g in got:
        if g.endswith(S.RO.REDACTED[:-1]):
            assert S._prose(g) == g[:-len(S.RO.REDACTED) + 1].rstrip() + " " + S.RO.REDACTED[1:-1]
        else:
            assert S._prose(g) == g
    assert any(g.endswith(S.RO.REDACTED[:-1]) for g in got), "the split-marker edge is exercised"


def test_workflow_stored_reply_parity():
    """BUG-335: the reply the engine hands the record leaf is the reply ``record``
    stores, field for field, and ``record`` accepts it and stores the same thing again:
    redacting it in the prompt loses nothing the record keeps."""
    cred = lambda c: "sk-" + c * 24  # noqa: E731
    raw = _reply(_finding("Major", "BR-1 says %s here" % cred("a"), "it breaks with %s in it" % cred("b"),
                          refutation="I tried GITHUB_TOKEN=%s" % ("c" * 24)),
                 _finding("minor", "AC-1", "a typo; isn't it? (50%)"))
    raw["coverage"]["lensesRun"].append("lens %s" % cred("d"))
    raw["coverage"]["lensesSkipped"][0]["reason"] = "skipped: %s" % cred("e")
    raw["coverage"]["rules"][1]["reason"] = "restates BR-1 <with> %s" % cred("f")
    reply, problem = S.check_reply(json.loads(json.dumps(raw)))
    assert problem is None
    got = _engine("const r = JSON.parse(process.argv[3]);"
                  "process.stdout.write(JSON.stringify(h.attackStoredReply(h.attackReply(r))));", json.dumps(raw))
    strip = lambda fs: [{k: v for k, v in f.items() if k != "ref"} for f in fs]  # noqa: E731
    assert got["verdict"] == reply["verdict"]
    assert got["findings"] == strip(S.stored_findings(reply, None))
    assert got["coverage"] == S.stored_coverage(reply["coverage"], None)
    again, problem = S.check_reply(json.loads(json.dumps(got)))
    assert problem is None, "record accepts the reduced reply"
    assert S.stored_findings(again, None) == S.stored_findings(reply, None)
    assert S.stored_coverage(again["coverage"], None) == S.stored_coverage(reply["coverage"], None)
    text = json.dumps(got)
    for c in "abcdef":
        assert c * 24 not in text


def test_workflow_plan_and_scope_parity():
    """A plan ``attackPlan`` passes is one :func:`proposal_problems` passes, and
    ``attackScope`` prints what :func:`scope_entries` prints for the same record."""
    reply, _ = S.check_reply(_reply(_finding("critical", "BR-2", "a delete has no owner"),
                                    _finding("major", "BR-1", "STRIPE_API_KEY=abcdefghij leaks <here>"),
                                    _finding("minor", "AC-1", "a typo")))
    proposals = [_p("A1", "declined", "BR-2 at line 9 names the operator"),
                 _p("A2", "declined", "it's covered; see 'Out of Scope' & BR-4"), _p("A3", "deferred", "cosmetic")]
    findings = [dict(f, ref="A%d" % i) for i, f in enumerate(reply["findings"], 1)]
    got = _engine("const a = JSON.parse(process.argv[3]);"
                  "const plan = h.attackPlan(a.findings, a.proposals);"
                  "process.stdout.write(JSON.stringify({plan, scope: h.attackScope({spec: a.spec, findings: a.findings}, plan.plan)}));",
                  json.dumps({"findings": findings, "proposals": proposals, "spec": SPEC_REL}))
    assert got["plan"]["problems"] == []
    problems, chosen = S.proposal_problems(findings, got["plan"]["plan"])
    assert problems == []
    record = {"spec": SPEC_REL, "findings": [dict(f, disposition=chosen[f["ref"]][0], note=chosen[f["ref"]][1])
                                             for f in findings]}
    assert got["scope"] == S.scope_entries(record)
    # A plan propose would refuse is never written: the engine makes the finding fixed.
    bad = [_p("A1", "deferred", "later"), _p("A3", "declined", "no")]
    got = _engine("const a = JSON.parse(process.argv[3]);"
                  "process.stdout.write(JSON.stringify(h.attackPlan(a.findings, a.proposals)));",
                  json.dumps({"findings": findings, "proposals": bad}))
    assert S.proposal_problems(findings, bad)[0], "propose refuses these"
    assert S.proposal_problems(findings, got["plan"])[0] == []
    assert [p["disposition"] for p in got["plan"]] == ["fixed", "fixed", "fixed"]


# --- Phase-5 review fixes ----------------------------------------------------

def test_settle_refuses_fixed_findings_on_an_unchanged_spec(capsys, ctx):
    """BR-3: a finding marked fixed is fixed in the spec; settle refuses while the spec
    at HEAD is still the attacked one, and changes nothing."""
    _to_judged(capsys, ctx, [_finding("major")], [_p("A1", "fixed", "BR-1 names the role")])
    _report_and_commit(capsys, ctx)
    before = _bytes(ctx)
    rc, out, _ = _settle(capsys, ctx)
    assert rc == 1 and "A1 is fixed, but the spec at HEAD is the spec the adversary attacked" in out
    assert _bytes(ctx) == before
    _commit(ctx["root"], {SPEC_REL: SPEC_TEXT.replace("An operator", "An admin")}, "fix")
    assert _settle(capsys, ctx)[0] == 0


def test_settle_refuses_an_open_question_that_carries_a_secret(capsys, ctx):
    """An open question is copied from the redacted text settle prints, never from the
    raw reply: a tagged item the redaction would change is refused."""
    _to_judged(capsys, ctx, [_finding("major")], [_p("A1", "open-question", "a product choice")])
    secret = "sk-" + "d" * 24
    _report_and_commit(capsys, ctx, SPEC_TEXT + "- [ ] Who may delete with %s? (adversary A1)\n" % secret)
    rc, out, _ = _settle(capsys, ctx)
    assert rc == 1 and "the open question tagged A1 carries text the redaction removes" in out
    assert secret not in out
    _commit(ctx["root"], {SPEC_REL: _with_question("A1")}, "redacted")
    assert _settle(capsys, ctx)[0] == 0


def test_done_refuses_a_changed_spec_not_validated_again(capsys, ctx):
    """BR-6: when the fix pass changed the spec, Phase 1 ends only after a /validate
    attempt numbered past revalidateFrom is recorded."""
    _to_judged(capsys, ctx, [_finding("major")], [_p("A1", "fixed", "BR-1 names the role")])
    _report_and_commit(capsys, ctx, SPEC_TEXT.replace("An operator", "An admin"))
    assert _settle(capsys, ctx)[0] == 0
    before = _bytes(ctx)
    rc, _, err = _main(capsys, "done", "--state", ctx["state"])
    assert rc == 2 and "no /validate attempt after 2" in err
    assert _bytes(ctx) == before
    _set_state(ctx, validateAttempts={"phase1": 3, "phase3": 0})
    assert _main(capsys, "done", "--state", ctx["state"])[0] == 0


def test_report_keeps_a_long_break_scenario_whole(capsys, ctx):
    """BR-10: the report is the durable copy, so a 600-character break scenario with
    sentence punctuation survives into it."""
    scenario = ("Two owners (Ana and Ben) share a workspace; Ana's purge request isn't checked. " * 8).strip()
    assert len(scenario) > 600
    _to_judged(capsys, ctx, [_finding("major", scenario=scenario)], [_p("A1", "fixed")])
    _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])
    text = (ctx["dir"] / "adversary-report.md").read_text(encoding="utf-8")
    assert "- Break scenario: %s\n" % scenario in text


def test_record_lists_rules_the_coverage_left_out(capsys, ctx):
    """The coverage entity marks every BR and AC; a rule the reply did not list is
    stored and shown, and the reply is still recorded."""
    reply = _reply(_finding("major"))
    reply["coverage"]["rules"] = [{"rule": "BR-1", "status": "attacked"}]
    assert _record(capsys, ctx, reply)[0] == 0
    assert _record_of(ctx)["coverage"]["missing"] == ["BR-2"]
    assert _propose(capsys, ctx, [_p("A1", "fixed")])[0] == 0
    _main(capsys, "scope", "--state", ctx["state"])
    _main(capsys, "report", "--state", ctx["state"], "--spec", ctx["spec"])
    text = (ctx["dir"] / "adversary-report.md").read_text(encoding="utf-8")
    assert "Rules the attack did not account for: BR-2\n" in text
    assert "Rules the attack did not account for: BR-2" in _main(capsys, "pr-section", "--state", ctx["state"])[1]
    # Only rules the spec defines count: another REQ's ids, mentioned in prose, do not.
    text = "- [ ] BR-1: x, as REQ-652 BR-16 does\n- **AC-2** y (BR-1)\n### BR-3\nsee AC-9\n"
    assert S.spec_rules(text) == ["BR-1", "AC-2", "BR-3"]


def test_a_refutation_must_cite_the_spec_or_a_file_it_names(capsys, ctx, tmp_path):
    """BR-4: evidence that checks out but cites neither the spec nor a file the spec
    names overturns the decline; a file the spec names is enough."""
    _record(capsys, ctx, _reply(_finding("critical")))
    _propose(capsys, ctx, [_p("A1", "declined", "covered")])
    _judge(capsys, ctx, {"verdicts": [_v("A1", "refuted", ["src/app.py:3"], severity="Critical")]})
    finding = _record_of(ctx)["findings"][0]
    assert finding["disposition"] == "fixed"
    assert "cites neither %s nor a file it names" % SPEC_REL in finding["rejected"]
    assert S._cites_spec(["src/app.py:3"], SPEC_REL, "see src/app.py for the handler")
    assert S._cites_spec(["./%s:7" % SPEC_REL], SPEC_REL, "")
    assert S._cites_spec(["test:src/app.py::test_delete"], SPEC_REL, "src/app.py")
    assert not S._cites_spec(["README.md:1"], SPEC_REL, "src/app.py")


def test_bug_334_a_refutation_citing_part_of_a_named_path_does_not_stand(capsys, ctx):
    """BUG-334: the BR-4 check matched a cited path anywhere in the spec text, so
    ``r.py:10``, or ``arbiter.py:5`` from another directory, counted as a file a spec
    naming ``tools/delegate/arbiter.py`` names. Only the whole path counts."""
    body = "".join("line %d\n" % i for i in range(1, 11))
    spec = SPEC_TEXT + "\nThe arbiter lives in `tools/delegate/arbiter.py`.\n"
    _commit(ctx["root"], {SPEC_REL: spec, "r.py": body, "arbiter.py": body,
                          "tools/delegate/arbiter.py": body}, "name the arbiter")
    _record(capsys, ctx, _reply(_finding("critical"), _finding("critical"), _finding("critical")))
    _propose(capsys, ctx, [_p("A1", "declined", "covered"), _p("A2", "declined", "covered"),
                           _p("A3", "declined", "covered")])
    _judge(capsys, ctx, {"verdicts": [
        _v("A1", "refuted", ["r.py:10"], severity="Critical"),
        _v("A2", "refuted", ["arbiter.py:5"], severity="Critical"),
        _v("A3", "refuted", ["tools/delegate/arbiter.py:5"], severity="Critical")]})
    findings = _record_of(ctx)["findings"]
    assert [f["disposition"] for f in findings] == ["fixed", "fixed", "declined"]
    for finding in findings[:2]:
        assert "cites neither %s nor a file it names" % SPEC_REL in finding["rejected"]


def test_bug_334_a_named_path_is_a_whole_path_token():
    """BUG-334: a path the spec names is a whole run of path characters, bounded by
    anything else (whitespace, backticks, brackets, a ``:line``), with a leading
    ``./`` and a sentence's closing period dropped. A substring of a longer path or
    word is not one, and neither is a shorter or longer path of the same file name."""
    spec = "tools/delegate/arbiter.py"
    for cited in ("r.py:10", "arbiter.py:5", "delegate/arbiter.py:5", "test:arbiter.py::test_x",
                  "s/delegate/arbiter.py:1", "tools/delegate/arbiter.p:1"):
        assert not S._cites_spec([cited], SPEC_REL, spec), cited
    assert not S._cites_spec(["a.py:1"], SPEC_REL, "see data.py")
    assert not S._cites_spec(["README.md:1"], SPEC_REL, "see docs/README.md")
    assert not S._cites_spec(["run.sh:1"], SPEC_REL, "partials/tests/run.sh")
    assert not S._cites_spec(["dir/file.py:1"], SPEC_REL, "other/dir/file.py")
    assert not S._cites_spec(["other/dir/file.py:1"], SPEC_REL, "dir/file.py")
    for text in ("`tools/delegate/arbiter.py`", "see tools/delegate/arbiter.py.",
                 "(tools/delegate/arbiter.py)", "tools/delegate/arbiter.py:12",
                 "./tools/delegate/arbiter.py, and more", "[x](./tools/delegate/arbiter.py)",
                 '"tools/delegate/arbiter.py"', "tools/delegate/arbiter.py\n"):
        assert S._cites_spec(["tools/delegate/arbiter.py:5"], SPEC_REL, text), text
        assert S._cites_spec(["./tools/delegate/arbiter.py:5"], SPEC_REL, text), text
        assert S._cites_spec(["test:tools/delegate/arbiter.py::test_x"], SPEC_REL, text), text
    assert S._cites_spec(["%s:3" % SPEC_REL], SPEC_REL, "")


def test_pr_section_marks_an_answered_question(capsys, ctx):
    _to_judged(capsys, ctx, [_finding("critical")], [_p("A1", "open-question", "a product choice")])
    _report_and_commit(capsys, ctx, _with_question("A1"))
    assert _settle(capsys, ctx)[0] == 0
    assert "open question." in _main(capsys, "pr-section", "--state", ctx["state"])[1]
    _main(capsys, "answer", "--state", ctx["state"])
    assert "open question, answered." in _main(capsys, "pr-section", "--state", ctx["state"])[1]

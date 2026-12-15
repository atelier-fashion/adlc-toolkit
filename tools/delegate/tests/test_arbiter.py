"""REQ-723 TASK-304, TASK-305 — tools/delegate/arbiter.py, what an arbiter's verdict may do.

One class per subcommand, plus ``TestEvidenceChecker`` and ``TestEffective``.
``check`` and ``pr-section`` read the state alone, so most of their cases need
no checkout; the end-to-end ones run ``scope`` and ``record`` first.
Every subcommand runs through ``main(argv)`` against a real git checkout built in
``tmp_path``, so the evidence check reads a real ``HEAD`` (BR-5). Each rejection
has a must-fire case and a benign neighbour that passes. The tree under review
is never run: a planted ``conftest.py`` and friends are never imported
(LESSON-718), and the module imports no ``subprocess``.
"""
import ast
import importlib.util
import itertools
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "tools" / "delegate" / "arbiter.py"


def _load():
    spec = importlib.util.spec_from_file_location("arbiter_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


A = _load()

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

_GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@e"}

APP_LINES = 10
_FILES = {
    "README.md": "readme\n",
    "src/app.py": "".join("line %d\n" % i for i in range(1, APP_LINES + 1)),
    "src/util.py": "a\nb\nc",  # no final newline: three lines
    "tests/test_app.py": ("def helper():\n    pass\n\n\ndef test_guard():\n    assert helper() is None\n\n\n"
                          "class TestRetry:\n    def test_param(self):\n        pass\n"),
    "web/ui.test.js": "const test = require('node:test');\ntest('renders empty state', () => {});\n",
    "partials/tests/x.test.sh": "begin case_one\n",
    "pkg/x_test.go": "package pkg\n\nfunc TestX(t *testing.T) {}\n",
    "tools/helper.py": "def test_not_a_test_file():\n    pass\n",
}
GUARD = "test:tests/test_app.py::test_guard"
CREDENTIAL_CITE = "AKIA" + "A" * 16 + "/x.py:3"


def _git(root, *args):
    env = dict(os.environ, **_GIT_ENV)
    return subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args],
                          check=True, env=env, capture_output=True, text=True).stdout


def _commit(root, files, message="files"):
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", message)


def _make_repo(root):
    root.mkdir()
    _git(root, "init", "-q")
    _commit(root, _FILES)


@pytest.fixture
def ctx(tmp_path):
    """A committed checkout, one untracked and one staged-only file, and a spec
    directory beside it for the state file and the reply."""
    root = tmp_path / "wt"
    _make_repo(root)
    (root / "untracked.py").write_text("x\n", encoding="utf-8")
    (root / "tests" / "test_staged.py").write_text("def test_staged():\n    pass\n", encoding="utf-8")
    _git(root, "add", "tests/test_staged.py")
    spec = tmp_path / "spec"
    spec.mkdir()
    return {"root": root, "tmp": tmp_path, "spec": spec, "state": spec / "pipeline-state.json"}


def _f(severity, title, line, **extra):
    base = {"severity": severity, "file": "src/app.py", "line": line, "class": "defect-class",
            "title": title, "fixed": False}
    base.update(extra)
    return base


def _crit():
    return _f("Critical", "null read on retry", 3)


def _must():
    return _f("Major", "loop bound", 5, mustFix=True)


def _major():
    return _f("Major", "naming drift", 2, file="src/util.py")


def _minor():
    return _f("Minor", "comment typo", 1, file="src/util.py")


def _base():
    return [_crit(), _must(), _major(), _minor()]


def _write_state(ctx, findings=None, **extra):
    data = {"req": "REQ-001",
            "repos": {"wt": {"primary": True, "worktree": str(ctx["root"]), "touched": True}}}
    if findings is not None:
        data["verify"] = {"findings": findings, "loops": 0, "consolidatedAt": "2026-12-03T00:00:00Z"}
    data.update(extra)
    ctx["state"].write_text(json.dumps(data, indent=2), encoding="utf-8")
    return ctx["state"]


def _state(ctx):
    return json.loads(ctx["state"].read_text(encoding="utf-8"))


def _bytes(ctx):
    return ctx["state"].read_bytes()


def _main(capsys, *args):
    rc = A.main([str(a) for a in args])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def _scope(capsys, ctx, n=1, declines=None):
    args = ["scope", "--state", ctx["state"], "--pass", n]
    if declines is not None:
        path = ctx["spec"] / "declines.json"
        path.write_text(json.dumps(declines), encoding="utf-8")
        args += ["--declines", path]
    return _main(capsys, *args)


def _record(capsys, ctx, reply, n=1, family="anthropic"):
    path = ctx["spec"] / ("arbiter-pass-%d.json" % n)
    if isinstance(reply, bytes):
        path.write_bytes(reply)
    else:
        path.write_text(reply if isinstance(reply, str) else json.dumps(reply), encoding="utf-8")
    args = ["record", "--state", ctx["state"], "--worktree", ctx["root"], "--pass", n, "--input", path]
    if family is not None:
        args += ["--arbiter-family", family]
    return _main(capsys, *args)


def _v(ref, verdict, severity, evidence=(), reason="judged from the code"):
    return {"ref": ref, "verdict": verdict, "severity": severity, "evidence": list(evidence),
            "reason": reason}


def _reply(*verdicts, observations=None):
    value = {"verdicts": list(verdicts)}
    if observations is not None:
        value["observations"] = observations
    return value


def _verify(ctx):
    return _state(ctx)["verify"]["findings"]


def _pass(ctx, n=1):
    return _state(ctx)["arbiter"]["passes"][n - 1]


SKIP_LINE = "/proceed: arbiter skipped (pass %d): %s\n"


# --- the module itself --------------------------------------------------------

def test_vocabularies_are_closed():
    assert A.VERDICTS == ("upheld", "downgraded", "refuted", "cannot-decide")
    assert A.SKIP_REASONS == ("subagent-mode", "no-subagents", "no-blocking-findings", "invalid-output",
                              "no-consolidation")
    assert A.SKIP_COMMAND_REASONS == ("subagent-mode", "no-subagents")
    assert A.PASSES == (1, 2)
    assert A.COUNT_KEYS == ("upheld", "downgraded", "refuted", "cannotDecide", "rejected",
                            "missing", "discarded")
    assert A.SEVERITIES is A.CF.SEVERITIES


def test_stdlib_only_loads_by_path_and_imports_no_subprocess(tmp_path):
    """Nothing on sys.path, and no way to run anything: only git, through cross_family.Tree."""
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert imported == {"argparse", "importlib", "json", "os", "re", "sys"}
    probe = ("import importlib.util, sys\n"
             "s = importlib.util.spec_from_file_location('arb', sys.argv[1])\n"
             "m = importlib.util.module_from_spec(s); s.loader.exec_module(m)\n"
             "print(m.VERDICTS[0], m.effective({'severity': 'Critical'})['blocking'])\n")
    proc = subprocess.run([sys.executable, "-I", "-c", probe, str(SCRIPT)], cwd=str(tmp_path),
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.split() == ["upheld", "True"]


def test_unknown_or_missing_subcommand_is_usage(capsys):
    assert _main(capsys)[0] == 2
    assert _main(capsys, "check-everything")[0] == 2


# --- scope --------------------------------------------------------------------

@needs_git
class TestScope:
    def test_pass_one_scopes_critical_and_must_fix(self, capsys, ctx):
        """BR-2 with its benign cases: a Major that is not must-fix and a Minor stay out."""
        _write_state(ctx, _base())
        rc, out, err = _scope(capsys, ctx)
        assert rc == 0 and err == ""
        printed = json.loads(out)
        assert printed == {"pass": 1, "findings": [
            {"ref": "F1", "file": "src/app.py", "line": 3, "class": "defect-class", "severity": "Critical",
             "mustFix": False, "title": "null read on retry"},
            {"ref": "F2", "file": "src/app.py", "line": 5, "class": "defect-class", "severity": "Major",
             "mustFix": True, "title": "loop bound"},
        ]}
        record = _pass(ctx)
        assert record["pass"] == 1 and record["status"] == "pending"
        assert [e["ref"] for e in record["scope"]] == ["F1", "F2"]
        assert record["arbiterFamily"] == "unknown" and record["verdicts"] == []
        assert record["counts"] == dict.fromkeys(A.COUNT_KEYS, 0)
        assert _state(ctx)["arbiter"]["observations"] == []

    @pytest.mark.parametrize("must_fix,scoped", [
        (True, True), ("yes", True), (1, True),
        (False, False), (0, False), ("", False), (None, False),
    ])
    def test_must_fix_is_read_as_javascript_truthiness(self, capsys, ctx, must_fix, scoped):
        """ADR-5: the engine's predicate, Critical or a truthy mustFix, at any severity."""
        _write_state(ctx, [_f("Minor", "a minor", 2, mustFix=must_fix)])
        rc, out, _ = _scope(capsys, ctx)
        assert rc == 0
        assert len(json.loads(out)["findings"]) == (1 if scoped else 0)

    def test_declines_join_the_scope_with_their_reason(self, capsys, ctx):
        """A proposed decline of any severity is scoped, matched by dedupe key (case
        and spacing of the title do not matter); one on a blocking finding marks it,
        never duplicates it."""
        _write_state(ctx, _base())
        rc, out, _ = _scope(capsys, ctx, declines=[
            {"file": "src/util.py", "title": "  Comment   TYPO ", "reason": "src/util.py:1 is code; not a comment"},
            {"file": "src/app.py", "title": "null read on retry", "reason": "src/app.py:2 guards it"},
        ])
        assert rc == 0
        found = json.loads(out)["findings"]
        assert [(f["ref"], f["title"]) for f in found] == [
            ("F1", "null read on retry"), ("F2", "loop bound"), ("F3", "comment typo")]
        assert found[0]["proposedDecline"] == "src/app.py:2 guards it"
        assert "proposedDecline" not in found[1]
        assert found[2]["proposedDecline"] == "src/util.py:1 is code not a comment"
        assert [e.get("proposedDecline") for e in _pass(ctx)["scope"]] == [
            "src/app.py:2 guards it", None, "src/util.py:1 is code not a comment"]

    def test_unmatched_decline_exits_2_and_writes_nothing(self, capsys, ctx):
        _write_state(ctx, _base())
        before = _bytes(ctx)
        rc, out, err = _scope(capsys, ctx, declines=[
            {"file": "src/util.py", "title": "comment typo", "reason": "fine"},
            {"file": "src/app.py", "title": "a finding nobody recorded", "reason": "fine"},
        ])
        assert rc == 2 and out == ""
        assert "entry 2 matches no verify finding" in err
        assert _bytes(ctx) == before

    @pytest.mark.parametrize("declines", [{"file": "a"}, [{"file": "a"}], [{"file": 1, "title": "t"}],
                                          [{"file": "a", "title": "t", "reason": 3}]])
    def test_malformed_declines_file_is_usage(self, capsys, ctx, declines):
        _write_state(ctx, _base())
        before = _bytes(ctx)
        assert _scope(capsys, ctx, declines=declines)[0] == 2
        assert _bytes(ctx) == before

    def test_empty_scope_records_no_blocking_findings(self, capsys, ctx):
        """AC-8: nothing blocks and nothing is proposed for decline: no dispatch."""
        _write_state(ctx, [_major(), _minor()])
        rc, out, err = _scope(capsys, ctx)
        assert rc == 0
        assert json.loads(out) == {"findings": []}
        assert err == SKIP_LINE % (1, "no-blocking-findings")
        record = _pass(ctx)
        assert (record["status"], record["reason"], record["scope"]) == ("skipped", "no-blocking-findings", [])
        before = _bytes(ctx)
        assert _scope(capsys, ctx) == (0, out, err), "a re-run says the same"
        assert _bytes(ctx) == before, "and writes nothing"

    def test_state_without_verify_records_no_consolidation(self, capsys, ctx):
        """BR-9: no R3 record (an exec run excises R3) is not "nothing blocks": the
        pass is skipped for ``no-consolidation``, never ``no-blocking-findings``."""
        _write_state(ctx)
        rc, out, err = _scope(capsys, ctx)
        assert (rc, json.loads(out), err) == (0, {"findings": []}, SKIP_LINE % (1, "no-consolidation"))
        assert _state(ctx)["arbiter"]["passes"][0]["reason"] == "no-consolidation"

    def test_consolidation_with_no_findings_is_no_blocking_findings(self, capsys, ctx):
        """The benign path: R3 recorded a consolidation that found nothing."""
        _write_state(ctx, findings=[])
        rc, out, err = _scope(capsys, ctx)
        assert (rc, json.loads(out), err) == (0, {"findings": []}, SKIP_LINE % (1, "no-blocking-findings"))

    def test_pass_two_scope_and_no_pass_three(self, capsys, ctx):
        """BR-10: pass 2 takes only what still blocks under its pass-1 verdict, new or
        upheld and still present; it needs pass 1 recorded; there is no pass 3."""
        gone = _f("Major", "upheld then fixed", 8, mustFix=True)
        down_out = _f("Critical", "downgraded out", 4)
        down_in = _f("Critical", "downgraded but still blocking", 6, mustFix=True)
        _write_state(ctx, [_crit(), _must(), down_out, down_in, gone])
        assert _scope(capsys, ctx, n=2)[0] == 2, "no pass 1 recorded"
        assert _main(capsys, "scope", "--state", ctx["state"], "--pass", "3")[0] == 2
        assert _main(capsys, "scope", "--state", ctx["state"], "--pass", "0")[0] == 2
        assert _scope(capsys, ctx)[0] == 0
        rc, _, err = _scope(capsys, ctx, n=2)
        assert rc == 2 and "pass 1 is still pending" in err
        rc, _, _ = _record(capsys, ctx, _reply(
            _v("F1", "refuted", "Critical", ["src/app.py:2-4"]),
            _v("F2", "upheld", "Major"),
            _v("F3", "downgraded", "Minor", ["src/app.py:4"]),
            _v("F4", "downgraded", "Major", ["src/app.py:6"]),
            _v("F5", "upheld", "Major"),
        ))
        assert rc == 0
        # Step D re-verify: R3 re-records verify. The fixed one is gone, two are new.
        data = _state(ctx)
        kept = [f for f in data["verify"]["findings"] if f["title"] != "upheld then fixed"]
        data["verify"]["findings"] = kept + [_f("Critical", "raised by the re-verify", 9),
                                             _f("Major", "new but not blocking", 1)]
        ctx["state"].write_text(json.dumps(data), encoding="utf-8")
        rc, out, _ = _scope(capsys, ctx, n=2)
        assert rc == 0
        assert [(f["ref"], f["title"]) for f in json.loads(out)["findings"]] == [
            ("F1", "loop bound"), ("F2", "downgraded but still blocking"), ("F3", "raised by the re-verify")]
        assert [p["status"] for p in _state(ctx)["arbiter"]["passes"]] == ["ran", "pending"]
        assert _main(capsys, "skip", "--state", ctx["state"], "--pass", "3", "--reason", "subagent-mode")[0] == 2

    def test_rescope_of_a_ran_pass_refuses(self, capsys, ctx):
        _write_state(ctx, _base())
        _scope(capsys, ctx)
        _record(capsys, ctx, _reply(_v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major")))
        before = _bytes(ctx)
        rc, _, err = _scope(capsys, ctx)
        assert rc == 2 and "already ran" in err
        assert _bytes(ctx) == before

    def test_rescope_of_a_pending_pass_recomputes(self, capsys, ctx):
        """A resume after the scope was written and before the dispatch: scope again."""
        _write_state(ctx, _base())
        _scope(capsys, ctx)
        data = _state(ctx)
        data["verify"]["findings"].append(_f("Critical", "found late", 7))
        ctx["state"].write_text(json.dumps(data), encoding="utf-8")
        rc, out, _ = _scope(capsys, ctx)
        assert rc == 0
        assert [f["ref"] for f in json.loads(out)["findings"]] == ["F1", "F2", "F3"]
        assert len(_state(ctx)["arbiter"]["passes"]) == 1

    def test_printed_scope_is_validated_and_cut(self, capsys, ctx):
        """The scope reaches the arbiter's prompt: a bad path is not echoed, free text is
        cut and redacted. State keeps the recorded strings, so dedupe keys still match."""
        secret = "sk-" + "a" * 24
        title = "loop <script> bound; uses %s" % secret
        _write_state(ctx, [_f("Critical", title, 3, file="../etc/passwd")])
        rc, out, _ = _scope(capsys, ctx)
        assert rc == 0
        printed = json.loads(out)["findings"][0]
        assert printed["file"] == "(no valid path)"
        assert printed["title"] == "loop script bound uses [REDACTED]"
        stored = _pass(ctx)["scope"][0]
        assert (stored["file"], stored["title"]) == ("../etc/passwd", title)

    @pytest.mark.parametrize("arbiter", [
        "x", {"passes": "x"}, {"passes": [{"pass": True, "status": "ran"}]},
        {"passes": [{"pass": 2, "status": "ran"}]}, {"passes": [{"pass": 1, "status": "done"}]},
        {"passes": [{"pass": 1, "status": "ran"}, {"pass": 2, "status": "ran"}, {"pass": 3, "status": "ran"}]},
    ])
    def test_malformed_arbiter_record_is_usage_never_repaired(self, capsys, ctx, arbiter):
        _write_state(ctx, _base(), arbiter=arbiter)
        before = _bytes(ctx)
        assert _scope(capsys, ctx)[0] == 2
        assert _bytes(ctx) == before

    def test_unreadable_state_is_usage(self, capsys, ctx):
        assert _scope(capsys, ctx)[0] == 2
        ctx["state"].write_text("[1]", encoding="utf-8")
        assert _scope(capsys, ctx)[0] == 2


# --- record -------------------------------------------------------------------

@needs_git
class TestRecord:
    def _scoped(self, capsys, ctx, findings=None):
        _write_state(ctx, _base() if findings is None else findings)
        rc, _, _ = _scope(capsys, ctx)
        assert rc == 0

    @pytest.mark.parametrize("layout,repo,proposed,stands", [
        ("cross", "wt", "refuted", True),
        ("cross", None, "refuted", True),
        ("cross", "api", "refuted", False),
        ("cross", "api", "downgraded", False),
        ("unmarked", "wt", "refuted", False),
        ("single", "wt", "refuted", True),
        ("single", "adlc-toolkit", "refuted", True),
    ], ids=["primary-repo", "no-repo", "sibling-repo", "sibling-downgrade",
            "no-marked-primary", "single-repo", "single-repo-other-id"])
    def test_refutation_stands_only_for_a_primary_repo_finding(self, capsys, ctx, layout, repo, proposed, stands):
        """BR-5 (Phase-5 fix): evidence is checked in the primary worktree only, so in
        cross-repo mode a refutation or downgrade of a sibling repo's finding is
        rejected and the finding is fixed, and with no marked primary every repo is
        outside. A primary-repo finding, one with no repo, and any finding of a
        single-repo run (benign path: the recorder's repo id need not match the
        state's key) are judged as before."""
        wt = {"primary": layout != "unmarked", "worktree": str(ctx["root"]), "touched": True}
        repos = {"wt": wt} if layout == "single" else {"wt": wt, "api": {"path": "../api", "touched": True}}
        crit = _crit() if repo is None else dict(_crit(), repo=repo)
        _write_state(ctx, [crit], repos=repos)
        assert _scope(capsys, ctx)[0] == 0
        severity = "Major" if proposed == "downgraded" else "Critical"
        rc, out, _ = _record(capsys, ctx, _reply(_v("F1", proposed, severity, ["src/app.py:2-4"], "guarded")))
        assert rc == 0
        verdict = _verify(ctx)[0]["verdict"]
        if stands:
            assert verdict["verdict"] == proposed
        else:
            assert verdict["verdict"] == "upheld" and verdict["proposed"] == proposed
            assert f"only in the primary worktree, not repo {repo}" in verdict["rejected"]

    def test_refutation_of_a_key_a_sibling_shares_is_rejected(self, capsys, ctx):
        """BR-5 (Phase-5 fix): scope dedupes by file and title, and record writes the
        verdict onto every finding with that key, so when a sibling repo's finding
        shares the primary finding's key, its refutation is rejected and both are fixed."""
        wt = {"primary": True, "worktree": str(ctx["root"]), "touched": True}
        repos = {"wt": wt, "api": {"path": "../api", "touched": True}}
        _write_state(ctx, [dict(_crit(), repo="wt"), dict(_crit(), repo="api")], repos=repos)
        assert _scope(capsys, ctx)[0] == 0
        rc, _, _ = _record(capsys, ctx, _reply(_v("F1", "refuted", "Critical", ["src/app.py:2-4"], "guarded")))
        assert rc == 0
        verdicts = [f["verdict"] for f in _verify(ctx)]
        assert [v["verdict"] for v in verdicts] == ["upheld", "upheld"]
        assert "not repo api" in verdicts[0]["rejected"]

    def test_valid_refutation_recorded(self, capsys, ctx):
        """AC-1 (benign path): a refutation whose evidence checks out is recorded,
        on the finding and in the pass record, and takes it out of blocking."""
        self._scoped(capsys, ctx)
        rc, out, err = _record(capsys, ctx, _reply(
            _v("F1", "refuted", "Critical", ["src/app.py:2-4", GUARD], "the guard at src/app.py:2 returns early"),
            _v("F2", "upheld", "Major"),
        ))
        assert rc == 0 and err == ""
        assert out.splitlines() == [
            "F1 refuted Critical src/app.py:3 null read on retry evidence: src/app.py:2-4, " + GUARD,
            "F2 upheld Major src/app.py:5 loop bound",
        ]
        verdict = _verify(ctx)[0]["verdict"]
        at = verdict.pop("at")
        assert verdict == {"verdict": "refuted", "severity": "Critical", "evidence": ["src/app.py:2-4", GUARD],
                           "reason": "the guard at src/app.py:2 returns early", "arbiterFamily": "anthropic",
                           "pass": 1}
        assert at.endswith("Z")
        assert _verify(ctx)[1]["verdict"]["verdict"] == "upheld"
        assert [("verdict" in f) for f in _verify(ctx)] == [True, True, False, False]
        record = _pass(ctx)
        assert (record["status"], record["arbiterFamily"]) == ("ran", "anthropic")
        assert record["counts"] == {"upheld": 1, "downgraded": 0, "refuted": 1, "cannotDecide": 0,
                                    "rejected": 0, "missing": 0, "discarded": 0}
        item = record["verdicts"][0]
        assert {k: item[k] for k in ("ref", "file", "title", "line", "class")} == {
            "ref": "F1", "file": "src/app.py", "title": "null read on retry", "line": 3, "class": "defect-class"}
        assert item["verdict"]["verdict"] == "refuted"
        assert A.effective(_verify(ctx)[0], _verify(ctx)[0]["verdict"])["blocking"] is False

    @pytest.mark.parametrize("evidence,why", [
        ([], "no evidence"),
        (["src/missing.py:1"], "evidence entry 1 of 1"),
        (["src/app.py:%d" % (APP_LINES + 1)], "evidence entry 1 of 1"),
        (["../src/app.py:3"], "evidence entry 1 of 1"),
        (["untracked.py:1"], "evidence entry 1 of 1"),
        (["test:tests/test_app.py::test_absent"], "evidence entry 1 of 1"),
        (["src/app.py:3", "src/app.py:99"], "evidence entry 2 of 2"),
        (["src/app.py:3 shows the guard"], "evidence entry 1 of 1"),
        ([CREDENTIAL_CITE], "evidence entry 1 of 1"),
    ])
    @pytest.mark.parametrize("kind,severity", [("refuted", "Critical"), ("downgraded", "Minor")])
    def test_evidence_that_fails_rewrites_to_upheld(self, capsys, ctx, evidence, why, kind, severity):
        """AC-2: every entry must check out, not one; a rejection is upheld at the
        finding's own severity with proposed and rejected recorded."""
        self._scoped(capsys, ctx)
        rc, out, _ = _record(capsys, ctx, _reply(_v("F1", kind, severity, evidence), _v("F2", "upheld", "Major")))
        assert rc == 0
        verdict = _verify(ctx)[0]["verdict"]
        assert (verdict["verdict"], verdict["severity"], verdict["proposed"]) == ("upheld", "Critical", kind)
        assert why in verdict["rejected"]
        assert verdict["evidence"] == [e for e in evidence if e == "src/app.py:3"], \
            "only entries that check out are kept; a credential shaped like a citation never is"
        assert out.splitlines()[0].startswith("F1 upheld Critical src/app.py:3 null read on retry (rejected: %s, "
                                              % kind)
        assert _pass(ctx)["counts"]["rejected"] == 1
        assert A.effective(_verify(ctx)[0], verdict)["blocking"] is True

    @pytest.mark.parametrize("severity,accepted", [
        ("Minor", True), ("Nit", True), ("Major", False), ("Critical", False)])
    def test_downgrade_must_be_strictly_lower(self, capsys, ctx, severity, accepted):
        self._scoped(capsys, ctx)
        rc, out, _ = _record(capsys, ctx, _reply(_v("F1", "upheld", "Critical"),
                                                 _v("F2", "downgraded", severity, ["src/app.py:5"])))
        assert rc == 0
        verdict = _verify(ctx)[1]["verdict"]
        if accepted:
            assert (verdict["verdict"], verdict["severity"]) == ("downgraded", severity)
            assert "rejected" not in verdict
            assert out.splitlines()[1] == "F2 downgraded %s src/app.py:5 loop bound evidence: src/app.py:5" % severity
            assert A.effective(_verify(ctx)[1], verdict) == {
                "severity": severity, "mustFix": False, "blocking": False, "declined": False}
        else:
            assert (verdict["verdict"], verdict["severity"]) == ("upheld", "Major")
            assert verdict["rejected"] == "downgraded to %s, which is not below Major" % severity

    def test_upheld_never_changes_severity(self, capsys, ctx):
        """BR-4: an upheld verdict cannot raise (or quietly lower) a severity."""
        self._scoped(capsys, ctx)
        _record(capsys, ctx, _reply(_v("F1", "upheld", "Nit"), _v("F2", "upheld", "Critical")))
        assert [f["verdict"]["severity"] for f in _verify(ctx)[:2]] == ["Critical", "Major"]

    def test_cannot_decide_resolves_to_upheld(self, capsys, ctx):
        """BR-6 / AC-3: a cannot-decide Major is fixed at Major."""
        self._scoped(capsys, ctx)
        rc, out, _ = _record(capsys, ctx, _reply(_v("F1", "upheld", "Critical"),
                                                 _v("F2", "cannot-decide", "Minor", reason="cannot tell")))
        assert rc == 0
        verdict = _verify(ctx)[1]["verdict"]
        assert (verdict["verdict"], verdict["severity"], verdict["proposed"]) == ("upheld", "Major", "cannot-decide")
        assert "rejected" not in verdict and "missing" not in verdict
        assert out.splitlines()[1] == "F2 upheld Major src/app.py:5 loop bound (cannot-decide)"
        counts = _pass(ctx)["counts"]
        assert (counts["upheld"], counts["cannotDecide"], counts["rejected"]) == (2, 1, 0)
        assert A.effective(_verify(ctx)[1], verdict) == {
            "severity": "Major", "mustFix": True, "blocking": True, "declined": False}

    def test_missing_ref_is_upheld_and_unknown_ref_discarded(self, capsys, ctx):
        """BR-3 / AC-4: exactly one verdict per scoped ref."""
        self._scoped(capsys, ctx)
        rc, out, _ = _record(capsys, ctx, _reply(_v("F2", "upheld", "Major"),
                                                 _v("F9", "refuted", "Major", ["src/app.py:3"])))
        assert rc == 0
        verdict = _verify(ctx)[0]["verdict"]
        assert (verdict["verdict"], verdict["severity"], verdict["missing"]) == ("upheld", "Critical", True)
        assert verdict["evidence"] == [] and verdict["reason"] == A.MISSING_REASON
        assert out.splitlines() == [
            "F1 upheld Critical src/app.py:3 null read on retry (missing: %s)" % A.MISSING_REASON,
            "F2 upheld Major src/app.py:5 loop bound",
        ]
        counts = _pass(ctx)["counts"]
        assert (counts["upheld"], counts["missing"], counts["discarded"], counts["refuted"]) == (2, 1, 1, 0)
        assert [f["ref"] for f in _pass(ctx)["verdicts"]] == ["F1", "F2"]
        assert all(f.get("verdict", {}).get("verdict") != "refuted" for f in _verify(ctx))

    def test_two_verdicts_for_one_ref_are_rejected(self, capsys, ctx):
        self._scoped(capsys, ctx)
        rc, _, _ = _record(capsys, ctx, _reply(_v("F1", "refuted", "Critical", ["src/app.py:3"]),
                                               _v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major")))
        assert rc == 0
        verdict = _verify(ctx)[0]["verdict"]
        assert (verdict["verdict"], verdict["proposed"]) == ("upheld", "refuted")
        assert verdict["rejected"] == "the reply gave 2 verdicts for this finding"
        assert _pass(ctx)["counts"]["discarded"] == 1

    def test_observations_never_enter_verify(self, capsys, ctx):
        """BR-4 / AC-5: an observation is printed and recorded, and never a finding."""
        self._scoped(capsys, ctx)
        before = [{k: v for k, v in f.items()} for f in _verify(ctx)]
        rc, out, _ = _record(capsys, ctx, _reply(
            _v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major"),
            observations=[
                {"file": "src/util.py", "line": 2, "title": "unused import; <b>"},
                {"file": "src/app.py", "line": 99, "title": "a line past the end is dropped, not the note"},
                {"file": "untracked.py", "title": "an untracked file is not kept"},
                {"file": "../etc/passwd", "title": "a .. path is not kept"},
                {"file": CREDENTIAL_CITE.split(":")[0], "title": "a credential shaped like a path"},
            ]))
        assert rc == 0
        assert _state(ctx)["arbiter"]["observations"] == [
            {"pass": 1, "file": "src/util.py", "line": 2, "title": "unused import b"},
            {"pass": 1, "file": "src/app.py", "title": "a line past the end is dropped, not the note"},
        ]
        assert out.splitlines()[2:] == [
            "observation: src/util.py:2 unused import b",
            "observation: src/app.py a line past the end is dropped, not the note",
        ]
        after = _verify(ctx)
        assert len(after) == len(before)
        assert [{k: v for k, v in f.items() if k != "verdict"} for f in after] == before
        assert [A.effective(f, f.get("verdict"))["blocking"] for f in after] == [True, True, False, False]

    @pytest.mark.parametrize("source,evidence,accepted", [
        (["cross-family"], ["src/app.py:7"], False),
        (["cross-family"], ["test:tests/test_app.py::test_absent"], False),
        (["cross-family"], [GUARD], True),
        (["cross-family"], ["src/app.py:7", GUARD], True),
        (["cross-family"], ["src/app.py:7", "test:tests/test_app.py::test_absent"], False),
        ("cross-family", ["src/app.py:7"], False),
        (["cross-family", "bogus"], ["src/app.py:7"], False),
        (["cross-family", "panel"], ["src/app.py:7"], True),
        (["panel"], ["src/app.py:7"], True),
    ])
    @pytest.mark.parametrize("kind,severity", [("refuted", "Critical"), ("downgraded", "Minor")])
    @pytest.mark.parametrize("family", ["anthropic", "openai", None])
    def test_cross_family_only_needs_test_evidence(self, capsys, ctx, source, evidence, accepted, kind,
                                                   severity, family):
        """BR-8 / AC-6 and ADR-4, for any arbiter family: a finding only the
        cross-family reviewer raised is refuted or downgraded only with a test
        citation that checks out. Benign: the panel also raised it, so a path:line
        is enough."""
        self._scoped(capsys, ctx, [_f("Critical", "race on the cache", 7, mustFix=True, source=source)])
        rc, _, _ = _record(capsys, ctx, _reply(_v("F1", kind, severity, evidence)), family=family)
        assert rc == 0
        verdict = _verify(ctx)[0]["verdict"]
        assert verdict["verdict"] == (kind if accepted else "upheld")
        if not accepted and all(A.EvidenceChecker(str(ctx["root"])).check(e) for e in evidence):
            assert verdict["rejected"] == "a finding only the cross-family reviewer raised needs a test citation"

    @pytest.mark.parametrize("reply", [
        "", "not json", "[]", '{"verdicts": []', "null", '"text"',
        json.dumps({"verdicts": [], "extra": 1}),
        json.dumps({"observations": []}),
        json.dumps({"verdicts": {}}),
        json.dumps({"verdicts": [], "observations": {}}),
        json.dumps({"verdicts": [dict(_v("F1", "refuted", "Critical", ["src/app.py:3"]), note="x")]}),
        json.dumps({"verdicts": [{k: v for k, v in _v("F1", "upheld", "Critical").items() if k != "reason"}]}),
        json.dumps(_reply(_v("1", "upheld", "Critical"))),
        json.dumps(_reply(_v("F12345", "upheld", "Critical"))),
        json.dumps(_reply(_v("F1\n", "upheld", "Critical"))),
        json.dumps(_reply(_v("F1", "rejected", "Critical"))),
        json.dumps(_reply(_v("F1", "Refuted", "Critical"))),
        json.dumps(_reply(_v("F1", "upheld", "High"))),
        json.dumps(_reply(dict(_v("F1", "upheld", "Critical"), evidence="src/app.py:3"))),
        json.dumps(_reply(_v("F1", "upheld", "Critical", ["src/app.py:%d" % i for i in range(1, 12)]))),
        json.dumps(_reply(_v("F1", "upheld", "Critical", [3]))),
        json.dumps(_reply(dict(_v("F1", "upheld", "Critical"), reason=None))),
        json.dumps({"verdicts": [_v("F1", "upheld", "Critical")] * 201}),
        json.dumps(_reply(observations=[{"file": "src/app.py", "title": "t"}] * 51)),
        json.dumps(_reply(observations=[{"file": "src/app.py"}])),
        json.dumps(_reply(observations=[{"file": "src/app.py", "title": "t", "line": True}])),
        json.dumps(_reply(observations=[{"file": "src/app.py", "title": "t", "line": 0}])),
        json.dumps(_reply(observations=[{"file": "src/app.py", "title": "t", "severity": "Major"}])),
        '{"verdicts": [], "verdicts": [%s]}' % json.dumps(_v("F1", "refuted", "Critical", ["src/app.py:3"])),
        '{"verdicts": [{"ref": "F1", "verdict": "upheld", "severity": "Critical", "evidence": [], '
        '"reason": "r", "reason": "s"}]}',
        '{"verdicts": [], "observations": [{"file": "src/app.py", "title": "t", "line": NaN}]}',
        b"\xff\xfe not utf-8",
        "x" * (1024 * 1024 + 1),
    ], ids=lambda reply: "reply-%d" % len(reply))  # a 1 MiB id would reach the env as PYTEST_CURRENT_TEST
    def test_invalid_output_is_skipped(self, capsys, ctx, reply):
        """BR-9: output that is not JSON or fails the closed shape records skipped /
        invalid-output, applies nothing, prints one stderr line, and exits 3."""
        self._scoped(capsys, ctx)
        rc, out, err = _record(capsys, ctx, reply)
        assert rc == 3
        assert err == SKIP_LINE % (1, "invalid-output")
        assert out.startswith("arbiter reply not applied: ") and out.count("\n") == 1
        assert all("verdict" not in f for f in _verify(ctx))
        record = _pass(ctx)
        assert (record["status"], record["reason"]) == ("skipped", "invalid-output")
        assert [e["ref"] for e in record["scope"]] == ["F1", "F2"]
        assert record["verdicts"] == [] and record["counts"] == dict.fromkeys(A.COUNT_KEYS, 0)
        assert _state(ctx)["arbiter"]["observations"] == []
        before = _bytes(ctx)
        good = _reply(_v("F1", "refuted", "Critical", ["src/app.py:3"]), _v("F2", "upheld", "Major"))
        rc, _, err = _record(capsys, ctx, good)
        assert (rc, err) == (3, SKIP_LINE % (1, "invalid-output")), "no retry until a verdict suits"
        assert _bytes(ctx) == before

    @pytest.mark.parametrize("reply", [
        "```json\n%s\n```\n" % json.dumps(_reply(_v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major"))),
        "\n  %s  \n" % json.dumps(_reply(_v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major"))),
        json.dumps(_reply(_v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major"), observations=[])),
        json.dumps(_reply()),
    ])
    def test_valid_shapes_are_accepted(self, capsys, ctx, reply):
        """Benign neighbours of BR-9: one enclosing fence, surrounding space, an
        absent or empty observations list, and an empty verdicts list."""
        self._scoped(capsys, ctx)
        rc, out, err = _record(capsys, ctx, reply)
        assert rc == 0 and err == ""
        assert _pass(ctx)["status"] == "ran"
        assert len(out.splitlines()) == 2

    def test_verdict_written_before_print(self, capsys, ctx, monkeypatch):
        """BR-11 / AC-13: one atomic write holds every verdict on its verify entry and
        the pass record, and it lands before the first line is printed."""
        self._scoped(capsys, ctx)
        writes = []
        write_state = A.RO.write_state
        monkeypatch.setattr(A.RO, "write_state", lambda path, data: (writes.append(path), write_state(path, data)))
        seen = []
        out = A._out
        skip_line = A._skip_line
        monkeypatch.setattr(A, "_out", lambda line: (seen.append(_state(ctx)), out(line)))
        monkeypatch.setattr(A, "_skip_line", lambda n, r: (seen.append(_state(ctx)), skip_line(n, r)))
        rc, _, _ = _record(capsys, ctx, _reply(_v("F1", "refuted", "Critical", ["src/app.py:3"]),
                                               _v("F2", "downgraded", "Minor", ["src/app.py:5"]),
                                               observations=[{"file": "src/util.py", "title": "note"}]))
        assert rc == 0 and len(writes) == 1
        first = seen[0]
        assert [f.get("verdict", {}).get("verdict") for f in first["verify"]["findings"]] == [
            "refuted", "downgraded", None, None]
        assert first["arbiter"]["passes"][0]["status"] == "ran"
        assert first["arbiter"]["observations"][0]["title"] == "note"
        # invalid-output: the skip is recorded before its stderr line too
        _write_state(ctx, _base())
        writes.clear()
        seen.clear()
        assert _scope(capsys, ctx)[0] == 0
        assert len(writes) == 1 and seen[0]["arbiter"]["passes"][0]["status"] == "pending"
        writes.clear()
        seen.clear()
        assert _record(capsys, ctx, "not json")[0] == 3
        assert len(writes) == 1 and seen[0]["arbiter"]["passes"][0]["reason"] == "invalid-output"

    def test_nothing_runs_in_the_worktree(self, ctx):
        """LESSON-718: a planted conftest.py, a pytest.py and a json.py that would
        shadow the real ones are never imported, by record or by check-evidence."""
        marker = ctx["tmp"] / "executed"
        payload = "open(%r, 'a').write(__name__ + '\\n')\n" % str(marker)
        _commit(ctx["root"], {"conftest.py": payload, "pytest.py": payload, "json.py": payload,
                              "tests/conftest.py": payload, "tests/__init__.py": payload}, "hostile")
        _write_state(ctx, _base())
        run = [sys.executable, str(SCRIPT)]
        proc = subprocess.run(run + ["scope", "--state", str(ctx["state"]), "--pass", "1"],
                              cwd=str(ctx["root"]), capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        reply = ctx["spec"] / "arbiter-pass-1.json"
        reply.write_text(json.dumps(_reply(_v("F1", "refuted", "Critical", [GUARD]),
                                           _v("F2", "upheld", "Major"))), encoding="utf-8")
        proc = subprocess.run(run + ["record", "--state", str(ctx["state"]), "--worktree", str(ctx["root"]),
                                     "--pass", "1", "--input", str(reply)],
                              cwd=str(ctx["root"]), capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines()[0].startswith("F1 refuted Critical")
        proc = subprocess.run(run + ["check-evidence", "--worktree", str(ctx["root"]), "--cite", GUARD,
                                     "--cite", "test:tests/test_app.py::test_absent"],
                              cwd=str(ctx["root"]), capture_output=True, text=True)
        assert json.loads(proc.stdout) == {GUARD: True, "test:tests/test_app.py::test_absent": False}
        assert not marker.exists(), marker.read_text()

    def test_reason_is_cut_then_redacted_keeping_real_citations(self, capsys, ctx):
        """The reason is free text: cut to the narrow charset, then the declineReason
        redaction, which keeps a citation the repository holds whole and redacts a
        credential shaped like one (LESSON-916)."""
        rel = "tools/risk-assessment-" + "x" * 20 + ".py"
        _commit(ctx["root"], {rel: "".join("v%d = %d\n" % (i, i) for i in range(1, 16))}, "risk")
        self._scoped(capsys, ctx)
        secret = "sk-" + "b" * 24
        reason = "%s:12 clamps it; <b>%s</b> and %s" % (rel, secret, CREDENTIAL_CITE)
        assert A.RO.redact(rel + ":12") != rel + ":12", "the chain alone would cut into this citation"
        _record(capsys, ctx, _reply(_v("F1", "refuted", "Critical", [rel + ":12"], reason),
                                    _v("F2", "upheld", "Major")))
        verdict = _verify(ctx)[0]["verdict"]
        assert verdict["reason"] == "%s:12 clamps it b [REDACTED] /b and [REDACTED]/x.py:3" % rel
        assert verdict["evidence"] == [rel + ":12"] and verdict["verdict"] == "refuted"

    def test_rerecord_replays_and_writes_nothing(self, capsys, ctx):
        """A resume after the write: the recorded verdicts are printed again, and a
        second reply is never applied."""
        self._scoped(capsys, ctx)
        rc, first, _ = _record(capsys, ctx, _reply(_v("F1", "refuted", "Critical", ["src/app.py:3"]),
                                                   _v("F2", "upheld", "Major"),
                                                   observations=[{"file": "src/util.py", "title": "note"}]))
        assert rc == 0
        before = _bytes(ctx)
        rc, again, err = _record(capsys, ctx, _reply(_v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major")))
        assert (rc, again) == (0, first)
        assert "already recorded" in err
        assert _bytes(ctx) == before

    def test_replay_keeps_evidence_a_later_commit_moved(self, capsys, ctx):
        """A resume after Step C's fix commit: the evidence checked when the verdict
        was recorded is printed again, though the cited line is gone at HEAD, because
        Step C builds the declineReason from that list (Phase-5 fix)."""
        self._scoped(capsys, ctx)
        rc, first, _ = _record(capsys, ctx, _reply(_v("F1", "refuted", "Critical", ["src/app.py:3"], "guarded"),
                                                   _v("F2", "upheld", "Major")))
        assert rc == 0 and "src/app.py:3" in first
        (ctx["root"] / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
        _git(ctx["root"], "commit", "-qam", "shrink")
        rc, again, err = _record(capsys, ctx, _reply(_v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major")))
        assert (rc, again) == (0, first) and "already recorded" in err

    def test_steps_out_of_order_are_usage(self, capsys, ctx):
        _write_state(ctx, _base())
        good = _reply(_v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major"))
        rc, _, err = _record(capsys, ctx, good)
        assert rc == 2 and "run scope first" in err
        assert "arbiter" not in _state(ctx), "a refusal writes nothing"
        _scope(capsys, ctx)
        assert _record(capsys, ctx, good, n=2)[0] == 2, "pass 2 before pass 1 is recorded"
        before = _bytes(ctx)
        args = ["record", "--state", ctx["state"], "--worktree", ctx["root"], "--pass", "1"]
        assert _main(capsys, *args, "--input", ctx["spec"] / "absent.json")[0] == 2
        assert _main(capsys, "record", "--state", ctx["state"], "--worktree", ctx["tmp"] / "nowhere",
                     "--pass", "1", "--input", ctx["spec"] / "absent.json")[0] == 2
        assert _main(capsys, *args)[0] == 2, "--input is required: never stdin"
        assert _bytes(ctx) == before and _pass(ctx)["status"] == "pending"
        _main(capsys, "skip", "--state", ctx["state"], "--pass", "1", "--reason", "subagent-mode")
        rc, _, err = _record(capsys, ctx, good)
        assert rc == 2 and "skipped (subagent-mode)" in err

    @pytest.mark.parametrize("family,recorded", [
        ("anthropic", "anthropic"), ("moonshot", "moonshot"), ("Anthropic", "unknown"),
        ("kimi-k2", "unknown"), ("", "unknown"), (None, "unknown"),
    ])
    def test_arbiter_family_is_normalised(self, capsys, ctx, family, recorded):
        self._scoped(capsys, ctx)
        _record(capsys, ctx, _reply(_v("F1", "upheld", "Critical")), family=family)
        assert _pass(ctx)["arbiterFamily"] == recorded
        assert {f["verdict"]["arbiterFamily"] for f in _verify(ctx)[:2]} == {recorded}

    def test_pass_two_verdict_replaces_the_one_on_verify_and_pass_one_keeps_its_own(self, capsys, ctx):
        self._scoped(capsys, ctx)
        _record(capsys, ctx, _reply(_v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major")))
        rc, out, _ = _scope(capsys, ctx, n=2)
        assert rc == 0 and [f["ref"] for f in json.loads(out)["findings"]] == ["F1", "F2"]
        rc, _, _ = _record(capsys, ctx, _reply(_v("F1", "refuted", "Critical", ["src/app.py:3"]),
                                               _v("F2", "upheld", "Major")), n=2)
        assert rc == 0
        assert (_verify(ctx)[0]["verdict"]["verdict"], _verify(ctx)[0]["verdict"]["pass"]) == ("refuted", 2)
        assert _pass(ctx, 1)["verdicts"][0]["verdict"]["verdict"] == "upheld"
        assert _pass(ctx, 2)["status"] == "ran"


# --- skip ---------------------------------------------------------------------

@needs_git
class TestSkip:
    @pytest.mark.parametrize("reason", ["subagent-mode", "no-subagents"])
    def test_skip_records_one_reason_and_one_stderr_line(self, capsys, ctx, reason):
        _write_state(ctx, _base())
        rc, out, err = _main(capsys, "skip", "--state", ctx["state"], "--pass", "1", "--reason", reason)
        assert (rc, out, err) == (0, "", SKIP_LINE % (1, reason))
        record = _pass(ctx)
        assert (record["status"], record["reason"], record["arbiterFamily"]) == ("skipped", reason, "unknown")
        assert record["scope"] == [] and record["counts"] == dict.fromkeys(A.COUNT_KEYS, 0)
        assert all("verdict" not in f for f in _verify(ctx))

    def test_skip_is_idempotent(self, capsys, ctx):
        """A pass keeps exactly one recorded reason; a repeat writes nothing."""
        _write_state(ctx, _base())
        _main(capsys, "skip", "--state", ctx["state"], "--pass", "1", "--reason", "subagent-mode")
        before = _bytes(ctx)
        for reason in ("subagent-mode", "no-subagents"):
            rc, _, err = _main(capsys, "skip", "--state", ctx["state"], "--pass", "1", "--reason", reason)
            assert (rc, err) == (0, SKIP_LINE % (1, "subagent-mode"))
        assert _bytes(ctx) == before

    @pytest.mark.parametrize("reason", ["no-blocking-findings", "invalid-output", "bored", ""])
    def test_skip_takes_only_its_two_reasons(self, capsys, ctx, reason):
        _write_state(ctx, _base())
        before = _bytes(ctx)
        assert _main(capsys, "skip", "--state", ctx["state"], "--pass", "1", "--reason", reason)[0] == 2
        assert _bytes(ctx) == before

    def test_skip_of_a_pending_pass_keeps_its_scope(self, capsys, ctx):
        _write_state(ctx, _base())
        _scope(capsys, ctx)
        _main(capsys, "skip", "--state", ctx["state"], "--pass", "1", "--reason", "no-subagents")
        record = _pass(ctx)
        assert (record["status"], [e["ref"] for e in record["scope"]]) == ("skipped", ["F1", "F2"])

    def test_skip_out_of_order_is_usage(self, capsys, ctx):
        _write_state(ctx, _base())
        skip = ["skip", "--state", ctx["state"], "--reason", "subagent-mode", "--pass"]
        assert _main(capsys, *skip, "2")[0] == 2, "pass 2 needs pass 1"
        assert _main(capsys, *skip, "3")[0] == 2
        _scope(capsys, ctx)
        _record(capsys, ctx, _reply(_v("F1", "upheld", "Critical"), _v("F2", "upheld", "Major")))
        before = _bytes(ctx)
        rc, _, err = _main(capsys, *skip, "1")
        assert rc == 2 and "already ran" in err
        assert _bytes(ctx) == before
        assert _main(capsys, *skip, "2")[0] == 0
        assert _pass(ctx, 2)["reason"] == "subagent-mode"


# --- check-evidence -----------------------------------------------------------

@needs_git
class TestCheckEvidence:
    def test_one_boolean_per_citation_by_the_same_check(self, capsys, ctx):
        cites = ["src/app.py:3", "src/app.py:99", GUARD, "test:web/ui.test.js::renders empty state",
                 "../src/app.py:3", "src/app.py:3 and more"]
        rc, out, _ = _main(capsys, "check-evidence", "--worktree", ctx["root"],
                           *itertools.chain.from_iterable(("--cite", c) for c in cites))
        assert rc == 0 and out.count("\n") == 1
        result = json.loads(out)
        assert list(result) == cites
        checker = A.EvidenceChecker(str(ctx["root"]))
        assert result == {c: checker.check(c) for c in cites}
        assert list(result.values()) == [True, False, True, True, False, False]

    def test_usage(self, capsys, ctx):
        assert _main(capsys, "check-evidence", "--worktree", ctx["root"])[0] == 2
        assert _main(capsys, "check-evidence", "--worktree", ctx["tmp"] / "nowhere", "--cite", "a.py:1")[0] == 2


# --- the evidence check -------------------------------------------------------

@needs_git
class TestEvidenceChecker:
    @pytest.mark.parametrize("entry,ok", [
        # benign: each grammar form, checking out at HEAD
        ("src/app.py:3", True),
        ("src/app.py:1-%d" % APP_LINES, True),
        ("src/app.py:%d" % APP_LINES, True),
        ("src/util.py:3", True),
        ("README.md:1", True),
        (GUARD, True),
        ("test:tests/test_app.py::TestRetry::test_param", True),
        ("test:tests/test_app.py::test_param", True),
        ("test:web/ui.test.js::renders empty state", True),
        ("test:partials/tests/x.test.sh::case_one", True),
        ("test:pkg/x_test.go::TestX", True),
        # must-fire: each way an entry fails
        ("", False),
        ("src/app.py", False),
        ("src/app.py:0", False),
        ("src/app.py:%d" % (APP_LINES + 1), False),
        ("src/app.py:5-3", False),
        ("src/app.py:3-%d" % (APP_LINES + 1), False),
        ("src/util.py:4", False),
        ("src/missing.py:1", False),
        ("untracked.py:1", False),
        ("tests/test_staged.py:1", False),
        ("../src/app.py:3", False),
        ("src/../src/app.py:3", False),
        ("/abs/src/app.py:3", False),
        ("src/app.py:3 shows the guard", False),
        ("see src/app.py:3", False),
        ("src/app.py:3, src/app.py:4", False),
        ("src/app.py:3.", False),
        ("test:tests/test_app.py::test_absent", False),
        ("test:tests/test_app.py::helper", False),
        ("test:tests/test_app.py::test_guard passes", False),
        ("test:tests/test_app.py::test_guardian", False),
        ("test:tests/test_app.py::test_guard[a]", False),
        ("test:tests/test_app.py::TestRetry::test_guard", False),
        ("test:tools/helper.py::test_not_a_test_file", False),
        ("test:tests/test_staged.py::test_staged", False),
        ("test:../tests/test_app.py::test_guard", False),
        ("test:web/ui.test.js::renders", False),
        ("tests/test_app.py::test_guard", False),
        (CREDENTIAL_CITE, False),
        (3, False),
        (None, False),
    ])
    def test_one_entry_is_one_token_that_checks_out_at_head(self, ctx, entry, ok):
        """BR-5 / AC-2: a missing file, an out-of-range line, a .. path, an untracked
        file, a test the file does not define, or prose around a token fails."""
        assert A.EvidenceChecker(str(ctx["root"])).check(entry) is ok

    def test_every_entry_must_check_out_not_one(self, ctx):
        """ADR-3: unlike DeclineChecker, one good citation does not carry a bad one."""
        checker = A.EvidenceChecker(str(ctx["root"]))
        assert checker.verdict(["src/app.py:3", GUARD]) == (True, "")
        assert checker.verdict(["src/app.py:3", "src/app.py:99"]) == (
            False, "evidence entry 2 of 2 does not check out at HEAD")
        assert checker.verdict([]) == (False, "no evidence")
        assert checker.verdict(None) == (False, "no evidence")
        assert checker.verdict("src/app.py:3") == (False, "no evidence")
        assert A.CF.DeclineChecker(str(ctx["root"])).verdict("src/app.py:3 and src/app.py:99")[0] is True

    def test_cross_only_needs_a_test_citation(self, ctx):
        checker = A.EvidenceChecker(str(ctx["root"]))
        assert checker.verdict(["src/app.py:3"], cross_only=True)[0] is False
        assert checker.verdict([GUARD], cross_only=True) == (True, "")
        assert checker.verdict(["src/app.py:3", GUARD], cross_only=True) == (True, "")
        assert checker.verdict(["src/app.py:3"]) == (True, "")

    def test_reads_head_not_disk(self, ctx):
        (ctx["root"] / "src" / "app.py").write_text("x\n" * 40, encoding="utf-8")
        checker = A.EvidenceChecker(str(ctx["root"]))
        assert checker.check("src/app.py:%d" % APP_LINES) is True
        assert checker.check("src/app.py:%d" % (APP_LINES + 1)) is False

    def test_enclosing_repo_is_not_asked(self, tmp_path):
        """LESSON-743: a directory with no .git of its own checks out nothing, though
        the repository that encloses it tracks the file."""
        outer = tmp_path / "outer"
        _make_repo(outer)
        assert A.EvidenceChecker(str(outer)).check("README.md:1") is True
        nested = A.EvidenceChecker(str(outer / "src"))
        assert nested.check("app.py:1") is False
        assert A.EvidenceChecker(str(outer / "tests")).check("test:test_app.py::test_guard") is False


# --- the verdict-to-finding rule ----------------------------------------------

def _oracle(severity, must_fix, verdict):
    """The architecture's rule, restated independently of the module."""
    order = ["Critical", "Major", "Minor", "Nit"]
    truthy = bool(must_fix)
    kind = verdict.get("verdict") if isinstance(verdict, dict) else None
    if isinstance(verdict, dict) and ("rejected" in verdict or "missing" in verdict):
        kind = None
    if kind == "refuted":
        return {"severity": severity, "mustFix": truthy, "blocking": False, "declined": True}
    new = verdict.get("severity") if kind == "downgraded" else None
    if new in order and severity in order and order.index(new) > order.index(severity):
        keep = truthy and new in ("Critical", "Major")
        return {"severity": new, "mustFix": keep, "blocking": new == "Critical" or keep, "declined": False}
    return {"severity": severity, "mustFix": truthy, "blocking": severity == "Critical" or truthy,
            "declined": False}


_VERDICT_CASES = [None] + [{"verdict": k, "severity": s} for k in ("upheld", "downgraded", "refuted",
                                                                     "cannot-decide")
                           for s in ("Critical", "Major", "Minor", "Nit")]


class TestEffective:
    def test_fixture_table(self):
        for row in A.EFFECTIVE_FIXTURE:
            assert A.effective(row["finding"], row["verdict"]) == row["expect"], row

    def test_fixture_rows_round_trip_as_json(self):
        """The parity test reads the table as JSON, so it must survive JSON."""
        rows = json.loads(json.dumps(A.EFFECTIVE_FIXTURE))
        assert A.effective_rows(rows) == [row["expect"] for row in rows]

    @pytest.mark.parametrize("severity,must_fix,verdict", list(itertools.product(
        ("Critical", "Major", "Minor", "Nit"), (True, False, None), _VERDICT_CASES)))
    def test_matches_an_independent_oracle(self, severity, must_fix, verdict):
        finding = {"severity": severity}
        if must_fix is not None:
            finding["mustFix"] = must_fix
        assert A.effective(finding, verdict) == _oracle(severity, must_fix, verdict)

    def test_rejected_or_missing_verdicts_change_nothing(self):
        finding = {"severity": "Critical", "mustFix": True}
        unchanged = A.effective(finding)
        for extra in ({"rejected": "no evidence"}, {"missing": True}):
            for kind in ("refuted", "downgraded"):
                assert A.effective(finding, dict({"verdict": kind, "severity": "Nit"}, **extra)) == unchanged

    def test_never_raises_on_data(self):
        for finding, verdict in ((None, None), ({}, {}), ("x", []), ({"severity": 3}, {"verdict": 3})):
            assert A.effective(finding, verdict)["declined"] is False


# --- check and pr-section (TASK-305) -------------------------------------------

AT = "2026-12-02T00:00:00Z"


def _stored(kind, severity, n=1, evidence=("src/app.py:3",), reason="judged from the code", **extra):
    """A verdict as ``record`` stores it on a ``verify`` entry."""
    value = {"verdict": kind, "severity": severity, "evidence": list(evidence), "reason": reason,
             "arbiterFamily": "anthropic", "pass": n, "at": AT}
    value.update(extra)
    return value


def _passes_for(findings):
    """The ``arbiter.passes`` a ``record`` would have left behind for these
    findings' verdicts, so ``check`` finds each verdict in the arbiter's record."""
    passes = {}
    for f in findings:
        v = f.get("verdict")
        if not isinstance(v, dict):
            continue
        n = v.get("pass") if v.get("pass") in (1, 2) else 1
        item = {"ref": "F%d" % (len(passes.get(n, [])) + 1), "file": f.get("file", ""),
                "title": f.get("title", ""), "class": f.get("class", "x"), "verdict": v}
        passes.setdefault(n, []).append(item)
    if not passes:
        return None
    out = [_ran(n, verdicts=passes.get(n, [])) for n in range(1, max(passes) + 1)]
    return {"passes": out, "observations": []}


def _plain_state(tmp_path, findings, **extra):
    """A state file with no checkout behind it: ``check`` and ``pr-section`` read the state alone.
    With no ``arbiter`` given, the one a ``record`` of these verdicts would leave is written."""
    data = {"req": "REQ-001", "verify": {"findings": findings, "loops": 0, "consolidatedAt": "2026-12-03T00:00:00Z"}}
    if "arbiter" not in extra:
        record = _passes_for(findings)
        if record is not None:
            data["arbiter"] = record
    data.update(extra)
    path = tmp_path / "pipeline-state.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def _check(capsys, path):
    rc, out, err = _main(capsys, "check", "--state", path)
    return rc, out.splitlines(), err


def _section(capsys, path):
    rc, out, err = _main(capsys, "pr-section", "--state", path)
    assert (rc, err) == (0, "")
    return out


def _ran(n=1, family="anthropic", counts=None, verdicts=()):
    return {"pass": n, "status": "ran", "arbiterFamily": family, "scope": [],
            "counts": counts or dict.fromkeys(A.COUNT_KEYS, 0), "verdicts": list(verdicts), "at": AT}


NONE_OUTSTANDING = ["arbiter verdicts: none outstanding"]


class TestCheck:
    """BR-7: Step C is bound to the verdicts; Phase 6 refuses what it was not bound to."""

    def test_skipped_arbiter_declines_nothing(self, capsys, tmp_path):
        """BR-9: with the arbiter skipped, or never recorded, nothing may be declined;
        everything else is as it was (a finding with no verdict is not held to fixing)."""
        kept = [_crit(), dict(_must(), fixed=True), dict(_minor(), disposition="deferred"),
                _f("Nit", "spacing", 4)]
        skipped = {"passes": [{"pass": 1, "status": "skipped", "reason": "subagent-mode",
                               "arbiterFamily": "unknown", "scope": [], "counts": {}, "verdicts": [],
                               "at": AT}], "observations": []}
        for extra in ({}, {"arbiter": skipped}):
            assert _check(capsys, _plain_state(tmp_path, kept, **extra)) == (0, NONE_OUTSTANDING, "")
            declined = dict(_major(), disposition="declined", declineReason="src/util.py:2 names it")
            rc, lines, _ = _check(capsys, _plain_state(tmp_path, kept + [declined], **extra))
            assert (rc, lines) == (1, ["arbiter finding declined without an arbiter refutation: "
                                       "Major src/util.py:2 naming drift"])

    def test_minor_deferral_kept_and_upheld_critical_not_deferrable(self, capsys, tmp_path):
        """AC-9: an upheld Minor and a Major downgraded to Minor may be deferred; an
        upheld Critical may not."""
        benign = [dict(_minor(), disposition="deferred", verdict=_stored("upheld", "Minor")),
                  dict(_must(), disposition="deferred", verdict=_stored("downgraded", "Minor"))]
        assert _check(capsys, _plain_state(tmp_path, benign)) == (0, NONE_OUTSTANDING, "")
        critical = dict(_crit(), disposition="deferred", verdict=_stored("upheld", "Critical"))
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, benign + [critical]))
        assert (rc, lines) == (1, ["arbiter finding upheld and blocking at Critical, but deferred: "
                                   "Critical src/app.py:3 null read on retry"])

    @pytest.mark.parametrize("verdict,ok", [
        (_stored("upheld", "Critical", 2), True),
        (_stored("upheld", "Critical", 2, proposed="cannot-decide"), True),
        (_stored("upheld", "Critical", 2, proposed="refuted", rejected="no evidence"), True),
        (_stored("downgraded", "Major", 2), True),
        (_stored("upheld", "Critical", 1), False),
        (_stored("refuted", "Critical", 2), False),
        (_stored("upheld", "Critical", "2"), False),
        (None, False),
    ], ids=["upheld-pass-two", "cannot-decide-pass-two", "rejected-pass-two",
            "downgraded-still-blocking-pass-two", "upheld-pass-one", "refuted-pass-two",
            "pass-as-string", "no-verdict"])
    def test_unresolved_only_after_pass_two(self, capsys, tmp_path, verdict, ok):
        """BR-10, AC-10: a finding the arbiter held in pass 2 that its one fix pass did
        not fix may be ``unresolved``; nothing else may."""
        finding = dict(_crit(), mustFix=True, disposition="unresolved")
        if verdict is not None:
            finding["verdict"] = verdict
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, [finding]))
        if ok:
            assert (rc, lines) == (0, NONE_OUTSTANDING)
        elif isinstance(verdict, dict) and not isinstance(verdict.get("pass"), int):
            # A pass that is not a number is no verdict the arbiter could have recorded.
            assert (rc, lines) == (1, ["arbiter finding verdict is not the one the arbiter recorded: "
                                       "Critical src/app.py:3 null read on retry"])
        else:
            assert (rc, lines) == (1, ["arbiter finding unresolved without a pass-2 upheld or downgraded "
                                       "verdict: Critical src/app.py:3 null read on retry"])

    @pytest.mark.parametrize("pass_two", ["invalid-output", "no-blocking-findings"])
    def test_unresolved_after_a_skipped_pass_two(self, capsys, tmp_path, pass_two):
        """BR-9, BR-10: a pass 2 skipped after pass 1 ran leaves the pass-1 verdict
        final, so a finding pass 1 upheld that the one fix pass did not fix may be
        ``unresolved``: a skip never halts. A finding with no verdict may not."""
        held = dict(_crit(), mustFix=True, disposition="unresolved", verdict=_stored("upheld", "Critical", 1))
        record = _passes_for([held])
        record["passes"].append({"pass": 2, "status": "skipped", "reason": pass_two, "scope": [],
                                 "arbiterFamily": "unknown", "at": AT})
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, [held], arbiter=record))
        assert (rc, lines) == (0, NONE_OUTSTANDING)
        bare = dict(_crit(), mustFix=True, disposition="unresolved")
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, [bare], arbiter=record))
        assert rc == 1 and lines[0].startswith("arbiter finding unresolved without")

    @pytest.mark.parametrize("reason", ["subagent-mode", "no-subagents", "no-consolidation"])
    def test_unresolved_after_a_pass_two_never_dispatched_is_refused(self, capsys, tmp_path, reason):
        """A pass 2 skipped because the arbiter could not run has not shown the
        finding past one fix, so it is fixed, never ``unresolved`` (Phase-5 fix)."""
        held = dict(_crit(), mustFix=True, disposition="unresolved", verdict=_stored("upheld", "Critical", 1))
        record = _passes_for([held])
        record["passes"].append({"pass": 2, "status": "skipped", "reason": reason, "scope": [],
                                 "arbiterFamily": "unknown", "at": AT})
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, [held], arbiter=record))
        assert rc == 1 and lines[0].startswith("arbiter finding unresolved without")

    def test_unresolved_after_pass_two_still_pending_is_refused(self, capsys, tmp_path):
        """A pass 2 with no outcome (scoped, never recorded) makes no pass-1 verdict final."""
        held = dict(_crit(), mustFix=True, disposition="unresolved", verdict=_stored("upheld", "Critical", 1))
        record = _passes_for([held])
        record["passes"].append({"pass": 2, "status": "pending", "scope": [], "arbiterFamily": "unknown", "at": AT})
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, [held], arbiter=record))
        assert rc == 1 and lines[0].startswith("arbiter finding unresolved without")

    @pytest.mark.parametrize("planted", [
        _stored("refuted", "Critical", 1),
        _stored("downgraded", "Minor", 1),
        _stored("upheld", "Minor", 1),
    ], ids=["refuted", "downgraded", "severity-changed"])
    def test_a_verdict_the_arbiter_did_not_record_is_refused(self, capsys, tmp_path, planted):
        """BR-7, BR-11: a verdict on a ``verify`` entry that the arbiter's pass record
        does not hold (written by hand, or passed in an R3 input) retires nothing."""
        record = {"passes": [_ran(1, verdicts=[{"ref": "F1", "file": "src/app.py", "title": "null read on retry",
                                                "class": "x", "verdict": _stored("upheld", "Critical", 1)}])],
                  "observations": []}
        finding = dict(_crit(), mustFix=True, disposition="declined",
                       declineReason="src/app.py:3", verdict=planted)
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, [finding], arbiter=record))
        assert (rc, lines) == (1, ["arbiter finding verdict is not the one the arbiter recorded: "
                                   "Critical src/app.py:3 null read on retry"])
        benign = dict(finding, verdict=_stored("upheld", "Critical", 1), disposition="fixed")
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, [benign], arbiter=record))
        assert (rc, lines) == (0, NONE_OUTSTANDING)

    @pytest.mark.parametrize("extra,problem", [
        ({"disposition": "fixed"}, None),
        ({"fixed": True}, None),
        ({"disposition": "ignored", "fixed": True}, None),
        ({}, "upheld and blocking at Critical, but not fixed"),
        ({"disposition": "ignored"}, "upheld and blocking at Critical, but not fixed"),
        ({"disposition": "deferred"}, "upheld and blocking at Critical, but deferred"),
        ({"disposition": "deferred", "fixed": True}, "upheld and blocking at Critical, but deferred"),
        ({"disposition": "declined", "declineReason": "src/app.py:3"}, "declined without an arbiter refutation"),
    ], ids=["fixed", "fixed-flag", "unknown-disposition-fixed-flag", "no-disposition",
            "unknown-disposition", "deferred", "deferred-with-fixed-flag", "declined"])
    def test_upheld_blocking_is_fixed_or_refused(self, capsys, tmp_path, extra, problem):
        """BR-7: the fixer may not decline or defer an upheld Critical; ``fixed`` and the
        R3 ``fixed`` flag pass, read as ``cross_family.outstanding`` reads them."""
        finding = dict(_crit(), verdict=_stored("upheld", "Critical"), **extra)
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, [finding]))
        if problem is None:
            assert (rc, lines) == (0, NONE_OUTSTANDING)
        else:
            assert (rc, lines) == (1, ["arbiter finding %s: Critical src/app.py:3 null read on retry" % problem])

    @pytest.mark.parametrize("finding,verdict,blocks", [
        (_crit(), _stored("downgraded", "Major"), False),
        (dict(_crit(), mustFix=True), _stored("downgraded", "Major"), True),
        (_must(), _stored("downgraded", "Minor"), False),
        (_must(), _stored("downgraded", "Major"), True),
        (_crit(), _stored("downgraded", "Major", rejected="no evidence"), True),
        (_crit(), _stored("refuted", "Critical", missing=True), True),
        (_minor(), _stored("upheld", "Minor"), False),
        (dict(_minor(), mustFix=True), _stored("upheld", "Minor"), True),
    ], ids=["critical-to-major", "must-fix-critical-to-major", "must-fix-major-to-minor",
            "downgrade-not-lower", "rejected-downgrade", "missing-refutation", "upheld-minor",
            "upheld-must-fix-minor"])
    def test_downgraded_is_judged_at_its_new_severity(self, capsys, tmp_path, finding, verdict, blocks):
        """BR-7: blocking is ``effective()`` at the resulting severity, so a deferral
        stands or falls with what the verdict left."""
        state = _plain_state(tmp_path, [dict(finding, disposition="deferred", verdict=verdict)])
        rc, lines, _ = _check(capsys, state)
        assert rc == (1 if blocks else 0), lines
        if blocks:
            assert "blocking at %s, but deferred" % A.effective(finding, verdict)["severity"] in lines[0]

    def test_refuted_decline_passes_for_panel_and_cross_family(self, capsys, tmp_path):
        """AC (TASK-305): a refuted finding recorded ``declined`` passes; one without a
        refutation fails, panel or cross-family alike."""
        refuted = _stored("refuted", "Critical", evidence=[GUARD])
        good = [dict(_crit(), disposition="declined", verdict=refuted),
                dict(_crit(), title="raised twice", source=["panel", "cross-family"],
                     disposition="declined", verdict=refuted),
                dict(_crit(), title="cross only", source=["cross-family"], disposition="declined",
                     verdict=refuted)]
        assert _check(capsys, _plain_state(tmp_path, good)) == (0, NONE_OUTSTANDING, "")
        bad = [dict(f, verdict=_stored("upheld", "Critical")) for f in good]
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, bad))
        assert rc == 1 and lines == [
            "arbiter finding declined without an arbiter refutation: Critical src/app.py:3 %s" % t
            for t in ("null read on retry", "raised twice", "cross only")]

    def test_no_verdict_and_no_decline_is_not_checked(self, capsys, tmp_path):
        """A state written before REQ-723, or with no arbiter record, passes."""
        assert _check(capsys, _plain_state(tmp_path, _base())) == (0, NONE_OUTSTANDING, "")
        path = tmp_path / "bare.json"
        path.write_text('{"req": "REQ-001"}', encoding="utf-8")
        assert _check(capsys, path) == (0, NONE_OUTSTANDING, "")

    def test_every_problem_one_line_in_verify_order(self, capsys, tmp_path):
        findings = [dict(_must(), verdict=_stored("upheld", "Major")),
                    dict(_minor(), disposition="unresolved"),
                    dict(_crit(), disposition="declined")]
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, findings))
        assert (rc, lines) == (1, [
            "arbiter finding upheld and blocking at Major, but not fixed: Major src/app.py:5 loop bound",
            "arbiter finding unresolved without a pass-2 upheld or downgraded verdict: "
            "Minor src/util.py:1 comment typo",
            "arbiter finding declined without an arbiter refutation: Critical src/app.py:3 null read on retry",
        ])

    def test_state_fields_are_validated_or_cut(self, capsys, tmp_path):
        hostile = {"severity": "Critical", "file": "../etc/passwd", "line": -4, "disposition": "deferred",
                   "title": "x `$(id)` sk-" + "a" * 24, "verdict": _stored("upheld", "Critical")}
        rc, lines, _ = _check(capsys, _plain_state(tmp_path, [hostile]))
        assert rc == 1 and len(lines) == 1
        assert lines[0].startswith("arbiter finding upheld and blocking at Critical, but deferred: "
                                   "Critical (no valid path) x id ")
        for leaked in ("../", "`", "$(", "a" * 24, "-4"):
            assert leaked not in lines[0]

    @pytest.mark.parametrize("body", [None, "[1, 2]", "{not json"])
    def test_unreadable_state_is_usage(self, capsys, tmp_path, body):
        path = tmp_path / "state.json"
        if body is not None:
            path.write_text(body, encoding="utf-8")
        rc, lines, err = _check(capsys, path)
        assert (rc, lines) == (2, []) and err.startswith("arbiter: ")

    @needs_git
    def test_binds_what_record_wrote(self, capsys, ctx):
        """End to end: ``scope`` and ``record`` write the verdicts Step C then honours."""
        _write_state(ctx, _base())
        _scope(capsys, ctx)
        _record(capsys, ctx, _reply(_v("F1", "refuted", "Critical", ["src/app.py:2-4"]),
                                    _v("F2", "upheld", "Major")))
        data = _state(ctx)
        data["verify"]["findings"][0].update(disposition="declined", declineReason="src/app.py:2-4")
        data["verify"]["findings"][1]["disposition"] = "deferred"
        ctx["state"].write_text(json.dumps(data), encoding="utf-8")
        rc, lines, _ = _check(capsys, ctx["state"])
        assert (rc, lines) == (1, ["arbiter finding upheld and blocking at Major, but deferred: "
                                   "Major src/app.py:5 loop bound"])
        data["verify"]["findings"][1]["disposition"] = "fixed"
        ctx["state"].write_text(json.dumps(data), encoding="utf-8")
        assert _check(capsys, ctx["state"]) == (0, NONE_OUTSTANDING, "")


TABLE_HEAD = (
    "| Pass | Status | Skip reason | Arbiter family | Upheld | Downgraded | Refuted | Cannot decide "
    "| Rejected | Missing | Discarded |\n"
    "|------|--------|-------------|----------------|--------|------------|---------|---------------"
    "|----------|---------|-----------|\n")

EXPECTED_SECTION = (
    "## Arbiter\n\n" + TABLE_HEAD +
    "| 1 | ran | - | anthropic | 2 | 0 | 1 | 0 | 1 | 1 | 1 |\n"
    "| 2 | skipped | no-blocking-findings | unknown | 0 | 0 | 0 | 0 | 0 | 0 | 0 |\n"
    "\n### Refuted findings\n\n"
    "- Critical src/app.py:3 null read on retry. Refuted in pass 1. Evidence: src/app.py:2-4, "
    + GUARD + ". Reason: the guard at src/app.py:2 returns early\n"
    "\n### Cross-family findings refuted on test evidence\n\nNone.\n"
    "\n### Downgraded findings\n\nNone.\n"
    "\n### Rejected verdicts\n\n"
    "- Pass 1 F3: Major src/util.py:2 naming drift. Proposed refuted, rejected: evidence entry 1 of 1 "
    "does not check out at HEAD. Upheld at Major.\n"
    "\n### Unresolved after pass 2\n\nNone.\n"
    "\n### Observations\n\n"
    "- Pass 1: src/util.py:2 the helper is never called\n")


class TestPrSection:
    """BR-12: every finding the pipeline chose not to fix, and why, from the state alone."""

    @needs_git
    def test_refuted_listed_with_evidence(self, capsys, ctx):
        """AC-1: a refuted Critical is listed with its evidence and reason; the table
        carries each pass's status, skip reason, family and counts."""
        _write_state(ctx, [_crit(), _must(), dict(_major(), mustFix=True)])
        _scope(capsys, ctx)
        _record(capsys, ctx, _reply(
            _v("F1", "refuted", "Critical", ["src/app.py:2-4", GUARD], "the guard at src/app.py:2 returns early"),
            _v("F3", "refuted", "Major", ["src/missing.py:1"]),
            _v("F9", "refuted", "Major", ["src/app.py:3"]),
            observations=[{"file": "src/util.py", "line": 2, "title": "the helper is never called"}]))
        # Step C declines F1 and fixes F2 and F3; Step D's re-verify no longer raises
        # them, so pass 2 has nothing in scope. F3's rejection stays in pass 1's record.
        data = _state(ctx)
        data["verify"]["findings"] = data["verify"]["findings"][:1]
        data["verify"]["findings"][0].update(disposition="declined", declineReason="src/app.py:2-4")
        ctx["state"].write_text(json.dumps(data), encoding="utf-8")
        _scope(capsys, ctx, n=2)
        assert _section(capsys, ctx["state"]) == EXPECTED_SECTION
        assert _check(capsys, ctx["state"]) == (0, NONE_OUTSTANDING, "")

    @needs_git
    def test_cross_family_refutations_heading(self, capsys, ctx):
        """AC-6, BR-8: a finding only the cross-family reviewer raised, refuted on a
        test, is listed under its own heading with the note on what was checked; a
        finding the panel also raised stays under Refuted findings."""
        _write_state(ctx, [dict(_crit(), source=["cross-family"]),
                           dict(_must(), source=["panel", "cross-family"])])
        _scope(capsys, ctx)
        _record(capsys, ctx, _reply(_v("F1", "refuted", "Critical", [GUARD], "the guard test covers it"),
                                    _v("F2", "refuted", "Major", ["src/app.py:5"], "bounded at line 5")))
        out = _section(capsys, ctx["state"])
        assert ("\n### Refuted findings\n\n- Major src/app.py:5 loop bound. Refuted in pass 1. Evidence: "
                "src/app.py:5. Reason: bounded at line 5\n") in out
        assert ("\n### Cross-family findings refuted on test evidence\n\n" + A.TEST_EVIDENCE_NOTE + "\n\n"
                "- Critical src/app.py:3 null read on retry. Refuted in pass 1. Evidence: " + GUARD
                + ". Reason: the guard test covers it\n") in out
        assert out.count("null read on retry") == 1

    def test_not_recorded_is_one_line(self, capsys, tmp_path):
        """BR-11: no arbiter record means no arbiter ran, said in one line."""
        expected = "## Arbiter\n\n" + A.NOT_RECORDED_LINE + "\n"
        for extra in ({"arbiter": None}, {"arbiter": {}}, {"arbiter": "ran"}, {"arbiter": [1]}):
            findings = [dict(_crit(), verdict=_stored("refuted", "Critical"))]
            assert _section(capsys, _plain_state(tmp_path, findings, **extra)) == expected
        path = tmp_path / "bare.json"
        path.write_text("{}", encoding="utf-8")
        assert _section(capsys, path) == expected

    def test_skips_downgrades_rejections_unresolved_and_observations(self, capsys, tmp_path):
        record = {"passes": [
            _ran(1, counts={"upheld": 2, "downgraded": 1, "refuted": 0, "cannotDecide": 1, "rejected": 1,
                            "missing": 0, "discarded": 0},
                 verdicts=[{"ref": "F2", "file": "src/app.py", "title": "loop bound", "line": 5,
                            "class": "defect-class",
                            "verdict": _stored("upheld", "Major", proposed="downgraded",
                                               rejected="downgraded to Major, which is not below Major")}]),
            {"pass": 2, "status": "skipped", "reason": "invalid-output", "arbiterFamily": "anthropic",
             "scope": [], "counts": dict.fromkeys(A.COUNT_KEYS, 0), "verdicts": [], "at": AT}],
            "observations": [{"pass": 2, "file": "README.md", "title": "stale heading"}]}
        findings = [dict(_crit(), fixed=True, verdict=_stored("downgraded", "Minor", evidence=[GUARD],
                                                             reason="only a log line")),
                    dict(_must(), disposition="unresolved",
                         verdict=_stored("upheld", "Major", 2, reason="the bound is off by one"))]
        out = _section(capsys, _plain_state(tmp_path, findings, arbiter=record))
        assert "| 1 | ran | - | anthropic | 2 | 1 | 0 | 1 | 1 | 0 | 0 |\n" in out
        assert "| 2 | skipped | invalid-output | anthropic | 0 | 0 | 0 | 0 | 0 | 0 | 0 |\n" in out
        assert ("\n### Downgraded findings\n\n- Critical src/app.py:3 null read on retry. Downgraded to Minor "
                "in pass 1. Evidence: " + GUARD + ". Reason: only a log line\n") in out
        assert ("\n### Rejected verdicts\n\n- Pass 1 F2: Major src/app.py:5 loop bound. Proposed downgraded, "
                "rejected: downgraded to Major, which is not below Major. Upheld at Major.\n") in out
        assert ("\n### Unresolved after pass 2\n\n- Major src/app.py:5 loop bound. Upheld in pass 2; not "
                "fixed. Reason: the bound is off by one\n") in out
        assert out.endswith("\n### Observations\n\n- Pass 2: README.md stale heading\n")
        assert "### Refuted findings\n\nNone.\n" in out

    def test_byte_stable(self, capsys, tmp_path):
        findings = [dict(_crit(), disposition="declined", verdict=_stored("refuted", "Critical"))]
        path = _plain_state(tmp_path, findings, arbiter={"passes": [_ran()], "observations": []})
        first = _section(capsys, path)
        assert _section(capsys, path) == first == A.pr_section(json.loads(path.read_text()))
        proc = subprocess.run([sys.executable, str(SCRIPT), "pr-section", "--state", str(path)],
                              capture_output=True, text=True)
        assert (proc.returncode, proc.stdout) == (0, first)

    def test_state_fields_are_validated_or_cut(self, capsys, tmp_path):
        """The session writes the state, so nothing in it reaches the PR body unchecked:
        enums fall back, counts must be whole numbers, evidence tokens are kept whole
        or dropped (a credential shaped like a citation is dropped, LESSON-916), and
        free text is cut and redacted."""
        secret = "sk-" + "b" * 24
        record = {"passes": [{"pass": 7, "status": "maybe", "reason": "rm -rf /", "arbiterFamily": "$(id)",
                              "counts": {"upheld": -1, "downgraded": True, "refuted": "3", "rejected": 1.5},
                              "verdicts": [{"ref": "X1;", "file": "../x.py", "title": "`t` " + secret,
                                            "verdict": {"verdict": "upheld", "severity": "High",
                                                        "proposed": "maybe", "rejected": "why " + secret}}]},
                             {"pass": 2, "status": "skipped", "reason": "because"},
                             {"pass": 3, "status": "ran"}],
                  "observations": [{"pass": 1, "file": "../etc/passwd", "line": 0, "title": "$(id) " + secret},
                                   "not an object"]}
        verdict = _stored("refuted", "Critical",
                          evidence=[CREDENTIAL_CITE, "../src/app.py:3", "src/app.py:3 and more", 7, "src/app.py:3"],
                          reason="see `rm -rf` " + secret)
        findings = [dict(_crit(), file="a|b.py", title="<b>t</b> " + secret, verdict=verdict)]
        out = _section(capsys, _plain_state(tmp_path, findings, arbiter=record))
        assert "| - | not recorded | - | unknown | - | - | - | - | - | - | - |\n" in out
        assert "| 2 | skipped | not recorded | unknown | - | - | - | - | - | - | - |\n" in out
        assert "| 3 |" not in out
        assert ("- Critical (no valid path):3 b t /b [REDACTED]. Refuted in pass 1. Evidence: src/app.py:3 "
                "(4 not shown). Reason: see rm -rf [REDACTED]\n") in out
        assert ("- Pass - -: - (no valid path) t [REDACTED]. Proposed -, rejected: why [REDACTED]. "
                "Upheld at -.\n") in out
        assert "- Pass 1: (no valid path) id [REDACTED]\n" in out
        for leaked in (secret, "b" * 24, "AKIA", "../", "$(", "`", "rm -rf /", "because", "maybe",
                       "High", "X1;", "<", "|b"):
            assert leaked not in out, leaked

    @pytest.mark.parametrize("body", [None, "[]", "nope"])
    def test_unreadable_state_is_usage(self, capsys, tmp_path, body):
        path = tmp_path / "state.json"
        if body is not None:
            path.write_text(body, encoding="utf-8")
        rc, out, err = _main(capsys, "pr-section", "--state", path)
        assert (rc, out) == (2, "") and err.startswith("arbiter: ")


# --- TASK-309: the workflow engine holds the same rule and vocabularies (BR-13) ---

def _engine(script, *args):
    """Run ``script`` under node with the engine's PURE exports bound to ``h``; its
    stdout is JSON. Skips when node is not installed (LESSON-441's parity half)."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed: the engine half needs it")
    loader = REPO_ROOT / "workflows" / "tests" / "_load-pure.js"
    workflow = REPO_ROOT / "workflows" / "adlc-sprint.workflow.js"
    out = subprocess.run([node, "-e", "const h = require(process.argv[1])(process.argv[2]);" + script,
                          str(loader), str(workflow), *args], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


class TestEngineParity:
    def test_effective_finding_matches_effective_rows(self):
        """``effectiveFinding`` over EFFECTIVE_FIXTURE, row for row, is :func:`effective`."""
        rows = json.loads(json.dumps(A.EFFECTIVE_FIXTURE))
        got = _engine("const rows = JSON.parse(process.argv[3]);"
                      "process.stdout.write(JSON.stringify(rows.map((r) => h.effectiveFinding(r.finding, r.verdict))));",
                      json.dumps(rows))
        assert got == A.effective_rows(rows) == [row["expect"] for row in rows]

    def test_effective_finding_matches_the_oracle_grid(self):
        """Every severity, mustFix and verdict combination the oracle test covers."""
        rows = []
        for severity, must_fix, verdict in itertools.product(("Critical", "Major", "Minor", "Nit"),
                                                             (True, False, None), _VERDICT_CASES):
            finding = {"severity": severity}
            if must_fix is not None:
                finding["mustFix"] = must_fix
            rows.append({"finding": finding, "verdict": verdict})
        got = _engine("const rows = JSON.parse(process.argv[3]);"
                      "process.stdout.write(JSON.stringify(rows.map((r) => h.effectiveFinding(r.finding, r.verdict))));",
                      json.dumps(rows))
        assert got == A.effective_rows(rows)

    def test_vocabularies_and_bounds_match(self):
        got = _engine("process.stdout.write(JSON.stringify({"
                      "verdicts: h.ARBITER_VERDICTS, skip: h.ARBITER_SKIP_REASONS, counts: h.ARBITER_COUNT_KEYS,"
                      "ref: h.ARBITER_REF_PATTERN, severities: h.ARBITER_SEVERITIES, missing: h.ARBITER_MISSING_REASON,"
                      "maxVerdicts: h.ARBITER_MAX_VERDICTS, maxObservations: h.ARBITER_MAX_OBSERVATIONS,"
                      "maxEvidence: h.ARBITER_MAX_EVIDENCE, dispositions: h.DISPOSITIONS}));")
        assert got["verdicts"] == list(A.VERDICTS)
        assert got["skip"] == list(A.SKIP_REASONS)
        assert got["counts"] == list(A.COUNT_KEYS)
        assert got["ref"] == A.REF_PATTERN
        assert got["severities"] == list(A.SEVERITIES)
        assert got["missing"] == A.MISSING_REASON
        assert (got["maxVerdicts"], got["maxObservations"], got["maxEvidence"]) == (
            A.MAX_VERDICTS, A.MAX_OBSERVATIONS, A.MAX_EVIDENCE)
        assert "unresolved" in got["dispositions"]
        final = _engine("process.stdout.write(JSON.stringify(h.ARBITER_FINAL_SKIPS));")
        assert final == list(A.CF.FINAL_SKIPS), "the pass-2 skips that make a pass-1 verdict final"

    def test_free_text_matches(self):
        """Phase-5 fix (LESSON-744, LESSON-916): the engine titles and cuts free text as
        ``_free`` does with no checker, so a scope title the redaction changed is the
        same string in both engines, and the engine's chain is credential_redact's."""
        texts = ["race in task-runner_registry_lookup_handler", "STRIPE_API_KEY=fixture0value1not2real",
                 'GITHUB_TOKEN="gho_abc" and more', "Bearer " + "a" * 30, "AKIA" + "B" * 16 + "!",
                 "ghp_" + "c" * 40, "x" * 250 + " sk-" + "d" * 30, "plain <title> & 'quotes'",
                 "a  b\tc\nd", "", "[REDACTED] kept", "sk-" + "e" * 19]
        got = _engine("const t = JSON.parse(process.argv[3]);"
                      "process.stdout.write(JSON.stringify({free: t.map((x) => h.arbiterFreeText(x)),"
                      " re: h.ARBITER_REDACT_RE.source}));", json.dumps(texts))
        assert got["free"] == [A._free(t) for t in texts]
        assert got["re"] == A.RO.REDACT_RE.pattern

    def test_citation_grammar_matches(self):
        """A token the engine sends to ``check-evidence`` is one :class:`EvidenceChecker`
        reads as a citation, and the other way round (within the engine's length cap)."""
        tokens = ["partials/forge.sh:120", "partials/forge.sh:120-134", "src/a.py:0",
                  "test:tests/test_app.py::test_guard", "test:tests/test_app.py::TestRetry::test_param",
                  "test:web/ui.test.js::renders empty state", "-rf:3", "", "src/a.py", "src/a.py:",
                  "src/a.py:x", "../a.py:1", "a/../b.py:1", "src/a.py:1 and more", "src/a.py:1,src/b.py:2",
                  "LESSON-123", "it's:1", "a.py:1;id", "src/a.py:1234567890", "test:a.py::", "test:a.py:: x",
                  "not-a-citation", "src/a.py:3\n"]
        got = _engine("const t = JSON.parse(process.argv[3]);"
                      "process.stdout.write(JSON.stringify(t.map((x) => h.arbiterCitation(x) !== null)));",
                      json.dumps(tokens))
        cf = A.CF
        want = [bool(t) and ".." not in t and bool(cf._PATH_CITE_RE.fullmatch(t) or cf._TEST_CITE_RE.fullmatch(t))
                for t in tokens]
        assert got == want


# --- free text: redacted before it is cut (Phase-5 fix) --------------------------

@pytest.mark.parametrize("raw,expected", [
    ("The fixture still sets STRIPE_API_KEY=fixture0value1not2a3real4key here",
     "The fixture still sets [REDACTED] here"),
    ('uses GITHUB_TOKEN="gho_abcdefghijklmnop" in CI', "uses [REDACTED] in CI"),
    ("a key sk-" + "a" * 24 + " in the log", "a key [REDACTED] in the log"),
    ("plain reason, nothing secret: src/app.py:3", "plain reason, nothing secret: src/app.py:3"),
    ("odd <chars> & quotes 'here'", "odd chars quotes here"),
    (None, ""),
], ids=["assignment-arm", "quoted-token", "sk-run", "benign", "cut-only", "not-text"])
def test_free_text_is_redacted_before_the_cut(raw, expected):
    """LESSON-916: cutting first turned `NAME_API_KEY=value` into `NAME_API_KEY value`,
    which the assignment arm cannot match, so the value reached the state and the PR."""
    assert A._free(raw) == expected


def test_free_text_keeps_the_limit_and_one_marker():
    text = A._free("x" * 300 + " AWS AKIA" + "A" * 16)
    assert len(text) <= 200 and "AKIA" not in text
    assert A._free("NAME_TOKEN=abcdefghij NAME_TOKEN=klmnopqrst") == "[REDACTED] [REDACTED]"


# --- the shape check, parameterised by ref pattern (REQ-740) -----------------------

def test_phase5_shape_check_is_unchanged_by_the_ref_parameter():
    """REQ-740 TASK-359: check_shape and parse_reply take a ref pattern so the spec
    attack's ``A…`` refs reuse them. With no pattern they are Phase 5's, byte for
    byte: ``F…`` refs only, and the same "not F<number>" problem."""
    phase5 = {"verdicts": [_v("F1", "upheld", "Critical")]}
    spec = {"verdicts": [_v("A1", "upheld", "Critical")]}
    assert A.check_shape(phase5) == (phase5 | {"observations": []}, None)
    assert A.check_shape(spec) == (None, "verdict 1 has a ref that is not F<number>")
    assert A.parse_reply(json.dumps(spec)) == (None, "verdict 1 has a ref that is not F<number>")
    assert A.parse_reply(json.dumps(phase5))[1] is None
    spec_re = A.re.compile(r"A[0-9]{1,4}")
    assert A.check_shape(spec, spec_re)[1] is None
    assert A.parse_reply(json.dumps(phase5), spec_re) == (None, "verdict 1 has a ref that is not A<number>")
    assert A.check_shape.__defaults__ == (A._REF_RE,) and A.parse_reply.__defaults__ == (A._REF_RE,)
    assert A._REF_RE.pattern == "F[0-9]{1,4}" and A.REF_PATTERN == "^F[0-9]{1,4}$"

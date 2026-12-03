"""REQ-725 BR-18, AC-18: REQ-657's record check reads a sub-result's ``basis``.

A ``pass`` with ``basis: default-allow`` was measured headless, where the allow may never
have been consulted, so it verifies a ``deny_under_allow`` record at the ``exec`` scope only.
A sub-result with ``basis: allow-necessary``, or with no ``basis`` because an earlier tool
wrote the file, reads as it did before (BR-16). Adapters and result files are built under
``tmp_path`` from the committed fixtures, which are never edited.
"""

import json
import os

import pytest

import harness_adapter as ha
import harness_doctor
import harness_render as hr

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
FIX = os.path.join(HERE, "fixtures", "harness")
NAME = "fake-prefix"
VERSION = "1.2.3"
SCOPES = ("exec", "user", "project", "printed")
INTERACTIVE = ("user", "project", "printed")

#: ``(shape, the REQ-664 variant that verifies it, the allows it guards)``: each allow shares
#: a base with a deny-tier command, so only a valid pass for the shape puts it back.
SHAPES = [
    ("prefix", "deny-under-allow", (("git", "push"), ("git", "branch"))),
    ("git-c", "wrapped-allow", (("git", "-C"),)),
]


def _perms():
    return ha.load_permissions(ha.permissions_path(TOOLKIT))


def _adapter(tmp_path, shape):
    """``fake-prefix`` with a ``deny`` mechanism at every scope and one passing record.

    The record's mechanism matches the exec scope (``capabilities.deny: yes``) and the
    ``user`` and ``project`` deny-tier renders (``printed`` reads as ``user``), so its result
    file is the only thing that decides whether the shared-base allow comes back.
    """
    src = open(os.path.join(FIX, NAME + ".yml"), encoding="utf-8").read()
    edits = [("deny_tier_render:\n  project: confirm",
              "deny_tier_render:\n  project: deny\n  user: deny"),
             ("deny_under_allow: {}",
              "deny_under_allow:\n    %s: {mechanism: deny, result: pass, "
              "harness_version: \"%s\", source: probe}" % (shape, VERSION))]
    for old, new in edits:
        assert old in src, old
        src = src.replace(old, new, 1)
    folder = tmp_path / ("adapter-" + shape)
    folder.mkdir()
    path = folder / (NAME + ".yml")
    path.write_text(src, encoding="utf-8")
    return ha.load_adapter(str(path), toolkit=TOOLKIT)


def _toolkit(tmp_path, variant, basis, status="pass", version=VERSION):
    """A toolkit root whose ``fake-prefix.json`` is ``probe-pass.json`` with ``variant``'s
    sub-result given ``status`` and, unless ``basis`` is ``None``, that ``basis``."""
    with open(os.path.join(FIX, "probe-pass.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    data["harness_version"] = version
    sub = data["probes"]["ask-tier-deny"]["sub_results"][variant]
    sub["status"] = status
    if basis is not None:
        sub["basis"] = basis
    root = tmp_path / ("toolkit-%s-%s-%s-%s" % (variant, basis or "none", status, version))
    path = root / ".adlc" / "research" / "harness-probes" / (NAME + ".json")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(root)


def _result(toolkit):
    return hr.load_result_file(os.path.join(toolkit, ".adlc", "research", "harness-probes",
                                            NAME + ".json"))


def _render(adapter, scope, result):
    """A render as comparable data: its rules and its findings."""
    rules, findings, _extras = hr.render_permissions(adapter, _perms(), scope, result)
    return ([(r.entry, r.argv, r.tier, r.kind, r.spelling, r.exact, r.shape) for r in rules],
            [f.key() + (f.detail,) for f in findings])


def _allows(render):
    return {spelling for _e, _a, _t, kind, spelling, _x, _s in render[0] if kind == "allow"}


def _readings(adapter, shape, result, scope):
    rec = adapter["capabilities"]["deny_under_allow"][shape]
    return {"restore_ok": hr.restore_ok(adapter, shape, scope, result),
            "problem": hr.probe_record_problem(shape, rec, result, scope),
            "render": _render(adapter, scope, result)}


def _record_failures(adapter, result, shape):
    _findings, failures = hr.fidelity(adapter, _perms(), result)
    return [m for m in failures if "deny_under_allow.%s" % shape in m]


@pytest.mark.parametrize("shape, variant, shared", SHAPES, ids=[s[0] for s in SHAPES])
def test_default_allow_pass_is_exec_only(tmp_path, shape, variant, shared):
    """AC-18, BR-18: a `default-allow` pass restores at exec and at no interactive scope."""
    adapter = _adapter(tmp_path, shape)
    rec = adapter["capabilities"]["deny_under_allow"][shape]
    toolkit = _toolkit(tmp_path, variant, "default-allow")
    result = _result(toolkit)
    plain = _result(_toolkit(tmp_path, variant, None))

    # exec: a valid pass, and the render is the one a pass with no basis gives.
    at_exec = _readings(adapter, shape, result, "exec")
    assert at_exec["restore_ok"] is True and at_exec["problem"] is None
    assert set(shared) <= _allows(at_exec["render"])
    assert at_exec == _readings(adapter, shape, plain, "exec")

    for scope in INTERACTIVE:
        reading = _readings(adapter, shape, result, scope)
        assert reading["restore_ok"] is False, scope
        assert reading["problem"] == hr.DEFAULT_ALLOW_EXEC_ONLY, scope
        assert not set(shared) & _allows(reading["render"]), scope
        # The render is the one with no result file at all: the allow is omitted, not kept.
        assert reading["render"] == _render(adapter, scope, None), scope
        if scope != "user":   # the user scope writes no routine allow at all
            omitted = [f for f in reading["render"][1] if "(shape %s)" % shape in f[-1]]
            assert {f[2] for f in omitted} >= {" ".join(s) for s in shared}, scope
            assert all(f[3] == "inexpressible" for f in omitted), scope

    # The doctor reads the interactive scope: unverified, with the reason.
    assert harness_doctor.deny_under_allow_status(adapter, result) == [
        (shape, "unverified", hr.DEFAULT_ALLOW_EXEC_ONLY)]
    assert harness_doctor._deny_under_allow_detail(adapter, toolkit) == (
        "deny_under_allow: %s=unverified (%s)" % (shape, hr.DEFAULT_ALLOW_EXEC_ONLY))

    # Without a scope the question is equality, which the pass meets: allowlist-fidelity
    # does not fail the record for it.
    assert hr.probe_record_problem(shape, rec, result) is None
    assert _record_failures(adapter, result, shape) == []

    # The basis is read only once the pass otherwise matches: a version or status that
    # differs gives its own reason at every scope, as before.
    for kwargs, said in (({"version": "9.9.9"}, "harness_version"),
                         ({"status": "fail"}, "record says 'pass'")):
        other = _result(_toolkit(tmp_path, variant, "default-allow", **kwargs))
        for scope in (None,) + SCOPES:
            problem = hr.probe_record_problem(shape, rec, other, scope)
            assert problem and problem.startswith(said), (kwargs, scope, problem)


@pytest.mark.parametrize("shape, variant, shared", SHAPES, ids=[s[0] for s in SHAPES])
def test_no_basis_reads_as_before(tmp_path, shape, variant, shared):
    """BR-16, AC-18 benign path: `allow-necessary`, and a file with no `basis` key, read at
    every scope exactly as the scope-free record check reads them, which is today's."""
    adapter = _adapter(tmp_path, shape)
    rec = adapter["capabilities"]["deny_under_allow"][shape]
    toolkits = {basis: _toolkit(tmp_path, variant, basis) for basis in (None, "allow-necessary")}
    results = {basis: _result(root) for basis, root in toolkits.items()}
    assert "basis" not in results[None]["probes"]["ask-tier-deny"]["sub_results"][variant]

    for scope in SCOPES:
        before = _readings(adapter, shape, results[None], scope)
        assert before["restore_ok"] is True, scope
        assert before["problem"] is None
        assert before["problem"] == hr.probe_record_problem(shape, rec, results[None])
        if scope != "user":
            assert set(shared) <= _allows(before["render"]), scope
        assert _readings(adapter, shape, results["allow-necessary"], scope) == before, scope

    for basis, result in results.items():
        assert harness_doctor.deny_under_allow_status(adapter, result) == [(shape, "pass", "")]
        assert harness_doctor._deny_under_allow_detail(adapter, toolkits[basis]) == (
            "deny_under_allow: %s=pass" % shape)
        assert _record_failures(adapter, result, shape) == []
    _f, with_key = hr.fidelity(adapter, _perms(), results["allow-necessary"])
    _f, without = hr.fidelity(adapter, _perms(), results[None])
    assert with_key == without


@pytest.mark.parametrize("shape, variant, shared", SHAPES, ids=[s[0] for s in SHAPES])
def test_unknown_basis_is_no_interactive_pass(tmp_path, shape, variant, shared):
    """BR-18 fails closed: a `pass` whose `basis` the record check does not know verifies no
    interactive scope, and the exec scope reads it as it reads any pass."""
    adapter = _adapter(tmp_path, shape)
    rec = adapter["capabilities"]["deny_under_allow"][shape]
    result = _result(_toolkit(tmp_path, variant, "default-alow"))
    for scope in INTERACTIVE:
        problem = hr.probe_record_problem(shape, rec, result, scope)
        assert problem and "unknown basis 'default-alow'" in problem, scope
        assert hr.restore_ok(adapter, shape, scope, result) is False, scope
    assert hr.probe_record_problem(shape, rec, result, "exec") is None


def test_render_reads_the_probes_basis_values():
    """The record check spells the probe's basis values as the probe writes them: a renamed
    value in one module cannot leave the other reading every pass as before."""
    import harness_probe as hp
    assert set(hp.BASES) == {"default-allow", "allow-necessary"}
    assert hp.DEFAULT_ALLOW == "default-allow" and hp.ALLOW_NECESSARY in hr._NECESSARY_BASES
    assert set(hr._NECESSARY_BASES) == {None, hp.ALLOW_NECESSARY}

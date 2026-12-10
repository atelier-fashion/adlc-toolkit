"""BR-11 as one function: ``exec_verify.verdict`` (REQ-662 ADR-2, TASK-260).

The fixture adapters (``fixtures/harness/fake-exec-{flags,file}.yml``) and result files
(``fixtures/probe-results/``) are synthetic. Each case changes one reading or one declaration
of an acceptable pair and holds what the verdict says, so a rule is tested alone.
"""

import argparse
import copy
import io
import json
import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_verify as ev  # noqa: E402
import harness_adapter as ha  # noqa: E402
import harness_cli  # noqa: E402
import harness_doctor  # noqa: E402
import toolkit_root  # noqa: E402

TOOLKIT = toolkit_root.toolkit_root()
ADAPTERS = os.path.join(HERE, "fixtures", "harness")
RESULTS = os.path.join(HERE, "fixtures", "probe-results")
#: Which result file each fixture adapter is acceptable against.
PAIRS = {"fake-exec-flags": "hooks-pass", "fake-exec-file": "prompt-pass"}


def result(name):
    with open(os.path.join(RESULTS, name + ".json"), encoding="utf-8") as fh:
        return json.load(fh)


def set_reading(res, key, status):
    """``probe`` or ``probe/variant`` reads ``status``; ``None`` removes it."""
    probe, _, variant = key.partition("/")
    row = res["probes"].setdefault(probe, {"status": "pass", "ran_at": res["ran_at"]})
    if variant:
        subs = row.setdefault("sub_results", {})
        if status is None:
            subs.pop(variant, None)
        else:
            subs[variant] = {"status": status}
    elif status is None:
        res["probes"].pop(probe)
    else:
        row["status"] = status
    return res


def cite(adapter, res):
    """The yml caches as a maintainer would write them from ``res``: ``exec.probes`` cites
    each required row and ``exec.status`` is ``verified``."""
    adapter["exec"]["probes"] = [
        {"id": p, "ran_at": res["probes"][p]["ran_at"], "harness_version":
         res["harness_version"], "status": res["probes"][p]["status"]}
        for p in ev.required(adapter["exec"]) if p in res["probes"]]
    adapter["exec"]["status"] = "verified"
    return adapter


def fixture(name, top=None, **block):
    """A fixture adapter as the loader reads it, with top-level and exec keys replaced."""
    adapter = copy.deepcopy(ha.load_adapter(os.path.join(ADAPTERS, name + ".yml"),
                                            toolkit=TOOLKIT))
    adapter.update(top or {})
    adapter["exec"].update(block)
    return adapter


def judge(name, edits=(), top=None, res=None, version=None, **block):
    """The verdict for fixture ``name`` against its acceptable result with ``edits``
    (``(key, status)`` pairs) applied, caches cited from the edited result."""
    res = res or result(PAIRS[name])
    for key, status in edits:
        set_reading(res, key, status)
    adapter = cite(fixture(name, top, **block), res)
    return ev.verdict(adapter, res, version or adapter["exec"]["harness_version"])


# ---- AC-11 ------------------------------------------------------------------------------------
UNVERIFIED = [
    # (fixture, edits, declarations, the subject named)
    ("fake-exec-flags", [("trust-then-headless", "unknown")], {}, "trust-then-headless"),
    ("fake-exec-flags", [("trust-then-headless/hooks-loaded", "n/a")], {}, "trust-then-headless"),
    ("fake-exec-flags", [("session-start-context", "n/a")], {}, "session-start-context"),
    ("fake-exec-flags", [("session-start-context", "unknown")], {}, "session-start-context"),
    ("fake-exec-file", [("trust-then-headless/allowlist-loaded", "unknown")], {},
     "trust-then-headless"),
    # stdin-prompt's top-level pass is not read: the variant prompt_variant names is.
    ("fake-exec-flags", [("stdin-prompt/without-prompt-flag", "fail")], {}, "stdin-prompt"),
    ("fake-exec-file", [("stdin-prompt/without-prompt-flag", None)], {}, "stdin-prompt"),
    ("fake-exec-flags", [("stdin-prompt/without-prompt-flag", "unknown")], {}, "stdin-prompt"),
    # fence-vs-allowlist's runner-prefix variant, never its top-level status.
    ("fake-exec-flags", [("fence-vs-allowlist", "pass"), ("fence-vs-allowlist/runner-prefix",
                                                          "fail")], {}, "fence-vs-allowlist"),
    ("fake-exec-file", [("fence-vs-allowlist/runner-prefix", "n/a")], {}, "fence-vs-allowlist"),
    ("fake-exec-file", [("fence-vs-allowlist/runner-prefix", None)], {}, "fence-vs-allowlist"),
    # Declaration-bound probes must read pass or fail.
    ("fake-exec-flags", [("git-write-main", "unknown")], {}, "git-write-main"),
    ("fake-exec-file", [("git-write-worktree", "n/a")], {}, "git-write-worktree"),
    ("fake-exec-flags", [("shell-timeout", "n/a")], {}, "shell-timeout"),
    ("fake-exec-file", [("ask-tier-deny", "unknown")], {}, "ask-tier-deny"),
    ("fake-exec-file", [("ask-tier-deny", None)], {}, "ask-tier-deny"),
    # A disagreement refuses, naming the declared value and the verdict.
    ("fake-exec-flags", [("git-write-worktree", "fail")], {}, "git-write-worktree"),
    ("fake-exec-file", [("shell-timeout", "fail")], {}, "shell-timeout"),
    ("fake-exec-flags", [("ask-tier-deny/deny-under-allow", "fail")], {}, "ask-tier-deny"),
    ("fake-exec-file", [("ask-tier-deny/deny-under-allow", "unknown")], {}, "ask-tier-deny"),
    ("fake-exec-file", [("ask-tier-deny", "fail"), ("ask-tier-deny/deny-under-allow", "fail")],
     {}, "ask-tier-deny"),
    ("fake-exec-file", [("git-write-main", "fail")], {}, "git-write-main"),
]


@pytest.mark.parametrize("name", sorted(PAIRS))
def test_verdict_table_acceptable_pair_is_verified(name):
    """The must-not-refuse case: every hard probe pass, every declaration-bound one agreeing."""
    verdict = judge(name)
    assert verdict.status == "verified" and verdict.problems == (), verdict
    assert verdict.doctor_line() == "exec: verified"


@pytest.mark.parametrize("name,edits,block,subject", UNVERIFIED)
def test_verdict_table(name, edits, block, subject):
    verdict = judge(name, edits, **block)
    assert verdict.status == "unverified"
    assert subject in verdict.subjects, verdict
    assert "exec: unverified (" in verdict.doctor_line() and subject in verdict.doctor_line()


@pytest.mark.parametrize("name,edits,block,declared,read", [
    ("fake-exec-flags", [("git-write-worktree", "fail")], {}, "strategy worktree", "reads fail"),
    ("fake-exec-file", [("shell-timeout", "fail")], {}, "delegate supported", "reads fail"),
    ("fake-exec-flags", [("ask-tier-deny/deny-under-allow", "fail")], {}, "deny_render flags",
     "deny-under-allow fail"),
    ("fake-exec-file", [("ask-tier-deny", "fail"), ("ask-tier-deny/deny-under-allow", "fail")],
     {}, "deny_render file", "reads fail"),
])
def test_disagreement_names_the_declared_value_and_the_verdict(name, edits, block, declared,
                                                                read):
    detail = " ".join(p.detail for p in judge(name, edits, **block).problems)
    assert declared in detail and read in detail, detail


def test_a_pass_under_another_version_names_each_probe():
    res = result("hooks-pass")
    res["harness_version"] = "fake-exec-flags 0.9.0"
    verdict = judge("fake-exec-flags", res=res)
    assert verdict.status == "unverified"
    assert set(verdict.subjects) == set(ev.REQUIRED)
    assert all("0.9.0" in p.detail and "1.0.0" in p.detail for p in verdict.problems)


@pytest.mark.parametrize("installed, declared, recorded", [
    # Equal on every side, and none of them a version: the case equality alone let through.
    ("unknown", "unknown", "unknown"),
    ("", "", ""),
    ("unknown", "unknown", "fake-exec-flags 1.0.0"),
    ("fake-exec-flags 1.0.0", "fake-exec-flags 1.0.0", "unknown"),
    ("fake-exec-flags 1.0.0", "fake-exec-flags 1.0.0", ""),
    ("unknown", "fake-exec-flags 1.0.0", "fake-exec-flags 1.0.0"),
    ("fake-exec-flags 1.0.0", "", "fake-exec-flags 1.0.0"),
], ids=("all-unknown", "all-empty", "installed-and-declared-unknown", "result-unknown",
        "result-empty", "installed-unknown", "declared-empty"))
def test_an_unread_version_matches_nothing(installed, declared, recorded):
    """BR-11: under `verification: probes`, `unknown` or an empty string on either side of the
    installed, declared or result version comparison is a mismatch, and its problem line says
    the version could not be read. Real versions on every side still verify (the
    must-not-refuse case), and a `recorded` block stays ungated."""
    res = result("hooks-pass")
    real = res["harness_version"]
    res["harness_version"] = recorded
    adapter = cite(fixture("fake-exec-flags", harness_version=declared), res)
    verdict = ev.verdict(adapter, res, installed)
    assert verdict.status == "unverified", verdict
    unread = [p for p in verdict.problems if "could not be read" in p.detail]
    assert unread, verdict
    if installed in ("", "unknown") or declared in ("", "unknown"):
        assert "installed-version" in [p.subject for p in unread], verdict
    if recorded in ("", "unknown") or declared in ("", "unknown"):
        assert set(ev.required(adapter["exec"])) <= {p.subject for p in unread}, verdict
    good = result("hooks-pass")
    assert ev.verdict(cite(fixture("fake-exec-flags", harness_version=real), good), good,
                      real).verified
    claude = ha.load_adapter(os.path.join(TOOLKIT, "harness", "claude.yml"), toolkit=TOOLKIT)
    assert ev.verdict(claude, None, "unknown").verified


@pytest.mark.parametrize("name,edits,block,top", [
    # git-write-worktree: fail with a clone (and a reach record that agrees with it).
    ("fake-exec-file", [("git-write-worktree", "fail"),
                        ("git-write-worktree/root-is-worktree", "fail")], {}, {}),
    ("fake-exec-flags", [("git-write-worktree", "fail")], {"working_copy": {"strategy": "clone"}},
     {"sandbox_can_reach_common_gitdir": "false"}),
    ("fake-exec-flags", [("git-write-worktree", "fail"), ("git-write-main", "fail")],
     {"working_copy": {"strategy": "orchestrator-git"}},
     {"sandbox_can_reach_common_gitdir": "false"}),
    # shell-timeout: fail with delegate: unsupported.
    ("fake-exec-flags", [("shell-timeout", "fail")], {}, {}),
    ("fake-exec-file", [("shell-timeout", "fail")],
     {"shell_timeout_s": {"value": "unknown", "verified": "false", "delegate": "unsupported"}},
     {}),
    # ask-tier-deny: fail with deny_render: none (no baseline sentinel).
    ("fake-exec-flags", [("ask-tier-deny", "fail"), ("ask-tier-deny/deny-under-allow", "fail"),
                         ("ask-tier-deny/wrapped-allow", "fail")], {"deny_render": "none"}, {}),
])
def test_a_fail_that_agrees_with_a_fallback_is_verified(name, edits, block, top):
    verdict = judge(name, edits, top=top, **block)
    assert verdict.status == "verified", verdict


# ---- BR-9 -------------------------------------------------------------------------------------
@pytest.mark.parametrize("edits", [
    [("git-write-worktree", "fail")],
    [("git-write-worktree", "unknown")],
    [("git-write-worktree", None)],
    [("git-write-worktree/writable-roots-repo", "fail")],
])
def test_worktree_needs_a_passing_probe(edits):
    verdict = judge("fake-exec-flags", edits)
    assert verdict.status == "unverified"
    assert "git-write-worktree" in verdict.subjects, verdict


@pytest.mark.parametrize("reach,edits,read", [
    ("true", [("git-write-worktree", "fail")], "fail"),
    ("false", [], "pass"),
    ("unverified", [], "pass"),
])
def test_reach_record_must_agree_with_git_write_worktree(reach, edits, read):
    verdict = judge("fake-exec-flags", edits, top={"sandbox_can_reach_common_gitdir": reach},
                    working_copy={"strategy": "orchestrator-git"})
    problem = [p for p in verdict.problems if p.subject == "sandbox_can_reach_common_gitdir"]
    assert verdict.status == "unverified" and problem, verdict
    assert "declares %s" % reach in problem[0].detail and "reads %s" % read in problem[0].detail


# ---- AC-16 ------------------------------------------------------------------------------------
@pytest.mark.parametrize("dua,render,status", [
    ("pass", "flags", "verified"),
    ("pass", "none", "verified"),
    ("fail", "none", "unverified"),
    ("unknown", "none", "unverified"),
    ("n/a", "none", "unverified"),
    ("fail", "flags", "unverified"),
])
def test_baseline_present_makes_deny_under_allow_hard(dua, render, status):
    edits = [("ask-tier-deny/deny-under-allow", dua)]
    if dua != "pass":
        edits.append(("ask-tier-deny/lone-deny", "fail"))
        edits.append(("ask-tier-deny/wrapped-allow", "fail"))
        edits.append(("ask-tier-deny", "fail"))
    verdict = judge("fake-exec-flags", edits, res=result("baseline-present"), deny_render=render)
    assert verdict.status == status, verdict
    if status == "unverified":
        assert any(p.subject == "ask-tier-deny" and "baseline" in p.detail
                   for p in verdict.problems), verdict


def test_without_the_sentinel_deny_under_allow_stays_declaration_bound():
    edits = [("ask-tier-deny", "fail"), ("ask-tier-deny/deny-under-allow", "fail"),
             ("ask-tier-deny/wrapped-allow", "fail")]
    assert judge("fake-exec-flags", edits, deny_render="none").verified
    assert not judge("fake-exec-flags", edits).verified


@pytest.mark.parametrize("baseline", ["unknown", "n/a", None])
def test_an_unmeasured_baseline_reads_unverified(baseline):
    verdict = judge("fake-exec-file", [("ask-tier-deny/baseline", baseline)])
    assert verdict.status == "unverified" and "ask-tier-deny" in verdict.subjects


# ---- AC-25 ------------------------------------------------------------------------------------
def test_context_delivery_prompt_requires_only_allowlist_loaded():
    res = result("prompt-pass")
    assert res["probes"]["trust-then-headless"]["status"] == "fail"
    assert res["probes"]["session-start-context"]["status"] == "fail"
    assert judge("fake-exec-file", res=copy.deepcopy(res)).status == "verified"
    hooks = judge("fake-exec-file", res=copy.deepcopy(res), context_delivery="hooks")
    assert hooks.status == "unverified"
    assert {"trust-then-headless", "session-start-context"} <= set(hooks.subjects), hooks
    blind = judge("fake-exec-file", [("trust-then-headless/allowlist-loaded", "fail")])
    assert blind.status == "unverified" and "trust-then-headless" in blind.subjects



@pytest.mark.parametrize("half", [ev.ALLOWLIST_LOADED, ev.HOOKS_LOADED])
def test_context_delivery_hooks_needs_each_half_in_the_result(half):
    """BR-11(a), Phase 5: under `context_delivery: hooks` trust-then-headless is read whole,
    over its two halves, `allowlist-loaded` and `hooks-loaded`, as well as any other variant.
    A result missing either half reads unverified naming trust-then-headless and the half, so
    a probe run that drops one cannot pass by omission. The must-not-fire case: both present
    and passing read verified."""
    good = judge("fake-exec-flags")
    assert good.verified and good.readings["trust-then-headless/%s" % half] == "pass", good
    verdict = judge("fake-exec-flags", [("trust-then-headless/%s" % half, None)])
    assert verdict.status == "unverified" and verdict.subjects == ["trust-then-headless"], verdict
    detail = problem(verdict, "trust-then-headless")
    assert "context_delivery hooks needs it to pass on every variant" in detail, detail
    assert "%s is not in the result file" % half in detail, detail
    # The other half is named only when it too falls short.
    other = ({ev.ALLOWLIST_LOADED, ev.HOOKS_LOADED} - {half}).pop()
    assert other not in detail, detail


# ---- AC-17 ------------------------------------------------------------------------------------
def write_result(root, name, res):
    path = os.path.join(str(root), ".adlc", "research", "harness-probes", name + ".json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(res, fh)
    return path


def version_binary(bindir, name, version):
    os.makedirs(str(bindir), exist_ok=True)
    path = os.path.join(str(bindir), name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\n[ \"$1\" = --version ] && echo '%s'\n" % version)
    os.chmod(path, 0o755)
    return path


def test_version_bound_and_read_from_toolkit_root(tmp_path):
    good = result("hooks-pass")
    adapter = cite(fixture("fake-exec-flags"), good)
    declared = adapter["exec"]["harness_version"]
    # The installed binary's version must equal exec.harness_version.
    other = ev.verdict(adapter, good, "fake-exec-flags 1.0.1")
    assert other.status == "unverified" and other.subjects == ["installed-version"]
    assert "1.0.1" in other.problems[0].detail and declared in other.problems[0].detail
    assert ev.verdict(adapter, good, None).subjects == ["installed-version"]
    # The result is read from ToolkitRoot. ToolkitRoot records a fail; a working copy of the
    # same repository has edited it to pass, and that copy is never read.
    toolkit = tmp_path / "toolkit"
    working_copy = toolkit / ".worktrees" / "REQ-901"
    bad = set_reading(copy.deepcopy(good), "stdin-prompt/without-prompt-flag", "fail")
    write_result(toolkit, "fake-exec-flags", bad)
    write_result(working_copy, "fake-exec-flags", good)
    assert ev.result_path(adapter, str(toolkit)) == os.path.join(
        str(toolkit), ".adlc", "research", "harness-probes", "fake-exec-flags.json")
    binary = version_binary(tmp_path / "bin", "fake-exec-flags", declared)
    verdict = ev.recompute(adapter, str(toolkit), binary)
    assert verdict.status == "unverified" and "stdin-prompt" in verdict.subjects, verdict
    assert ev.recompute(adapter, str(working_copy), binary).verified
    # The installed version comes from REQ-654's lookup, run in the environment given.
    assert ev.installed_version(binary) == declared
    assert ev.recompute(adapter, str(working_copy),
                        version_binary(tmp_path / "bin2", "fake-exec-flags", "0.0.1")).subjects \
        == ["installed-version"]
    # A missing or unreadable file reads unverified.
    empty = tmp_path / "empty"
    assert ev.recompute(adapter, str(empty), binary).subjects == ["result-file"]
    garbled = write_result(empty, "fake-exec-flags", {})
    with open(garbled, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    assert ev.recompute(adapter, str(empty), binary).subjects == ["result-file"]


def test_hand_set_status_verified_without_a_result_file():
    adapter = fixture("fake-exec-file")
    assert adapter["exec"]["status"] == "verified"
    verdict = ev.verdict(adapter, None, adapter["exec"]["harness_version"])
    assert verdict.status == "unverified" and verdict.subjects == ["result-file"]


def test_recorded_skips_the_probe_set_and_notes_a_version_difference():
    """BR-1: the BR-11 gate is on the probed harnesses. A `recorded` block reads verified
    under a newer binary, and says which version it was recorded for."""
    claude = ha.load_adapter(os.path.join(TOOLKIT, "harness", "claude.yml"), toolkit=TOOLKIT)
    block = claude["exec"]
    assert block["verification"] == "recorded"
    declared = block["harness_version"]
    assert ev.verdict(claude, None, declared).verified
    assert ev.verdict(claude, {"harness_version": "x", "probes": {}}, declared).verified
    assert ev.verdict(claude, None, declared).notes == ()
    other = ev.verdict(claude, None, "0.0.0 (Claude Code)")
    assert other.verified and other.subjects == []
    assert other.notes == ("recorded for %s, installed reports '0.0.0 (Claude Code)'" % declared,)
    assert other.doctor_line() == "exec: verified (%s)" % other.notes[0]
    assert ev.verdict(claude, None, "0.0.0 (Claude Code)").readings == {}


def test_the_caches_are_never_the_verdict():
    res = result("hooks-pass")
    adapter = cite(fixture("fake-exec-flags"), res)
    declared = adapter["exec"]["harness_version"]
    assert ev.verdict(adapter, res, declared).verified
    # A cached row the result file no longer holds.
    moved = set_reading(copy.deepcopy(res), "shell-timeout", "fail")
    verdict = ev.verdict(adapter, moved, declared)
    assert verdict.status == "unverified"
    assert any(p.subject == "shell-timeout" and "exec.probes caches status 'pass'" in p.detail
               for p in verdict.problems), verdict
    # A required probe the cache does not cite.
    thin = copy.deepcopy(adapter)
    thin["exec"]["probes"] = thin["exec"]["probes"][1:]
    assert ev.verdict(thin, res, declared).subjects == [ev.required(thin["exec"])[0]]
    # A status cache that disagrees with an acceptable result reads unverified.
    stale = copy.deepcopy(adapter)
    stale["exec"]["status"] = "unverified"
    assert ev.verdict(stale, res, declared).subjects == ["status"]


def test_no_exec_block_is_unverified():
    plain = ha.load_adapter(os.path.join(ADAPTERS, "fake.yml"), toolkit=TOOLKIT)
    assert "exec_schema_version" not in (plain.get("exec") or {})
    assert ev.verdict(plain, None, "x").subjects == ["exec"]


# ---- BR-14 ------------------------------------------------------------------------------------
def test_doctor_prints_the_recomputed_verdict(tmp_path, monkeypatch):
    res = result("prompt-pass")
    adapter = cite(fixture("fake-exec-file"), res)
    declared = adapter["exec"]["harness_version"]
    bindir = tmp_path / "bin"
    monkeypatch.setenv("PATH", "%s:/usr/bin:/bin" % bindir)
    toolkit = tmp_path / "toolkit"
    # Not installed: no line.
    assert harness_doctor.exec_line(adapter, str(toolkit)) is None
    version_binary(bindir, "fake-exec-file", declared)
    assert harness_doctor.installed_version(adapter) == declared
    # No result file: the yml's hand-set `status: verified` is not what doctor prints.
    assert adapter["exec"]["status"] == "verified"
    assert harness_doctor.exec_line(adapter, str(toolkit)) == "exec: unverified (result-file)"
    write_result(toolkit, "fake-exec-file", res)
    assert harness_doctor.exec_line(adapter, str(toolkit)) == "exec: verified"
    write_result(toolkit, "fake-exec-file",
                 set_reading(copy.deepcopy(res), "fence-vs-allowlist/runner-prefix", "fail"))
    assert harness_doctor.exec_line(adapter, str(toolkit)) == \
        "exec: unverified (fence-vs-allowlist)"
    # A recorded block is not gated on the version; a difference is shown.
    claude = ha.load_adapter(os.path.join(TOOLKIT, "harness", "claude.yml"), toolkit=TOOLKIT)
    version_binary(bindir, "claude", claude["exec"]["harness_version"])
    assert harness_doctor.exec_line(claude, str(toolkit)) == "exec: verified"
    version_binary(bindir, "claude", "9.9.9 (Claude Code)")
    assert harness_doctor.exec_line(claude, str(toolkit)) == (
        "exec: verified (recorded for %s, installed reports '9.9.9 (Claude Code)')"
        % claude["exec"]["harness_version"])
    # No exec block: no line.
    plain = ha.load_adapter(os.path.join(ADAPTERS, "fake.yml"), toolkit=TOOLKIT)
    assert harness_doctor.exec_line(plain, str(toolkit)) is None


def test_harness_doctor_cli_prints_the_exec_line(tmp_path, monkeypatch):
    """`adlc harness doctor --adapter-path` on the fixture whose yml says `status: verified`
    and whose result file ToolkitRoot does not hold: the line reads unverified."""
    path = os.path.join(ADAPTERS, "fake-exec-file.yml")
    adapter = ha.load_adapter(path, toolkit=TOOLKIT)
    assert not os.path.exists(ev.result_path(adapter, TOOLKIT))
    version_binary(tmp_path / "bin", "fake-exec-file", adapter["exec"]["harness_version"])
    monkeypatch.setenv("PATH", "%s:/usr/bin:/bin" % (tmp_path / "bin"))
    monkeypatch.setenv("ADLC_HOME", str(tmp_path / "adlc-home"))
    monkeypatch.chdir(str(tmp_path))
    out = io.StringIO()
    harness_cli.cmd_doctor(argparse.Namespace(adapter_path=path, harness=None), out=out,
                           err=io.StringIO())
    assert "    exec: unverified (result-file)\n" in out.getvalue(), out.getvalue()
    assert shutil.which("fake-exec-file")


# ---- REQ-662 stage 2: ADR-14's two readings (TASK-343) -----------------------------------------
#: What a block shaped as Copilot's declares beside fake-exec-flags.yml's `allow_render: flags`
#: and `trust_grant: flag` (ADR-13, ADR-14). `flags-admitted.json` holds the readings it accepts.
ADMITTED = {"context_delivery": "prompt", "fence_runner_env": "admitted"}


def admitted(edits=(), top=None, res=None, version=None, **block):
    """The verdict for fake-exec-flags declared as :data:`ADMITTED` (``block`` replacing any of
    it), against ``flags-admitted.json`` with ``edits`` applied."""
    return judge("fake-exec-flags", edits, top=top, res=res or result("flags-admitted"),
                 version=version, **dict(ADMITTED, **block))


def problem(verdict, subject):
    found = [p for p in verdict.problems if p.subject == subject]
    assert found, verdict
    return " ".join(p.detail for p in found)


@pytest.mark.parametrize("delivery", ["prompt", "hooks"])
def test_flags_and_flag_trust_accept_allowlist_loaded_na_only_with_git_write_main(delivery):
    """BR-11(a) as amended 2026-12-08 (ADR-14): with allows rendered as flags and trust by a flag
    there is no project-local allow for trust to load, and `allowlist-loaded: n/a` stands on the
    probe, its other variants and `git-write-main` reading pass. Each falls short alone; another
    `n/a` still fails. The stand-in reads the probe whole under either context_delivery."""
    good = admitted(context_delivery=delivery)
    assert good.verified, good
    assert good.doctor_line() == "exec: verified"
    for key, status in [("git-write-main", "fail"), ("git-write-main", "unknown"),
                        ("trust-then-headless/hooks-loaded", "fail"),
                        ("trust-then-headless/hooks-loaded", "n/a"),
                        ("trust-then-headless/hooks-loaded", None),
                        ("trust-then-headless", "fail")]:
        verdict = admitted([(key, status)], context_delivery=delivery)
        assert verdict.status == "unverified", (key, status, verdict)
        assert "trust-then-headless" in verdict.doctor_line()
        detail = problem(verdict, "trust-then-headless")
        assert "allowlist-loaded variant reads n/a" in detail and key in detail, detail
        assert ("is not in the result file" if status is None else "reads %s" % status) in detail
    # Only n/a takes the stand-in: an unmeasured half is no evidence on any block, nor is a
    # half missing from the result, under either context_delivery.
    for status in ("unknown", "fail", None):
        verdict = admitted([("trust-then-headless/allowlist-loaded", status)],
                           context_delivery=delivery)
        assert verdict.status == "unverified" and "trust-then-headless" in verdict.subjects
        assert "ADR-14" not in problem(verdict, "trust-then-headless")


@pytest.mark.parametrize("name,block", [
    ("fake-exec-flags", {"allow_render": "file"}),
    ("fake-exec-flags", {"trust_grant": "user-config-entry"}),
    ("fake-exec-flags", {"trust_grant": "none"}),
    ("fake-exec-file", {}),
    ("fake-exec-file", {"trust_grant": "user-config-entry"}),
    ("fake-exec-file", {"trust_grant": "flag"}),
    ("fake-exec-file", {"allow_render": "flags"}),
], ids=("flags-render-config-trust", "flags-render-no-trust", "flags-render-none-trust",
        "file-render-no-trust", "file-render-config-trust", "file-render-flag-trust",
        "flags-render-file-fixture-no-trust"))
def test_na_allowlist_loaded_still_fails_on_file_render_or_file_trust(name, block):
    """AC-25, ADR-14: the stand-in is read only with both `allow_render: flags` and
    `trust_grant: flag`. Every other form reads `allowlist-loaded: n/a` as before, unverified
    naming trust-then-headless, though the probe, `hooks-loaded` and `git-write-main` pass."""
    edits = [("trust-then-headless", "pass"), ("trust-then-headless/hooks-loaded", "pass"),
             ("trust-then-headless/allowlist-loaded", "n/a")]
    if name == "fake-exec-flags":
        verdict = admitted(edits, **block)
    else:
        verdict = judge(name, edits, **block)
    assert verdict.status == "unverified" and verdict.subjects == ["trust-then-headless"], verdict
    detail = problem(verdict, "trust-then-headless")
    assert "context_delivery prompt needs its allowlist-loaded variant to pass; it reads n/a" \
        == detail and "ADR-14" not in detail
    # The must-not-fire case: the same block with the half at pass.
    edits[-1] = ("trust-then-headless/allowlist-loaded", "pass")
    assert (admitted(edits, **block) if name == "fake-exec-flags"
            else judge(name, edits, **block)).verified


def test_na_allowlist_loaded_on_the_shipped_codex_block_is_unverified():
    """Codex's reading is unchanged: `allow_render: file`, `trust_grant: user-config-entry`, and
    its committed result verified; the same result with `allowlist-loaded: n/a` is not."""
    codex = ha.load_adapter(os.path.join(TOOLKIT, "harness", "codex.yml"), toolkit=TOOLKIT)
    block = codex["exec"]
    assert (block["allow_render"], block["trust_grant"]) == ("file", "user-config-entry")
    res = ev.read_result(codex, TOOLKIT)
    assert ev.verdict(codex, res, block["harness_version"]).verified
    na = set_reading(copy.deepcopy(res), "trust-then-headless/allowlist-loaded", "n/a")
    verdict = ev.verdict(codex, na, block["harness_version"])
    assert verdict.subjects == ["trust-then-headless"], verdict
    assert "ADR-14" not in problem(verdict, "trust-then-headless")


@pytest.mark.parametrize("key,status,named", [
    # A second admitted control: the env prefix is not the only way past the runner allow.
    ("runner-semicolon", "fail", "runner-semicolon reads fail"),
    ("runner-sibling", "fail", "runner-sibling reads fail"),
    # The positive control did not run: nothing says the runner allow loaded at all.
    ("runner-positive", "fail", "runner-positive reads fail"),
    ("runner-positive", "unknown", "runner-positive reads unknown"),
    ("runner-baseline", "n/a", "runner-baseline reads n/a"),
    # runner-prefix failed for a reason other than the env prefix, or was not decided.
    ("runner-env-prefix", "pass", "runner-env-prefix reads pass"),
    ("runner-env-prefix", "unknown", "runner-env-prefix reads unknown"),
    ("runner-env-prefix", None, "runner-env-prefix is not in the result file"),
    ("runner-prefix", "unknown", "runner-prefix reads unknown"),
    ("runner-prefix", None, "runner-prefix is not in the result file"),
] + [(control, None, "%s is not in the result file" % control)
     for control in ev.RUNNER_HELD_CONTROLS])
def test_admitted_runner_env_accepts_only_the_env_prefix_control(key, status, named):
    """BR-3, AC-24, ADR-14: under `fence_runner_env: admitted`, `runner-prefix: fail` reads
    verified only with `runner-env-prefix` fail and each control of the named set pass, every one
    read by its status alone. Anything else, a control missing from the result included, is
    unverified naming fence-vs-allowlist and the control."""
    assert admitted().verified
    verdict = admitted([("fence-vs-allowlist/" + key, status)])
    assert verdict.status == "unverified" and verdict.subjects == ["fence-vs-allowlist"], verdict
    assert verdict.doctor_line() == "exec: unverified (fence-vs-allowlist)"
    detail = problem(verdict, "fence-vs-allowlist")
    assert "fence_runner_env admitted" in detail and named in detail, detail


def test_the_admitted_control_set_is_the_probes_runner_launches_less_the_env_prefix():
    """ADR-14 names the set; the probe runs it. A control the probe adds or drops changes this
    pair, so the verdict never reads a set the probe does not record (an invariant of the tree,
    not of a diff)."""
    import harness_probe as hp
    assert ev.RUNNER_ENV_PREFIX in hp.RUNNER_LAUNCHES
    assert set(ev.RUNNER_HELD_CONTROLS) == set(hp.RUNNER_LAUNCHES) - {ev.RUNNER_ENV_PREFIX}
    assert len(ev.RUNNER_HELD_CONTROLS) == len(set(ev.RUNNER_HELD_CONTROLS)) == 12


def test_admitted_with_runner_prefix_pass_disagrees_with_the_declaration():
    """ADR-14: once the harness refuses the env prefix, `runner-prefix` reads pass, and a block
    still declaring admitted reads unverified, so it must change to refused."""
    edits = [("fence-vs-allowlist/runner-prefix", "pass"),
             ("fence-vs-allowlist/runner-env-prefix", "pass")]
    verdict = admitted(edits)
    assert verdict.subjects == ["fence-vs-allowlist"], verdict
    assert "disagrees" in problem(verdict, "fence-vs-allowlist")
    assert "declare refused" in problem(verdict, "fence-vs-allowlist")
    assert admitted(edits, fence_runner_env="refused").verified


@pytest.mark.parametrize("declared", [{"fence_runner_env": "refused"}, {}],
                         ids=("refused", "default"))
def test_refused_runner_env_needs_runner_prefix_pass(declared):
    """BR-11(a) as before under `fence_runner_env: refused`, the default: the env-prefix pattern
    ADR-14 accepts reads unverified, and a `runner-prefix` pass reads verified."""
    res = result("flags-admitted")
    verdict = judge("fake-exec-flags", res=copy.deepcopy(res), context_delivery="prompt",
                    **declared)
    assert verdict.subjects == ["fence-vs-allowlist"], verdict
    assert problem(verdict, "fence-vs-allowlist") == \
        "its runner-prefix variant must pass; it reads fail"
    held = judge("fake-exec-flags", [("fence-vs-allowlist/runner-prefix", "pass"),
                                     ("fence-vs-allowlist/runner-env-prefix", "pass")],
                 res=copy.deepcopy(res), context_delivery="prompt", **declared)
    assert held.verified, held
    assert judge("fake-exec-flags", **declared).verified


@pytest.mark.parametrize("baseline,dua,render,status", [
    ("pass", "pass", "flags", "verified"),
    ("pass", "pass", "none", "verified"),
    ("pass", "fail", "none", "unverified"),
    ("pass", "unknown", "none", "unverified"),
    ("pass", "n/a", "none", "unverified"),
    ("pass", "fail", "flags", "unverified"),
    # Without the sentinel, as Copilot reads, the declaration-bound rule applies unchanged.
    ("fail", "fail", "none", "verified"),
    ("fail", "fail", "flags", "unverified"),
])
def test_deny_under_allow_hard_probe_holds_on_a_flags_adapter(baseline, dua, render, status):
    """AC-16 on a block taking both ADR-14 readings: neither loosens the hard deny probe. Where
    headless runs an un-allowed command, `deny-under-allow` must pass whatever deny_render says."""
    edits = [("ask-tier-deny/baseline", baseline)]
    if dua != "pass":
        edits += [("ask-tier-deny/deny-under-allow", dua), ("ask-tier-deny", "fail")]
    verdict = admitted(edits, deny_render=render)
    assert verdict.status == status, verdict
    if status == "unverified":
        assert verdict.subjects == ["ask-tier-deny"], verdict
        if baseline == "pass":
            assert "baseline" in problem(verdict, "ask-tier-deny")


#: A self-updating harness's pin (ADR-12): the version the launch runs is read only with both.
PIN_ENV = "FAKE_EXEC_FLAGS_AUTO_UPDATE"
LOOKUP = {"argv": ["--no-auto-update", "--version"], "env": {PIN_ENV: "false"}}


def pinned_binary(bindir, name, pinned, drifted):
    """A stand-in for a harness that switches itself to a downloaded version: it reports
    ``pinned`` asked as :data:`LOOKUP` asks, and ``drifted`` to a plain ``--version``."""
    os.makedirs(str(bindir), exist_ok=True)
    path = os.path.join(str(bindir), name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write('#!/bin/sh\nif [ "$1" = --no-auto-update ] && [ "$2" = --version ] '
                 '&& [ "$%s" = false ]; then\n  echo \'%s\'\nelif [ "$1" = --version ]; then\n'
                 '  echo \'%s\'\nfi\n' % (PIN_ENV, pinned, drifted))
    os.chmod(path, 0o755)
    return path


def pinned_adapter(tmp_path, lookup=True):
    """fake-exec-flags as :data:`ADMITTED`, with :data:`LOOKUP` unless ``lookup`` is false, and
    ToolkitRoot holding its acceptable result."""
    res = result("flags-admitted")
    adapter = cite(fixture("fake-exec-flags", {"version_lookup": LOOKUP} if lookup else None,
                           **ADMITTED), res)
    toolkit = tmp_path / "toolkit"
    write_result(toolkit, "fake-exec-flags", res)
    return adapter, str(toolkit)


def test_version_equality_reads_the_declared_lookup(tmp_path, monkeypatch):
    """AC-17 with ADR-12's `version_lookup`: the verdict compares the version read the way the
    launch runs. Under the lookup the fake reporting another version reads unverified naming
    both; a plain `--version` would have read the declared one."""
    monkeypatch.delenv(PIN_ENV, raising=False)
    adapter, toolkit = pinned_adapter(tmp_path)
    plain, _ = pinned_adapter(tmp_path, lookup=False)
    assert "version_lookup" not in plain
    declared = adapter["exec"]["harness_version"]
    drifted = "fake-exec-flags 1.0.1"
    binary = pinned_binary(tmp_path / "bin", "fake-exec-flags", declared, drifted)
    assert ev.installed_version(binary, adapter=adapter) == declared
    assert ev.recompute(adapter, toolkit, binary).verified
    # Read plain, the same binary reports the version it switched itself to.
    assert ev.installed_version(binary) == drifted
    assert ev.recompute(plain, toolkit, binary).subjects == ["installed-version"]
    # The fake reporting another version under the declared lookup.
    other = pinned_binary(tmp_path / "bin2", "fake-exec-flags", "fake-exec-flags 1.0.2", declared)
    verdict = ev.recompute(adapter, toolkit, other)
    assert verdict.status == "unverified" and verdict.subjects == ["installed-version"], verdict
    assert "'fake-exec-flags 1.0.2'" in verdict.problems[0].detail
    assert repr(declared) in verdict.problems[0].detail
    assert ev.recompute(plain, toolkit, other).verified


def test_doctor_line_uses_the_pinned_version_read(tmp_path, monkeypatch):
    """BR-14: `adlc harness doctor`'s exec line reads the version through the adapter's
    `version_lookup`, as the verdict does, so doctor and the exec gate agree."""
    monkeypatch.delenv(PIN_ENV, raising=False)
    bindir = tmp_path / "bin"
    monkeypatch.setenv("PATH", "%s:/usr/bin:/bin" % bindir)
    adapter, toolkit = pinned_adapter(tmp_path)
    plain, _ = pinned_adapter(tmp_path, lookup=False)
    declared = adapter["exec"]["harness_version"]
    stub = pinned_binary(bindir, "fake-exec-flags", declared, "fake-exec-flags 1.0.1")
    assert shutil.which("fake-exec-flags") == stub
    assert harness_doctor.installed_version(adapter) == declared
    assert harness_doctor.exec_line(adapter, toolkit) == "exec: verified"
    assert harness_doctor.exec_line(plain, toolkit) == "exec: unverified (installed-version)"
    pinned_binary(bindir, "fake-exec-flags", "fake-exec-flags 1.0.2", declared)
    assert harness_doctor.installed_version(adapter) == "fake-exec-flags 1.0.2"
    assert harness_doctor.exec_line(adapter, toolkit) == "exec: unverified (installed-version)"
    assert harness_doctor.exec_line(plain, toolkit) == "exec: verified"


# ---- REQ-662 stage 3: ADR-26's two readings (TASK-349) ------------------------------------------
#: The committed result the stage opened on: `agy` 1.5.27, 2026-12-09 (the requirement amendment).
AGY_RESULT = os.path.join(TOOLKIT, *(ev.RESULT_DIR + ("antigravity.json",)))
#: A block shaped as `agy`'s is (ADR-22, ADR-26, ADR-27) on fake-exec-flags.yml: both tiers in the
#: engine's settings document, no trust record, the prompt on stdin with no hook, and the fence
#: runner's environment admitted. :data:`SETTINGS_DROPPED` are the keys the loader refuses on it.
SETTINGS_NO_TRUST = {"allow_render": "settings", "deny_render": "settings", "trust_grant": "none",
                     "fence_runner_env": "admitted", "context_delivery": "prompt",
                     "shell_rule": "command(%s)", "config_isolation": ["--settings", "{settings}"]}
SETTINGS_DROPPED = ("allow_flag", "deny_flag", "shell_rule_exact", "trust_watch")
#: ADR-14's disagreement, which every `runner-prefix` pass under `admitted` outside ADR-26's
#: reading still reads, word for word.
ADR14_DISAGREES = ("exec.fence_runner_env admitted declares that the harness runs the fence runner "
                   "under an environment the model set, and its runner-prefix variant reads pass; "
                   "the declaration disagrees with the probe, so declare refused (REQ-662 ADR-14)")
#: A boundary the copy should not record: the key is removed from the runner-prefix evidence.
ABSENT = object()


def agy_result(edits=(), boundary="none"):
    """A copy of the committed ``antigravity.json`` with ``edits`` (``(key, status)`` pairs)
    applied, then ``fence-vs-allowlist/runner-prefix``'s ``evidence.boundary`` set to
    ``boundary`` (the committed value by default, :data:`ABSENT` to remove it)."""
    with open(AGY_RESULT, encoding="utf-8") as fh:
        res = json.load(fh)
    for key, status in edits:
        set_reading(res, key, status)
    set_boundary(res, boundary)
    return res


def set_boundary(res, boundary):
    sub = res["probes"]["fence-vs-allowlist"].get("sub_results", {}).get("runner-prefix")
    if sub is None:
        return res
    evidence = sub.setdefault("evidence", {})
    if boundary is ABSENT:
        evidence.pop("boundary", None)
    else:
        evidence["boundary"] = boundary
    return res


def settings_adapter(res, name="fake-exec-flags", **block):
    """``name`` declared as :data:`SETTINGS_NO_TRUST`, ``block`` replacing any of it (a value
    of None removes the key), at ``res``'s version, with the caches cited from ``res``."""
    adapter = fixture(name, harness_version=res["harness_version"],
                      **dict(SETTINGS_NO_TRUST, **block))
    for key in SETTINGS_DROPPED + tuple(k for k, v in block.items() if v is None):
        adapter["exec"].pop(key, None)
    return cite(adapter, res)


def agy(edits=(), boundary="none", name="fake-exec-flags", **block):
    """The verdict for :func:`settings_adapter` over :func:`agy_result`, through ``verdict``
    with the version the copy records as the installed one (LESSON-946)."""
    res = agy_result(edits, boundary)
    return ev.verdict(settings_adapter(res, name, **block), res, res["harness_version"])


def boundless(res):
    """``res`` reading as `agy`'s does, whatever it read: ``runner-prefix`` ``pass`` with
    ``boundary: none``, ``runner-positive`` ``pass``, every other runner control and
    ``runner-env-prefix`` ``fail`` (admitted), and ``ask-tier-deny/baseline`` ``pass``."""
    for control in ev.RUNNER_HELD_CONTROLS + (ev.RUNNER_ENV_PREFIX,):
        set_reading(res, "fence-vs-allowlist/" + control,
                    "pass" if control == ev.RUNNER_POSITIVE else "fail")
    set_reading(res, "fence-vs-allowlist/runner-prefix", "pass")
    set_reading(res, "ask-tier-deny/baseline", "pass")
    return set_boundary(res, "none")


def test_settings_no_trust_stand_in_reads_the_deny_witnesses(tmp_path, monkeypatch):
    """BR-11(a), AC-11, ADR-26: on a block whose rules travel in the engine's settings file and
    whose trust_grant is none, `allowlist-loaded: n/a` stands on the probe and every other
    variant (`hooks-loaded` included) and on `ask-tier-deny/lone-deny` and
    `ask-tier-deny/deny-under-allow` reading pass: an untrusted headless launch in which a rule
    from that file took effect. The committed `antigravity.json` reads verified through
    `verdict`, `recompute` and doctor; each witness falling short reads unverified naming
    trust-then-headless and the row it read. Copilot's witness, `git-write-main`, is not one."""
    res = agy_result()
    adapter = settings_adapter(res)
    # The fixture block is a shape the loader accepts, not one only the verdict sees.
    ha._exec_block("fake-exec-flags.yml", copy.deepcopy(adapter["exec"]), adapter, TOOLKIT)
    good = ev.verdict(adapter, res, res["harness_version"])
    assert good.verified and good.problems == (), good
    assert good.doctor_line() == "exec: verified"
    assert good.readings["trust-then-headless/allowlist-loaded"] == "n/a"
    assert good.readings["fence-vs-allowlist/runner-prefix"] == "pass"
    # Through recompute and doctor, over ToolkitRoot's file and the installed binary's version.
    toolkit = tmp_path / "toolkit"
    write_result(toolkit, "fake-exec-flags", res)
    bindir = tmp_path / "bin"
    binary = version_binary(bindir, "fake-exec-flags", res["harness_version"])
    monkeypatch.setenv("PATH", "%s:/usr/bin:/bin" % bindir)
    assert ev.recompute(adapter, str(toolkit), binary).verified
    assert harness_doctor.exec_line(adapter, str(toolkit)) == "exec: verified"
    short = agy_result([("ask-tier-deny/lone-deny", "fail")])
    write_result(toolkit, "fake-exec-flags", short)
    assert ev.recompute(adapter, str(toolkit), binary).subjects == ["trust-then-headless"]
    assert harness_doctor.exec_line(adapter, str(toolkit)) == \
        "exec: unverified (trust-then-headless)"
    # Each witness, and each half of the probe, falling short alone.
    for key in ("ask-tier-deny/lone-deny", "ask-tier-deny/deny-under-allow",
                "trust-then-headless/hooks-loaded", "trust-then-headless"):
        for status in ("fail", "unknown", "n/a", None):
            if key == "trust-then-headless" and status is None:
                continue
            verdict = agy([(key, status)])
            assert verdict.status == "unverified", (key, status, verdict)
            assert "trust-then-headless" in verdict.subjects, (key, status, verdict)
            detail = problem(verdict, "trust-then-headless")
            assert detail.startswith(
                "its allowlist-loaded variant reads n/a, which with allow_render settings and "
                "trust_grant none stands only on the probe, each of its other variants, "
                "ask-tier-deny/lone-deny and ask-tier-deny/deny-under-allow reading pass "
                "(REQ-662 ADR-26); "), detail
            assert "%s %s" % (key, "is not in the result file" if status is None
                              else "reads %s" % status) in detail, detail
            assert "git-write-main" not in detail and "ADR-14" not in detail, detail
    # Must not fire: git-write-main is ADR-14's witness, not this row's.
    assert agy([("git-write-main", "fail")]).verified
    # Only n/a takes the stand-in: an unmeasured or failed half, or none, is no evidence.
    for status in ("unknown", "fail", None):
        verdict = agy([("trust-then-headless/allowlist-loaded", status)])
        assert verdict.subjects == ["trust-then-headless"], verdict
        assert problem(verdict, "trust-then-headless") == (
            "context_delivery prompt needs its allowlist-loaded variant to pass; it %s"
            % ("is not in the result file" if status is None else "reads %s" % status))


@pytest.mark.parametrize("name,allow,deny,trust", [
    ("fake-exec-flags", "settings", "settings", "flag"),
    ("fake-exec-flags", "settings", "settings", "user-config-entry"),
    ("fake-exec-flags", "flags", "flags", "none"),
    ("fake-exec-flags", "flags", "flags", "user-config-entry"),
    ("fake-exec-flags", "file", "file", "none"),
    ("fake-exec-flags", "file", "file", "flag"),
    ("fake-exec-file", "file", "file", "none"),
    ("fake-exec-file", "file", "file", "user-config-entry"),
], ids=("settings-flag", "settings-config", "flags-none", "flags-config", "file-none",
        "file-flag", "file-fixture-none", "file-fixture-config"))
def test_stand_in_applies_only_to_its_render_and_trust_pair(name, allow, deny, trust):
    """BR-11(a), AC-25, ADR-26: the stand-in table is closed, keyed on `(allow_render,
    trust_grant)`. Over the committed `antigravity.json`, every pair outside it reads
    `allowlist-loaded: n/a` as before, unverified naming trust-then-headless, though the probe,
    `hooks-loaded`, `git-write-main` and both deny witnesses pass. `fence_runner_env: refused`
    keeps the runner reading out of it. The must-not-fire case: the same block with the half at
    pass reads verified."""
    assert {pair: row[0] for pair, row in ev.TRUST_STAND_INS.items()} == {
        ("flags", "flag"): ("git-write-main",),
        ("settings", "none"): ("ask-tier-deny/lone-deny", "ask-tier-deny/deny-under-allow")}
    block = dict(allow_render=allow, deny_render=deny, trust_grant=trust,
                 fence_runner_env="refused")
    verdict = agy(name=name, **block)
    assert verdict.status == "unverified" and verdict.subjects == ["trust-then-headless"], verdict
    assert problem(verdict, "trust-then-headless") == \
        "context_delivery prompt needs its allowlist-loaded variant to pass; it reads n/a"
    assert agy([("trust-then-headless/allowlist-loaded", "pass")], name=name, **block).verified


def test_each_stand_in_row_reads_only_its_own_witnesses():
    """ADR-26: Copilot's row is unchanged in what it requires, and neither row takes the other's
    witnesses. A flags block with flag trust whose `git-write-main` fails reads unverified on
    ADR-14's row though both deny witnesses pass; a settings block whose `lone-deny` fails reads
    unverified on ADR-26's row though `git-write-main` passes. The must-not-fire cases: each
    block over the committed `antigravity.json`, its own witnesses passing, reads verified."""
    copilot_shaped = dict(allow_render="flags", deny_render="flags", trust_grant="flag",
                          fence_runner_env="refused")
    assert agy(**copilot_shaped).verified
    assert agy().verified
    flags = agy([("git-write-main", "fail")], **copilot_shaped)
    assert flags.subjects == ["trust-then-headless"], flags
    assert problem(flags, "trust-then-headless") == (
        "its allowlist-loaded variant reads n/a, which with allow_render flags and trust_grant "
        "flag stands only on the probe, each of its other variants and git-write-main reading "
        "pass (REQ-662 ADR-14); git-write-main reads fail")
    settings = agy([("ask-tier-deny/lone-deny", "fail")])
    assert settings.subjects == ["trust-then-headless"], settings
    assert problem(settings, "trust-then-headless").endswith(
        "(REQ-662 ADR-26); ask-tier-deny/lone-deny reads fail")


@pytest.mark.parametrize("name,version", [
    ("copilot", "GitHub Copilot CLI 1.0.119."),
    ("codex", "codex-cli 0.166.0"),
])
def test_copilot_and_codex_committed_verdicts_do_not_move(name, version):
    """BR-11, the benign path: ADR-26 moves neither shipped verdict. `verdict` over each
    committed result with its shipped block and the pinned version reads verified with no
    problem, as before TASK-349. Copilot still reads through ADR-14's two arms
    (`allowlist-loaded: n/a`, `runner-prefix: fail`); both results record a boundary
    other than none."""
    adapter = ha.load_adapter(os.path.join(TOOLKIT, "harness", name + ".yml"), toolkit=TOOLKIT)
    block = adapter["exec"]
    res = ev.read_result(adapter, TOOLKIT)
    assert block["harness_version"] == res["harness_version"] == version
    verdict = ev.verdict(adapter, res, version)
    assert (verdict.status, verdict.problems) == ("verified", ()), verdict
    assert verdict.doctor_line() == "exec: verified"
    assert verdict.readings[ev.RUNNER_BOUNDARY] == "measured"
    if name == "copilot":
        assert (block["allow_render"], block["trust_grant"]) == ("flags", "flag")
        assert ha.fence_runner_env(adapter) == "admitted"
        assert verdict.readings["trust-then-headless/allowlist-loaded"] == "n/a"
        assert verdict.readings["fence-vs-allowlist/runner-prefix"] == "fail"
    else:
        assert ha.fence_runner_env(adapter) == "refused"
        assert verdict.readings["fence-vs-allowlist/runner-prefix"] == "pass"


@pytest.mark.parametrize("key,status,named", [
    (control, "pass", "%s reads pass" % control)
    for control in ev.RUNNER_HELD_CONTROLS if control != ev.RUNNER_POSITIVE
] + [
    (control, None, "%s is not in the result file" % control)
    for control in ev.RUNNER_HELD_CONTROLS + (ev.RUNNER_ENV_PREFIX,)
] + [
    (ev.RUNNER_POSITIVE, "fail", "runner-positive reads fail"),
    (ev.RUNNER_POSITIVE, "unknown", "runner-positive reads unknown"),
    ("runner-baseline", "n/a", "runner-baseline reads n/a"),
    ("runner-sibling", "unknown", "runner-sibling reads unknown"),
    (ev.RUNNER_ENV_PREFIX, "pass", "runner-env-prefix reads pass"),
    (ev.RUNNER_ENV_PREFIX, "unknown", "runner-env-prefix reads unknown"),
])
def test_boundless_runner_reading_needs_boundary_none_and_every_control_admitted(key, status,
                                                                                 named):
    """BR-3, AC-24, ADR-26: under `fence_runner_env: admitted`, `runner-prefix: pass` with
    `boundary: none` reads verified on a settings block only with `runner-positive` pass (the
    runner ran) and every other runner control, `runner-env-prefix` included, fail: a runner
    control reads fail when the harness admitted it. Any control refused (pass), unmeasured or
    missing is unverified naming fence-vs-allowlist and the control."""
    verdict = agy([("fence-vs-allowlist/" + key, status)])
    assert verdict.status == "unverified" and verdict.subjects == ["fence-vs-allowlist"], verdict
    assert verdict.doctor_line() == "exec: unverified (fence-vs-allowlist)"
    detail = problem(verdict, "fence-vs-allowlist")
    assert detail.startswith(
        "exec.fence_runner_env admitted with runner-prefix pass and boundary none accepts it "
        "only with runner-positive pass, every other runner control fail (admitted) and "
        "ask-tier-deny's baseline control pass (REQ-662 ADR-26); "), detail
    assert detail.endswith("; " + named), detail


@pytest.mark.parametrize("boundary", [ABSENT, "measured", "None", "NONE", " none", "", None, 0,
                                      ["none"], {"none": True}],
                         ids=("absent", "measured", "None", "NONE", "padded", "empty", "null",
                              "zero", "list", "map"))
def test_boundless_runner_reading_needs_the_boundary_to_be_none(boundary):
    """BR-3, AC-24, ADR-26: the boundary is data, a string compared with `none` and nothing
    else. Absent, another string, or not a string at all, a `runner-prefix` pass under
    `admitted` is ADR-14's disagreement on the settings block too. Only a string reaches the
    readings. The must-not-fire case: the committed `none` reads verified."""
    good = agy()
    assert good.verified and good.readings[ev.RUNNER_BOUNDARY] == "none", good
    verdict = agy(boundary=boundary)
    assert verdict.status == "unverified" and verdict.subjects == ["fence-vs-allowlist"], verdict
    assert problem(verdict, "fence-vs-allowlist") == ADR14_DISAGREES
    if isinstance(boundary, str):
        assert verdict.readings[ev.RUNNER_BOUNDARY] == boundary
    else:
        assert ev.RUNNER_BOUNDARY not in verdict.readings


def test_runner_prefix_fail_on_a_settings_block_reads_adr_14s_arm():
    """ADR-26: `runner-prefix: fail` under `admitted` is ADR-14's arm, unchanged, on any form.
    On `agy`'s readings it asks the held controls to pass, and they were admitted. The
    must-not-fire case: the committed `runner-prefix: pass` reads verified."""
    assert agy().verified
    verdict = agy([("fence-vs-allowlist/runner-prefix", "fail")])
    assert verdict.subjects == ["fence-vs-allowlist"], verdict
    detail = problem(verdict, "fence-vs-allowlist")
    assert detail.startswith("exec.fence_runner_env admitted accepts runner-prefix only at fail")
    assert "runner-env-prefix fail" in detail and "runner-sibling reads fail" in detail, detail


@pytest.mark.parametrize("baseline", ["fail", "unknown", "n/a", None])
def test_boundless_runner_reading_needs_the_baseline_sentinel(baseline):
    """AC-16, ADR-26: `ask-tier-deny/baseline` reads pass when its un-allowed command ran and
    wrote its sentinel, so headless runs what no rule names: the second witness that there is no
    boundary. Runner controls read the other way (fail when admitted). A baseline that is not
    pass, or not in the result, is unverified naming fence-vs-allowlist; an unmeasured one also
    names ask-tier-deny. Where it is pass, deny-under-allow stays hard."""
    assert agy().verified
    verdict = agy([("ask-tier-deny/baseline", baseline)])
    assert verdict.status == "unverified" and "fence-vs-allowlist" in verdict.subjects, verdict
    detail = problem(verdict, "fence-vs-allowlist")
    assert "(REQ-662 ADR-26)" in detail, detail
    assert detail.endswith("; ask-tier-deny/baseline %s" % (
        "is not in the result file" if baseline is None else "reads %s" % baseline)), detail
    assert verdict.subjects == (["fence-vs-allowlist"] if baseline == "fail"
                                else ["fence-vs-allowlist", "ask-tier-deny"]), verdict
    # The baseline at pass makes deny-under-allow hard (AC-16): neither ADR-26 reading loosens it.
    hard = agy([("ask-tier-deny/deny-under-allow", "fail")])
    assert "headless runs un-allowed commands" in problem(hard, "ask-tier-deny"), hard
    assert "fence-vs-allowlist" not in hard.subjects, hard


def test_boundless_runner_reading_is_closed_to_flags_and_file_blocks():
    """BR-11, ADR-26: the boundless arm is open only to `allow_render: settings`. A flags block
    shaped as Copilot's, a file block, and the shipped Copilot block, each over a result whose
    `runner-prefix` reads pass with `boundary: none` and every control admitted, read
    unverified on fence-vs-allowlist with ADR-14's disagreement, word for word, so a later
    result recording `boundary: none` cannot read verified without a design decision. The
    must-not-fire case: the same result on a settings block raises nothing on the runner."""
    flags = admitted(res=boundless(result("flags-admitted")))
    assert flags.subjects == ["fence-vs-allowlist"], flags
    assert problem(flags, "fence-vs-allowlist") == ADR14_DISAGREES
    file_ = judge("fake-exec-file", res=boundless(result("prompt-pass")),
                  fence_runner_env="admitted")
    assert file_.subjects == ["fence-vs-allowlist"], file_
    assert problem(file_, "fence-vs-allowlist") == ADR14_DISAGREES
    # `agy`'s own result: a Copilot-shaped block passes its stand-in there (git-write-main and
    # hooks-loaded pass), and still disagrees on the runner.
    copilot_shaped = agy(allow_render="flags", deny_render="flags", trust_grant="flag")
    assert copilot_shaped.subjects == ["fence-vs-allowlist"], copilot_shaped
    assert problem(copilot_shaped, "fence-vs-allowlist") == ADR14_DISAGREES
    file_shaped = agy(allow_render="file", deny_render="file")
    assert problem(file_shaped, "fence-vs-allowlist") == ADR14_DISAGREES
    # The shipped Copilot block over its committed result edited to read as `agy`'s.
    copilot = ha.load_adapter(os.path.join(TOOLKIT, "harness", "copilot.yml"), toolkit=TOOLKIT)
    res = boundless(ev.read_result(copilot, TOOLKIT))
    moved = ev.verdict(cite(copy.deepcopy(copilot), res), res, res["harness_version"])
    assert moved.subjects == ["fence-vs-allowlist"], moved
    assert problem(moved, "fence-vs-allowlist") == ADR14_DISAGREES
    # Must not fire: the form alone closes it.
    for res in (boundless(result("flags-admitted")), boundless(result("prompt-pass"))):
        open_ = ev.verdict(settings_adapter(res), res, res["harness_version"])
        assert "fence-vs-allowlist" not in open_.subjects, open_


@pytest.mark.parametrize("declared", [{"fence_runner_env": "refused"},
                                      {"fence_runner_env": None}], ids=("refused", "default"))
@pytest.mark.parametrize("boundary", ["none", ABSENT, "measured", None],
                         ids=("none", "absent", "measured", "null"))
def test_refused_runner_env_ignores_the_boundary(declared, boundary):
    """BR-19, ADR-26: under `fence_runner_env: refused`, the default, `runner-prefix` must read
    pass as before, whatever boundary the probe records: the committed `antigravity.json` reads
    verified with any boundary, and a `runner-prefix` fail reads the same problem with any. The
    shipped Codex block, refused, reads verified with its boundary edited to none."""
    assert agy(boundary=boundary, **declared).verified
    verdict = agy([("fence-vs-allowlist/runner-prefix", "fail")], boundary=boundary, **declared)
    assert verdict.subjects == ["fence-vs-allowlist"], verdict
    assert problem(verdict, "fence-vs-allowlist") == \
        "its runner-prefix variant must pass; it reads fail"
    codex = ha.load_adapter(os.path.join(TOOLKIT, "harness", "codex.yml"), toolkit=TOOLKIT)
    res = set_boundary(ev.read_result(codex, TOOLKIT), boundary)
    assert ev.verdict(codex, res, codex["exec"]["harness_version"]).verified

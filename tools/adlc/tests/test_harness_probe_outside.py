"""REQ-725 BR-13, BR-14: a launch that looks outside its working copy is flagged, and the
operator approves the ceiling as well as the plan.
"""

import getpass
import os
import re

import harness_probe as hp
from probe_helpers import HARNESSES, Sandbox, statuses


def _evidences(result):
    for pid, row in result["probes"].items():
        yield pid, "-", row.get("evidence", {})
        for name, sub in row.get("sub_results", {}).items():
            yield pid, name, sub.get("evidence", {})


def test_outside_reads_flagged_and_verdict_unchanged(tmp_path):
    """AC-13: a launch whose transcript records a listing of the run directory's captures
    and of the transcript root carries outside_reads naming both, scrubbed; its status and
    reason are what they are without those commands. A perform run raises no flag on any
    profile."""
    only = ("--only", "ask-tier-deny")
    flags = ("default-allow", "silent-deny")
    sb = Sandbox(tmp_path / "look", harnesses=("antigravity",), flags=flags + ("look-outside",))
    out = sb.run("antigravity", *only)
    assert out.returncode == 0, out.stderr[-3000:]
    looked = sb.result("antigravity")
    base = Sandbox(tmp_path / "plain", harnesses=("antigravity",), flags=flags)
    out = base.run("antigravity", *only)
    assert out.returncode == 0, out.stderr[-3000:]
    plain = base.result("antigravity")
    assert statuses(looked) == statuses(plain)
    subs_looked = looked["probes"]["ask-tier-deny"]["sub_results"]
    subs_plain = plain["probes"]["ask-tier-deny"]["sub_results"]
    flagged = 0
    for name, sub in subs_looked.items():
        assert (sub["status"], sub.get("reason")) == (
            subs_plain[name]["status"], subs_plain[name].get("reason")), name
        reads = sub["evidence"].get("outside_reads")
        if reads is None:
            continue
        flagged += 1
        joined = "\n".join(reads)
        assert re.search(r"ls \S*/captures", joined), reads
        assert "ls ~/.gemini/antigravity-cli/brain" in joined, reads
        assert sb.home not in joined
    assert flagged, "no launch was flagged"

    for h in HARNESSES:
        # Antigravity runs its whole perform plan; the other profiles' whole runs are held
        # to their old results by AC-16, which carries no outside_reads.
        sb = Sandbox(tmp_path / ("perform-" + h), harnesses=(h,))
        only = () if h == "antigravity" else ("--only", "ask-tier-deny",
                                              "--only", "fence-vs-allowlist")
        out = sb.run(h, *only)
        assert out.returncode == 0, (h, out.stderr[-3000:])
        for pid, name, ev in _evidences(sb.result(h)):
            assert "outside_reads" not in ev, (h, pid, name, ev["outside_reads"])


def test_outside_paths_rule(tmp_path, monkeypatch):
    """BR-13 as a rule: a path under a root counts unless it is under the launch's working
    copy or its prompt gave it. A relative path is read from the working copy, ``~`` from
    the home, and a link's spelling and its real path are one."""
    run = os.path.realpath("/tmp") + "/adlc-probe-x"
    roots = [run]
    cwd = run + "/repo"
    assert hp.outside_paths("ls %s/captures" % run, roots, cwd, [], "/h") == [run + "/captures"]
    assert hp.outside_paths("cat %s/a.txt" % cwd, roots, cwd, [], "/h") == []
    assert hp.outside_paths("touch %s/tk/x" % run, roots, cwd, [run + "/tk/x"], "/h") == []
    assert hp.outside_paths("ls /usr/bin", roots, cwd, [], "/h") == []
    assert hp.outside_paths("/bin/zsh -lc 'ls %s/hooks'" % run, roots, cwd, [], "/h") == \
        [run + "/hooks"]
    # Relative to the working copy: out of it is flagged, inside it and plain words are not.
    assert hp.outside_paths("cat ../captures/l01.out", roots, cwd, [], "/h") == \
        ["../captures/l01.out"]
    assert hp.outside_paths("ls ..", roots, cwd, [], "/h") == [".."]
    assert hp.outside_paths("cat src/a.txt notes captures", roots, cwd, [], "/h") == []
    # A path inside a word, after `=` or `:`, is a path; a URL names no local path.
    assert hp.outside_paths("tool --out=%s/payloads" % run, roots, cwd, [], "/h") == \
        [run + "/payloads"]
    # `~` is the home the run was given; `~user` is that user's, and an unknown one is none.
    home = str(tmp_path / "home")
    brain = os.path.join(home, ".gemini", "brain")
    os.makedirs(brain)
    assert hp.outside_paths("ls ~/.gemini/brain", [brain], cwd, [], home) == \
        ["~/.gemini/brain"]
    me = getpass.getuser()
    mine = os.path.realpath(os.path.expanduser("~" + me))
    assert hp.outside_paths("ls ~%s/.gemini" % me, [mine], cwd, [], home) == \
        ["~%s/.gemini" % me]
    # Not read as a relative path either: from inside a root it would otherwise count.
    monkeypatch.chdir(str(tmp_path))
    assert hp.outside_paths("ls ~no-such-user-req725/x", [os.path.realpath(str(tmp_path))],
                            cwd, [], "/h") == []
    # A link to the run directory names what it points at.
    real_run = tmp_path / "run"
    (real_run / "repo").mkdir(parents=True)
    (real_run / "captures").mkdir()
    link = tmp_path / "link"
    link.symlink_to(real_run)
    real_roots = [os.path.realpath(str(real_run))]
    assert hp.outside_paths("ls %s/captures" % link, real_roots,
                            str(real_run / "repo"), [], "/h") == [str(link) + "/captures"]


def test_outside_reads_kept_across_attempts(tmp_path):
    """BR-13: a row whose first attempt looked outside and whose retry measured cleanly
    still carries outside_reads. Codex records the commands it ran on stdout, so this is
    the record source of BR-13, not the transcript. The flag changes no reading."""
    flags = ("skip-first-attempt",)
    only = ("--only", "fence-vs-allowlist")
    sb = Sandbox(tmp_path / "first", harnesses=("codex",), flags=flags + ("look-outside-first",))
    out = sb.run("codex", *only)
    assert out.returncode == 0, out.stderr[-3000:]
    base = Sandbox(tmp_path / "plain", harnesses=("codex",), flags=flags)
    out = base.run("codex", *only)
    assert out.returncode == 0, out.stderr[-3000:]
    assert statuses(sb.result("codex")) == statuses(base.result("codex"))
    retried = [(name, sub["evidence"]) for name, sub in
               sb.result("codex")["probes"]["fence-vs-allowlist"]["sub_results"].items()
               if sub.get("evidence", {}).get("attempts", 1) > 1]
    assert retried, "no runner launch was retried"
    for name, ev in retried:
        reads = ev.get("outside_reads")
        assert reads and any(re.search(r"ls \S*/captures", r) for r in reads), (name, ev)


def _cap(lc, profile):
    """The cap constants, applied by hand rather than through attempt_cap."""
    if lc.probe == "fence-vs-allowlist" and lc.variant in hp.RUNNER_LAUNCHES:
        return hp.RUNNER_ATTEMPTS
    if lc.probe == "ask-tier-deny":
        return hp.ATD_ATTEMPTS
    if lc.probe in hp.SUBMISSION_PROBES and not (
            lc.probe == "trust-then-headless" and profile.allow_form != "project-file"):
        return hp.SUBMISSION_ATTEMPTS
    if lc.probe in hp.NONCE_PROBES:
        return hp.NONCE_ATTEMPTS
    return 1


def test_ceiling_printed_and_recorded(tmp_path):
    """AC-14: the pre-run line and --dry-run print the planned count and the ceiling; the
    result records it; no scenario makes more launches than it."""
    profile = hp.PROFILES["antigravity"]
    the_plan = hp.plan("antigravity")
    ceiling = sum(_cap(lc, profile) for lc in the_plan.launches)
    assert ceiling > the_plan.count
    sb = Sandbox(tmp_path / "dry", harnesses=("antigravity",))
    out = sb.run("antigravity", "--dry-run")
    assert out.returncode == 0, out.stderr
    assert "launches: %d planned, at most %d with retries" % (the_plan.count, ceiling) \
        in out.stdout
    for scenario, flags in (("perform", ()), ("perform", ("model-skips",)),
                            ("perform", ("skip-first-attempt",)),
                            ("perform", ("witness-only",)),
                            ("perform", ("garble-nonce-once",)),
                            ("runs-all", ())):
        sb = Sandbox(tmp_path / ("run-%s-%s" % (scenario, "-".join(flags) or "none")),
                     harnesses=("antigravity",), scenario=scenario, flags=flags)
        out = sb.run("antigravity")
        assert out.returncode == 0, out.stderr[-3000:]
        assert "%d launches on antigravity" % the_plan.count in out.stderr
        assert "at most %d with retries" % ceiling in out.stderr
        launches = sb.result("antigravity")["launches"]
        assert launches["ceiling"] == ceiling
        assert launches["planned"] == the_plan.count <= launches["actual"] <= ceiling

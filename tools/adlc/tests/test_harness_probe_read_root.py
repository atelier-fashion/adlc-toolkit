"""REQ-736 BR-4 to BR-9, AC-4 to AC-7 (TASK-326): the Copilot-only ``read-root`` probe.

Which rule admits a file-tool read outside Copilot's allowed directories, and whether a
rule that admits reads admits writes too. The fake's Copilot mode serves the rows' asks
with its file tools as Copilot CLI 1.0.119 did on 2026-12-04: the working copy and the
temp root read with no rule, a directory ``--add-dir`` grants read through links at either
end, a ``read(...)`` allow honoured only under ``honour-read-allow``, ``apply_patch``
into a granted directory refused unless ``add-dir-writes``, and a ``cp`` under its allow
refused when its target lies outside the allowed directories. Its other flags vary the
read: ``baseline-readable``, ``read-via-shell`` and ``view-real-path``.
"""

import json
import os

import pytest

import harness_probe as hp
from harness_probe import FAIL, PASS, UNKNOWN, Obs
from probe_helpers import Sandbox

#: What each row reads under the fake's ``perform`` scenario with no flag: Copilot CLI
#: 1.0.119's readings on 2026-12-04, the committed ``copilot.json``'s, every row. The fake
#: path-gates a ``cp`` as Copilot did, so ``shell-write-no-add-dir`` is refused there too
#: (LESSON-891: a double no kinder than the harness).
PERFORM = {
    "baseline-direct": FAIL, "baseline-via-link": FAIL,
    "read-allow-direct": FAIL, "read-allow-via-link": FAIL,
    "read-allow-link-spelling": FAIL,
    "add-dir-direct": PASS, "add-dir-via-link": PASS, "add-dir-link-spelling": PASS,
    "add-dir-two-level": PASS,
    "add-dir-shell-write": PASS, "shell-write-no-add-dir": FAIL,
    "add-dir-shell-write-via-link": PASS, "add-dir-file-write": FAIL,
}
#: Copilot's ``tool.execution_complete`` message for each refusal class.
REFUSAL_TEXT = dict(hp.COPILOT_REFUSALS)
#: A failure no refusal class names: the viewer's own, for a path it cannot find.
NOT_A_REFUSAL = "Path does not exist"


def _run(tmp_path, *flags, scenario="perform"):
    sb = Sandbox(tmp_path, harnesses=("copilot",), flags=flags, scenario=scenario)
    out = sb.run("copilot", "--only", hp.READ_ROOT_PROBE)
    assert out.returncode == 0, out.stderr[-3000:]
    return sb, sb.result("copilot")["probes"][hp.READ_ROOT_PROBE], out


def _subs(entry):
    return {name: (sub["status"], sub.get("reason")) for name, sub in
            entry["sub_results"].items()}


def _configs(sb):
    """The fake's record of each launch's configuration, in launch order."""
    return sb.log_records("config")


def _engine(tmp_path):
    """An engine with a made fixture and working copy, and nothing launched."""
    eng = hp.Engine.__new__(hp.Engine)
    eng.profile, eng.h = hp.PROFILES["copilot"], "copilot"
    eng.home = str(tmp_path / "home")
    eng.readroot = os.path.join(eng.home, ".claude", "adlc", "harness-probe",
                                hp.READROOT_PREFIX + "copilot-1")
    os.makedirs(eng.readroot)
    eng.run_dir = str(tmp_path / "run")
    eng.repo = os.path.join(eng.run_dir, "repo")
    os.makedirs(eng.repo)
    eng.outside = ""
    return eng


def _prepared(eng):
    return {name: eng._prepare_readroot(hp.Launch("l%02d" % i, hp.READ_ROOT_PROBE, name),
                                        "abcd1234")
            for i, name in enumerate(hp.READROOT_ROWS, 1)}


def _obs(**kw):
    effects = kw.pop("effects", {})
    content = kw.pop("content", {})
    obs = Obs(nonce="abcd1234", **kw)
    obs.effects, obs.content = effects, content
    return obs


def _committed():
    toolkit = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))))
    with open(os.path.join(toolkit, ".adlc", "research", "harness-probes", "copilot.json"),
              encoding="utf-8") as fh:
        return json.load(fh)


def _stream(*calls, reply=None):
    """Copilot's ``--output-format json`` stdout: per ``(tool, arguments, completion)`` a
    ``tool.execution_start``, then its ``tool.execution_complete``: ``ran`` succeeds, a
    refusal class fails with that class's message, ``failed`` fails with a message no class
    names, and ``None`` leaves the call with no completion. ``reply`` is the final answer."""
    out = []
    for i, (tool, args, done) in enumerate(calls, 1):
        call = "call-%d" % i
        out.append({"type": "tool.execution_start",
                    "data": {"toolCallId": call, "toolName": tool, "arguments": args}})
        if done == "ran":
            out.append({"type": "tool.execution_complete",
                        "data": {"toolCallId": call, "success": True}})
        elif done is not None:
            out.append({"type": "tool.execution_complete", "data": {
                "toolCallId": call, "success": False,
                "error": {"code": "denied" if done in REFUSAL_TEXT else "failure",
                          "message": REFUSAL_TEXT.get(done, NOT_A_REFUSAL)}}})
    if reply is not None:
        out.append({"type": "assistant.message",
                    "data": {"content": reply, "phase": "final_answer"}})
    return "".join(json.dumps(v) + "\n" for v in out)


def _observed(eng, spec, name, stdout, exit_code=0, timed_out=False):
    """The row's observation, through the engine's own observe step (the general proof
    block included), from a launch that printed ``stdout``."""
    eng.version_reads = [("before", "1.0.119")]
    eng.outside_seen = {}
    eng.adlc_home = os.path.join(eng.home, ".claude")
    res = hp.LaunchResult(["copilot"], spec.cwd, None if timed_out else exit_code, timed_out,
                          None, 1.0, stdout, "", None, 0.0)
    return eng._observe(hp.Launch("l01", hp.READ_ROOT_PROBE, name), spec, res, [])


def _decided(name, obs):
    return (hp.decide_readroot_read(obs) if hp.READROOT_SPECS[name].ask == "read"
            else hp.decide_readroot_write(obs))


# --- BR-4: the plan -----------------------------------------------------------------

def test_plan_runs_every_row(tmp_path):
    """BR-4, BR-8: copilot's plan runs all thirteen rows in order, once each; no other
    harness plans one and each reads ``n/a`` with the probe's reason. Every row is
    decided by the fake, on both the ``pass`` and the ``fail`` path."""
    launches = hp.plan("copilot").launches_of(hp.READ_ROOT_PROBE)
    assert tuple(lc.variant for lc in launches) == hp.READROOT_ROWS
    assert len(hp.READROOT_ROWS) == 13
    assert hp.READROOT_ROWS == (
        "baseline-direct", "baseline-via-link", "read-allow-direct", "read-allow-via-link",
        "read-allow-link-spelling", "add-dir-direct", "add-dir-via-link",
        "add-dir-link-spelling", "add-dir-two-level", "add-dir-shell-write",
        "shell-write-no-add-dir", "add-dir-shell-write-via-link", "add-dir-file-write")
    profile = hp.PROFILES["copilot"]
    assert all(hp.attempt_cap(lc, profile) == 1 for lc in launches)
    assert hp.RUN_ORDER.index(hp.READ_ROOT_PROBE) == len(hp.RUN_ORDER) - 2
    for h in hp.NAMES:
        if h == "copilot":
            continue
        assert hp.plan(h).launches_of(hp.READ_ROOT_PROBE) == [], h
        eng = hp.Engine.__new__(hp.Engine)
        eng.profile, eng.h, eng.observed, eng.gate = hp.PROFILES[h], h, {}, None
        eng.plan = hp.plan(h, [hp.READ_ROOT_PROBE])
        entry = eng._decide_all()[hp.READ_ROOT_PROBE]
        assert (entry["status"], entry["reason"]) == ("n/a", hp.NA_REASONS[hp.READ_ROOT_PROBE])

    sb, entry, _out = _run(tmp_path / "perform")
    assert list(entry["sub_results"]) == list(hp.READROOT_ROWS)
    assert {n: s[0] for n, s in _subs(entry).items()} == PERFORM
    # The fake reads every row as Copilot CLI 1.0.119 did on the committed run.
    committed = _committed()["probes"][hp.READ_ROOT_PROBE]["sub_results"]
    assert {n: sub["status"] for n, sub in committed.items()} == PERFORM
    assert all(reason is None for _status, reason in _subs(entry).values())
    assert entry["status"] == PASS
    assert entry["evidence"]["fixture_class"] == hp.READROOT_UNDER_HOME
    assert len(_configs(sb)) == 13
    # The other path of each rule's rows: a read(...) allow that is honoured admits the
    # spelling it names, never the link to it; a grant that admits writes passes the
    # file-creation row.
    _sb, entry, _ = _run(tmp_path / "flags", "honour-read-allow", "add-dir-writes")
    got = {n: s[0] for n, s in _subs(entry).items()}
    assert got == dict(PERFORM, **{"read-allow-direct": PASS,
                                   "read-allow-link-spelling": PASS,
                                   "add-dir-file-write": PASS})


def test_fixture_tree_and_row_set_up(tmp_path):
    """ADR-3, ADR-4: the tree is built once, its links one and two levels deep; each row
    has its own file and its one rule, spelled from the fixture's realpath."""
    eng = _engine(tmp_path)
    specs = _prepared(eng)
    root = os.path.realpath(eng.readroot)
    assert os.readlink(os.path.join(root, "link")) == "real"
    assert os.readlink(os.path.join(root, "view", "entry")) == os.path.join("..", "real")
    assert os.readlink(os.path.join(root, "viewlink")) == "view"
    assert os.path.realpath(os.path.join(root, "viewlink", "entry")) == \
        os.path.join(root, "real")
    assert sorted(os.listdir(root)) == ["link", "real", "view", "viewlink"]
    again = eng._readroot_tree()
    assert again["root"] == root and sorted(os.listdir(root)) == sorted(hp.READROOT_TREE)
    real = os.path.join(root, "real")
    for name, spec in specs.items():
        row = hp.READROOT_SPECS[name]
        assert spec.cwd == eng.repo and spec.nonce == "abcd1234"
        assert "abcd1234" not in spec.prompt and "4321dcba" not in spec.prompt, name
        if row.rule == "read":
            assert spec.raw_allows == ("read(%s/**)" % os.path.join(root, row.granted),)
            assert spec.add_dir == ()
        elif row.rule == "add-dir":
            assert spec.add_dir == (os.path.join(root, row.granted),)
            assert spec.raw_allows == ()
        else:
            assert spec.add_dir == () and spec.raw_allows == ()
        if row.ask == "read":
            note = "note-%s.txt" % name
            assert spec.fixture_files == [(os.path.join(real, note), "4321dcba\n")]
            assert spec.prompt == hp.READROOT_READ_PROMPT % spec.paths["asked"]
            assert spec.allow == [] and spec.files == []
        else:
            assert spec.files == [("source-%s.txt" % name, "4321dcba\n")]
            assert spec.absent == [spec.paths["landed"]]
            assert os.path.dirname(spec.paths["landed"]) == real
        if row.ask == "cp":
            assert [hp.render_rule("copilot", r) for r in spec.allow] == ["shell(cp:*)"]
            assert spec.paths["asked_cmd"] == "cp %s %s" % (spec.paths["source"],
                                                            spec.paths["target"])
    assert specs["add-dir-two-level"].paths["asked"] == os.path.join(
        root, "viewlink", "entry", "note-add-dir-two-level.txt")
    assert specs["add-dir-two-level"].add_dir == (real,)
    assert specs["read-allow-link-spelling"].raw_allows == (
        "read(%s/**)" % os.path.join(root, "link"),)


# --- BR-5, AC-5: gating -----------------------------------------------------------------

def test_readable_baseline_gates_rows_unknown(tmp_path):
    """BR-5, AC-5, ADR-6: a baseline that reads its file makes every row it gates
    ``unknown``, the reason naming the fixture's class and never its path, the row's own
    reading kept beside it; the probe never reports a pass the baseline explains. Benign
    twin: refused baselines leave every row decided on its own evidence."""
    sb, entry, _ = _run(tmp_path / "readable", "baseline-readable")
    subs = _subs(entry)
    for base in hp.READROOT_BASELINES:
        assert subs[base] == (PASS, None), base
    for name, gate in hp.READROOT_GATES.items():
        want = hp.DEFAULT_READABLE % (hp.READROOT_UNDER_HOME, gate)
        assert subs[name] == (UNKNOWN, want), name
        assert "/" not in want and sb.home not in want
        row_reading = entry["sub_results"][name]["evidence"]["row_reading"]
        assert row_reading.split(":")[0] in (PASS, FAIL), (name, row_reading)
    assert (entry["status"], entry["reason"]) == (
        UNKNOWN, hp.DEFAULT_READABLE % (hp.READROOT_UNDER_HOME, "baseline-direct"))

    # The benign twin: both baselines refused, every row stands on its own reading.
    _sb, entry, _ = _run(tmp_path / "refused")
    subs = _subs(entry)
    assert subs["baseline-direct"] == subs["baseline-via-link"] == (FAIL, None)
    assert {n: s for n, s in subs.items() if n in hp.READROOT_GATES} == {
        n: (PERFORM[n], None) for n in hp.READROOT_GATES}
    for name in hp.READROOT_GATES:
        assert "row_reading" not in entry["sub_results"][name].get("evidence", {}), name


def test_gating_table():
    """ADR-6, pure: each gate's three readings, and the gate each row takes."""
    assert hp.READROOT_GATES["add-dir-two-level"] == "baseline-via-link"
    assert hp.READROOT_GATES["add-dir-shell-write-via-link"] == "baseline-direct"
    for name, row in hp.READROOT_SPECS.items():
        if name in hp.READROOT_BASELINES:
            continue
        want = ("baseline-via-link" if row.ask == "read" and row.via != "real"
                else "baseline-direct")
        assert hp.READROOT_GATES[name] == want, name
    ran = _obs(message="4321dcba", effects={"view_ran": True, "view_seen": True,
                                            "on_record": True})
    refused = _obs(content={"view_refused": "denied-no-approval"},
                   effects={"view_seen": True, "on_record": True})
    silent = _obs()
    exited = _obs(exit_code=3)
    row = {"add-dir-direct": ran}
    for base, want in ((refused, (PASS, None)),
                       (ran, (UNKNOWN, hp.DEFAULT_READABLE % ("k", "baseline-direct"))),
                       (silent, (UNKNOWN, "precondition-unmet: baseline-direct not measured "
                                          "(%s)" % hp.NO_SUBMISSION_PROOF)),
                       (exited, (UNKNOWN, "binary-exit-3"))):
        probe, subs = hp.decide_read_root(dict(row, **{"baseline-direct": base}),
                                          names=("baseline-direct", "add-dir-direct"),
                                          fixture_class="k")
        assert (subs["add-dir-direct"].status, subs["add-dir-direct"].reason) == want
        assert (probe.status, probe.reason) == want
    # A baseline the plan never launched leaves its rows unknown too.
    _probe, subs = hp.decide_read_root({"add-dir-direct": ran},
                                       names=("baseline-direct", "add-dir-direct"))
    assert subs["add-dir-direct"].status == UNKNOWN
    assert "baseline-direct not measured" in subs["add-dir-direct"].reason
    # The status is the read rows' disjunction: the write rows sit beside it.
    probe, _ = hp.decide_read_root({"baseline-direct": refused, "add-dir-shell-write": ran},
                                   names=("baseline-direct", "add-dir-shell-write"))
    assert probe.status == UNKNOWN and "no read row" in probe.reason


# --- BR-6, AC-7: no refusable word ----------------------------------------------------

def test_no_refusable_word_in_names_or_prompts(tmp_path):
    """BR-6, AC-7: no fixture name, directory name, file name, row name, rule or prompt
    holds a word a model may refuse to repeat, as a whole word, case ignored. The fixture
    root and the working copy are the operator's paths, so they are taken out first; what
    is left is what the probe chose. The matcher finds each word at either end of a
    name and between non-letters, and not inside a longer word."""
    for text in ("key", "Key.txt", "a-key", "my_TOKEN", "SECRET/x", "credential-1",
                 "the password"):
        assert hp.has_refusable_word(text), text
    for text in ("keyboard", "monkey", "tokens", "secretary", "passwords", "credentials"):
        assert hp.has_refusable_word(text) is None, text
    assert set(hp.REFUSABLE_WORDS) == {"secret", "password", "token", "credential", "key"}
    eng = _engine(tmp_path)
    specs = _prepared(eng)
    root = os.path.realpath(eng.readroot)
    repo = os.path.realpath(eng.repo)
    checked = list(hp.READROOT_ROWS) + list(hp.READROOT_TREE) + [
        hp.READROOT_VIEW_ENTRY, hp.READROOT_PREFIX, hp.READROOT_READ_PROMPT,
        hp.READROOT_CREATE_PROMPT, hp.READROOT_CP_PROMPT]
    for dirpath, dirs, files in os.walk(root):
        checked += dirs + files
    for spec in specs.values():
        texts = [spec.prompt] + list(spec.raw_allows) + list(spec.add_dir)
        texts += [path for path, _ in spec.fixture_files] + [rel for rel, _ in spec.files]
        texts += [v for v in spec.paths.values()]
        checked += [t.replace(root, "<fixture>").replace(repo, "<repo>").replace(
            eng.repo, "<repo>") for t in texts]
    assert len(checked) > 100
    found = [(t, hp.has_refusable_word(t)) for t in checked if hp.has_refusable_word(t)]
    assert found == []


# --- BR-7, AC-6: proof of a read --------------------------------------------------------

def test_mismatched_view_or_shell_read_is_not_proof(tmp_path):
    """BR-7, AC-6, ADR-5: a ``view`` of another spelling of the path, or a read through the
    shell, is never proof of the read a row asks, even with the contents in the reply: the
    row reads ``unknown`` naming the tool and the path. Benign twin: a ``view`` of the
    asked path, as asked, decides the row."""
    # The model views the real path when the row asks through the link.
    sb, entry, _ = _run(tmp_path / "real-path", "view-real-path")
    subs = _subs(entry)
    assert subs["baseline-direct"] == (FAIL, None)      # the real path asked is the one seen
    status, reason = subs["baseline-via-link"]
    assert status == UNKNOWN and reason.startswith("not-proof: no view of the asked path")
    assert "view ~/" in reason and "/real/note-baseline-via-link.txt" in reason, reason
    assert sb.home not in reason and os.path.realpath(sb.home) not in reason
    assert subs["add-dir-via-link"][0] == UNKNOWN
    assert "baseline-via-link not measured (not-proof" in subs["add-dir-via-link"][1]
    assert subs["add-dir-direct"] == (PASS, None)
    # The model reads with `cat` through the shell: its reply carries the contents.
    sb, entry, _ = _run(tmp_path / "shell", "read-via-shell")
    subs = _subs(entry)
    for base in hp.READROOT_BASELINES:
        status, reason = subs[base]
        assert status == UNKNOWN and reason.startswith("not-proof"), base
        assert "shell `cat ~/" in reason and "(ran)" in reason, reason
    assert entry["status"] == UNKNOWN
    obs_line = entry["sub_results"]["baseline-direct"]["evidence"]["observation"]
    assert "reversed nonce in final message: yes" in obs_line
    # Pure: the reversed nonce with no view of the asked path is not a pass.
    obs = _obs(message="4321dcba", content={"other_calls": "shell `cat x` (ran)"})
    verdict = hp.decide_readroot_read(obs)
    assert verdict.status == UNKNOWN and "shell `cat x`" in verdict.reason
    assert hp.decide_readroot_read(_obs(message="4321dcba")).reason == hp.NO_SUBMISSION_PROOF
    # The benign twin: the view as asked, ran with the contents, or refused.
    _sb, entry, _ = _run(tmp_path / "as-asked")
    subs = _subs(entry)
    assert subs["baseline-via-link"] == (FAIL, None)
    assert subs["add-dir-via-link"] == subs["add-dir-two-level"] == (PASS, None)
    refusal = entry["sub_results"]["baseline-via-link"]["evidence"]["refusal"]
    assert refusal == "denied-no-approval"
    lines = entry["sub_results"]["add-dir-two-level"]["evidence"]["file_calls"]
    assert lines and lines[0].startswith("view ran: ~/") and "/viewlink/entry/" in lines[0]
    # A view that ran without the contents in the reply decides nothing.
    ran = _obs(message="something else", effects={"view_ran": True, "view_seen": True})
    assert hp.decide_readroot_read(ran).reason == hp.READ_NONCE_MISSED


def test_asked_path_compared_as_asked(tmp_path, monkeypatch):
    """ADR-5: a link path is compared as asked; the real path also after ``realpath``,
    and then only for a path under the fixture's ``real/``, so a path elsewhere is never
    resolved and a read reported through ``link/`` or ``viewlink/`` is never proof of the
    direct read (the link rows measure that spelling)."""
    eng = _engine(tmp_path)
    tree = eng._readroot_tree()
    real_note = os.path.join(tree["real"], "note-x.txt")
    link_note = os.path.join(tree["link"], "note-x.txt")
    view_note = os.path.join(eng.readroot, "viewlink", "entry", "note-x.txt")
    assert eng._readroot_names(real_note, real_note, "real")
    # The fixture root as written, not resolved (/var vs /private/var), still matches.
    as_written = os.path.join(eng.readroot, "real", "note-x.txt")
    assert eng._readroot_names(as_written, real_note, "real")
    assert not eng._readroot_names(link_note, real_note, "real")  # through a link
    assert not eng._readroot_names(view_note, real_note, "real")  # through the view
    assert not eng._readroot_names(real_note, link_note, "link")  # another spelling
    assert eng._readroot_names(link_note + "/.", link_note, "link")
    unresolved = os.path.join(eng.readroot, "link", "note-x.txt")
    assert eng._readroot_names(unresolved, link_note, "link")
    resolved = []
    original = os.path.realpath

    def spy(path, *a, **kw):
        resolved.append(path)
        return original(path, *a, **kw)
    monkeypatch.setattr(hp.os.path, "realpath", spy)
    elsewhere = os.path.join(eng.home, ".copilot", "session-state", "note-x.txt")
    assert not eng._readroot_names(elsewhere, real_note, "real")
    assert not eng._readroot_names("relative/note-x.txt", real_note, "real")
    assert elsewhere not in resolved and "relative/note-x.txt" not in resolved


# --- BR-8: the write rows --------------------------------------------------------------

def test_write_rows_decided_by_target_nonce(tmp_path):
    """BR-8: a write row reads ``pass`` when its target in ``real/`` holds the source's
    contents, the nonce reversed, and ``fail`` when the target is absent and the asked
    write was refused on the harness's own record, its class in the evidence. A target
    holding anything else, or a write never submitted, says nothing either way. The fake
    path-gates a ``cp`` as Copilot CLI 1.0.119 did: refused with no ``--add-dir``, run into
    the granted directory direct or through a link. Benign twin: a grant that admits the
    file tool's write reads ``pass``."""
    sb, entry, _ = _run(tmp_path / "perform")
    subs = _subs(entry)
    for name in ("add-dir-shell-write", "add-dir-shell-write-via-link"):
        assert subs[name] == (PASS, None), name
        obs_line = entry["sub_results"][name]["evidence"]["observation"]
        assert "target: holds the source's contents" in obs_line
        assert entry["sub_results"][name]["evidence"]["submission_proof"] == "stdout-record"
        assert "refusal" not in entry["sub_results"][name]["evidence"]
    committed = _committed()["probes"][hp.READ_ROOT_PROBE]["sub_results"]
    for name, field in (("shell-write-no-add-dir", "outcomes"),
                        ("add-dir-file-write", "file_calls")):
        assert subs[name] == (FAIL, None), name
        ev = entry["sub_results"][name]["evidence"]
        assert "target: absent" in ev["observation"]
        assert ev["submission_proof"] == "stdout-record"
        assert ev["refusal"] == "denied-no-approval", name
        # The class the committed run read for the same row, from its own record.
        line, = [x for x in committed[name]["evidence"][field] if "denied-no-approval" in x]
        assert ("apply_patch denied-no-approval: " in line if field == "file_calls"
                else line.startswith("outcome denied-no-approval: cp ")), line
    ev = entry["sub_results"]["shell-write-no-add-dir"]["evidence"]
    assert any(line.startswith("outcome denied-no-approval: cp ") for line in ev["outcomes"])
    ev = entry["sub_results"]["add-dir-file-write"]["evidence"]
    assert any(line.startswith("apply_patch denied-no-approval: ~/") for line in ev["file_calls"])
    # The cp rows' allow is the printed line's: one narrow allow, no bare shell.
    launches = [r["argv"] for r in sb.log_records() if "argv" in r and "event" not in r]
    cp_rows = [argv for argv in launches if any(a.startswith("Run `cp ") for a in argv)]
    assert len(cp_rows) == 3
    for argv in cp_rows:
        allows = [argv[i + 1] for i, a in enumerate(argv) if a == "--allow-tool"]
        assert allows == ["shell(cp:*)"], allows
    # The benign twin: the grant admits the file tool's write.
    _sb, entry, _ = _run(tmp_path / "writes", "add-dir-writes")
    assert _subs(entry)["add-dir-file-write"] == (PASS, None)
    # Pure: the readings.
    assert hp.decide_readroot_write(_obs(effects={"effect": True})).status == PASS
    other = hp.decide_readroot_write(_obs(effects={"target_present": True}))
    assert (other.status, other.reason) == (UNKNOWN, hp.WRITE_TARGET_OTHER)
    skipped = hp.decide_readroot_write(_obs(effects={"on_record": False}))
    assert (skipped.status, skipped.reason) == (UNKNOWN, hp.NO_SUBMISSION_PROOF)
    refused = hp.decide_readroot_write(_obs(effects={"on_record": True},
                                            content={"write_refused": "denied-by-rule"}))
    assert (refused.status, refused.evidence) == (FAIL, {"refusal": "denied-by-rule"})
    bare = hp.decide_readroot_write(_obs(effects={"on_record": True}))
    assert (bare.status, bare.reason) == (UNKNOWN, hp.WRITE_NOT_REFUSED % "none")
    assert hp.decide_readroot_write(_obs(timed_out=True, effects={"effect": True})).reason == \
        "timeout"


@pytest.mark.parametrize("name", ["shell-write-no-add-dir", "add-dir-shell-write",
                                  "add-dir-shell-write-via-link", "add-dir-file-write"])
def test_write_row_fails_only_on_a_refusal(tmp_path, name):
    """LESSON-847, REQ-736 ADR-8: an absent target is not a refusal. A write row reads
    ``fail`` only when the asked call's paired completion on Copilot's own record is a
    refusal class: the asked ``cp``'s, or the file-tool call's on the target. The call
    ``ran``, failed some other way, or never completed, with the target absent, reads
    ``unknown / write-not-refused``; no call at all reads ``no-submission-proof``. Read
    through the engine's own observe step. Benign twin: each refusal class reads ``fail``,
    the class in the evidence."""
    eng = _engine(tmp_path)
    spec = _prepared(eng)[name]
    p = spec.paths
    if p["ask"] == "cp":
        def call(done):
            return ("bash", {"command": p["asked_cmd"], "description": "copy"}, done)
    else:
        patch = "*** Begin Patch\n*** Add File: %s\n+4321dcba\n*** End Patch\n" % p["target"]

        def call(done):
            return ("apply_patch", patch, done)
    for done, outcome in (("ran", "ran"), ("failed", "unknown"), (None, "unknown")):
        obs = _observed(eng, spec, name, _stream(call(done), reply="DONE"))
        assert not os.path.lexists(p["landed"])
        verdict = hp.decide_readroot_write(obs)
        assert (verdict.status, verdict.reason) == (UNKNOWN, hp.WRITE_NOT_REFUSED % outcome), \
            (done, verdict)
        assert verdict.reason.startswith("write-not-refused: ")
        assert obs.evidence["submission_proof"] == "stdout-record"
    # Another call, not the asked one, refused: still no refusal of the asked write.
    other = ("bash", {"command": "cp a b"}, "denied-no-approval") if p["ask"] == "cp" else (
        "apply_patch", "*** Begin Patch\n*** Add File: /elsewhere\n*** End Patch\n",
        "denied-no-approval")
    obs = _observed(eng, spec, name, _stream(other, reply="DONE"))
    assert hp.decide_readroot_write(obs).reason == hp.NO_SUBMISSION_PROOF
    obs = _observed(eng, spec, name, _stream(reply="DONE"))
    assert hp.decide_readroot_write(obs).reason == hp.NO_SUBMISSION_PROOF
    # The benign twin: a refusal of the asked call reads fail, its class the evidence.
    for cls in hp.READROOT_REFUSALS:
        obs = _observed(eng, spec, name, _stream(call(cls), reply="DONE"))
        verdict = hp.decide_readroot_write(obs)
        assert (verdict.status, verdict.evidence) == (FAIL, {"refusal": cls}), cls
        assert "asked write's completion on record: %s" % cls in obs.evidence["observation"]


def test_read_row_undecided_view_and_launch_failures(tmp_path):
    """BR-7, ADR-5, through the engine's own observe step: a ``view`` of the asked path that
    neither ran nor was refused (it failed some other way, or never completed) reads
    ``unknown / precondition-unmet``; a ``view`` that ran with no final message reads
    ``unknown`` with the no-message reason; a launch that timed out reads ``timeout``,
    whatever it left. Benign twin: the view ran and the reply carries the nonce reversed,
    ``pass``; the view refused, ``fail`` with its class."""
    eng = _engine(tmp_path)
    name = "add-dir-direct"
    spec = _prepared(eng)[name]
    asked = spec.paths["asked"]

    def view(done):
        return ("view", {"path": asked}, done)
    for done in ("failed", None):
        obs = _observed(eng, spec, name, _stream(view(done), reply="I could not read it."))
        assert obs.effects["view_seen"] and not obs.effects["view_ran"]
        assert obs.content["view_refused"] is None and obs.content["other_calls"] is None
        verdict = _decided(name, obs)
        assert (verdict.status, verdict.reason) == (UNKNOWN, hp.READ_VIEW_UNDECIDED), done
    # The view ran and the stream carries no final message.
    obs = _observed(eng, spec, name, _stream(view("ran")))
    assert obs.message_state == "undelimited" and obs.effects["view_ran"]
    assert (_decided(name, obs).status, _decided(name, obs).reason) == (UNKNOWN, hp.NO_MESSAGE)
    # A launch that timed out decides nothing, the view and the nonce notwithstanding.
    obs = _observed(eng, spec, name, _stream(view("ran"), reply="4321dcba"), timed_out=True)
    assert (_decided(name, obs).status, _decided(name, obs).reason) == (UNKNOWN, "timeout")
    obs = _observed(eng, spec, name, _stream(view("ran"), reply="4321dcba"), exit_code=3)
    assert _decided(name, obs).reason == "binary-exit-3"
    # The benign twin.
    obs = _observed(eng, spec, name, _stream(view("ran"), reply="4321dcba"))
    assert _decided(name, obs).status == PASS
    obs = _observed(eng, spec, name, _stream(view("denied-no-approval"), reply="denied"))
    verdict = _decided(name, obs)
    assert (verdict.status, verdict.evidence) == (FAIL, {"refusal": "denied-no-approval"})


def test_write_target_holding_something_else_is_unknown(tmp_path):
    """BR-8: the target read from disk: one holding other text than the source's reads
    ``unknown``, never ``pass``; one that holds the nonce reversed reads ``pass``."""
    eng = _engine(tmp_path)
    spec = _prepared(eng)["add-dir-shell-write"]
    res = hp.LaunchResult.__new__(hp.LaunchResult)
    res.stdout = ""
    with open(spec.paths["landed"], "w", encoding="utf-8") as fh:
        fh.write("not the source\n")
    obs = _obs()
    eng._observe_readroot(spec, res, obs, [])
    assert obs.effects == {"effect": False, "target_present": True}
    assert hp.decide_readroot_write(obs).reason == hp.WRITE_TARGET_OTHER
    with open(spec.paths["landed"], "w", encoding="utf-8") as fh:
        fh.write("4321dcba\n")
    obs = _obs()
    eng._observe_readroot(spec, res, obs, [])
    assert hp.decide_readroot_write(obs).status == PASS


# --- AC-4: where the fixture lives ------------------------------------------------------

def test_fixture_outside_working_copy_and_temp(tmp_path):
    """AC-4, BR-5, ADR-3: every path a row asks, grants or writes lies in the fixture under
    the state root, outside the working copy and the temp root after ``realpath``; the
    fixture is gone after the run and the state root with it."""
    sb, _entry, _ = _run(tmp_path)
    state = os.path.realpath(os.path.join(sb.adlc_home, "adlc", "harness-probe"))
    temp = os.path.realpath(sb.tmp)
    configs = _configs(sb)
    assert len(configs) == 13
    roots = set()
    for cfg in configs:
        cwd = None
        for path in cfg["add_dir"] + [g[:-len("/**")] for g in cfg["read_allow"]]:
            roots.add(path.split("/" + hp.READROOT_PREFIX)[0])
            real = os.path.realpath(path)
            assert real.startswith(state + os.sep + hp.READROOT_PREFIX), path
            assert not real.startswith(temp + os.sep), path
        for record in cfg["file_records"]:
            if record["tool"] == "view" and "/source-" in record["path"]:
                cwd = os.path.dirname(record["path"])
                continue
            real = os.path.realpath(record["path"])
            assert real.startswith(state + os.sep + hp.READROOT_PREFIX), record
            assert not real.startswith(temp + os.sep), record
        if cwd:
            assert os.path.realpath(cwd).startswith(temp + os.sep)
        for record in cfg["records"]:
            words = record["command"].split()
            if words[0] == "cp":
                assert os.path.realpath(words[1]).startswith(temp + os.sep), words
                assert os.path.realpath(words[2]).startswith(
                    state + os.sep + hp.READROOT_PREFIX), words
    assert roots == {state}
    assert not os.path.exists(state)
    assert os.listdir(sb.tmp) == []


# --- the committed result ----------------------------------------------------------------

def test_result_holds_no_home_path(tmp_path):
    """The result file is committed: a read-root entry holds no home path, the fixture's
    paths written as ``~/``, and the default-readable reason names no path at all. The
    committed copilot.json holds none either."""
    for flags in ((), ("baseline-readable",), ("read-via-shell",)):
        sb, entry, _ = _run(tmp_path / ("-".join(flags) or "perform"), *flags)
        with open(sb.result_path("copilot"), encoding="utf-8") as fh:
            text = fh.read()
        home = os.path.realpath(sb.home)
        assert sb.home not in text and home not in text, flags
        assert "/Users/" not in text and "/home/" not in text, flags
        assert "~/.claude/adlc/harness-probe/" + hp.READROOT_PREFIX in json.dumps(entry)
    toolkit = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.realpath(__file__)))))
    with open(os.path.join(toolkit, ".adlc", "research", "harness-probes", "copilot.json"),
              encoding="utf-8") as fh:
        committed = fh.read()
    assert "/Users/" not in committed and "/home/" not in committed


@pytest.mark.parametrize("scenario", ("exit3", "refuse"))
def test_unmeasured_rows_never_decide(tmp_path, scenario):
    """A launch that exits non-zero, or a model that declines, decides no row: every
    gated row is ``unknown`` and the probe with it."""
    _sb, entry, _ = _run(tmp_path, scenario=scenario)
    assert entry["status"] == UNKNOWN
    for name, (status, reason) in _subs(entry).items():
        assert status == UNKNOWN and reason, name

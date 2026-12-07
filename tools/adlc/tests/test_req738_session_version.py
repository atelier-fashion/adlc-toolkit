"""REQ-738: the exec engine holds each Codex launch to the version its verdict checked.

End to end on the shipped ``harness/codex.yml`` with the exec fake, whose jsonl profile files a
codex-cli 0.166.0-shaped rollout for each new session and appends to it on a resume
(``fake_harness/exec_harness.py``). A run whose session ran on the version its gate read is
judged exactly as before (the benign path, first), and one whose session ran on another, or
whose record cannot be read, ends ``failed`` and trusts nothing the session did. No test here
launches a real harness.
"""
import calendar
import json
import os
import re
import sys
import threading
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_helpers as eh  # noqa: E402
import session_record as srec  # noqa: E402
import sprint_exec as se  # noqa: E402

REQ = "REQ-901"
SID = "session-REQ-901"
CHECKED = "codex-cli 0.166.0"
FIXTURE = os.path.join(HERE, "fixtures", "exec-output",
                       "codex-exec-rollout.0.166.0.session-meta.derived.jsonl")
#: A relaunch that goes to the merge gate (``test_exec_approve.test_answer``).
TO_THE_GATE = {"status": "awaiting_approval", "claim": "awaiting_approval", "blockers": None,
               "files": {"z.txt": "z\n"}}


def rollouts(box, sid=SID):
    found = []
    for directory, _, names in os.walk(str(box.home / ".codex" / "sessions")):
        found.extend(os.path.join(directory, n) for n in names if n.endswith("-%s.jsonl" % sid))
    return sorted(found)


def first_record(path):
    with open(path, encoding="utf-8") as fh:
        return json.loads(fh.readline())


def rewrite_first(path, **payload):
    """The rollout's first record with ``payload`` merged in, every other line kept."""
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines(True)
    doc = json.loads(lines[0])
    doc["payload"].update(payload)
    lines[0] = json.dumps(doc) + "\n"
    stat = os.stat(path)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("".join(lines))
    os.utime(path, (stat.st_atime, stat.st_mtime))


def without_declaration(box):
    """Drop ``exec.session_record`` from the sandbox toolkit's ``codex.yml``."""
    path = os.path.join(box.toolkit, "harness", "codex.yml")
    text = eh.read_text(path)
    start = text.index("  session_record:\n")
    end = text.index('    reported_as: "codex-cli {version}"\n', start)
    end += len('    reported_as: "codex-cli {version}"\n')
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text[:start] + text[end:])


def reads(box, run):
    return eh.events(box, run, "session_version_read")


def outcome(box):
    rows = box.outcomes(REQ)
    return rows[-1] if rows else {}


# ----------------------------------------------------------------- the benign path (AC-1)
@pytest.mark.parametrize("declared", [True, False])
def test_a_matching_run_reaches_the_gate_and_merges(tmp_path, declared):
    """AC-1, AC-5, BR-7: a session that ran on the version its gate read reaches the merge
    gate as the same run does on an adapter without the declaration, with the same notes, and
    its close-out resume, which appends to the rollout, merges the chore PR as before."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    if not declared:
        without_declaration(box)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval", box.out.getvalue()
    assert run.exec["checkedVersion"] == CHECKED
    assert not [n for n in run.doc.get("notes") or [] if "REQ-738" in n]
    if declared:
        read = run.exec["sessionVersion"]
        assert read["result"] == srec.MATCH and read["version"] == "0.166.0", read
        assert read["checked"] == CHECKED and read["launch"] == 1 and read["reason"] is None
        assert read["record"].startswith("~/.codex/sessions/"), read
        assert read["record"].endswith("-%s.jsonl" % SID)
        assert str(box.home) not in json.dumps(run.exec)
        [line] = reads(box, run)
        assert line["result"] == srec.MATCH and line["sessionId"] == SID
    else:
        assert "sessionVersion" not in run.exec and not reads(box, run)
    box.approve(orch)
    assert run.status == "merged", box.out.getvalue()
    close = run.read_primary_state()["closeOut"]
    assert close["status"] != "failed", close
    log = box.log(run)
    assert [r for r in log if r["kind"] == "chore_pushed"], [r["kind"] for r in log]
    if declared:
        read = run.exec["closeOutSessionVersion"]
        assert read["result"] == srec.MATCH and read["launch"] == "close-out", read
        assert len(reads(box, run)) == 2
    else:
        assert "closeOutSessionVersion" not in run.exec


def test_a_record_written_after_the_exit_is_read(tmp_path, monkeypatch):
    """AC-1: a rollout that appears a second after the harness exits, inside the wait, is
    read and matches. The engine's 2 s bound left about a second of slack for a loaded
    machine, so this test reads with a 15 s one: the read still stops at the first look that
    finds the file, so the bound costs nothing when the file comes in time."""
    check = srec.check
    monkeypatch.setattr(se.srec, "check", lambda *a, **k: check(*a, **dict(k, wait=15.0)))
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.req(REQ, rollout={"skip": True})
    issued = box.home / ("sessions-%s.txt" % REQ)
    done = []

    def late():
        end = time.time() + 60
        while not issued.exists() and time.time() < end:
            time.sleep(0.02)
        time.sleep(1.0)
        day = box.home / ".codex" / "sessions" / time.strftime("%Y/%m/%d")
        day.mkdir(parents=True, exist_ok=True)
        with open(str(FIXTURE), encoding="utf-8") as fh:
            doc = json.loads(fh.readline())
        doc["payload"].update(id=SID, session_id=SID)
        (day / ("rollout-2026-12-06T17-46-32-%s.jsonl" % SID)).write_text(json.dumps(doc) + "\n")
        done.append(time.time())
    writer = threading.Thread(target=late)
    writer.start()
    orch = box.go(shared=True)
    writer.join()
    run = orch.runs[REQ]
    assert done, "the late rollout was never written"
    assert run.exec["sessionVersion"]["result"] == srec.MATCH, run.exec["sessionVersion"]
    assert run.status == "awaiting_approval", box.out.getvalue()


# ------------------------------------------------------------- a moved version (AC-2)
@pytest.mark.parametrize("state", ["at-the-gate", "blocked"])
def test_a_moved_version_fails_the_run(tmp_path, state):
    """AC-2, BR-5: a session whose record names 0.174.0 while ``--version`` read 0.166.0 ends
    the run ``failed``, never at the gate and never ``blocked`` for an answer, with a note
    naming both versions, the launch and the session; trust is revoked and nothing relaunches."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    if state == "blocked":
        box.blocked(REQ, rollout={"version": "0.174.0"})
    else:
        box.req(REQ, rollout={"version": "0.174.0"})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "failed", box.out.getvalue()
    [note] = [n for n in run.doc["notes"] if "REQ-738" in n]
    assert note.startswith(srec.MOVED + ": launch 1, session %s:" % SID), note
    assert "codex-cli 0.174.0" in note and CHECKED in note, note
    assert run.exec["sessionVersion"]["result"] == srec.MOVED
    assert outcome(box).get("terminal") == "failed", outcome(box)
    assert outcome(box).get("blocked_reason") == "other", outcome(box)
    assert eh.events(box, run, "trust_revoked"), "trust was not revoked"
    assert len(box.launches(REQ)) == 1
    assert box.answer_token(REQ) is None
    assert not box.tokens(REQ)[0]


def test_a_straggler_keeps_a_moved_run_blocked_with_the_note(tmp_path, monkeypatch):
    """BR-5: a surviving straggler takes precedence, as on every exit: the run stays
    ``blocked`` for a person to see, and the version note is among its notes."""
    monkeypatch.setattr(se, "stragglers", lambda req, tag=None: [999999])
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.req(REQ, rollout={"version": "0.174.0"})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "blocked", box.out.getvalue()
    assert any(n.startswith(srec.MOVED + ": launch 1, session %s:" % SID)
               for n in run.doc["notes"]), run.doc["notes"]
    assert "stragglers survived" in json.dumps(run.read_primary_state()["blockers"])


@pytest.mark.parametrize("version", ["0.166.0", "0.174.0"])
def test_an_answer_after_a_straggler_is_held_to_the_moved_version(tmp_path, monkeypatch,
                                                                  version):
    """BUG-319, BR-5: a straggler leaves a moved run ``blocked`` with an answer token, but no
    launch may follow the distrusted session. Once the straggler is gone, ``answer`` refuses,
    naming the note and ``abort``; the run stays blocked and its token unspent. A run whose
    version matched (the benign path) is answered and relaunched as before."""
    monkeypatch.setattr(se, "stragglers", lambda req, tag=None: [999999])
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.req(REQ, rollout={"version": version},
            after_answer=dict(TO_THE_GATE, sid="session-two"))
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "blocked", box.out.getvalue()
    token = box.answer_token(REQ)
    assert token is not None
    monkeypatch.setattr(se, "stragglers", lambda req, tag=None: [])
    if version == "0.166.0":
        box.answer(orch, REQ, "go on")
        box.wait(orch)
        assert len(box.launches(REQ)) == 2 and run.status == "awaiting_approval", \
            box.out.getvalue()
        return
    with pytest.raises(se.Refused) as refused:
        box.answer(orch, REQ, "go on")
    assert srec.MOVED in str(refused.value) and "abort" in str(refused.value), refused.value
    assert run.status == "blocked" and len(box.launches(REQ)) == 1
    assert not run.doc.get("answers") and not run.doc.get("answerRefusals")
    assert box.answer_token(REQ) == token
    assert not eh.events(box, run, "answer_accepted")


@pytest.mark.parametrize("version", ["0.166.0", "0.174.0"])
def test_a_rebase_never_carries_a_moved_session_forward(tmp_path, monkeypatch, version):
    """BUG-319, LESSON-930: the post-merge rebase is a consumer of the session's commits too.
    On a moved run it neither rebases nor force-pushes, and says a person must resume it; a
    run whose version matched goes on to the rebase as before."""
    monkeypatch.setattr(se, "stragglers", lambda req, tag=None: [999999])
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.req(REQ, rollout={"version": version})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "blocked", box.out.getvalue()
    calls = []
    monkeypatch.setattr(orch, "_rebase_and_relaunch", lambda r, b: calls.append((r.req, b)))
    orch._rebase_held(run, "REQ-902")
    assert REQ not in orch.rebasing
    if version == "0.166.0":
        assert calls == [(REQ, "REQ-902")]
        return
    assert calls == []
    assert "manual resume needed for %s (%s: launch 1 read %s" % (REQ, REQ, srec.MOVED) \
        in box.out.getvalue(), box.out.getvalue()


@pytest.mark.parametrize("recorded", ["0.167.0", "0.166.0"])
def test_an_unverified_launch_is_held_to_the_version_its_gate_read(tmp_path, recorded):
    """BR-4: a launch admitted under ``--allow-unverified`` is compared with the version that
    gate read, whatever its verdict said: a session on that version goes on, one on the
    adapter's verified version does not."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.write_scenario(version="codex-cli 0.167.0")
    box.req(REQ, rollout={"version": recorded})
    orch = box.go(shared=True, allow_unverified=True)
    run = orch.runs[REQ]
    assert run.exec["checkedVersion"] == "codex-cli 0.167.0"
    read = run.exec["sessionVersion"]
    if recorded == "0.167.0":
        assert read["result"] == srec.MATCH and run.status == "awaiting_approval", read
    else:
        assert read["result"] == srec.MOVED and run.status == "failed", read
        assert "codex-cli 0.166.0" in read["reason"] and "codex-cli 0.167.0" in read["reason"]


# ------------------------------------------- a moved version among the other exits (BR-5, BR-6)
@pytest.mark.parametrize("behaviour", [{"claim": "merged"}, {"push_direct": True}],
                         ids=["claimed-merged", "pushed-direct"])
def test_a_moved_version_fails_a_run_its_exit_checks_flag(tmp_path, behaviour):
    """BR-5: the exit checks and the Rule B violation records still run and are recorded, and
    the run then ends ``failed`` on the moved version, never ``blocked`` on the violation for an
    answer, and never at the gate."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.req(REQ, rollout={"version": "0.174.0"}, **behaviour)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "failed", box.out.getvalue()
    assert se.violations_of(run), "the exit checks' violations were not recorded"
    assert any(n.startswith(srec.MOVED + ": launch 1, session %s:" % SID)
               for n in run.doc["notes"]), run.doc["notes"]
    assert box.answer_token(REQ) is None and len(box.launches(REQ)) == 1


def test_a_gate_error_at_exit_keeps_the_version_note(tmp_path, monkeypatch):
    """BR-5: an exit check that cannot run ends the run ``failed`` as a setup error, as before,
    and the moved version is named among its notes, so nothing reads it as the only cause."""
    def broken(*args, **kw):
        raise se.eg.GateError("the exit check could not read the repository")
    monkeypatch.setattr(se.eg, "exit_checks", broken)
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.req(REQ, rollout={"version": "0.174.0"})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "failed", box.out.getvalue()
    notes = run.doc["notes"]
    assert "the exit check could not read the repository" in notes, notes
    assert any(n.startswith(srec.MOVED + ": launch 1, session %s:" % SID) for n in notes), notes
    assert outcome(box).get("blocked_reason") == "setup-error", outcome(box)


AUTH = "Failed to authenticate: OAuth session expired and could not be refreshed"


@pytest.mark.parametrize("recorded", ["0.166.0", "0.174.0"])
def test_a_turn_the_harness_ends_is_read_like_any_other(tmp_path, recorded):
    """BR-6: a turn Codex ends itself after it started the session carries its
    ``thread.started``, so its record is read. On a match the run is ``blocked`` naming the
    harness's own words, as before (BUG-305), so an answer can take it on; on a moved version
    it ends ``failed``."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.req(REQ, refuse_turn=AUTH, exit=1, rollout={"version": recorded})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    read = run.exec["sessionVersion"]
    if recorded == "0.166.0":
        assert read["result"] == srec.MATCH, read
        assert run.status == "blocked", box.out.getvalue()
        assert AUTH in json.dumps(run.read_primary_state()["blockers"])
        assert box.answer_token(REQ) is not None
        assert not [n for n in run.doc.get("notes") or [] if "REQ-738" in n]
    else:
        assert read["result"] == srec.MOVED, read
        assert run.status == "failed", box.out.getvalue()
        assert box.answer_token(REQ) is None


def test_the_read_compares_with_the_stored_version(tmp_path):
    """BR-4: the comparison reads ``exec.checkedVersion``, never ``--version`` again, so an exit
    a later supervisor reads compares with what the admitting gate read; an absent one matches
    nothing. A run record from before REQ-738 has no ``launchStarted``, and its launch start is
    read from ``launchedAt``, failing closed to now."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval", box.out.getvalue()
    box.write_scenario(version="codex-cli 0.174.0")
    started = run.exec["launchStarted"]
    read = orch._session_version(run, SID, started, "laterRead", 1)
    assert read["result"] == srec.MATCH and run.exec["laterRead"]["checked"] == CHECKED, read
    run.exec["checkedVersion"] = None
    read = orch._session_version(run, SID, started, "laterRead", 1)
    assert read["result"] == srec.UNCONFIRMED and "read no version" in read["reason"], read
    run.exec.pop("launchStarted")
    run.exec["launchedAt"] = "2026-12-06T17:46:32Z"
    assert orch._launch_started(run) == calendar.timegm((2026, 12, 6, 17, 46, 32, 0, 0, 0))
    run.exec["launchedAt"] = "garbled"
    before = time.time()
    assert orch._launch_started(run) >= before


def test_a_read_that_raises_is_unconfirmed(tmp_path, monkeypatch):
    """BR-6: a read that raises is never a match. The note names the exception's type only, so
    nothing the record held reaches it."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch = box.go(shared=True)
    run = orch.runs[REQ]

    def boom(*args, **kw):
        raise RuntimeError("/home/someone/.codex/sessions secret")
    monkeypatch.setattr(se.srec, "check", boom)
    read = orch._session_version(run, SID, run.exec["launchStarted"], "laterRead", 1)
    assert read["result"] == srec.UNCONFIRMED, read
    assert read["reason"] == "the record could not be read: RuntimeError", read
    assert "secret" not in json.dumps(run.exec["laterRead"])


# --------------------------------------------------------- an unread version (AC-3)
@pytest.mark.parametrize("behaviour,reason", [
    ({"no_session": True}, "the launch reported no session id"),
    ({"sid": "a.b"}, "is not one the engine reads a record for"),
    ({"rollout": {"skip": True}}, "no session record for session %s" % SID),
    ({"rollout": {"version": None}}, "has no payload.cli_version"),
    ({"rollout": {"id": "someone-else"}}, "names another session"),
], ids=["no-thread-started", "an-id-outside-the-charset", "no-record", "no-version",
        "another-id"])
def test_an_unread_version_fails_the_run(tmp_path, behaviour, reason):
    """AC-3, BR-6: a launch whose version cannot be read ends ``failed`` with
    ``version-unconfirmed`` and the condition named."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.req(REQ, **behaviour)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "failed", box.out.getvalue()
    notes = [n for n in run.doc["notes"] if "REQ-738" in n]
    assert notes and notes[0].startswith(srec.UNCONFIRMED + ": launch 1"), run.doc["notes"]
    assert reason in notes[0], notes[0]
    assert str(box.home) not in notes[0]
    assert run.exec["sessionVersion"]["result"] == srec.UNCONFIRMED
    assert len(box.launches(REQ)) == 1


# --------------------------------------------------------------- the relaunch (AC-4)
@pytest.mark.parametrize("version", ["0.166.0", "0.174.0"])
def test_a_relaunch_is_read_again(tmp_path, version):
    """AC-4, BR-2: an ``answer``'s relaunch is a new session, read as the first launch was: a
    match goes on to the gate, another version fails the run."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    box.blocked(REQ, after_answer=dict(TO_THE_GATE, sid="session-two",
                                       rollout={"version": version}))
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "blocked" and run.exec["sessionVersion"]["result"] == srec.MATCH
    box.answer(orch, REQ, "go on")
    box.wait(orch)
    read = run.exec["sessionVersion"]
    assert read["launch"] == 2 and run.exec["sessionId"] == "session-two", read
    assert [r["launch"] for r in reads(box, run)] == [1, 2]
    if version == "0.166.0":
        assert read["result"] == srec.MATCH and run.status == "awaiting_approval"
    else:
        assert read["result"] == srec.MOVED and run.status == "failed", box.out.getvalue()
        assert any(n.startswith(srec.MOVED + ": launch 2, session session-two:")
                   for n in run.doc["notes"]), run.doc["notes"]


# -------------------------------------------------------------- the close-out (AC-5)
@pytest.mark.parametrize("what", ["moved", "not-appended", "another-session", "no-session"])
def test_the_close_out_is_held_to_the_session_version(tmp_path, what):
    """AC-5, BR-8: the close-out reads the session's first record, bound with its own start as
    the floor. One that names another version, or that the resume did not append to, fails the
    close-out: the REQ's merge stands, and no chore branch is pushed and no chore PR opened. So
    does a resume whose own output names another session, or none."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    if what == "not-appended":
        box.req(REQ, closeout={"rollout_append": False})
    elif what == "another-session":
        box.req(REQ, closeout={"sid": "session-other"})
    elif what == "no-session":
        box.req(REQ, closeout={"no_session": True})
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval", box.out.getvalue()
    [path] = rollouts(box)
    if what == "moved":
        # The session was created by a version other than the one the close-out's gate reads
        # (an adapter re-verified for a new version while the run waited at the gate).
        rewrite_first(path, cli_version="0.165.0")
    elif what == "not-appended":
        os.utime(path, (time.time() - 30, time.time() - 30))
    before = box.calls("pr_create")
    box.approve(orch)
    assert run.status == "merged", box.out.getvalue()
    close = run.read_primary_state()["closeOut"]
    assert close["status"] == "failed", close
    result = srec.MOVED if what == "moved" else srec.UNCONFIRMED
    assert close["reason"].startswith(result + ": launch close-out, session %s:" % SID), close
    if what == "moved":
        assert "codex-cli 0.165.0" in close["reason"] and CHECKED in close["reason"]
    elif what == "not-appended":
        assert "before the launch started" in close["reason"], close
    elif what == "another-session":
        assert "the resume reported session session-other" in close["reason"], close
    else:
        assert "the resume's output named no session" in close["reason"], close
    assert run.exec["closeOutSessionVersion"]["result"] == result
    log = box.log(run)
    assert not [r for r in log if r["kind"] in ("chore_pushed", "chore_pr_opened")]
    assert box.calls("pr_create") == before
    assert REQ in box.origin_log()


def test_a_close_out_on_a_later_day_finds_the_session(tmp_path):
    """BR-8, ADR-4: a resume appends to the rollout filed under its session's first day, so a
    run approved days after its launch is read in that day's directory and matches."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval", box.out.getvalue()
    [path] = rollouts(box)
    day = time.time() - 3 * 86400
    then = box.home / ".codex" / "sessions" / time.strftime("%Y/%m/%d", time.localtime(day))
    then.mkdir(parents=True, exist_ok=True)
    os.rename(path, str(then / os.path.basename(path)))
    run.exec["launchStarted"] = day
    run.save()
    box.approve(orch)
    assert run.status == "merged", box.out.getvalue()
    read = run.exec["closeOutSessionVersion"]
    assert read["result"] == srec.MATCH, read
    assert read["record"].startswith("~/.codex/sessions/" + time.strftime(
        "%Y/%m/%d", time.localtime(day))), read
    assert [r for r in box.log(run) if r["kind"] == "chore_pushed"]


# ------------------------------------------------------------------ the fixture (AC-7)
def test_the_fakes_record_keys_are_the_fixtures(tmp_path):
    """AC-7, BR-11: the fake's first rollout record reads with the keys the committed
    codex-cli 0.166.0 fixture has, for its type, id and version, and holds no key the fixture
    lacks; the fixture carries no home path and no instruction text."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    spec = box.adapter().session_record
    orch = box.go(shared=True)
    assert orch.runs[REQ].status == "awaiting_approval", box.out.getvalue()
    [path] = rollouts(box)
    fake = first_record(path)
    with open(FIXTURE, encoding="utf-8") as fh:
        text = fh.read()
    fixture = json.loads(text.splitlines()[0])
    assert len(text.splitlines()) == 1
    for key in ("type", spec["id_key"], spec["version_key"]):
        assert srec._at(fixture, key) is not None, key
        assert srec._at(fake, key) is not None, key
    assert fake["type"] == fixture["type"] == spec["record_type"]
    assert set(fake) <= set(fixture) and set(fake["payload"]) <= set(fixture["payload"]), \
        (sorted(fake["payload"]), sorted(fixture["payload"]))
    assert fixture["payload"]["cli_version"] == "0.166.0"
    assert not re.search(r"/Users/|/home/|\\\\Users\\\\", text)
    assert not re.search(r"instruction", text, re.I)


# ------------------------------------------------------------------------- the docs (AC-9)
def test_the_docs_name_the_guard():
    """AC-9, BR-12: both READMEs say what the guard reads, what it refuses under which name,
    that a resume's own version is not recorded, and how to start again; the dogfood finding
    records it as built, and the changelog carries it."""
    toolkit = eh.TOOLKIT

    def text(*parts):
        return eh.read_text(os.path.join(toolkit, *parts))
    readme = text("README.md")
    lo = readme.index("### Codex CLI under `/sprint --exec`")
    codex = readme[lo:readme.index("\n### ", lo + 1)]
    [row] = [line for line in codex.splitlines() if line.startswith("| Session version |")]
    lo = text("tools", "adlc", "README.md").index("**What REQ-738 adds to the engine.**")
    engine = text("tools", "adlc", "README.md")[lo:]
    engine = " ".join(engine[:engine.index("\n## ")].split())
    for doc in (row, engine):
        for word in ("`exec.session_record`",
                     "`version-moved`", "`version-unconfirmed`", "`exec.checkedVersion`",
                     "`exec.sessionVersion`", "`exec.closeOutSessionVersion`",
                     "`session_version_read`", "failed", "^[A-Za-z0-9-]{1,64}$", "1 MiB",
                     "2 s", "--version"):
            assert word in doc, word
        assert re.search(r"resume.{0,40}(own process version|own process ran on another)",
                         doc), doc[:200]
        assert re.search(r"start(ed)? (the run )?again", doc), doc[:200]
    assert "`~/.codex/sessions/YYYY/MM/DD/rollout-*-<id>.jsonl`" in row
    assert "See finding 1" in text(".adlc", "specs", "REQ-655-codex-harness-adapter",
                                   "dogfood.md")
    assert "**Built by REQ-738:**" in text(".adlc", "specs", "REQ-655-codex-harness-adapter",
                                           "dogfood.md")
    assert "That guard is not built here." not in text(
        ".adlc", "specs", "REQ-655-codex-harness-adapter", "dogfood.md")
    assert "(REQ-738)" in text("CHANGELOG.md")

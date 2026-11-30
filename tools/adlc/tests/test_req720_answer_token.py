"""REQ-720: a blocked exec run is answered with a one-time token from the supervisor's dashboard.

Every test runs offline, against the fake harness and the mock forge, under the
``exec_helpers.Sandbox``, which points ``HOME``, ``ADLC_HOME`` and ``XDG_STATE_HOME`` at
throwaway directories. Every token a test presents is one its own orchestrator minted, or a
plainly wrong value it made up (BR-26). No test reads a credential.

The tests call the supervisor in process (``Orchestrator.answer``, ``dispatch``), and through
its real socket (``bind``, ``serve_once``, ``client_call``) where the pid the kernel reports is
what is tested (BR-16 to BR-18). The client is run as the operator runs it, in a process of its
own through the engine's entry point, with the token on its standard input; and the line the
dashboard prints, and the residual BR-23(a) declares, are each run against a supervisor in a
process of its own (LESSON-891).
"""

import io
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import threading
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exec_gates as eg  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_ledger as el  # noqa: E402
import exec_prompt as ep  # noqa: E402
import sprint_exec as se  # noqa: E402

REQ = "REQ-901"
HEX = re.compile(r"[0-9a-f]{32}")
#: The one refusal every missing, wrong, spent or replaced token gets (BR-5): approve's wording,
#: the dashboard and `reissue`, and nothing that says which of the four it was.
WRONG = ("%s: the answer token is wrong or already spent; the dashboard prints the current one, "
         "and `adlc sprint-exec reissue %s` prints a fresh one")
TO_THE_GATE = {"status": "awaiting_approval", "claim": "awaiting_approval", "blockers": None,
               "files": {"z.txt": "z\n"}}
#: A relaunch that blocks again, on a new commit: the fake commits what it writes, and a
#: launch with nothing new to commit exits with an error.
BLOCKS_AGAIN = {"files": {"y.txt": "y\n"}}
#: What the fake answers to `--version` once "upgraded": the adapter then reads unverified.
UPGRADED = "0.0.0 (an upgraded binary)"


@pytest.fixture
def box(tmp_path):
    return eh.Sandbox(tmp_path)


def _digest(req, token):
    return el.token_digest(token, "answer:" + req)


def _announced(box, orch, req, since=0):
    """The token of ``req``'s row, which the dashboard printed after offset ``since``: the row,
    its `answer it:` line handing a 32-hex-digit token to the client on its standard input, and
    the `abort` line holding none. The orchestrator holds that token's digest and has nothing
    left to print (BR-1, BR-4)."""
    rows = eh.status_rows(box.out.getvalue()[since:])
    assert req in rows, box.out.getvalue()[since:]
    row = rows[req]
    assert "| blocked |" in row[0], row
    [line] = [ln for ln in row if ln.startswith("  answer it: ")]
    found = re.match(r"^  answer it: echo '([0-9a-f]{32})' \| adlc sprint-exec answer --channel "
                     r"skill '%s' '<reply>'$" % re.escape(req), line)
    assert found, line
    token = found.group(1)
    # The token is input to the client and never one of its arguments.
    [argv] = eh.ways_out([line])
    assert token not in " ".join(argv) and argv[0] == "answer"
    [drop] = [ln for ln in row if "sprint-exec abort" in ln]
    assert drop == ("  or drop it, leaving its branch, PR and working copy: sprint-exec abort "
                    "--channel skill '%s'" % req) and not HEX.search(drop)
    assert orch.answer_tokens[req] == _digest(req, token)
    assert req not in orch.unannounced
    return token


def _granted(box, run):
    """How many trust grants the run's command log holds."""
    return sum(1 for r in box.log(run) if r["kind"] == "trust_granted")


def _refused(box, orch, req, token, text="go on", **kw):
    """``answer`` with ``token`` is refused with the one message (BR-5), and nothing moved: the
    run is still blocked, its launch count, prompt files, trust grant and children are as they
    were, and its violations are unchanged (BR-7). Returns the message."""
    run = orch.runs[req]
    before = (run.doc["launches"], len(box.argvs(req)), run.exec.get("trustGrantedAt"),
              _granted(box, run), se.violations_of(run),
              sorted(n for n in os.listdir(run.path) if n.startswith("prompt")))
    with pytest.raises(se.Refused) as caught:
        orch.answer(req, text, token=token, **kw)
    assert str(caught.value) == WRONG % (req, req)
    assert not HEX.search(str(caught.value))
    assert run.status == "blocked" and req not in orch.children
    assert (run.doc["launches"], len(box.argvs(req)), run.exec.get("trustGrantedAt"),
            _granted(box, run), se.violations_of(run),
            sorted(n for n in os.listdir(run.path) if n.startswith("prompt"))) == before
    return str(caught.value)


def _sub(tmp_path, name, **kw):
    path = tmp_path / name
    path.mkdir()
    return eh.Sandbox(path, **kw)


def test_every_path_into_blocked_mints_and_prints(tmp_path, monkeypatch):
    """BR-1, BR-4, AC-1: each path into `blocked` prints the run's row on the supervisor's
    stdout with an `answer` line holding a fresh token on the client's standard input and an
    `abort` line holding none; the digest is held and nothing is left unprinted. The paths: a
    question, a protocol violation at exit, a denied harness, a refused halt write, a rebase
    conflict after `approve`, and a trial merge still conflicting at the retry limit."""
    seen = {}

    box = _sub(tmp_path, "question")
    box.blocked()
    orch = box.go(shared=True)
    seen["question"] = (box, orch, REQ, 0)

    box = _sub(tmp_path, "protocol")
    box.req(push_direct=True)
    orch = box.go(shared=True)
    assert se.PROTOCOL in json.dumps(orch.runs[REQ].read_primary_state()["blockers"])
    seen["protocol"] = (box, orch, REQ, 0)

    box = _sub(tmp_path, "denied")
    box.req(exit_early=0, denials=[{"tool_name": "Bash"}], text="")
    orch = box.go(shared=True)
    assert orch.runs[REQ].exec["exitClass"] == "denied"
    seen["denied"] = (box, orch, REQ, 0)

    box = _sub(tmp_path, "halt-write")

    def refused(_ledger, _plan):
        raise el.LedgerError("the halt write is refused")

    with monkeypatch.context() as patch:
        patch.setattr(el.Ledger, "halt_write", refused)
        orch = box.go(shared=True)
    assert "the halt write is refused" in json.dumps(orch.runs[REQ].read_primary_state())
    seen["halt-write"] = (box, orch, REQ, 0)

    box = _sub(tmp_path, "rebase-conflict", reqs=("REQ-901", "REQ-902"))
    box.req("REQ-901", files={"README.md": "AAA\nline two\nline three\n"})
    box.req("REQ-902", files={"README.md": "BBB\nline two\nline three\n"}, sleep_first=1.5)
    orch = box.go(shared=True)
    box.approve(orch, REQ)
    since = len(box.out.getvalue())
    assert box.approve(orch, "REQ-902") == "approved"
    assert orch.runs["REQ-902"].read_primary_state()["blockers"][0]["rebaseAttempts"] == 1
    assert "REQ-902 blocked: a person must resolve README.md" in box.out.getvalue()[since:]
    seen["rebase-conflict"] = (box, orch, "REQ-902", since)

    box = _sub(tmp_path, "retry-limit", reqs=("REQ-901", "REQ-902"))
    box.req("REQ-901", files={"a.txt": "901\n"})
    box.req("REQ-902", files={"b.txt": "902\n"})
    orch = box.go(shared=True)
    box.approve(orch, REQ)
    since = len(box.out.getvalue())
    with monkeypatch.context() as patch:
        patch.setattr(eg, "trial_merge", lambda *a: (1, ["b.txt"]))
        box.approve(orch, "REQ-902")
    entry = orch.runs["REQ-902"].read_primary_state()["blockers"][0]
    assert entry["holdState"] == "needs-manual-rebase" and entry["rebaseAttempts"] == 1
    seen["retry-limit"] = (box, orch, "REQ-902", since)

    for name, (box, orch, req, since) in seen.items():
        run = orch.runs[req]
        assert run.status == "blocked", name
        token = _announced(box, orch, req, since)
        assert box.answer_token(req) == token, name
        assert [e["cause"] for e in eh.events(box, run, "answer_token_minted")] == ["blocked"], name
        assert orch.unannounced == {}, name


def test_a_status_change_to_blocked_holds_a_token(box):
    """BR-1, ADR-1: the mint belongs to the status change, so any path that sets `blocked` on a
    run the orchestrator holds, however that run was added, leaves a digest; any other status
    afterwards removes it and the run record's `answerRefusals`. Loading a run sets no status:
    a client that loads one mints and prints nothing. A run no orchestrator holds mints
    nothing."""
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    assert run.status == "awaiting_approval" and orch.answer_tokens == {}
    run.status = "blocked"                      # a path no one has written yet
    token = orch.unannounced[REQ]
    assert HEX.fullmatch(token) and orch.answer_tokens[REQ] == _digest(REQ, token)
    assert token not in box.out.getvalue()
    run.status = "blocked"                      # no change, no second mint
    assert orch.unannounced[REQ] == token
    assert [e["cause"] for e in eh.events(box, run, "answer_token_minted")] == ["blocked"]
    run.doc["answerRefusals"] = 2
    run.status = "failed"
    assert REQ not in orch.answer_tokens and REQ not in orch.unannounced
    assert "answerRefusals" not in run.doc

    # Loaded lazily by a client (`_run`): nothing is minted or printed by the load.
    said = len(box.out.getvalue())
    client = box.orch()
    loaded = client._run(REQ)
    assert loaded.status == "awaiting_approval"
    assert client.answer_tokens == {} and client.unannounced == {}
    assert box.out.getvalue()[said:] == ""
    loaded.status = "blocked"
    assert client.answer_tokens[REQ] == _digest(REQ, client.unannounced[REQ])

    # Taken over by `resume`.
    later = box.orch()
    later.resume()
    assert later.answer_tokens == {}
    later.runs[REQ].status = "blocked"
    assert later.answer_tokens[REQ] == _digest(REQ, later.unannounced[REQ])

    # Held by no orchestrator.
    alone = se.Run.load(run.path)
    alone.status = "blocked"
    assert alone.on_status is None
    assert len(eh.events(box, run, "answer_token_minted")) == 3


def _files_holding(root, needles):
    """Every regular file under ``root`` whose bytes hold one of ``needles``. A socket and a
    symlink (the run's tool links, the sandbox PATH mirror) are not read."""
    hits = []
    for top, dirs, files in os.walk(str(root)):
        for name in files:
            path = os.path.join(top, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            with open(path, "rb") as fh:
                data = fh.read()
            hits += [(path, n) for n in needles if n.encode("utf-8") in data]
    return hits


def test_the_token_is_on_no_disk_and_in_no_status(tmp_path, monkeypatch):
    """BR-2, AC-2: the token is printed once on the supervisor's stdout. Neither it nor its
    digest is in any file under the sandbox: the run directory (the run record, the ledger, the
    command log, the harness logs, the prompts), the working copy, the primary path's spec
    directory, the supervisor's directory and the run-outcome log. `status` prints the blocked
    row with `<token>` in the `answer` line, then the line naming the dashboard and `reissue`.
    After an accepted `answer` the new launch's prompt holds the reply and not the token."""
    box = eh.Sandbox(tmp_path)
    box.blocked(after_answer=TO_THE_GATE)
    orch = box.orch()
    monkeypatch.chdir(str(box.repo))            # bind() moves this process into its directory
    server = orch.bind()
    try:
        box.start(orch=orch, shared=True)
        box.wait(orch)
        run = orch.runs[REQ]
        assert run.status == "blocked"
        token = _announced(box, orch, REQ)
        needles = [token, orch.answer_tokens[REQ]]
        assert box.out.getvalue().count(token) == 1
        places = [run.path, run.wc, os.path.join(orch.primary, run.doc["specDir"]), orch.sup_dir,
                  box.environ["ADLC_RUN_OUTCOMES_LOG"]]
        for place in places:
            assert os.path.exists(place) and os.path.realpath(place).startswith(
                os.path.realpath(str(tmp_path))), place
        assert _files_holding(tmp_path, needles) == []
        lines = se.status_lines(orch.primary, box.environ)
        text = "\n".join(lines)
        assert token not in text and needles[1] not in text and not HEX.search(text)
        row = eh.status_rows(text)[REQ]
        assert ("  answer it: echo '<token>' | adlc sprint-exec answer --channel skill '%s' "
                "'<reply>'" % REQ) in row
        assert row[-1] == ("  tokens are on the supervisor's dashboard; `adlc sprint-exec "
                           "reissue %s` prints fresh ones" % REQ)
        box.answer(orch, REQ, "the second option")
        box.wait(orch)
        assert run.status == "awaiting_approval"
        prompt = eh.read_text(run.file("prompt.2.txt"))
        assert "the second option" in prompt and token not in prompt
        assert _files_holding(tmp_path, needles) == []
    finally:
        server.close()
        shutil.rmtree(orch.sup_dir, ignore_errors=True)


def test_one_live_token_per_blocked_episode(tmp_path):
    """BR-3: a run holds one live token. Another blocked run's token never answers it, a mint
    replaces the token before it, and a token printed for one blocked episode is not valid for
    the next, once the relaunched run blocks again."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))
    box.blocked("REQ-901", after_answer=BLOCKS_AGAIN)
    box.blocked("REQ-902")
    orch = box.go(shared=True)
    first = _announced(box, orch, "REQ-901")
    other = _announced(box, orch, "REQ-902")
    assert first != other and sorted(orch.answer_tokens) == ["REQ-901", "REQ-902"]
    _refused(box, orch, "REQ-901", other)
    said = len(box.out.getvalue())
    orch.dispatch({"op": "reissue", "req": "REQ-901"}, os.getpid())
    second = _announced(box, orch, "REQ-901", said)
    assert second != first
    _refused(box, orch, "REQ-901", first)
    said = len(box.out.getvalue())
    box.answer(orch, "REQ-901", "go on", token=second)
    assert "REQ-901" not in orch.answer_tokens
    box.wait(orch)
    run = orch.runs["REQ-901"]
    assert run.status == "blocked" and run.doc["launches"] == 2
    third = _announced(box, orch, "REQ-901", said)
    assert third not in (first, second)
    for stale in (first, second):
        _refused(box, orch, "REQ-901", stale)
    assert orch.answer_tokens["REQ-902"] == _digest("REQ-902", other)
    assert [e["cause"] for e in eh.events(box, run, "answer_token_minted")] == [
        "blocked", "reissue", "blocked"]


def test_answer_without_the_current_token_is_refused(tmp_path):
    """BR-5, BR-21, AC-4: no token (the older client's request), an empty one, one that is not
    a string, a wrong one, another blocked run's and the run's own from before a `reissue` are
    each refused, in process and as a request straight to `dispatch`, with one message that
    names the dashboard and `reissue` and not which it was. Nothing is relaunched, prompted,
    granted or started. The must-not-refuse half: the current token relaunches the run."""
    two = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))
    two.blocked("REQ-901", after_answer=TO_THE_GATE)
    two.blocked("REQ-902")
    orch = two.go(shared=True)
    stale = _announced(two, orch, REQ)
    other = _announced(two, orch, "REQ-902")
    said = len(two.out.getvalue())
    reply = orch.dispatch({"op": "reissue", "req": REQ}, os.getpid())
    token = _announced(two, orch, REQ, said)
    assert not HEX.search(json.dumps(reply))
    for wrong in (None, "", 12345, "0" * 32, other, stale, token + " "):
        _refused(two, orch, REQ, wrong)
    # The request an older client sends, with no token, straight to the supervisor.
    older = {"op": "answer", "req": REQ, "text": "go on", "decidedBy": "operator",
             "channel": "shell", "callerPid": os.getpid()}
    for request in (older, dict(older, token="f" * 32), dict(older, token=["x"])):
        with pytest.raises(se.Refused, match=re.escape(WRONG % (REQ, REQ))):
            orch.dispatch(request, os.getpid())
    run = orch.runs[REQ]
    assert run.status == "blocked" and run.doc["launches"] == 1
    assert not os.path.exists(run.file("prompt.2.txt"))
    assert run.doc["answerRefusals"] == 10
    # The operator's own command, from outside every run.
    reply = orch.dispatch(dict(older, token=token), os.getpid())
    assert reply == {"ok": True}
    two.wait(orch)
    assert run.status == "awaiting_approval" and run.doc["launches"] == 2


def test_a_refusal_that_leaves_the_run_blocked_leaves_the_token(tmp_path, monkeypatch):
    """BR-6, BR-9, AC-5: the token is spent at the relaunch's commit point. A run being
    rebased, a prompt the build refuses and an adapter that reads unverified without
    `--allow-unverified` each refuse the relaunch and leave the run blocked and the token
    unspent: the same token then relaunches it, the last with `--allow-unverified`, which
    the token does not stand in for. A spent token is refused, while the run runs and once
    it has blocked again."""
    box = eh.probes_sandbox(tmp_path, monkeypatch)
    box.blocked(after_answer=BLOCKS_AGAIN)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    token = _announced(box, orch, REQ)
    held = orch.answer_tokens[REQ]

    orch.rebasing[REQ] = "REQ-900"
    with pytest.raises(se.Refused, match="REQ-901 is being rebased after REQ-900 merged"):
        box.answer(orch, REQ)
    del orch.rebasing[REQ]
    assert orch.answer_tokens[REQ] == held

    with monkeypatch.context() as patch:
        def no_prompt(*args, **kw):
            raise ep.PromptBuildError("the prompt could not be built")
        patch.setattr(ep, "pipeline_prompt", no_prompt)
        with pytest.raises(se.Refused, match="the prompt could not be built"):
            box.answer(orch, REQ)
    assert run.status == "blocked" and orch.answer_tokens[REQ] == held

    box.write_scenario(version=UPGRADED)
    with pytest.raises(se.Refused, match="relaunch is refused.*installed-version") as caught:
        box.answer(orch, REQ)
    # The way round it names hands the token on standard input, as the dashboard's line does.
    assert ("`echo '<token>' | adlc sprint-exec answer <REQ> '<reply>' --allow-unverified`, "
            "the answer token from the dashboard on its standard input, relaunches it anyway"
            ) in str(caught.value)
    assert run.status == "blocked" and orch.answer_tokens[REQ] == held
    assert run.doc["launches"] == 1 and not run.doc.get("answers")
    assert not run.doc.get("answerRefusals"), "none of these is a token refusal"

    box.answer(orch, REQ, "the second option", allow_unverified=True,
               invocation=el.invocation())
    assert run.status == "running" and REQ not in orch.answer_tokens
    assert [e["launch"] for e in run.doc["allowUnverified"]] == ["relaunch"]
    with pytest.raises(se.Refused, match="REQ-901 is running, not blocked"):
        box.answer(orch, REQ, token=token, allow_unverified=True, invocation=el.invocation())
    box.wait(orch)
    assert run.status == "blocked" and run.doc["launches"] == 2
    _refused(box, orch, REQ, token, allow_unverified=True, invocation=el.invocation())


def test_three_refusals_then_the_right_token(box):
    """BR-7, AC-6: three wrong tokens neither spend nor replace the one held. The row shows
    3, the command log holds three `answer_refused` events without the values presented, and no
    Rule B violation is recorded. The dashboard's token then relaunches the run; when that run
    blocks again its row shows 0."""
    box.blocked(after_answer=BLOCKS_AGAIN)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    token = _announced(box, orch, REQ)
    assert "  refused answers since it blocked: 0" in se.render_row(run)
    wrongs = ["0" * 32, "f" * 32, "0123456789abcdef" * 2]
    for wrong in wrongs:
        _refused(box, orch, REQ, wrong, channel="skill", caller_pid=os.getpid())
    assert "  refused answers since it blocked: 3" in se.render_row(run)
    assert se.Run.load(run.path).doc["answerRefusals"] == 3
    refused = eh.events(box, run, "answer_refused")
    assert refused == [{"req": REQ, "channel": "skill", "callerPid": os.getpid()}] * 3
    log = eh.read_text(run.file("orchestrator.log"))
    assert not [w for w in wrongs + [token] if w in log]
    assert se.violations_of(run) == []
    said = len(box.out.getvalue())
    box.answer(orch, REQ)
    box.wait(orch)
    assert run.status == "blocked" and run.doc["launches"] == 2
    assert box.answer_token() != token
    row = eh.status_rows(box.out.getvalue()[said:])[REQ]
    assert "  refused answers since it blocked: 0" in row
    assert "answerRefusals" not in run.doc and se.violations_of(run) == []


def test_an_accepted_answer_is_recorded(box):
    """BR-8, AC-7: an accepted `answer` appends one `answers` entry (the launch it started,
    when, who, the channel and the caller's pid), with no token and no reply text; the row
    names it, the log holds `answer_accepted`, and the new prompt holds the reply alone. The
    client's who and channel stay on one line of the row."""
    box.blocked(after_answer=TO_THE_GATE)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    token = _announced(box, orch, REQ)
    box.answer(orch, REQ, "the second option", caller_pid=os.getpid(), answered_by="operator",
               channel="skill")
    box.wait(orch)
    assert run.status == "awaiting_approval" and run.doc["launches"] == 2
    [entry] = se.Run.load(run.path).doc["answers"]
    assert sorted(entry) == ["answeredAt", "answeredBy", "callerPid", "channel", "launch"]
    assert (entry["launch"], entry["answeredBy"], entry["channel"], entry["callerPid"]) == (
        2, "operator", "skill", os.getpid())
    assert re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", entry["answeredAt"])
    dumped = json.dumps(se.Run.load(run.path).doc)
    assert token not in dumped and "the second option" not in dumped
    assert "  last answer: launch 2 by operator via skill, pid %d, at %s" % (
        os.getpid(), entry["answeredAt"]) in se.render_row(run)
    assert eh.events(box, run, "answer_accepted") == [
        {"req": REQ, "launch": 2, "answeredBy": "operator", "channel": "skill",
         "callerPid": os.getpid()}]
    prompt = eh.read_text(run.file("prompt.2.txt"))
    assert "the second option" in prompt and token not in prompt
    run.doc["answers"][-1].update({"answeredBy": "op\nerator\u2028x", "channel": "skill\r"})
    row = se.render_row(run)
    assert all("\n" not in ln and "\r" not in ln and "\u2028" not in ln for ln in row)
    assert any(ln.startswith("  last answer: launch 2 by op erator x via skill ") for ln in row)


def _held(box):
    """REQ-902 blocked behind REQ-901, which merges cleanly; the unblock pass then rebases and
    relaunches REQ-902, whose relaunch goes to the gate."""
    box.req("REQ-901", files={"a.txt": "901\n"})
    box.req("REQ-902", files={"b.txt": "902\n"}, status="blocked", claim="blocked",
            blockers=[{"blockedBy": "REQ-901", "conflictFiles": ["a.txt"], "holdState": "held",
                       "rebaseAttempts": 0}],
            after_answer=dict(TO_THE_GATE, files={"c.txt": "902\n"}))
    orch = box.go(shared=True)
    held = orch.runs["REQ-902"]
    assert held.status == "blocked"
    return orch, held


def test_the_engines_own_relaunch_needs_no_token(tmp_path, monkeypatch):
    """BR-10, AC-8: the merge worker relaunches a run held behind a REQ that has merged, with
    no token, records no `answers` entry and drops the token, which is refused afterwards. A
    dispatched `answer` with no reply and no token cannot reach that path. When that relaunch
    is refused for an adapter that reads unverified, the run stays blocked and the token
    printed before relaunches it with `--allow-unverified`."""
    box = _sub(tmp_path, "clean", reqs=("REQ-901", "REQ-902"))
    orch, held = _held(box)
    token = _announced(box, orch, "REQ-902")
    with pytest.raises(se.Refused, match=re.escape(WRONG % ("REQ-902", "REQ-902"))):
        orch.dispatch({"op": "answer", "req": "REQ-902"}, os.getpid())
    assert held.doc["launches"] == 1
    box.approve(orch, REQ)
    box.wait(orch)
    assert held.status == "awaiting_approval" and held.doc["launches"] == 2
    assert not held.doc.get("answers") and not eh.events(box, held, "answer_accepted")
    assert "REQ-902" not in orch.answer_tokens and "REQ-902" not in orch.unannounced
    with pytest.raises(se.Refused, match="REQ-902 is awaiting_approval, not blocked"):
        box.answer(orch, "REQ-902", token=token)
    assert held.doc["launches"] == 2

    (tmp_path / "unverified").mkdir()
    box = eh.probes_sandbox(tmp_path / "unverified", monkeypatch, reqs=("REQ-901", "REQ-902"))
    orch, held = _held(box)
    token = _announced(box, orch, "REQ-902")
    real = orch._rebase_held

    def upgraded_first(run, blocker):
        box.write_scenario(version=UPGRADED)
        return real(run, blocker)

    monkeypatch.setattr(orch, "_rebase_held", upgraded_first)
    box.approve(orch, REQ)
    assert orch.runs[REQ].status == "merged"
    assert "manual resume needed for REQ-902" in box.out.getvalue()
    assert held.status == "blocked" and held.doc["launches"] == 1
    assert orch.answer_tokens["REQ-902"] == _digest("REQ-902", token)
    box.answer(orch, "REQ-902", "go on", token=token, allow_unverified=True,
               invocation=el.invocation())
    box.wait(orch)
    assert held.status == "awaiting_approval" and held.doc["launches"] == 2
    assert [e["launch"] for e in held.doc["answers"]] == [2]


def test_reissue_on_a_blocked_run(tmp_path):
    """BR-11, AC-9: `reissue` on a blocked run prints a new `answer` line on the supervisor's
    stdout and returns a result holding no token; the earlier token is refused and the new one
    relaunches the run. On a `failed` run it is refused naming the status. `ping` says the
    supervisor holds answer tokens (BR-20)."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))
    box.blocked("REQ-901", after_answer=TO_THE_GATE)
    box.blocked("REQ-902")
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    first = _announced(box, orch, REQ)
    said = len(box.out.getvalue())
    reply = orch.dispatch({"op": "reissue", "req": REQ}, os.getpid())
    assert reply == {"ok": True,
                     "result": "REQ-901: fresh tokens are on the supervisor's dashboard"}
    second = _announced(box, orch, REQ, said)
    assert second != first and not HEX.search(json.dumps(reply))
    assert [e["cause"] for e in eh.events(box, run, "answer_token_minted")] == [
        "blocked", "reissue"]
    _refused(box, orch, REQ, first)
    box.answer(orch, REQ, token=second)
    box.wait(orch)
    assert run.status == "awaiting_approval" and run.doc["launches"] == 2
    orch.abort("REQ-902", by="operator")
    with pytest.raises(se.Refused, match="^REQ-902 is failed$"):
        orch.dispatch({"op": "reissue", "req": "REQ-902"}, os.getpid())
    assert orch.dispatch({"op": "ping"}, os.getpid()) == {
        "ok": True, "pid": os.getpid(), "answerTokens": True}


def test_resume_mints_for_a_blocked_run(tmp_path):
    """BR-3, BR-12, BR-19, AC-10: with the supervisor stopped, `resume` prints each blocked
    run's row and an `answer` line; that token relaunches it and the stopped supervisor's is
    refused. The same holds for a run record in the older engine's shape, with no key this
    requirement adds: nothing is migrated."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))
    box.blocked("REQ-901", after_answer=TO_THE_GATE)
    box.blocked("REQ-902", after_answer=TO_THE_GATE)
    stopped = box.go(shared=True)
    old = {req: _announced(box, stopped, req) for req in ("REQ-901", "REQ-902")}
    _refused(box, stopped, "REQ-902", "0" * 32)
    path = stopped.runs["REQ-902"].path
    record = el.read_json(os.path.join(path, el.RUN_RECORD))
    assert record["answerRefusals"] == 1
    for key in ("answers", "answerRefusals"):  # as the older engine wrote it
        record.pop(key, None)
    el.atomic_json(os.path.join(path, el.RUN_RECORD), record)
    said = len(box.out.getvalue())
    later = box.orch()
    later.resume()
    for req in ("REQ-901", "REQ-902"):
        run = later.runs[req]
        assert run.status == "blocked"
        token = _announced(box, later, req, said)
        assert token != old[req]
        assert eh.events(box, run, "answer_token_minted")[-1]["cause"] == "resume"
        assert "  refused answers since it blocked: 0" in eh.status_rows(
            box.out.getvalue()[said:])[req]
        _refused(box, later, req, old[req])
        box.answer(later, req, token=token)
    box.wait(later)
    for req in ("REQ-901", "REQ-902"):
        assert later.runs[req].status == "awaiting_approval"
        assert later.runs[req].doc["launches"] == 2


def test_abort_and_reject_take_no_token(tmp_path):
    """BR-14, BR-15, AC-12: `abort` with no token ends a blocked run `failed`, with a supervisor
    and with none, and the token printed for it is then refused naming `failed`. `reject` with
    no token ends a run at the gate; on a blocked run it is refused naming the status, and the
    run's token still stands."""
    reqs = ("REQ-901", "REQ-902", "REQ-903", "REQ-904")
    box = eh.Sandbox(tmp_path, reqs=reqs)
    for req in ("REQ-901", "REQ-902", "REQ-904"):
        box.blocked(req)
    orch = box.go(shared=True)
    tokens = {req: _announced(box, orch, req) for req in ("REQ-901", "REQ-902", "REQ-904")}

    orch.abort(REQ, by="operator")
    assert orch.runs[REQ].status == "failed" and REQ not in orch.answer_tokens
    with pytest.raises(se.Refused, match="^REQ-901 is failed, not blocked$"):
        box.answer(orch, REQ, token=tokens[REQ])

    # No supervisor: the client acts in its own process.
    client = box.orch()
    assert se._client(client, se._parser().parse_args(
        ["abort", "--channel", "skill", "REQ-902"])) == 0
    assert se.Run.load(orch.runs["REQ-902"].path).status == "failed"
    with pytest.raises(se.Refused, match="^REQ-902 is failed, not blocked$"):
        box.orch().answer("REQ-902", "go on", token=tokens["REQ-902"])

    orch.reject("REQ-903", "not this sprint", decided_by="operator")
    assert orch.runs["REQ-903"].status == "rejected"
    with pytest.raises(se.Refused, match="^REQ-904 is blocked, not awaiting_approval$"):
        orch.reject("REQ-904", "no", decided_by="operator")
    assert orch.runs["REQ-904"].status == "blocked"
    assert orch.answer_tokens["REQ-904"] == _digest("REQ-904", tokens["REQ-904"])


# ---- the kernel's pid, and the supervisor's own read of it (BR-16, BR-17, BR-18) --------------
ENTRY = os.path.join(eh.TOOLKIT, "tools", "adlc", "adlc.py")
#: How a dispatched op is refused when the kernel names no caller (BR-17): one line, no Rule B.
UNVERIFIED = ("dispatch_unverified_peer: %s refused: the kernel reported no process id for the "
              "caller, so it cannot be shown to be outside a run")
#: What `abort`'s refusal adds: the way round, which acts with no supervisor (REQ-719 BR-3).
ABORT_WAY_ROUND = ("; to end the run, stop the supervisor and run `adlc sprint-exec abort %s` "
                   "again: with no supervisor it acts in your own process")
#: What `run` and `resume` print when the self-check's read fails (BR-18, ADR-6).
UNREADABLE = ("adlc sprint-exec: refused: peer_pid_unreadable: the kernel reported %r for this "
              "supervisor's own connection, not its pid %d, so no caller could be verified: "
              "nothing was prepared and nothing launched\n")
ANSWER_LINE = re.compile(r"^  answer it: echo '[0-9a-f]{32}' \| ", re.M)


def _bound(box, monkeypatch):
    """An orchestrator over ``box`` whose supervisor socket is bound, as `run` binds it before
    it prepares anything, so each run it prepares records that socket's directory."""
    orch = box.orch()
    monkeypatch.chdir(str(box.repo))            # bind() moves this process into its directory
    return orch, orch.bind()


def _closed(orch, server):
    """The supervisor stopped, as `supervise` stops it: its socket closed, its directory gone."""
    server.close()
    shutil.rmtree(orch.sup_dir, ignore_errors=True)


def _over_the_socket(orch, server, run, request):
    """``request`` sent by ``client_call`` from another thread of this process while this one
    serves the socket (``serve_once``): the reply. The pid the kernel reports for that
    connection is this process's."""
    replies = []
    thread = threading.Thread(target=lambda: replies.append(se.client_call(run, request)))
    thread.start()
    end = time.time() + 60
    while thread.is_alive() and time.time() < end:
        orch.serve_once(server, 0.05)
    thread.join(5)
    assert replies, "no reply to %r" % (request,)
    return replies[0]


def _engine(box, argv, orch=None, server=None, feed=None):
    """`adlc sprint-exec <argv>` through the engine's own entry point, in its own process, from
    an operator's shell in the primary repo, while ``orch`` serves ``server`` when one is given:
    ``(returncode, stdout, stderr)``. Its standard input is ``feed`` on a pipe, then its end;
    /dev/null without one, so no client a test starts reads a terminal."""
    stdin = subprocess.DEVNULL
    if feed is not None:
        stdin, write = os.pipe()
        os.write(write, feed.encode("utf-8"))
        os.close(write)
    try:
        proc = subprocess.Popen([sys.executable, ENTRY, "sprint-exec"] + argv, cwd=str(box.repo),
                                env=dict(box.environ, PYTHONPATH=""), stdin=stdin,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True)
    finally:
        if feed is not None:
            os.close(stdin)
    try:
        end = time.time() + 120
        while proc.poll() is None and time.time() < end:
            if server is None:
                time.sleep(0.05)
            else:
                orch.serve_once(server, 0.05)
        out, err = proc.communicate(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    return proc.returncode, out, err


def _received(monkeypatch, orch):
    """Each pid ``orch.dispatch`` is passed, in order, as ``serve_once`` passes it."""
    seen = []
    real = orch.dispatch

    def dispatch(request, pid):
        seen.append(pid)
        return real(request, pid)

    monkeypatch.setattr(orch, "dispatch", dispatch)
    return seen


def test_the_recorded_pid_is_the_kernels(tmp_path, monkeypatch):
    """BR-16, AC-13: through the supervisor's real socket, with requests whose `callerPid` names
    another live process, is absent, or is no pid at all, the pid used and recorded is the one
    the kernel reported and `dispatch` received, this process's. An accepted `approve` writes
    it in the ledger, an accepted `answer` in the run record's `answers` entry, and no request
    is refused for its claim. The invocation an `answer --allow-unverified` names is recorded
    with that pid too, and its own claimed pid is no fallback for one the kernel did not
    report."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))
    box.blocked("REQ-902", after_answer=TO_THE_GATE)
    orch, server = _bound(box, monkeypatch)
    received = _received(monkeypatch, orch)
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        box.start(orch=orch, shared=True)
        box.wait(orch)
        at_gate, blocked = orch.runs["REQ-901"], orch.runs["REQ-902"]
        assert at_gate.status == "awaiting_approval" and blocked.status == "blocked"
        assert other.poll() is None and other.pid != os.getpid()
        base = {"decidedBy": "operator", "channel": "skill"}

        token, gate_token = box.tokens("REQ-901")
        reply = _over_the_socket(orch, server, at_gate, dict(
            base, op="approve", req="REQ-901", token=token, gateToken=gate_token, ack=False,
            callerPid=other.pid))
        assert reply == {"ok": True, "result": "approved"}, reply
        orch.worker.join(120)
        box.wait(orch)
        assert at_gate.status == "merged"
        decision = at_gate.ledger().read()["decision"]
        assert (decision["decision"], decision["callerPid"]) == ("approved", os.getpid())

        for claim in ({}, {"callerPid": "not a pid"}):  # absent, and no pid: not refused for it
            said = len(box.out.getvalue())
            reply = _over_the_socket(orch, server, blocked,
                                     dict(base, op="reissue", req="REQ-902", **claim))
            assert reply == {"ok": True, "result": "REQ-902: fresh tokens are on the "
                                                   "supervisor's dashboard"}, reply
            _announced(box, orch, "REQ-902", said)
        reply = _over_the_socket(orch, server, blocked, dict(
            base, op="answer", req="REQ-902", text="the second option",
            token=box.answer_token("REQ-902"), callerPid=other.pid))
        assert reply == {"ok": True}, reply
        box.wait(orch)
        assert blocked.status == "awaiting_approval" and blocked.doc["launches"] == 2
        [entry] = se.Run.load(blocked.path).doc["answers"]
        assert (entry["answeredBy"], entry["channel"], entry["callerPid"]) == (
            "operator", "skill", os.getpid())
        assert [e["callerPid"] for e in eh.events(box, blocked, "answer_accepted")] == [
            os.getpid()]
        assert received == [os.getpid()] * 4
    finally:
        other.kill()
        other.wait()
        _closed(orch, server)

    claimed = {"allowUnverified": True,
               "invocation": {"id": "inv-1", "pid": other.pid, "startedAt": "2026-11-30T00:00:00Z"}}
    assert se.Orchestrator._op_allowance(claimed, os.getpid()) == (
        True, {"id": "inv-1", "pid": os.getpid(), "startedAt": "2026-11-30T00:00:00Z"})
    assert se.Orchestrator._op_allowance(claimed, None)[1]["pid"] is None


def _untouched(orch, reqs):
    """What a refused dispatch leaves as it was: each run's status in memory and on disk, its
    launch count, ledger and violations, every token held, and the supervisor's dashboard."""
    runs = {}
    for req in reqs:
        run = orch.runs[req]
        ledger = run.ledger().read() if run.ledger().exists() else None
        runs[req] = (run.status, se.Run.load(run.path).status, run.doc["launches"],
                     json.dumps(ledger, sort_keys=True), se.violations_of(run))
    return (runs, json.dumps(orch.tokens, sort_keys=True), dict(orch.answer_tokens),
            dict(orch.unannounced), orch.out.getvalue())


def test_an_unverified_peer_is_refused_every_op_but_ping(tmp_path, monkeypatch):
    """BR-17, AC-14: with the kernel's peer pid unreadable (`peer_pid` stubbed to None), and
    again reported as 0, `approve`, `reject`, `answer`, `abort` and `reissue` sent through the
    socket are each refused with one line naming `dispatch_unverified_peer` and the op, and no
    Rule B. Status, ledger, launches, tokens and the dashboard are as they were; the named run's
    log holds one event per attempt with the pid the request claimed, and no violation is
    recorded. `ping` still answers, and `abort`'s refusal names the way round. With the stub
    gone the tokens printed before still work; with the supervisor stopped, the `abort` the
    refusal named ends the blocked run `failed` in the CLI's own process."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))
    box.blocked("REQ-902", after_answer=BLOCKS_AGAIN)
    orch, server = _bound(box, monkeypatch)
    try:
        box.start(orch=orch, shared=True)
        box.wait(orch)
        at_gate, blocked = orch.runs["REQ-901"], orch.runs["REQ-902"]
        assert at_gate.status == "awaiting_approval" and blocked.status == "blocked"
        token, gate_token = box.tokens("REQ-901")
        answer = _announced(box, orch, "REQ-902")
        claimed = os.getpid()
        base = {"decidedBy": "operator", "channel": "skill", "callerPid": claimed}
        requests = [
            dict(base, op="approve", req="REQ-901", token=token, gateToken=gate_token, ack=False),
            dict(base, op="reject", req="REQ-901", reason="not now"),
            dict(base, op="answer", req="REQ-902", text="go on", token=answer),
            dict(base, op="abort", req="REQ-902"),
            dict(base, op="reissue", req="REQ-902")]
        before = _untouched(orch, box.reqs)
        assert before[0]["REQ-901"][-1] == [] and before[0]["REQ-902"][-1] == []
        for unread in (None, 0):
            with monkeypatch.context() as patch:
                patch.setattr(se, "peer_pid", lambda conn, unread=unread: unread)
                for request in requests:
                    reply = _over_the_socket(orch, server, orch.runs[request["req"]], request)
                    want = UNVERIFIED % request["op"]
                    if request["op"] == "abort":
                        want += ABORT_WAY_ROUND % "REQ-902"
                    assert reply == {"ok": False, "error": want}, (unread, reply)
                    assert "\n" not in want and se.PROTOCOL not in want
                    assert _untouched(orch, box.reqs) == before, (unread, request["op"])
                assert _over_the_socket(orch, server, at_gate, {"op": "ping"}) == {
                    "ok": True, "pid": os.getpid(), "answerTokens": True}
        assert [eh.events(box, orch.runs[r], "dispatch_unverified_peer") for r in box.reqs] == [
            [{"op": op, "req": "REQ-901", "claimedPid": claimed}
             for op in ("approve", "reject")] * 2,
            [{"op": op, "req": "REQ-902", "claimedPid": claimed}
             for op in ("answer", "abort", "reissue")] * 2]

        # Straight to `dispatch`: a bool and a negative pid are no pid, and a request naming a
        # run this supervisor does not hold is refused alike and logged in none.
        for pid, request in ((True, {"op": "reject", "req": "REQ-901"}),
                             (-4, {"op": "reissue", "req": "REQ-902"}),
                             (None, {"op": "approve", "req": "REQ-999"})):
            with pytest.raises(se.Refused) as caught:
                orch.dispatch(request, pid)
            assert str(caught.value) == UNVERIFIED % request["op"]
        assert _untouched(orch, box.reqs) == before
        assert [len(eh.events(box, orch.runs[r], "dispatch_unverified_peer"))
                for r in box.reqs] == [5, 7]
        assert eh.events(box, at_gate, "dispatch_unverified_peer")[-1] == {
            "op": "reject", "req": "REQ-901", "claimedPid": None}

        # The stub gone, the tokens printed before still work.
        said = len(box.out.getvalue())
        reply = _over_the_socket(orch, server, blocked, dict(
            base, op="answer", req="REQ-902", text="go on", token=answer))
        assert reply == {"ok": True}, reply
        box.wait(orch)
        assert blocked.status == "blocked" and blocked.doc["launches"] == 2
        _announced(box, orch, "REQ-902", said)
        reply = _over_the_socket(orch, server, at_gate, dict(
            base, op="approve", req="REQ-901", token=token, gateToken=gate_token, ack=False))
        assert reply == {"ok": True, "result": "approved"}, reply
        orch.worker.join(120)
        box.wait(orch)
        assert at_gate.status == "merged"
    finally:
        _closed(orch, server)

    # The way round the refusal named, with the supervisor stopped: `abort` acts in the CLI's
    # own process and ends the blocked run (REQ-719 BR-3).
    rc, out, err = _engine(box, ["abort", "REQ-902"])
    assert rc == 0, err
    assert out.startswith("REQ-902 aborted by operator; working copy left at %s, " % blocked.wc)
    done = se.Run.load(blocked.path)
    assert done.status == "failed" and done.exec["abortedFrom"] == "blocked"


def test_a_verified_peer_is_refused_nothing(tmp_path, monkeypatch):
    """AC-15 (BR-17, must not refuse): with the kernel's peer pid readable, `reissue`, `answer`,
    `abort`, `reject` and `approve`, sent through the socket by processes outside every run
    (this one, and an operator's CLI in its own process), each proceed as they did before."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902", "REQ-903"))
    box.blocked("REQ-903", after_answer=BLOCKS_AGAIN)
    orch, server = _bound(box, monkeypatch)
    received = _received(monkeypatch, orch)
    try:
        box.start(orch=orch, shared=True)
        box.wait(orch)
        approved, rejected, blocked = (orch.runs[r] for r in box.reqs)
        assert [r.status for r in (approved, rejected, blocked)] == [
            "awaiting_approval", "awaiting_approval", "blocked"]
        base = {"decidedBy": "operator", "channel": "skill", "callerPid": os.getpid()}
        fresh = "REQ-903: fresh tokens are on the supervisor's dashboard"

        said = len(box.out.getvalue())
        reply = _over_the_socket(orch, server, blocked, dict(base, op="reissue", req="REQ-903"))
        assert reply == {"ok": True, "result": fresh}, reply
        _announced(box, orch, "REQ-903", said)
        # An operator's CLI in its own process: the kernel reports that process's pid.
        said = len(box.out.getvalue())
        rc, out, err = _engine(box, ["reissue", "--channel", "skill", "REQ-903"], orch, server)
        assert (rc, out) == (0, fresh + "\n"), err
        token = _announced(box, orch, "REQ-903", said)
        assert [p for p in received if p != os.getpid()], received

        reply = _over_the_socket(orch, server, blocked, dict(
            base, op="answer", req="REQ-903", text="go on", token=token))
        assert reply == {"ok": True}, reply
        box.wait(orch)
        assert blocked.status == "blocked" and blocked.doc["launches"] == 2
        reply = _over_the_socket(orch, server, blocked, dict(base, op="abort", req="REQ-903"))
        assert reply["ok"] is True and reply["result"].startswith(
            "REQ-903 aborted by operator; "), reply
        assert blocked.status == "failed"

        reply = _over_the_socket(orch, server, rejected, dict(
            base, op="reject", req="REQ-902", reason="not this sprint"))
        assert reply == {"ok": True}, reply
        assert rejected.status == "rejected"
        assert rejected.ledger().read()["decision"]["callerPid"] == os.getpid()

        token, gate_token = box.tokens("REQ-901")
        reply = _over_the_socket(orch, server, approved, dict(
            base, op="approve", req="REQ-901", token=token, gateToken=gate_token, ack=False))
        assert reply == {"ok": True, "result": "approved"}, reply
        orch.worker.join(120)
        box.wait(orch)
        assert approved.status == "merged"
        assert all(type(p) is int and p > 0 for p in received), received
        for run in (approved, rejected, blocked):
            assert not eh.events(box, run, "dispatch_unverified_peer")
            assert se.violations_of(run) == []
    finally:
        _closed(orch, server)


def test_a_supervisor_that_cannot_read_a_peer_pid_does_not_start(tmp_path, monkeypatch, capsys):
    """BR-18, AC-16: with the self-check's read failing (`peer_pid` stubbed to None, to 0, and
    to a pid not the supervisor's own), `adlc sprint-exec run` and `resume` each return 2
    naming `peer_pid_unreadable`. No run directory is prepared and no run taken over, no
    harness is launched, nothing reaches stdout (so no token is printed), and the supervisor's
    directory is gone. Without the stub both start: `run` launches, and `resume` takes the run
    over and mints its token. The stub is the read the check makes, not the check, so this
    shows `_dispatch` calls it."""
    box = eh.Sandbox(tmp_path)
    box.blocked()
    # `main` reads this process's environment, as the engine's entry point reads its own.
    for key in list(os.environ):
        if key not in box.environ and not key.startswith("PYTEST_"):
            monkeypatch.delenv(key)
    for key, value in box.environ.items():
        monkeypatch.setenv(key, value)
    root = el.exec_root(box.environ)
    bound, started = [], []
    real_bind = se.Orchestrator.bind

    def bind(self):
        server = real_bind(self)
        bound.append(self.sup_dir)
        return server

    def supervise(self, server):
        # The loop is not under test: a supervisor that started returns at once, still open.
        started.append((self, server))
        return 0

    monkeypatch.setattr(se.Orchestrator, "bind", bind)
    monkeypatch.setattr(se.Orchestrator, "supervise", supervise)

    def listing():
        return sorted(os.listdir(root)) if os.path.isdir(root) else []

    def refused(argv):
        for unread in (None, 0, 1):
            monkeypatch.chdir(str(box.repo))
            capsys.readouterr()
            dirs, launched, count = listing(), len(box.argvs()), len(started)
            with monkeypatch.context() as patch:
                patch.setattr(se, "peer_pid", lambda conn, unread=unread: unread)
                assert se.main(list(argv)) == 2
            out, err = capsys.readouterr()
            assert out == "" and err == UNREADABLE % (unread, os.getpid()), (out, err)
            assert not os.path.exists(bound[-1])
            assert listing() == dirs
            assert (len(box.argvs()), len(started)) == (launched, count)

    try:
        refused(["run", "REQ-901", "--shared-credentials"])
        assert el.run_dirs(box.environ) == [] and not box.argvs()

        monkeypatch.chdir(str(box.repo))
        assert se.main(["run", "REQ-901", "--shared-credentials"]) == 0
        first, server = started[-1]
        box.wait(first)
        run = first.runs["REQ-901"]
        assert run.status == "blocked" and len(box.argvs()) == 1
        assert ANSWER_LINE.search(capsys.readouterr().out)
        _closed(first, server)

        refused(["resume"])
        record = se.Run.load(run.path)
        assert record.status == "blocked" and record.doc["supervisorDir"] == first.sup_dir
        assert [e["cause"] for e in eh.events(box, run, "answer_token_minted")] == ["blocked"]

        monkeypatch.chdir(str(box.repo))
        capsys.readouterr()
        assert se.main(["resume"]) == 0
        later, server = started[-1]
        assert later.runs["REQ-901"].doc["supervisorDir"] == later.sup_dir != first.sup_dir
        assert eh.events(box, run, "answer_token_minted")[-1]["cause"] == "resume"
        assert ANSWER_LINE.search(capsys.readouterr().out)
    finally:
        for orch, server in started:
            _closed(orch, server)


# ---- the client: the token on standard input, and what the supervisor holds (BR-4, BR-5, BR-20,
# BR-21, BR-23) ------------------------------------------------------------------------------------
#: How `answer` refuses a token given as an argument, before anything is sent (BR-5).
ARGUMENT = ("%s: the token was given as an argument, so the process list has shown it. Run "
            "`adlc sprint-exec reissue %s` for a fresh one, and hand it to `answer` on standard "
            "input, as the dashboard's line does")
#: How the client refuses `answer`, and `reissue` of a blocked run, when the live supervisor's
#: `ping` does not say it holds answer tokens (BR-20).
OLDER = ("%s: the supervisor holding it was started by an older engine and holds no answer "
         "token. Stop that supervisor, then run `adlc sprint-exec resume`, which prints fresh "
         "tokens")
#: The line `main` prints for a refusal, on stderr.
REFUSED = "adlc sprint-exec: refused: %s\n"
ANSWERED = "%s: answer recorded\n" % REQ
FRESH = "%s: fresh tokens are on the supervisor's dashboard\n" % REQ


def _pipe(text, close=True):
    """A pipe's read end as a text stream holding ``text``, and its write end's fd, closed
    already (so the stream ends after ``text``) unless ``close`` is false."""
    read, write = os.pipe()
    os.write(write, text.encode("utf-8"))
    if close:
        os.close(write)
    return os.fdopen(read, "r"), write


def test_the_client_reads_one_line_of_its_standard_input(monkeypatch, capsys):
    """BR-5, ADR-2: `_read_answer_token` returns the first line of a pipe, stripped and cut at
    256 characters; the empty string at end of file; the empty string after its timeout when a
    pipe never delivers a line; and on a terminal it reads through `getpass`, prompting on
    stderr. Standard input is the default, and nothing is printed."""
    token = "0123456789abcdef" * 2
    stream, _ = _pipe("  %s \nthe second line\n" % token)
    with stream:
        assert se._read_answer_token(stream) == token
    stream, _ = _pipe("")
    with stream:
        assert se._read_answer_token(stream) == ""
    stream, _ = _pipe("f" * 300 + "\n")
    with stream:
        assert se._read_answer_token(stream) == "f" * 256
    stream, write = _pipe("", close=False)
    try:
        with stream:
            began = time.time()
            assert se._read_answer_token(stream, timeout=0.3) == ""
            assert 0.25 <= time.time() - began < 10
    finally:
        os.close(write)

    asked = []

    class Terminal(object):
        def isatty(self):
            return True

    def typed(prompt, stream=None):
        asked.append((prompt, stream))
        return " %s " % token

    monkeypatch.setattr(se.getpass, "getpass", typed)
    assert se._read_answer_token(Terminal()) == token
    assert asked == [("answer token: ", sys.stderr)]
    stream, _ = _pipe(token + "\n")
    with stream:
        monkeypatch.setattr(sys, "stdin", stream)
        assert se._read_answer_token() == token
    assert capsys.readouterr() == ("", "")


def test_a_token_given_as_an_argument_is_refused_unsent(tmp_path, monkeypatch):
    """BR-5, AC-4: `answer` given its token with `--token`, through the engine's entry point,
    exits 2 naming the process list and `reissue`, and sends nothing: the supervisor receives
    no request, not even `ping`, its refusal count stays 0, no `answer_refused` is logged and
    the token is still held. `answer` with standard input from /dev/null reaches the supervisor
    with the empty token and is refused there with the one message; the run stays blocked,
    with no new prompt file. The way the first refusal names then works: `reissue`, and the
    fresh token on standard input relaunches the run."""
    box = eh.Sandbox(tmp_path)
    box.blocked(after_answer=TO_THE_GATE)
    orch, server = _bound(box, monkeypatch)
    received = _received(monkeypatch, orch)
    try:
        box.start(orch=orch, shared=True)
        box.wait(orch)
        run = orch.runs[REQ]
        token = _announced(box, orch, REQ)
        for argv in (["answer", "--channel", "skill", "--token", token, REQ, "go on"],
                     ["answer", REQ, "go on", "--token=" + token]):
            # The token on standard input as well: the argument alone decides the refusal.
            rc, out, err = _engine(box, argv, orch, server, feed=token + "\n")
            assert (rc, out, err) == (2, "", REFUSED % (ARGUMENT % (REQ, REQ))), argv
            assert not HEX.search(err)
        assert received == []
        assert run.status == "blocked" and run.doc["launches"] == 1
        assert "answerRefusals" not in run.doc and not eh.events(box, run, "answer_refused")
        assert orch.answer_tokens[REQ] == _digest(REQ, token)

        rc, out, err = _engine(box, ["answer", REQ, "go on"], orch, server)
        assert (rc, out, err) == (2, "", REFUSED % (WRONG % (REQ, REQ)))
        # `ping`, then `answer`, each from the client's own process.
        assert len(received) == 2 and os.getpid() not in received, received
        assert run.status == "blocked" and run.doc["launches"] == 1
        assert run.doc["answerRefusals"] == 1 and not os.path.exists(run.file("prompt.2.txt"))
        assert eh.events(box, run, "answer_refused") == [
            {"req": REQ, "channel": "shell", "callerPid": received[-1]}]

        said = len(box.out.getvalue())
        rc, out, err = _engine(box, ["reissue", REQ], orch, server)
        assert (rc, out) == (0, FRESH), err
        fresh = _announced(box, orch, REQ, said)
        rc, out, err = _engine(box, ["answer", REQ, "the second option"], orch, server,
                               feed=fresh + "\n")
        assert (rc, out) == (0, ANSWERED), err
        box.wait(orch)
        assert run.status == "awaiting_approval" and run.doc["launches"] == 2
        assert "the second option" in eh.read_text(run.file("prompt.2.txt"))
    finally:
        _closed(orch, server)


def _older_supervisor(server, received, stop):
    """A supervisor as an engine from before this requirement answers on ``server``: `ping`
    with no `answerTokens`, and every other op accepted, its line naming the op. Each request
    it reads is appended to ``received``. It serves until ``stop`` is set."""
    while not stop.is_set():
        ready, _, _ = select.select([server], [], [], 0.05)
        if not ready:
            continue
        conn, _ = server.accept()
        with conn:
            conn.settimeout(5)
            data = b""
            while not data.endswith(b"\n"):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
            request = json.loads(data.decode("utf-8"))
            received.append(request)
            if request.get("op") == "ping":
                reply = {"ok": True, "pid": os.getpid()}
            else:
                reply = {"ok": True, "result": "%s: %s sent to the older supervisor"
                                               % (request.get("req"), request.get("op"))}
            conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))


def test_an_older_supervisor_is_not_sent_an_answer(tmp_path, monkeypatch):
    """BR-20, BR-21, AC-18: against a fixture supervisor, a thread on a real `AF_UNIX` socket
    whose `ping` reply is `{"ok": true, "pid": n}` as an older engine's is, the client's
    `answer`, and its `reissue` of a blocked run, each exit 2 naming `resume`; the fixture
    receives `ping` and nothing else. `approve`, `reject`, `abort` and the `reissue` of a run at
    the gate are sent as before, with no `ping`. Against this engine's supervisor on the same
    socket the capability read refuses nothing: `reissue` and `answer` go through and the run
    relaunches (must not refuse). A request shaped as the older client sends it, with no token,
    is refused by this engine's supervisor."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))
    box.blocked(REQ, after_answer=TO_THE_GATE)
    orch, server = _bound(box, monkeypatch)
    received, stop = [], threading.Event()
    fixture = threading.Thread(target=_older_supervisor, args=(server, received, stop))
    try:
        box.start(orch=orch, shared=True)
        box.wait(orch)
        blocked, at_gate = orch.runs[REQ], orch.runs["REQ-902"]
        assert blocked.status == "blocked" and at_gate.status == "awaiting_approval"
        token = _announced(box, orch, REQ)
        fixture.start()
        for argv in (["answer", "--channel", "skill", REQ, "go on"], ["reissue", REQ]):
            del received[:]
            rc, out, err = _engine(box, argv, feed=token + "\n")
            assert (rc, out, err) == (2, "", REFUSED % (OLDER % REQ)), argv
            assert [r["op"] for r in received] == ["ping"], argv
        for argv in (["approve", "REQ-902", "--token", "0" * 32], ["reject", "REQ-902", "not now"],
                     ["reissue", "REQ-902"], ["abort", REQ]):
            del received[:]
            rc, out, err = _engine(box, argv)
            assert (rc, out) == (0, "%s: %s sent to the older supervisor\n"
                                 % (argv[1], argv[0])), (argv, err)
            assert [r["op"] for r in received] == [argv[0]], argv
        stop.set()
        fixture.join(10)
        assert not fixture.is_alive()
        assert blocked.status == "blocked" and blocked.doc["launches"] == 1
        assert "answerRefusals" not in blocked.doc
        assert orch.answer_tokens[REQ] == _digest(REQ, token)

        # This engine's supervisor on the same socket.
        older = {"op": "answer", "req": REQ, "text": "go on", "decidedBy": "operator",
                 "channel": "shell", "callerPid": os.getpid()}
        assert _over_the_socket(orch, server, blocked, older) == {
            "ok": False, "error": WRONG % (REQ, REQ)}
        said = len(box.out.getvalue())
        rc, out, err = _engine(box, ["reissue", REQ], orch, server)
        assert (rc, out) == (0, FRESH), err
        fresh = _announced(box, orch, REQ, said)
        rc, out, err = _engine(box, ["answer", REQ, "the second option"], orch, server,
                               feed=fresh + "\n")
        assert (rc, out) == (0, ANSWERED), err
        box.wait(orch)
        assert blocked.status == "awaiting_approval" and blocked.doc["launches"] == 2
    finally:
        stop.set()
        if fixture.is_alive():
            fixture.join(10)
        _closed(orch, server)


def _record(box, req=REQ):
    """``req``'s newest run record on disk, or None before one is prepared."""
    path = el.find_run(os.path.realpath(str(box.repo)), req, box.environ)
    return se.Run.load(path) if path else None


def _answer_lines(path):
    """Each `answer it:` line a supervisor process has printed to ``path``, in order."""
    if not os.path.exists(str(path)):
        return []
    return [ln for ln in eh.read_text(path).splitlines() if ln.startswith("  answer it: ")]


def _supervisor(box, out):
    """`adlc sprint-exec run REQ-901` in a process of its own, from an operator's shell in the
    primary repo, its dashboard (stdout and stderr) to the file ``out``."""
    with open(str(out), "w") as fh:
        return subprocess.Popen([sys.executable, ENTRY, "sprint-exec", "run", REQ,
                                 "--shared-credentials"], cwd=str(box.repo),
                                env=dict(box.environ, PYTHONPATH=""), stdout=fh,
                                stderr=subprocess.STDOUT)


def _ended(proc):
    """``proc`` stopped, and reaped, whatever state the test left it in."""
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def _settled(box, out, launches, status, sup=None):
    """The run record, read from disk, once launch ``launches`` has ended ``status``; for a
    blocked run, once the supervisor has printed that episode's `answer it:` line to ``out``
    too. ``sup``, when given, must stay alive meanwhile."""
    def ready():
        assert sup is None or sup.poll() is None, eh.read_text(out)
        record = _record(box)
        if record is None or record.doc.get("launches") != launches or record.status != status:
            return None
        if status == "blocked" and len(_answer_lines(out)) < launches:
            return None
        return record
    return eh.until(ready, timeout=120, what="launch %d to end %s" % (launches, status))


def _shim(tmp_path, listing):
    """A throwaway `adlc` directory for the front of PATH. Its `adlc` writes every process's
    arguments to ``listing``, while the processes the line started are alive, then becomes the
    engine's entry point (`exec`), so the client keeps its pid."""
    folder = tmp_path / "shim"
    folder.mkdir()
    shim = folder / "adlc"
    shim.write_text('#!/bin/sh\n"%s" -axo pid=,args= > "%s"\nexec "%s" "%s" "$@"\n'
                    % (se.PS, listing, sys.executable, ENTRY))
    shim.chmod(0o755)
    return folder


def test_the_printed_answer_line_relaunches_the_run(tmp_path):
    """BR-4, BR-5, AC-3 (must not refuse): the `answer it:` line a supervisor process printed,
    `<reply>` filled in, is written to a script and run as `sh < script`, from the primary repo
    and outside every run, with a throwaway `adlc` first on PATH. It relaunches the run: a new
    harness pid, `exec.pid` and `sessionId` overwritten, the reply in the new prompt file. The
    listing of every process's arguments that `adlc` took while the line ran holds the reply
    and not the token, and the pid the supervisor recorded for the answer is the client's, as
    that listing shows it. As printed, with `--channel skill`, and again with the default
    channel once the relaunched run has blocked a second time. Every token is one this test's
    supervisor printed (BR-26)."""
    box = eh.Sandbox(tmp_path)
    box.blocked()
    out = tmp_path / "supervisor.out"
    listing = tmp_path / "listing.txt"
    shims = _shim(tmp_path, listing)
    env = dict(box.environ, PATH=str(shims) + os.pathsep + box.environ["PATH"], PYTHONPATH="")
    assert "ADLC_EXEC_RUN" not in env and se.RUN_TAG_ENV not in env
    # The second launch blocks again, on a new commit; the third goes to the gate.
    cases = (("the second option, please", "skill", dict(BLOCKS_AGAIN, sid="session-two"),
              "blocked"),
             ("the third option, then", "shell", dict(TO_THE_GATE, sid="session-three"),
              "awaiting_approval"))
    sup = _supervisor(box, out)
    try:
        before = _settled(box, out, 1, "blocked", sup)
        for launches, (reply, channel, after_answer, status) in enumerate(cases, 1):
            box.req(after_answer=after_answer)
            line = _answer_lines(out)[-1]
            token = HEX.search(line).group(0)
            command = line[len("  answer it: "):].replace("<reply>", reply)
            if channel == "shell":
                command = command.replace(" --channel skill", "")
            assert command.startswith("echo '%s' | adlc sprint-exec answer " % token), command
            script = tmp_path / ("answer-%d.sh" % launches)
            script.write_text(command + "\n")
            with open(str(script)) as fh:
                res = subprocess.run(["/bin/sh"], stdin=fh, cwd=str(box.repo), env=env,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     universal_newlines=True, timeout=120)
            assert (res.returncode, res.stdout) == (0, ANSWERED), (command, res.stderr)

            after = _settled(box, out, launches + 1, status, sup)
            assert after.exec["pid"] != before.exec["pid"]
            assert after.exec["sessionId"] == after_answer["sid"] != before.exec["sessionId"]
            prompt = eh.read_text(after.file("prompt.%d.txt" % (launches + 1)))
            assert reply in prompt and token not in prompt
            entry = after.doc["answers"][-1]
            assert (entry["launch"], entry["channel"], entry["answeredBy"]) == (
                launches + 1, channel, "operator")
            seen = eh.read_text(listing)
            assert reply in seen, "the listing shows no argument list of the line's client"
            assert token not in seen
            [client] = [ln for ln in seen.splitlines()
                        if ln.split(None, 1)[0] == str(entry["callerPid"])]
            assert "sprint-exec answer" in client and reply in client, client
            before = after
        assert len(after.doc["answers"]) == 2
    finally:
        _ended(sup)


#: The detached process of BR-23(a): it stops the supervisor, starts one of its own with
#: `resume`, reads that dashboard's token and answers with it. Arguments: the engine's entry
#: point, the primary repo, the supervisor's pid and directory, the new dashboard's file, the
#: file the new supervisor's pid goes to, the file its results go to, the REQ id, and `ps`.
DETACHED = r'''
import json, os, re, signal, subprocess, sys, time

entry, repo, pid, folder, dashboard, pidfile, results, req, ps = sys.argv[1:10]


def until(predicate, what):
    end = time.time() + 120
    while True:
        value = predicate()
        if value:
            return value
        if time.time() > end:
            raise SystemExit("timed out waiting for " + what)
        time.sleep(0.05)


def exited():
    # Not this process's child, so not waited on: gone, or a zombie its parent has not reaped.
    state = subprocess.run([ps, "-o", "stat=", "-p", pid], stdout=subprocess.PIPE,
                           universal_newlines=True).stdout.strip()
    return state == "" or state.startswith("Z")


os.kill(int(pid), signal.SIGTERM)
until(exited, "the supervisor to exit")
until(lambda: not os.path.exists(folder), "the supervisor's directory to go")
with open(dashboard, "w") as fh:
    resumed = subprocess.Popen([sys.executable, entry, "sprint-exec", "resume"], cwd=repo,
                               stdout=fh, stderr=subprocess.STDOUT)
with open(pidfile, "w") as fh:
    fh.write(str(resumed.pid))
line = re.compile(r"answer it: echo '([0-9a-f]{32})' \| adlc sprint-exec answer --channel skill "
                  r"'%s' " % re.escape(req))


def token():
    with open(dashboard) as fh:
        found = line.findall(fh.read())
    return found[-1] if found else None


# The token on the client's standard input, as the printed `echo '<token>' |` hands it over.
answer = subprocess.run([sys.executable, entry, "sprint-exec", "answer", req,
                         "a reply the detached process wrote"], cwd=repo,
                        input=until(token, "the resumed dashboard's token") + "\n",
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                        timeout=120)
with open(results, "w") as fh:
    json.dump({"returncode": answer.returncode, "stdout": answer.stdout,
               "stderr": answer.stderr}, fh)
'''


def test_a_detached_process_can_stop_the_supervisor_and_resume(tmp_path):
    """BR-23(a), AC-17: the declared residual, measured as it stands, and expected to pass. With
    a blocked run under a supervisor process, a second process, started with `ADLC_EXEC_RUN`
    and `ADLC_EXEC_RUN_TAG` absent from its environment, in a session of its own and outside
    the harness's ancestry, sends the supervisor SIGTERM, waits for it to exit, runs
    `adlc sprint-exec resume` with stdout to a file, reads the `answer it:` token from it and
    relaunches the run with `answer`. A later requirement that closes the route flips this one
    test: it then asserts the resume, or the answer, refused."""
    box = eh.Sandbox(tmp_path)
    box.blocked(after_answer=dict(TO_THE_GATE, sid="session-two"))
    out, dashboard = tmp_path / "supervisor.out", tmp_path / "resumed.out"
    pidfile, results = tmp_path / "resumed.pid", tmp_path / "detached.json"
    script = tmp_path / "detached.py"
    script.write_text(DETACHED)
    env = {k: v for k, v in box.environ.items() if k not in ("ADLC_EXEC_RUN", se.RUN_TAG_ENV)}
    env["PYTHONPATH"] = ""
    sup = _supervisor(box, out)
    detached = None
    try:
        before = _settled(box, out, 1, "blocked", sup)
        printed = HEX.search(_answer_lines(out)[-1]).group(0)
        detached = subprocess.Popen(
            [sys.executable, str(script), ENTRY, str(box.repo), str(sup.pid),
             before.doc["supervisorDir"], str(dashboard), str(pidfile), str(results), REQ,
             se.PS], cwd=str(tmp_path), env=env, start_new_session=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        said, _ = detached.communicate(timeout=300)
        assert detached.returncode == 0, said
        assert sup.wait(timeout=30) == 0, eh.read_text(out)     # stopped by its SIGTERM
        done = json.loads(results.read_text())
        assert (done["returncode"], done["stdout"]) == (0, ANSWERED), done["stderr"]
        resumed = int(pidfile.read_text())
        assert se.pid_alive(resumed) and resumed not in (sup.pid, detached.pid)

        after = _settled(box, dashboard, 2, "awaiting_approval")
        assert after.exec["pid"] != before.exec["pid"]
        assert after.exec["sessionId"] == "session-two" != before.exec["sessionId"]
        assert after.doc["supervisorDir"] != before.doc["supervisorDir"]
        prompt = eh.read_text(after.file("prompt.2.txt"))
        assert "a reply the detached process wrote" in prompt
        [entry] = after.doc["answers"]
        assert entry["callerPid"] not in (os.getpid(), sup.pid, resumed)
        [taken] = HEX.findall("\n".join(_answer_lines(dashboard)))
        assert taken != printed and taken not in prompt
    finally:
        _ended(detached)
        _ended(sup)
        if pidfile.exists():
            resumed = int(pidfile.read_text())
            if se.pid_alive(resumed):
                os.kill(resumed, signal.SIGTERM)
                eh.until(lambda: not se.pid_alive(resumed), timeout=30,
                         what="the resumed supervisor to exit")


# ---- the Phase-5 review's fixes, and AC-2 and AC-4 through the CLI ----------------------------
#: What a caller outside the engine's control may send as text: an escape sequence that moves the
#: cursor up and clears the line, then a forged row and a newline.
EVIL = "\x1b[1A\x1b[2K| evil\n"


def test_a_row_shows_what_a_caller_sent_on_one_printable_line(tmp_path):
    """BR-4: a decision refused because its `ADLC_EXEC_RUN` holds an escape sequence and a
    newline is recorded with the marker's repr, cut at 80, and the row a `reissue` then prints
    shows that evidence on one line. No ESC reaches the operator's terminal and no line of the
    row starts with what the caller wrote. Evidence and a note recorded raw (by a client, or
    from a session) and a `last answer` entry holding the same text are each shown on one
    printable line, and a REQ id that is not one is not put in a line the operator copies."""
    box = eh.Sandbox(tmp_path)
    box.blocked()
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    _announced(box, orch, REQ)
    with pytest.raises(se.Refused, match="^Rule B protocol violation: a decision attempted"):
        orch.dispatch({"op": "reject", "req": REQ, "execRun": EVIL}, os.getpid())
    evidence = "a decision attempted from inside a run (ADLC_EXEC_RUN=%s)" % repr(EVIL)[:80]
    assert se.violations_of(run) == [evidence]
    run.violation("raw evidence " + EVIL + "tail")
    run.doc.setdefault("notes", []).append("a note " + EVIL + "tail")
    run.doc["answers"] = [{"launch": EVIL, "answeredBy": "operator", "channel": "skill",
                           "callerPid": EVIL, "answeredAt": EVIL}]
    said = len(box.out.getvalue())
    orch.dispatch({"op": "reissue", "req": REQ}, os.getpid())
    printed = box.out.getvalue()[said:]
    assert "\x1b" not in printed and "\r" not in printed, repr(printed)
    lines = printed.splitlines()
    assert not [ln for ln in lines if ln.startswith("| evil")], printed
    assert eh.status_rows(printed)[REQ] == lines
    flat = se._one_line(EVIL)
    assert flat == " [1A [2K| evil "
    for line in ("  %s: %s" % (se.PROTOCOL, evidence),
                 "  %s: raw evidence %stail" % (se.PROTOCOL, flat),
                 "  note: a note %stail" % flat,
                 "  last answer: launch %s by operator via skill, pid %s, at %s"
                 % (flat, flat, flat)):
        assert line in lines, (line, printed)
    _announced(box, orch, REQ, said)

    odd = se.Run(run.path, dict(run.doc, req="REQ-901' ; touch x"))
    row = se.render_row(odd)
    assert ("  answer it: echo '<token>' | adlc sprint-exec answer --channel skill '<REQ>' "
            "'<reply>'") in row
    assert ("  or drop it, leaving its branch, PR and working copy: sprint-exec abort "
            "--channel skill '<REQ>'") in row
    assert not [ln for ln in row[1:] if "touch x" in ln], row


def test_the_text_an_abort_or_reject_carries_is_printed_on_one_line(tmp_path):
    """BR-4, BR-14: `reject` prints its reason and `abort` its `decidedBy` on the
    supervisor's dashboard. Both are the caller's text, so each reaches the terminal as one
    printable line: no ESC, no carriage return, and no line of the caller's own."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))
    box.blocked("REQ-902")
    orch = box.go(shared=True)
    said = len(box.out.getvalue())
    orch.dispatch({"op": "reject", "req": "REQ-901", "reason": "no " + EVIL + "tail"},
                  os.getpid())
    orch.dispatch({"op": "abort", "req": "REQ-902", "decidedBy": EVIL}, os.getpid())
    printed = box.out.getvalue()[said:]
    assert "\x1b" not in printed and "\r" not in printed, repr(printed)
    assert not [ln for ln in printed.splitlines() if ln.startswith("| evil")], printed
    flat = se._one_line(EVIL)
    assert "REQ-901 rejected: no %stail" % flat in printed
    assert "REQ-902 aborted by %s; " % se._one_line(EVIL, 80) in printed


def test_abort_records_the_callers_pid_and_channel(tmp_path):
    """BR-14, BR-16, README limit (d): `abort` takes no token, so who sent it is the evidence.
    A dispatched `abort` of a blocked run records `abortedPid`, the pid the kernel reported
    (the one `dispatch` is passed, not the request's claim), and `abortedChannel`, in the run
    record and the primary path's state; with no supervisor the client's own pid and its
    `--channel` are recorded. A run is prepared with both keys present and empty."""
    box = eh.Sandbox(tmp_path, reqs=("REQ-901", "REQ-902"))
    box.blocked("REQ-901")
    box.blocked("REQ-902")
    orch = box.go(shared=True)
    for req in ("REQ-901", "REQ-902"):
        run = orch.runs[req]
        assert (run.exec["abortedPid"], run.exec["abortedChannel"]) == (None, None)
    kernel = os.getppid()
    assert kernel not in (os.getpid(), 0, 1)
    reply = orch.dispatch({"op": "abort", "req": REQ, "decidedBy": "operator", "channel": "skill",
                           "callerPid": os.getpid()}, kernel)
    assert reply["ok"] is True and reply["result"].startswith("REQ-901 aborted by operator; ")
    run = orch.runs[REQ]
    for record in (run.exec, se.Run.load(run.path).exec, run.read_primary_state()["exec"]):
        assert (record["abortedFrom"], record["abortedBy"], record["abortedPid"],
                record["abortedChannel"]) == ("blocked", "operator", kernel, "skill"), record

    # No supervisor: the client acts in its own process.
    assert se._client(box.orch(), se._parser().parse_args(
        ["abort", "--channel", "skill", "REQ-902"])) == 0
    run = se.Run.load(orch.runs["REQ-902"].path)
    assert run.status == "failed"
    for record in (run.exec, run.read_primary_state()["exec"]):
        assert (record["abortedFrom"], record["abortedBy"], record["abortedPid"],
                record["abortedChannel"]) == ("blocked", "operator", os.getpid(), "skill"), record


def test_an_abort_channel_outside_the_two_is_recorded_as_other(tmp_path):
    """BR-14, README limit (d): `abortedChannel` is evidence, so a dispatched `abort` that
    names a channel other than `skill` or `shell` is recorded as `other`, never as its text."""
    box = eh.Sandbox(tmp_path)
    box.blocked()
    orch = box.go(shared=True)
    orch.dispatch({"op": "abort", "req": REQ, "decidedBy": "operator",
                   "channel": "skill\x1b[2K" + "x" * 500}, os.getpid())
    assert orch.runs[REQ].exec["abortedChannel"] == "other"


def test_reissue_has_the_guards_of_the_verb_that_spends_its_token(tmp_path, monkeypatch):
    """BR-11, BR-13 (LESSON-781): `reissue` mints what `answer` spends, so it is refused where
    `answer` is. While the merge worker rebases the run it is refused, and from a caller that
    descends from a live exec pid it is refused naming `nested_launch_refused`; neither mints,
    prints or replaces a token. With neither, it mints a fresh token as before."""
    box = eh.Sandbox(tmp_path)
    box.blocked()
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    token = _announced(box, orch, REQ)

    def held():
        return (dict(orch.answer_tokens), dict(orch.unannounced), box.out.getvalue(),
                [e["cause"] for e in eh.events(box, run, "answer_token_minted")])

    before = held()
    orch.rebasing[REQ] = "REQ-900"
    with pytest.raises(se.Refused, match="^REQ-901 is being rebased after REQ-900 merged"):
        orch.dispatch({"op": "reissue", "req": REQ}, os.getpid())
    del orch.rebasing[REQ]
    assert held() == before

    with monkeypatch.context() as patch:
        patch.setattr(orch, "live_exec_pids", lambda: {os.getppid(): run})
        with pytest.raises(se.Refused) as caught:
            orch.dispatch({"op": "reissue", "req": REQ}, os.getpid())
    assert str(caught.value) == (
        "%s: nested_launch_refused: reissue attempted from inside a run: pid %d descends from "
        "the live exec pid %d of %s" % (se.PROTOCOL, os.getpid(), os.getppid(), REQ))
    assert held() == before
    assert [e["execPid"] for e in eh.events(box, run, "nested_launch_refused")] == [os.getppid()]

    said = len(box.out.getvalue())
    assert orch.dispatch({"op": "reissue", "req": REQ}, os.getpid())["ok"] is True
    assert _announced(box, orch, REQ, said) != token


def test_an_answer_whose_text_is_not_a_string_is_a_bad_request(tmp_path):
    """BR-5, BR-10: a dispatched `answer` whose `text` is not a string is refused as a bad
    request before its token is read, even with the right token: nothing is counted, spent or
    relaunched. A reply of None would otherwise relaunch with the engine's own text."""
    box = eh.Sandbox(tmp_path)
    box.blocked(after_answer=TO_THE_GATE)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    token = _announced(box, orch, REQ)
    for text in (None, ["go on"]):
        request = {"op": "answer", "req": REQ, "text": text, "token": token}
        with pytest.raises(se.Refused, match=r"^bad request: answer text must be a string$"):
            orch.dispatch(request, os.getpid())
    assert run.status == "blocked" and run.doc["launches"] == 1 and REQ not in orch.children
    assert not os.path.exists(run.file("prompt.2.txt"))
    assert "answerRefusals" not in run.doc and not eh.events(box, run, "answer_refused")
    assert orch.answer_tokens[REQ] == _digest(REQ, token)
    box.answer(orch, REQ, "the second option")
    box.wait(orch)
    assert run.status == "awaiting_approval" and run.doc["launches"] == 2


def _raw(orch, server, data):
    """``data`` written as is to the supervisor's socket from another thread, while this one
    serves it: the reply, parsed."""
    replies = []

    def send():
        conn = se.unix_connect(orch.sup_dir, 5)
        with conn:
            conn.sendall(data)
            got = b""
            while not got.endswith(b"\n"):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                got += chunk
        replies.append(json.loads(got.decode("utf-8")))

    thread = threading.Thread(target=send)
    thread.start()
    end = time.time() + 30
    while thread.is_alive() and time.time() < end:
        orch.serve_once(server, 0.05)
    thread.join(5)
    assert replies, "no reply to %r" % (data,)
    return replies[0]


def test_a_request_that_is_not_an_object_is_a_bad_request(tmp_path, monkeypatch):
    """A request that is JSON but not one object, written straight to the supervisor's socket,
    is refused as a bad request, and the supervisor goes on serving: `ping` still answers."""
    box = eh.Sandbox(tmp_path)
    orch, server = _bound(box, monkeypatch)
    try:
        for data in (b"[]\n", b"null\n", b"3\n", b'"ping"\n'):
            assert _raw(orch, server, data) == {
                "ok": False, "error": "bad request: a request is one JSON object"}, data
            assert _raw(orch, server, b'{"op": "ping"}\n') == {
                "ok": True, "pid": os.getpid(), "answerTokens": True}
    finally:
        _closed(orch, server)


def test_a_marker_that_is_not_a_string_is_a_bad_request(tmp_path, monkeypatch):
    """A request whose `execRun` is not a string (an object, a list, a number) is refused as a
    bad request before any guard reads it, for `reissue` as for the verbs that start a harness,
    and the supervisor goes on serving with the token it holds. The operator's own `reissue`
    with no marker still prints a fresh token (must not refuse)."""
    box = eh.Sandbox(tmp_path)
    box.blocked()
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    token = _announced(box, orch, REQ)
    held = dict(orch.answer_tokens)
    for op in ("reissue", "approve", "answer", "abort"):
        for marker in ({}, [], 7):
            with pytest.raises(se.Refused, match="^bad request: execRun is a string$"):
                orch.dispatch({"op": op, "req": REQ, "execRun": marker, "text": "x",
                               "token": token}, os.getpid())
    assert orch.answer_tokens == held and run.status == "blocked"
    assert se.violations_of(run) == []
    orch, server = _bound(box, monkeypatch)
    try:
        reply = _raw(orch, server, b'{"op": "reissue", "req": "%s", "execRun": {}}\n' % REQ.encode())
        assert reply == {"ok": False, "error": "bad request: execRun is a string"}
        assert _raw(orch, server, b'{"op": "ping"}\n')["ok"] is True
    finally:
        _closed(orch, server)


def test_the_token_read_is_bounded_by_its_timeout():
    """BR-5, ADR-2: the whole read of the token is bounded by the timeout, not only its first
    byte. A pipe that delivers part of a line and stays open gives the empty token within the
    timeout; a line written in two parts, a full line and one at the end of its input give the
    token; bytes that are not UTF-8 give the empty token; a stream with no descriptor is read
    with `readline`. The timeout and the cut are named."""
    assert (se.ANSWER_READ_TIMEOUT, se.ANSWER_TOKEN_MAX) == (10, 256)
    token = "0123456789abcdef" * 2
    read, write = os.pipe()
    os.write(write, b"abcdef")
    stream = os.fdopen(read, "r")
    got = []
    began = time.monotonic()
    thread = threading.Thread(target=lambda: got.append(se._read_answer_token(stream, 0.5)))
    thread.start()
    try:
        thread.join(1.5)
        assert not thread.is_alive(), "the read outlived its timeout"
        assert got == [""] and 0.45 <= time.monotonic() - began < 1.5
    finally:
        os.close(write)
        thread.join(10)
        stream.close()

    read, write = os.pipe()
    os.write(write, token[:10].encode("utf-8"))
    timer = threading.Timer(0.2, lambda: os.write(write, (token[10:] + "\n").encode("utf-8")))
    timer.start()
    try:
        with os.fdopen(read, "r") as stream:
            assert se._read_answer_token(stream, 5) == token
    finally:
        timer.join()
        os.close(write)
    for data, close, want in (((token + "\nmore").encode("utf-8"), False, token),
                              (token.encode("utf-8"), True, token),
                              (b"\xff\xfe\n", False, "")):
        read, write = os.pipe()
        os.write(write, data)
        if close:
            os.close(write)
        try:
            with os.fdopen(read, "r") as stream:
                assert se._read_answer_token(stream, 5) == want, data
        finally:
            if not close:
                os.close(write)
    assert se._read_answer_token(io.StringIO(" %s \nmore\n" % token)) == token


def test_a_log_that_cannot_be_written_does_not_stop_the_mint(tmp_path, monkeypatch):
    """BR-1, BR-2: the mint runs inside the status setter, so a command log that cannot be
    written does not raise there: the run is `blocked` and its token is held."""
    box = eh.Sandbox(tmp_path)
    orch = box.go(shared=True)
    run = orch.runs[REQ]

    def unwritable(*args, **kw):
        raise OSError("no space left on the device")

    monkeypatch.setattr(se.Toolbox, "log", unwritable)
    run.status = "blocked"
    assert run.status == "blocked"
    assert orch.answer_tokens[REQ] == _digest(REQ, orch.unannounced[REQ])


def test_a_token_that_cannot_be_encoded_is_a_counted_refusal(tmp_path):
    """BR-5, BR-7: a token that cannot be encoded to digest (a lone surrogate, which a JSON
    request can carry) is one refusal like any wrong token, in process and dispatched: counted,
    logged without the value, and the token held still stands."""
    box = eh.Sandbox(tmp_path)
    box.blocked(after_answer=TO_THE_GATE)
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    token = _announced(box, orch, REQ)
    assert se._answer_digest(token, REQ) == _digest(REQ, token)
    _refused(box, orch, REQ, "\ud800")
    with pytest.raises(se.Refused, match="^%s$" % re.escape(WRONG % (REQ, REQ))):
        orch.dispatch({"op": "answer", "req": REQ, "text": "go on", "token": "\ud800"},
                      os.getpid())
    assert run.doc["answerRefusals"] == 2
    assert eh.events(box, run, "answer_refused") == [
        {"req": REQ, "channel": "shell", "callerPid": None},
        {"req": REQ, "channel": "shell", "callerPid": os.getpid()}]
    assert orch.answer_tokens[REQ] == _digest(REQ, token)
    box.answer(orch, REQ, "the second option")
    box.wait(orch)
    assert run.status == "awaiting_approval"


def test_an_answer_whose_harness_cannot_start_is_marked_not_started(tmp_path, monkeypatch):
    """BR-6, BR-8, ADR-3: the `answers` entry is written at the commit point; when the harness
    then cannot be started, the entry stays, marked `started: false`, and the run ends
    `failed`. An entry whose harness started has no `started` key."""
    box = eh.Sandbox(tmp_path)
    box.blocked()
    orch = box.go(shared=True)
    run = orch.runs[REQ]
    _announced(box, orch, REQ)

    def no_start(*args, **kw):
        raise OSError("No such file or directory")

    monkeypatch.setattr(orch, "_spawn", no_start)
    with pytest.raises(se.Refused, match="could not be started: No such file or directory"):
        box.answer(orch, REQ, "the second option", answered_by="operator", channel="skill",
                   caller_pid=os.getpid())
    assert run.status == "failed" and REQ not in orch.answer_tokens
    [entry] = se.Run.load(run.path).doc["answers"]
    assert (entry["launch"], entry["answeredBy"], entry["started"]) == (2, "operator", False)


def test_status_prints_neither_the_token_nor_its_digest(tmp_path, monkeypatch, capsys):
    """BR-2, AC-2: `adlc sprint-exec status` and `status --json`, through `main` from the
    primary repo, print the blocked run's row with `<token>` in its `answer` line, then the
    line naming the dashboard and `reissue`; neither the token nor its digest is printed."""
    box = eh.Sandbox(tmp_path)
    box.blocked()
    orch = box.go(shared=True)
    token = _announced(box, orch, REQ)
    digest = orch.answer_tokens[REQ]
    # `main` reads this process's environment, as the engine's entry point reads its own.
    for key in list(os.environ):
        if key not in box.environ and not key.startswith("PYTEST_"):
            monkeypatch.delenv(key)
    for key, value in box.environ.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(str(box.repo))
    capsys.readouterr()
    for argv in (["status", "--json"], ["status"]):
        assert se.main(argv) == 0, argv
        out, err = capsys.readouterr()
        assert token not in out and digest not in out and not HEX.search(out), (argv, out)
        assert token not in err and digest not in err
        row = eh.status_rows(out)[REQ]
        assert ("  answer it: echo '<token>' | adlc sprint-exec answer --channel skill '%s' "
                "'<reply>'" % REQ) in row, (argv, out)
        assert row[-1] == ("  tokens are on the supervisor's dashboard; `adlc sprint-exec "
                           "reissue %s` prints fresh ones" % REQ)


def test_the_cli_answer_with_a_wrong_token_exits_2(tmp_path, monkeypatch):
    """BR-5, AC-4: `answer` through the engine's entry point, in its own process, with a wrong
    token on its standard input, exits 2 with the one message. The run stays `blocked`: its
    launch count is unchanged, no new prompt file exists, no trust grant is recorded and no
    harness was started; the refusal is counted and the token held still stands."""
    box = eh.Sandbox(tmp_path)
    box.blocked(after_answer=TO_THE_GATE)
    orch, server = _bound(box, monkeypatch)
    try:
        box.start(orch=orch, shared=True)
        box.wait(orch)
        run = orch.runs[REQ]
        token = _announced(box, orch, REQ)
        before = (_granted(box, run), len(box.argvs()))
        rc, out, err = _engine(box, ["answer", REQ, "go on"], orch, server, feed="0" * 32 + "\n")
        assert (rc, out, err) == (2, "", REFUSED % (WRONG % (REQ, REQ)))
        assert run.status == "blocked" and run.doc["launches"] == 1 and REQ not in orch.children
        assert not os.path.exists(run.file("prompt.2.txt"))
        assert (_granted(box, run), len(box.argvs())) == before
        assert run.doc["answerRefusals"] == 1
        assert orch.answer_tokens[REQ] == _digest(REQ, token)
    finally:
        _closed(orch, server)

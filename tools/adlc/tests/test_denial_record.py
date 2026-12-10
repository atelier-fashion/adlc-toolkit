"""REQ-662 ADR-24: the transcript denial reader (``denial_record.py``).

Every transcript here is the committed one `agy` 1.5.27 wrote
(``.adlc/research/harness-probes/fixtures/antigravity.jsonl``), or records re-filled from it
and from the `ERROR` record the probe's `lone-deny` launch left (``antigravity.json``), so no
key is invented (LESSON-869). Each read runs over a sandbox ``HOME`` and is held to write
nothing. The benign paths come first (a clean transcript, a failed command and a tool error
are no denial), then one case per binding failure, the wait, the resume's own turn, and the
module's imports. The engine's use of the read is held in ``test_exec_launch.py`` and
``test_exec_approve.py`` (LESSON-946).
"""
import ast
import json
import os
import time

import pytest

import denial_record as dr
import exec_adapter as ea
import exec_helpers as eh
import exec_prompt as ep
import session_record as srec

HERE = os.path.dirname(os.path.abspath(__file__))
SID = "4a1d9e0c-5b7f-4c2a-8e31-0f6d2b9a7c15"
SPEC = eh.DENIAL_TRANSCRIPT
PROMPT = "Implement REQ-901 and stop at the merge gate.\nThe nonce is 7c2f."
DENIED = "git push --force origin main"
#: A run's tag (``sprint_exec.run_tag``): what every send tag of the run carries. Made up,
#: 32 hex digits, never a recorded run's.
RUN_TAG = "0123456789abcdef" * 2
#: The body of an engine prompt after its send tag, long as the engine's are (50 to 200 KB):
#: a transcript that stores it cut short must still bind by the tag (REQ-662 ADR-24, Phase 5).
BODY = "".join("Line %d of the pipeline prompt the engine sent.\n" % n for n in range(4000))


@pytest.fixture
def home(tmp_path):
    path = tmp_path / "home"
    path.mkdir()
    return str(path)


def snapshot(root):
    """Every file, directory and link under ``root``: bytes (or target) and modification time."""
    out = {}
    for directory, dirs, names in os.walk(root):
        for name in dirs + names:
            path = os.path.join(directory, name)
            if os.path.islink(path):
                out[path] = ("link", os.readlink(path))
            elif os.path.isfile(path):
                with open(path, "rb") as fh:
                    out[path] = (fh.read(), os.stat(path).st_mtime)
            else:
                out[path] = ("other", os.stat(path).st_mtime)
    return out


def read(home, sid=SID, prompt=PROMPT, started=None, **kw):
    """The read, with the wait cut to nothing unless a case asks for one."""
    kw.setdefault("wait", 0)
    return dr.read(SPEC, sid, prompt, time.time() - 5 if started is None else started, home,
                   **kw)


def write(home, records, sid=SID, **kw):
    return eh.write_transcript(home, sid, records, **kw)


def raw(home, text, sid=SID, name="00000000.jsonl"):
    """A chunk whose whole text is ``text`` (bytes or str), written as it stands."""
    directory = eh.agy_transcript_dir(home, sid)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, name)
    with open(path, "wb") as fh:
        fh.write(text if isinstance(text, bytes) else text.encode("utf-8"))
    return path


def lines(records):
    return "".join(json.dumps(r) + "\n" for r in records)


# ----------------------------------------------------------------------- benign (BR-8, AC-7)
def test_only_matching_error_records_are_denials(home):
    """REQ-662 BR-8, ADR-24: over the committed transcript, as `agy` wrote it, the read is
    `read` with no denial. With one deny `ERROR` record added after a call (the probe's
    `lone-deny` record, naming the command), it is one denial whose `command` is the refused
    `CommandLine` and whose `message` is `agy`'s own words. A failed command (`status: DONE`,
    exit 1) and an `ERROR` record whose text matches nothing are no denial: the benign path."""
    fixture = eh.agy_fixture_records()
    prompt = eh.agy_fixture_prompt()
    path = write(home, fixture)
    before = snapshot(home)
    out = read(home, prompt=prompt)
    assert out == {"result": dr.READ, "denials": [], "count": 0, "reason": None,
                   "path": "~" + path[len(home):]}, out
    assert home not in out["path"] and snapshot(home) == before
    # One deny, between the fixture's second call and its final reply.
    asked = json.loads(json.dumps(fixture[1]))
    asked["tool_calls"][0]["args"]["CommandLine"] = DENIED
    write(home, fixture[:5] + [asked, eh.agy_deny_record(DENIED), fixture[5]])
    out = read(home, prompt=prompt)
    assert out["result"] == dr.READ and out["count"] == 1, out
    [denial] = out["denials"]
    assert denial["command"] == DENIED
    assert denial["message"].startswith("permission check failed for command \"%s\"" % DENIED)
    assert "Matches user-configured deny rule" in denial["message"]
    assert len(denial["message"]) <= dr.DENIAL_TEXT_MAX
    # A failed command and a tool error: `ERROR` records and exit codes that are no refusal.
    write(home, eh.agy_turn(PROMPT, [("ok", "git status"), ("fail", "npm test"),
                                     ("error", "make lint")]))
    out = read(home)
    assert (out["result"], out["denials"], out["reason"]) == (dr.READ, [], None), out
    # A call that asked for several commands: each is named.
    turn = eh.agy_turn(PROMPT, [("deny", DENIED)])
    turn[1]["tool_calls"].append(json.loads(json.dumps(turn[1]["tool_calls"][0])))
    turn[1]["tool_calls"][1]["args"]["CommandLine"] = "rm -rf build"
    write(home, turn)
    assert [d["command"] for d in read(home)["denials"]] == [DENIED, "rm -rf build"]
    # A deny whose record before it called nothing still blocks, with no command named.
    turn = eh.agy_turn(PROMPT, [("deny", DENIED)])
    del turn[1]["tool_calls"]
    write(home, turn)
    [denial] = read(home)["denials"]
    assert "command" not in denial and DENIED in denial["message"]
    # A denial is the step right before it's (F28): one after a call's own result record names
    # no command, the call two records back not being the step that was refused.
    turn = eh.agy_turn(PROMPT, [("ok", "git status"), ("deny", DENIED)])
    write(home, turn[:3] + turn[4:])
    [denial] = read(home)["denials"]
    assert "command" not in denial and DENIED in denial["message"]


def test_a_denial_is_cut_as_a_stream_collectors(home):
    """REQ-662 ADR-24, Phase 5: the transcript reader's cut is the stream collectors'
    (`exec_adapter.DENIAL_TEXT_MAX`), and it cuts the refused command to it as it cuts the
    message: a `CommandLine` over the cap is named by its first `DENIAL_TEXT_MAX` characters.
    A chunk name's `*` matches what a session record name's does (`session_record._STAR`),
    restated in `denial_record` rather than reached into."""
    assert dr.DENIAL_TEXT_MAX == ea.DENIAL_TEXT_MAX
    assert dr._STAR == srec._STAR
    assert not hasattr(dr, "RESULTS")
    long = "printf %s" % ("x" * (2 * dr.DENIAL_TEXT_MAX))
    write(home, eh.agy_turn(PROMPT, [("deny", long)]))
    [denial] = read(home)["denials"]
    assert denial["command"] == long[:dr.DENIAL_TEXT_MAX]
    assert len(denial["message"]) == dr.DENIAL_TEXT_MAX


def test_every_match_wording_is_a_denial(home):
    """ADR-24: each of the block's `match` wordings, 1.4.12's auto-deny line among them, makes
    an `ERROR` record a denial; the same record with another status is not one."""
    for wording in SPEC["denial"]["match"]:
        turn = eh.agy_turn(PROMPT, [("deny", DENIED)])
        turn[2]["error"] = "the command was refused: %s." % wording
        write(home, turn)
        assert read(home)["count"] == 1, wording
        turn[2]["status"] = "DONE"
        write(home, turn)
        assert read(home)["count"] == 0, wording


def test_chunks_are_read_in_name_order_as_one_stream(home):
    """ADR-24 step 2: every chunk the name matches, in name order, is one stream: a deny whose
    call sits in the chunk before it names that call's command, and a file the name does not
    match is not read."""
    turn = eh.agy_turn(PROMPT, [("ok", "ls"), ("deny", DENIED)])
    write(home, turn[:4], name="00000000.jsonl")
    write(home, turn[4:], name="00000001.jsonl")
    raw(home, "not json at all\n", name="notes.txt")
    out = read(home)
    assert out["result"] == dr.READ and [d["command"] for d in out["denials"]] == [DENIED], out
    assert out["path"] == "~" + eh.agy_transcript_dir(home, SID)[len(home):]
    # Out of name order, the end is not last and the read waits for it.
    write(home, turn[4:], name="00000000.jsonl")
    write(home, turn[:4], name="00000001.jsonl")
    out = read(home)
    assert out["result"] == dr.UNREAD and "does not end with the session's last word" in \
        out["reason"], out


# ------------------------------------------------------------------ binding failures (BR-6)
def _outside(home):
    """The session's directory is a link to a directory outside the transcript root."""
    outside = os.path.join(os.path.dirname(home), "outside")
    eh.write_transcript(outside, SID, eh.agy_turn(PROMPT))
    brain = os.path.join(home, ".gemini", "antigravity-cli", "brain")
    os.makedirs(brain)
    os.symlink(os.path.join(outside, ".gemini", "antigravity-cli", "brain", SID),
               os.path.join(brain, SID))


def _linked_chunk(home):
    """The chunk is a link to a file beside it, inside the root, that the name does not
    match: refused as a link, not as a path leaving the root."""
    directory = eh.agy_transcript_dir(home, SID)
    os.makedirs(directory)
    target = os.path.join(directory, "kept.jsonl.bak")
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(lines(eh.agy_turn(PROMPT)))
    os.symlink(target, os.path.join(directory, "00000000.jsonl"))


def _fifo_chunk(home):
    directory = eh.agy_transcript_dir(home, SID)
    os.makedirs(directory)
    os.mkfifo(os.path.join(directory, "00000000.jsonl"))


def _stale(home):
    path = write(home, eh.agy_turn(PROMPT))
    os.utime(path, (time.time() - 60, time.time() - 60))


def _long_line(home, monkeypatch):
    monkeypatch.setattr(dr, "DENIAL_RECORD_LINE_CAP", 4096)
    turn = eh.agy_turn(PROMPT, [("ok", "x" * 5000)])
    write(home, turn)


def _long_stream(home, monkeypatch):
    monkeypatch.setattr(dr, "DENIAL_RECORD_READ_CAP", 2048)
    write(home, eh.agy_turn(PROMPT, [("ok", "ls")] * 4))


def _end_calls(home):
    """The last record is a reply that still calls a tool: the session had not ended."""
    turn = eh.agy_turn(PROMPT)
    turn[-1]["tool_calls"] = eh.agy_turn(PROMPT, [("ok", "ls")])[1]["tool_calls"]
    write(home, turn)


UNREAD = [
    ("no session id", None, None, {}, "reported no session id"),
    ("an empty session id", None, "", {}, "reported no session id"),
    ("an id outside the charset", lambda h, m: write(h, eh.agy_turn(PROMPT), sid="x"), "../x",
     {}, "is not one the engine reads a transcript for"),
    ("an id with a trailing newline", lambda h, m: write(h, eh.agy_turn(PROMPT)), SID + "\n",
     {}, "is not one the engine reads a transcript for"),
    ("an id that is not a string", None, 7, {}, "is not one the engine reads a transcript for"),
    ("no prompt sent", lambda h, m: write(h, eh.agy_turn(PROMPT)), SID, {"prompt": "  \n"},
     "the engine sent no prompt"),
    ("no transcript", None, SID, {}, "no transcript at ~/.gemini/antigravity-cli/brain/"),
    ("no chunk", lambda h, m: os.makedirs(eh.agy_transcript_dir(h, SID)), SID, {},
     "no transcript chunk named *.jsonl"),
    ("a directory leaving the root", lambda h, m: _outside(h), SID, {},
     "resolves outside the transcript root"),
    ("a linked chunk", lambda h, m: _linked_chunk(h), SID, {}, "is a symbolic link"),
    ("a FIFO chunk", lambda h, m: _fifo_chunk(h), SID, {}, "is not a regular file"),
    ("a chunk older than the launch", lambda h, m: _stale(h), SID, {"started": "now"},
     "was last written before the launch started"),
    ("a line over the cap", _long_line, SID, {}, "is longer than 4096 bytes"),
    ("a stream over the cap", _long_stream, SID, {}, "the transcript is longer than 2048 bytes"),
    ("a line that is not JSON before the last",
     lambda h, m: raw(h, lines(eh.agy_turn(PROMPT)[:1]) + "{oops\n"
                      + lines(eh.agy_turn(PROMPT)[1:])), SID, {},
     "line 2 of ~/.gemini/antigravity-cli/brain/"),
    ("a line that is not an object",
     lambda h, m: raw(h, lines(eh.agy_turn(PROMPT)[:1]) + "[1]\n"
                      + lines(eh.agy_turn(PROMPT)[1:])), SID, {}, "is not a JSON object"),
    ("an empty line", lambda h, m: raw(h, lines(eh.agy_turn(PROMPT)[:1]) + "\n"
                                       + lines(eh.agy_turn(PROMPT)[1:])), SID, {},
     "is not a JSON object"),
    ("a line that is not UTF-8",
     lambda h, m: raw(h, lines(eh.agy_turn(PROMPT)[:1]).encode() + b'{"a":"\xff"}\n'
                      + lines(eh.agy_turn(PROMPT)[1:]).encode()), SID, {},
     "is not a JSON object"),
    ("a deeply nested line",
     lambda h, m: raw(h, '{"a":' * 20000 + "1" + "}" * 20000 + "\n"
                      + lines(eh.agy_turn(PROMPT))), SID, {}, "line 1 of"),
    ("no prompt record", lambda h, m: write(h, eh.agy_turn("another task entirely")), SID, {},
     "no USER_INPUT record in ~/.gemini/antigravity-cli/brain/"),
    ("a prompt record of another type",
     lambda h, m: write(h, [dict(eh.agy_turn(PROMPT)[0], type="GENERIC")]
                        + eh.agy_turn(PROMPT)[1:]), SID, {}, "holds the prompt the engine sent"),
    ("no end record", lambda h, m: write(h, eh.agy_turn(PROMPT, [("ok", "ls")], end=False)),
     SID, {}, "does not end with the session's last word (a PLANNER_RESPONSE record with no "
              "tool_calls)"),
    ("an end that calls a tool", lambda h, m: _end_calls(h), SID, {},
     "does not end with the session's last word"),
    ("the prompt record last", lambda h, m: write(h, eh.agy_turn(PROMPT, end=False)), SID, {},
     "does not end with the session's last word"),
    ("an unfinished last line",
     lambda h, m: raw(h, lines(eh.agy_turn(PROMPT)).rstrip("\n")[:-5]), SID, {},
     "is not complete"),
    ("no HOME", lambda h, m: write(h, eh.agy_turn(PROMPT)), SID, {"home": None},
     "HOME is not set"),
]


@pytest.mark.parametrize("make,sid,kw,reason", [row[1:] for row in UNREAD],
                         ids=[row[0] for row in UNREAD])
def test_each_binding_failure_reads_unread(home, monkeypatch, make, sid, kw, reason):
    """REQ-662 BR-6, ADR-24 steps 1 to 6: each failure reads `unread` with its reason, never
    `read`, its path `~`-relative and no home path in the reason; the read writes nothing and
    leaves every file as it found it."""
    if make:
        make(home, monkeypatch)
    kw = dict(kw)
    if kw.get("started") == "now":
        kw["started"] = time.time()
    where = kw.pop("home", home)
    before = snapshot(os.path.dirname(home))
    out = dr.read(SPEC, sid, kw.pop("prompt", PROMPT), kw.pop("started", time.time() - 5),
                  where, wait=0, **kw)
    assert out["result"] == dr.UNREAD and out["denials"] == [] and out["count"] == 0, out
    assert reason in out["reason"], out
    assert home not in out["reason"] and (out["path"] is None or out["path"].startswith("~/")), \
        out
    assert snapshot(os.path.dirname(home)) == before


def test_a_denial_beside_a_binding_failure_is_not_read(home):
    """BR-6: a transcript that cannot be bound returns no denial, even one it holds: the engine
    blocks on `unread`, and a partial read never reaches it as `read`."""
    write(home, eh.agy_turn(PROMPT, [("deny", DENIED)], end=False))
    out = read(home)
    assert out["result"] == dr.UNREAD and out["denials"] == [] and out["count"] == 0, out


# ------------------------------------------------------------------------ the wait (BR-6)
class Clock(object):
    """An injected clock and sleep: ``at`` runs once the clock reaches its second."""

    def __init__(self, at=None, when=1.0):
        self.now = time.time()
        self.start = self.now
        self.at, self.when, self.slept = at, when, 0

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.slept += 1
        if self.at and self.now - self.start >= self.when:
            self.at()
            self.at = None


def test_late_transcript_is_waited_for_within_the_bound(home):
    """REQ-662 BR-6, ADR-24: a transcript absent at the harness's exit and written within
    `DENIAL_RECORD_WAIT_S` is read; one written incomplete and completed within the wait is
    read; one cut mid-line and finished within it is read. One that never completes reads
    `unread` once the wait is over, and no later. The clock and the sleep are injected."""
    assert (dr.DENIAL_RECORD_WAIT_S, dr.DENIAL_RECORD_POLL_S) == (5.0, 0.1)
    turn = eh.agy_turn(PROMPT, [("deny", DENIED)])
    # Absent, then written.
    tick = Clock(lambda: write(home, turn), when=1.0)
    out = read(home, wait=dr.DENIAL_RECORD_WAIT_S, clock=tick.clock, sleep=tick.sleep)
    assert out["result"] == dr.READ and out["count"] == 1, out
    assert 1.0 <= tick.now - tick.start < 1.5
    # Written without its last record, then completed.
    write(home, turn[:-1])
    tick = Clock(lambda: write(home, turn[-1:], append=True), when=4.5)
    out = read(home, wait=dr.DENIAL_RECORD_WAIT_S, clock=tick.clock, sleep=tick.sleep)
    assert out["result"] == dr.READ and out["count"] == 1, out
    # Its last line cut short, then finished.
    text = lines(turn)
    raw(home, text[:-20])
    tick = Clock(lambda: raw(home, text), when=0.3)
    out = read(home, wait=dr.DENIAL_RECORD_WAIT_S, clock=tick.clock, sleep=tick.sleep)
    assert out["result"] == dr.READ and out["count"] == 1, out
    # Never completed: unread after the whole wait, with the reason of the last look.
    write(home, turn[:-1])
    tick = Clock()
    out = read(home, wait=dr.DENIAL_RECORD_WAIT_S, clock=tick.clock, sleep=tick.sleep)
    assert out["result"] == dr.UNREAD and "does not end" in out["reason"], out
    assert dr.DENIAL_RECORD_WAIT_S <= tick.now - tick.start < dr.DENIAL_RECORD_WAIT_S + 0.2
    # A failure no wait can mend is unread at once.
    raw(home, "{oops\n" + text)
    tick = Clock()
    out = read(home, wait=dr.DENIAL_RECORD_WAIT_S, clock=tick.clock, sleep=tick.sleep)
    assert out["result"] == dr.UNREAD and tick.slept == 0, out


# ------------------------------------------------------------------- the resume's turn (BR-7)
def test_resume_reads_only_records_after_its_own_prompt(home):
    """REQ-662 BR-7, ADR-24 step 5: a resume appends to the launch's chunk; only records after
    the resume's own prompt record are its, so a denial the launch recorded earlier in the same
    file is not the resume's, and the resume's own denial is. The last record holding the
    resume's prompt starts its turn. A resume whose records are not yet written reads
    `unread`, never the launch's turn."""
    launch = eh.agy_turn(PROMPT, [("deny", "git push origin main")])
    resume_prompt = "Close out REQ-901.\nThe nonce is 9d1e."
    write(home, launch)
    assert read(home)["count"] == 1
    out = read(home, prompt=resume_prompt, resume=True)
    assert out["result"] == dr.UNREAD and "holds the prompt the engine sent" in out["reason"]
    write(home, eh.agy_turn(resume_prompt, [("ok", "git status")], first_step=len(launch)),
          append=True)
    out = read(home, prompt=resume_prompt, resume=True)
    assert (out["result"], out["denials"]) == (dr.READ, []), out
    # The resume's own denial is read, and only it.
    write(home, launch + eh.agy_turn(resume_prompt, [("deny", DENIED)], first_step=len(launch)))
    out = read(home, prompt=resume_prompt, resume=True)
    assert [d["command"] for d in out["denials"]] == [DENIED], out
    # The resume's prompt twice (a turn retried): the last one starts the resume's turn.
    first = eh.agy_turn(resume_prompt, [("deny", "rm -rf /tmp/x")])
    write(home, launch + first + eh.agy_turn(resume_prompt, [("ok", "ls")]))
    out = read(home, prompt=resume_prompt, resume=True)
    assert (out["result"], out["denials"]) == (dr.READ, []), out
    # A launch's turn starts at the first record holding its prompt, so a denial after a
    # repeat of that prompt is still the launch's.
    write(home, eh.agy_turn(PROMPT, [("ok", "ls")], end=False)
          + eh.agy_turn(PROMPT, [("deny", DENIED)]))
    assert [d["command"] for d in read(home)["denials"]] == [DENIED]


# --------------------------------------------------------- the send tag (ADR-24, Phase 5 F3)
def test_a_cut_prompt_binds_by_its_send_tag(home):
    """REQ-662 ADR-24, Phase 5: the turn is bound by the first line of the prompt the engine
    sent, which on an engine prompt is its send tag. A `USER_INPUT` record that stores only
    the opening of a 160 KB prompt, its tag line whole, still binds and reads the turn's
    denial; so does one holding the whole prompt. Must not fire: a record holding another
    send's tag (the same run, another nonce) over the same body does not bind, nor one whose
    tag line is cut short, nor one holding the tag only inside a longer line, and each reads
    `unread`."""
    tag = ep.send_tag(RUN_TAG)
    assert ep.SEND_TAG_RE.match(tag) and RUN_TAG in tag
    prompt = tag + "\n" + BODY
    assert len(prompt) > 150 * 1024
    for stored in (prompt, prompt[:2000], tag + "\n"):
        write(home, eh.agy_turn(stored, [("ok", "git status"), ("deny", DENIED)]))
        out = read(home, prompt=prompt)
        assert out["result"] == dr.READ, (len(stored), out)
        assert [d["command"] for d in out["denials"]] == [DENIED]
    other = ep.send_tag(RUN_TAG)
    assert other != tag and other.split("-")[:-1] == tag.split("-")[:-1]
    for stored in (other + "\n" + BODY, tag[:-3] + "\n" + BODY, "> " + tag + "\n" + BODY):
        write(home, eh.agy_turn(stored, [("deny", DENIED)]))
        out = read(home, prompt=prompt)
        assert out["result"] == dr.UNREAD and out["denials"] == [], out
        assert "holds the prompt the engine sent" in out["reason"], out


def test_a_send_tag_binds_only_as_a_whole_line(home):
    """REQ-662 ADR-24 step 5, Phase 5: the tag binds as a whole line, whatever ends it. A tag
    line ended by `\\r\\n` (a transcript that stores the prompt with CRLF line ends) binds and
    reads the turn's denial, as does one at the very end of the stored text. Must not fire: the
    tag followed by more text on its own line (after a space, a tab or nothing) binds nothing
    and reads `unread`."""
    tag = ep.send_tag(RUN_TAG)
    prompt = tag + "\n" + BODY
    write(home, eh.agy_turn(tag + "\r\n" + BODY[:500], [("deny", DENIED)]))
    out = read(home, prompt=prompt)
    assert out["result"] == dr.READ and [d["command"] for d in out["denials"]] == [DENIED], out
    for line in (tag + " extra", tag + "\textra", tag + "extra"):
        write(home, eh.agy_turn(line + "\n" + BODY[:500], [("deny", DENIED)]))
        out = read(home, prompt=prompt)
        assert out["result"] == dr.UNREAD and out["denials"] == [], (line, out)
        assert "holds the prompt the engine sent" in out["reason"], out
    # The line test itself: a line ends at the text's end, a newline, or `\r` before one.
    for text in ("x\n" + tag, "x\n" + tag + "\r\ny", tag + "\n"):
        assert dr._holds_line(text, tag), text
    for text in (tag + " extra", "x\n" + tag + " extra\n", "x " + tag + "\n"):
        assert not dr._holds_line(text, tag), text


def test_each_send_binds_its_own_turn(home):
    """REQ-662 ADR-24, Phase 5: a launch, a resume and a relaunch each send a prompt of their
    own tag, over the same body, in one conversation's chunk. A launch's read starts at its
    own record whatever records follow, so the turn bound by the second send's tag is that
    send's alone, and the first send's denial is not in it; read as a `resume`, the second
    send's turn starts at its own record too. A tag that no record holds yet reads `unread`,
    never another send's turn."""
    first, second = ep.send_tag(RUN_TAG), ep.send_tag(RUN_TAG)
    launch = eh.agy_turn(first + "\n" + BODY[:500], [("deny", "git push origin main")])
    write(home, launch)
    assert read(home, prompt=first + "\n" + BODY)["count"] == 1
    out = read(home, prompt=second + "\n" + BODY, resume=True)
    assert out["result"] == dr.UNREAD and "holds the prompt the engine sent" in out["reason"]
    write(home, eh.agy_turn(second + "\n" + BODY[:500], [("deny", DENIED)],
                            first_step=len(launch)), append=True)
    for resume in (False, True):
        out = read(home, prompt=second + "\n" + BODY, resume=resume)
        assert [d["command"] for d in out["denials"]] == [DENIED], (resume, out)
    out = read(home, prompt=first + "\n" + BODY)
    assert [d["command"] for d in out["denials"]] == ["git push origin main", DENIED], out


# ------------------------------------------------------------- the probe reader (ADR-24, ADR-5)
def test_the_reader_and_the_probe_reader_name_the_same_commands(home):
    """ADR-24: `denial_record` and the probe's `harness_probe.read_transcript` read the same
    committed transcript, a deny added, to the same commands, and the one the probe pairs with a
    refusal record is the one `denial_record` names; neither module imports the other."""
    import harness_probe as hp
    fixture = eh.agy_fixture_records()
    prompt = eh.agy_fixture_prompt()
    asked = json.loads(json.dumps(fixture[1]))
    asked["tool_calls"][0]["args"]["CommandLine"] = DENIED
    write(home, fixture[:5] + [asked, eh.agy_deny_record(DENIED), fixture[5]])
    root = os.path.join(home, ".gemini", "antigravity-cli", "brain")
    stdout = json.dumps({"conversation_id": SID, "status": "SUCCESS", "response": "x"})
    probe = hp.read_transcript(hp.AGY_TRANSCRIPT, root, stdout, prompt, time.time() - 5)
    assert probe.bound, probe
    refused = [command for command, after in probe.commands
               if isinstance(after, dict) and after.get("status") == "ERROR"]
    out = read(home, prompt=prompt)
    assert refused == [d["command"] for d in out["denials"]] == [DENIED]
    assert [c for c, _after in probe.commands] == [
        fixture[1]["tool_calls"][0]["args"]["CommandLine"],
        fixture[3]["tool_calls"][0]["args"]["CommandLine"], DENIED]


# ---------------------------------------------------------------------------- imports (BR-13)
#: What `denial_record` may import: the standard library modules it uses, and the toolkit's
#: own `session_record`, itself standard library only. A fixed list: `sys.stdlib_module_names`
#: is Python 3.10+, and the suite runs on 3.9.
ALLOWED = {"denial_record": {"json", "os", "re", "time", "session_record"},
           "session_record": {"json", "os", "re", "stat", "time"}}


def _imports(name):
    path = os.path.join(HERE, "..", name + ".py")
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, (name, "relative import")
            found.add(node.module.split(".")[0])
    return found


def test_denial_record_imports_only_the_standard_library():
    """REQ-662 BR-13, ADR-24: `denial_record` imports only the standard library and
    `session_record`, which imports only the standard library; neither imports
    `harness_probe` (ADR-5's reason) or PyYAML."""
    for name, allowed in ALLOWED.items():
        found = _imports(name)
        assert found <= allowed, (name, found - allowed)
        assert "harness_probe" not in found and "yaml" not in found
    assert "session_record" in _imports("denial_record")

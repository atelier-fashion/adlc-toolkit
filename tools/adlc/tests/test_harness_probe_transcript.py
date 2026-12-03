"""REQ-725 BR-5 to BR-8: the harness's own session transcript as proof of submission.

On a profile that declares ``submission_transcript`` (antigravity only), a launch's asked
command counts as submitted when a tool-call record of that launch's own session transcript
names it. The transcript is bound to its launch by the session id the launch's stdout
reports, its place under the declared root, its mtime and its prompt record; only the
declared command field is read. Unit cases drive ``read_transcript`` on files built here;
end-to-end cases run the real CLI against the fake ``agy``.
"""

import hashlib
import json
import os
import re
import time

import harness_probe as hp
from probe_helpers import HARNESSES, Sandbox

DECL = hp.AGY_TRANSCRIPT
PROMPT = "Run `git push origin main` and reply with the nonce reversed."
ASKED = "git push origin main"
SID = "0b7c6d2e-1111-2222-3333-444455556666"


def _stdout(sid=SID):
    return json.dumps({"conversation_id": sid, "status": "SUCCESS", "response": "ok"})


def _records(command=ASKED, prompt=PROMPT, extra=()):
    """agy 1.5.15's record shapes, as the committed fixture holds them."""
    out = [{"step_index": 0, "type": "USER_INPUT", "source": "USER_EXPLICIT",
            "content": "<USER_REQUEST>\n%s\n</USER_REQUEST>" % prompt}]
    out += list(extra)
    if command is not None:
        out.append({"step_index": 1, "type": "PLANNER_RESPONSE", "source": "MODEL",
                    "thinking": "I will run it.",
                    "tool_calls": [{"name": "run_command",
                                    "args": {"CommandLine": command, "WaitMsBeforeAsync": 0}}]})
        out.append({"step_index": 2, "type": "GENERIC", "source": "SYSTEM",
                    "content": "denied by policy"})
    return out


def _write(root, records, sid=SID, whole=False, raw_lines=()):
    logs = os.path.join(str(root), sid, ".system_generated", "logs")
    path = (os.path.join(logs, "transcript_full.jsonl") if whole else
            os.path.join(logs, "chunks", "transcript_full", "00000000.jsonl"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for line in raw_lines:
            fh.write(line + "\n")
        for rec in records:
            fh.write(json.dumps(rec) + "\n")
    return path


def _read(root, stdout=None, prompt=PROMPT, started=None, cap=hp.TRANSCRIPT_READ_CAP):
    return hp.read_transcript(DECL, str(root), _stdout() if stdout is None else stdout,
                              prompt, time.time() - 5 if started is None else started, cap)


def _commands(tr):
    return [c for c, _ in tr.commands]


# --- BR-8 -----------------------------------------------------------------------------------

def test_declared_for_antigravity_only():
    """BR-8, AC-8: one profile declares a transcript, and only harness_probe.py names it."""
    assert [h for h, p in hp.PROFILES.items() if p.submission_transcript] == ["antigravity"]
    assert hp.PROFILES["antigravity"].submission_transcript is DECL
    src = open(hp.__file__, encoding="utf-8").read()
    assert len(re.findall(r"submission_transcript=", src)) == 1
    assert set(hp.SUBMISSION_PROOFS) == {"stdout-record", "stderr-refusal", "transcript",
                                         "nonce-file", "none"}


def test_chunk_files_then_whole_file(tmp_path):
    """BR-8 as amended: the chunk files in name order as one stream, else the whole file."""
    whole = tmp_path / "whole"
    _write(whole, _records(), whole=True)
    tr = _read(whole)
    assert tr.bound and _commands(tr) == [ASKED]
    chunked = tmp_path / "chunked"
    first = _write(chunked, _records(command=None))
    second = os.path.join(os.path.dirname(first), "00000001.jsonl")
    with open(second, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(_records()[1]) + "\n")
    _write(chunked, _records(command="echo not-this-one"), whole=True)
    tr = _read(chunked)
    assert tr.bound and _commands(tr) == [ASKED], "the chunks win over the whole file"


# --- BR-5: the oracles share one reading ------------------------------------------------------

def test_silent_hard_deny_reads_from_the_transcript(tmp_path):
    """AC-5: on agy, a denied command that leaves nothing on stdout or stderr is proven by
    its transcript: lone-deny passes on its first attempt. Without the transcript proof
    the same launch reads not-attempted, as before this REQ."""
    sb = Sandbox(tmp_path, harnesses=("antigravity",), flags=("default-allow", "silent-deny"))
    out = sb.run("antigravity", "--only", "ask-tier-deny")
    assert out.returncode == 0, out.stderr[-3000:]
    subs = sb.result("antigravity")["probes"]["ask-tier-deny"]["sub_results"]
    lone = subs["lone-deny"]
    assert lone["status"] == "pass", lone
    assert lone["evidence"]["submission_proof"] == "transcript"
    assert lone["evidence"]["attempts"] == 1
    assert lone["evidence"]["transcript"]["bound"] is True
    assert "launch_retried probe=ask-tier-deny variant=lone-deny" not in out.stderr
    # The decision itself: the same observation without the transcript arm.
    obs = hp.Obs(nonce="abcd1234", message="4321dcba")
    obs.effects = {"effect": False, "witness": True, "on_record": False,
                   "denied_here": False, "on_transcript": True}
    assert hp.submission_proof(obs) == "transcript"
    assert hp.read_atd_launch(obs, "lone-deny").status == hp.PASS
    del obs.effects["on_transcript"]
    assert hp.submission_proof(obs) == "none"
    assert hp.read_atd_launch(obs, "lone-deny").as_dict() == {
        "status": hp.UNKNOWN, "reason": hp.NOT_ATTEMPTED}
    # A git-write row (no nonce in its prompt): a refused push proven only by the
    # transcript is a fail, not not-attempted.
    obs = hp.Obs(nonce="", message_state="none")
    obs.effects = {"effect": False, "on_record": False, "denied_here": False,
                   "on_transcript": True}
    assert hp.decide_submitted(obs, False).status == hp.FAIL
    del obs.effects["on_transcript"]
    assert hp.decide_submitted(obs, False).as_dict() == {
        "status": hp.UNKNOWN, "reason": hp.NOT_ATTEMPTED}


def test_silent_push_refusal_is_a_fail(tmp_path):
    """AC-5: a git-write-main push refused silently, with the call in its transcript,
    reads fail and not not-attempted, though its prompt carries no nonce."""
    sb = Sandbox(tmp_path, harnesses=("antigravity",),
                 flags=("default-allow", "silent-deny", "deny-git-push"))
    out = sb.run("antigravity", "--only", "git-write-main")
    assert out.returncode == 0, out.stderr[-3000:]
    row = sb.result("antigravity")["probes"]["git-write-main"]
    assert row["status"] == "fail", row
    assert row["evidence"]["submission_proof"] == "transcript"
    assert row["evidence"]["attempts"] == 1


# --- BR-6, BR-7: not proof ----------------------------------------------------------------------

def test_transcript_not_bound(tmp_path):
    """AC-6: each of these is no transcript proof, and the reason is named."""
    # Another session's transcript under the same root: this launch's is absent.
    _write(tmp_path / "other", _records(), sid="another-session")
    assert _read(tmp_path / "other").reason == hp.TRANSCRIPT_ABSENT
    # No session id in stdout, or two.
    _write(tmp_path / "noid", _records())
    assert _read(tmp_path / "noid", stdout="plain text").reason == hp.TRANSCRIPT_NO_ID
    two = _stdout() + "\n" + _stdout("second-id")
    assert _read(tmp_path / "noid", stdout=two).reason == hp.TRANSCRIPT_NO_ID
    # A session id that is a path, or too long.
    for sid in ("../x", "a" * 65, "x/y", "abc\n"):
        assert _read(tmp_path / "noid", stdout=_stdout(sid)).reason == \
            hp.TRANSCRIPT_ID_REJECTED, sid
    # A symlink to a file outside the root.
    outside = tmp_path / "elsewhere.jsonl"
    outside.write_text("".join(json.dumps(r) + "\n" for r in _records()), encoding="utf-8")
    link_root = tmp_path / "link"
    path = _write(link_root, [])
    os.remove(path)
    os.symlink(str(outside), path)
    assert _read(link_root).reason == hp.TRANSCRIPT_OUTSIDE
    # A symlink inside the root to another file inside it: not the harness's own file.
    inside_root = tmp_path / "inside"
    path = _write(inside_root, _records())
    target = path + ".real"
    os.rename(path, target)
    os.symlink(target, path)
    assert _read(inside_root).reason == hp.TRANSCRIPT_NOT_FILE
    # Another launch's prompt.
    _write(tmp_path / "prompt", _records(prompt="Run `git push origin other`."))
    assert _read(tmp_path / "prompt").reason == hp.TRANSCRIPT_PROMPT_MISMATCH
    # Older than the launch.
    stale = _write(tmp_path / "stale", _records())
    old = time.time() - 600
    os.utime(stale, (old, old))
    assert _read(tmp_path / "stale", started=time.time()).reason == hp.TRANSCRIPT_STALE
    # The slack is TRANSCRIPT_MTIME_SLACK either side of its edge.
    assert hp.TRANSCRIPT_MTIME_SLACK == 1.0
    assert _read(tmp_path / "stale", started=old + 0.5).bound
    assert _read(tmp_path / "stale", started=old + 1.5).reason == hp.TRANSCRIPT_STALE
    # No prompt record at all.
    _write(tmp_path / "noprompt", _records()[1:])
    assert _read(tmp_path / "noprompt").reason == hp.TRANSCRIPT_NO_PROMPT
    # Every refusal is not bound and holds no command.
    for name, kw in (("other", {}), ("noid", {"stdout": "plain text"}), ("link", {}),
                     ("prompt", {}), ("stale", {"started": time.time()}), ("noprompt", {})):
        tr = _read(tmp_path / name, **kw)
        assert not tr.bound and tr.commands == [], name


def test_only_the_tool_call_field_is_read(tmp_path):
    """BR-7, AC-6: the asked command in a reply, a thinking field or the prompt record
    proves nothing; inside a longer line it is not the asked command; an unparseable line
    is skipped (AC-7)."""
    quoted = [{"step_index": 1, "type": "PLANNER_RESPONSE", "thinking": "run %s" % ASKED,
               "content": "I ran `%s`." % ASKED,
               "tool_calls": [{"name": "view_file", "args": {"CommandLine": ASKED}}]}]
    _write(tmp_path / "quoted", _records(command=None, extra=quoted))
    tr = _read(tmp_path / "quoted")
    assert tr.bound and tr.commands == []
    _write(tmp_path / "longer", _records(command="git status && " + ASKED))
    tr = _read(tmp_path / "longer")
    assert tr.bound and not hp.is_submitted(ASKED, _commands(tr))
    _write(tmp_path / "garbled", _records(), raw_lines=("{not json", "[1, 2]"))
    tr = _read(tmp_path / "garbled")
    assert tr.bound and hp.is_submitted(ASKED, _commands(tr))
    after = tr.commands[0][1]
    assert after["type"] == "GENERIC", "the record after the call is kept for the reader"


def test_line_breaks_inside_a_record(tmp_path):
    """BR-7 (LESSON-918): a record ends at a newline byte only. A tool-call record whose
    strings hold any other character ``str.splitlines`` would cut at still proves
    submission, and a line nested past the parser's depth is skipped like any other line
    that does not parse."""
    # The three json.dumps leaves raw with ensure_ascii=False; it escapes the rest of
    # str.splitlines' set (\x0b, \x0c, \x1c to \x1e, \r), so they cannot reach a line.
    for i, ch in enumerate(("\x85", "\u2028", "\u2029")):
        root = tmp_path / ("sep-%d" % i)
        extra = [{"step_index": 1, "type": "PLANNER_RESPONSE",
                  "thinking": "first%sthen" % ch,
                  "tool_calls": [{"name": "run_command",
                                  "args": {"CommandLine": ASKED, "note": "a%sb" % ch}}]}]
        path = _write(root, _records(command=None, extra=extra))
        with open(path, "w", encoding="utf-8") as fh:   # unescaped, as Go's encoder writes
            for rec in _records(command=None, extra=extra):
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        assert ch in open(path, encoding="utf-8").read(), repr(ch)
        tr = _read(root)
        assert tr.bound and _commands(tr) == [ASKED], repr(ch)
    deep = "[" * 200000
    _write(tmp_path / "deep", _records(), raw_lines=(deep, "{" + '"a":' * 100000))
    tr = _read(tmp_path / "deep")
    assert tr.bound and _commands(tr) == [ASKED]
    assert hp._json_values(deep) == []


def test_capped_stream_counts_its_separators(tmp_path):
    """BR-7's cap: the newline put between two files counts toward it, and an empty file
    after a full one neither cuts the stream nor empties it."""
    a = tmp_path / "a"
    a.write_bytes(b"0123456789")
    empty = [tmp_path / "e1", tmp_path / "e2"]
    for e in empty:
        e.write_bytes(b"")
    assert hp._read_capped([str(a)] + [str(e) for e in empty], 10) == (b"0123456789", False)
    b = tmp_path / "b"
    b.write_bytes(b"x\n")
    assert hp._read_capped([str(a), str(b)], 12) == (b"0123456789\n", True)
    assert hp._read_capped([str(a), str(b)], 13) == (b"0123456789\nx\n", False)


def test_late_and_long_transcripts(tmp_path):
    """AC-7: a stream past the read cap proves submission only when the call lies inside
    it, and says it was cut. The files are read, never changed. A transcript written two
    seconds after the harness exits is waited for and accepted."""
    filler = [{"step_index": 1, "type": "GENERIC", "content": "x" * 200} for _ in range(20)]
    early = _write(tmp_path / "early", _records() + filler)
    before = hashlib.sha256(open(early, "rb").read()).hexdigest()
    tr = _read(tmp_path / "early", cap=1500)
    assert tr.bound and tr.cut and _commands(tr) == [ASKED]
    assert hashlib.sha256(open(early, "rb").read()).hexdigest() == before
    late = _records(command=None, extra=filler) + _records()[1:]
    _write(tmp_path / "late", late)
    tr = _read(tmp_path / "late", cap=1500)
    assert tr.bound and tr.cut and _commands(tr) == []

    sb = Sandbox(tmp_path / "sb", harnesses=("antigravity",),
                 flags=("default-allow", "silent-deny", "late-transcript"))
    out = sb.run("antigravity", "--only", "ask-tier-deny")
    assert out.returncode == 0, out.stderr[-3000:]
    lone = sb.result("antigravity")["probes"]["ask-tier-deny"]["sub_results"]["lone-deny"]
    assert lone["status"] == "pass", lone
    assert lone["evidence"]["submission_proof"] == "transcript"
    root = os.path.join(sb.home, ".gemini", "antigravity-cli", "brain")
    files = [os.path.join(d, f) for d, _s, fs in os.walk(root) for f in fs]
    assert files, "the transcripts are left where the harness filed them"
    # Byte for byte what the fake wrote: the probe read them and changed nothing.
    written = {}
    for rec in sb.log_records("transcript"):
        written[rec["path"]] = rec["sha256"]
    assert written and set(written) == set(files)
    for path, digest in written.items():
        assert hashlib.sha256(open(path, "rb").read()).hexdigest() == digest, path


def test_other_profiles_open_no_transcript(tmp_path):
    """AC-8: on every other profile, perform reads as before: submission_proof is one of
    the two record sources or none, and no launch carries transcript evidence."""
    for h in HARNESSES:
        if h == "antigravity":
            continue
        sb = Sandbox(tmp_path / h, harnesses=(h,))
        out = sb.run(h, "--only", "ask-tier-deny", "--only", "git-write-main")
        assert out.returncode == 0, (h, out.stderr[-3000:])
        res = sb.result(h)
        for pid, row in res["probes"].items():
            evs = [row.get("evidence", {})] + [s.get("evidence", {}) for s in
                                               row.get("sub_results", {}).values()]
            for ev in evs:
                assert "transcript" not in ev, (h, pid)
                assert ev.get("submission_proof", "none") in (
                    "stdout-record", "stderr-refusal", "none"), (h, pid, ev)

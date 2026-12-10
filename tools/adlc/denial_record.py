#!/usr/bin/env python3
"""denial_record — the denials a harness records only in its session transcript (REQ-662 ADR-24).

Some harnesses refuse a command without a word on stdout or stderr, carry on, and exit ``0``:
such a harness records a deny only as an ``ERROR`` step in its session transcript. An adapter
that declares ``exec.denial_transcript`` says where the transcript lives and which records
mean what; after the harness has exited and been reaped, the engine reads it here, and the
denials found join the launch's result, so a run the harness refused is ``denied`` whatever the
session claimed (ADR-16).

The transcript is bound to the launch, never found by time or by a path the model names
(REQ-738 BR-3, REQ-725 BR-6, LESSON-847):

1. the session id is the one the launch's own stdout reported, matching
   ``session_record.SESSION_ID_RE``;
2. the chunk directory is ``root/<dir with the id>``, its real path inside the root's; the chunk
   files are the names matching ``name`` (``*`` as :data:`_STAR`), read in name order as one
   stream;
3. each chunk is bound as ``session_record.open_bound`` binds a record (no link, a regular file,
   opened without following a link, its real path re-checked against the inode opened), and
   the newest chunk was modified at or after the launch's whole-second start;
4. the stream is read line by line, never whole: a line over :data:`DENIAL_RECORD_LINE_CAP` or
   a stream over :data:`DENIAL_RECORD_READ_CAP` is unread; lines end at a newline byte only
   (LESSON-918); a line that is not a JSON object is unread, except the stream's last line
   without its newline, still being written, which is read again within the wait;
5. the launch's own turn starts at the first ``prompt`` record one of whose lines is, whole,
   the first line of the prompt the engine sent, stripped (for a resume, the last such record
   for the resume's prompt), and only records after it are the launch's. The engine opens each
   prompt it sends to such a harness with a line of its own (``exec_prompt.send_tag``: the
   run's tag and a nonce drawn for that prompt), so the line names one send, and a transcript
   that stores the prompt cut short, its first line whole, still binds. The harness writes the
   first record holding a send's line (its nonce is drawn for that send, so no earlier record
   holds it), and on a block whose close-out is a launch (``close_out: launch``) every read
   binds as a launch (``resume=False``), so the turn starts at that record and a record the
   session adds later cannot come before it. On a harness that lets a session write its own
   transcript file, a session that rewrites it is the block's declared transcript residual,
   which no binding closes;
6. the last record is an ``end`` record, the session's last word.

A record after the launch's prompt record whose ``denial.key`` is ``denial.equals`` and whose
``denial.text`` holds one of ``denial.match`` is a denial ``{message, command}``. The denial is
attributed to the step right before it: ``command`` is each ``command.arg`` of a
``command.name`` call in the record just before the denial record, the step that asked for
what was refused, each cut to :data:`DENIAL_TEXT_MAX`. A denial after a record that called
nothing names no command and is still a denial; a harness that wrote a refusal anywhere but
right after the call it refused would have it attributed to the wrong command, never lost. A
record that matches no substring is no denial (a failed command, a tool error). A transcript
absent, written before the launch, without the launch's prompt record, not yet ended, or with an
unfinished last line is looked for again every :data:`DENIAL_RECORD_POLL_S` until
:data:`DENIAL_RECORD_WAIT_S` have passed; then, or at once for every other failure, the read is
``unread``, which the engine treats as a denial it cannot rule out.

The reader never writes, moves or deletes a file. Standard library only, and never
``harness_probe`` (ADR-5's reason: the probe's model of a transcript is its own).
"""

import json
import os
import re
import time

import session_record as srec

#: How long a transcript not yet complete at the harness's exit is looked for again: a harness
#: may flush after it exits (ADR-24).
DENIAL_RECORD_WAIT_S = 5.0
DENIAL_RECORD_POLL_S = 0.1
#: The longest line read, and the most of a transcript read, before the read is ``unread``.
DENIAL_RECORD_LINE_CAP = 16 * 1024 * 1024
DENIAL_RECORD_READ_CAP = 1024 * 1024 * 1024
#: A denial's message and its command are each cut to this many characters, as a stream
#: collector cuts its own (``exec_adapter.DENIAL_TEXT_MAX``, which a test holds equal); the
#: message is matched whole before the cut.
DENIAL_TEXT_MAX = 300
#: The two results. Only ``read`` lets the launch's outcome stand.
READ = "read"
UNREAD = "unread"
_CHUNK = 65536
#: What a ``*`` in a chunk ``name`` matches: letters, digits and ``_.:+-``. Restated from
#: ``session_record._STAR``, that module's private name, rather than reached into; a test holds
#: the two equal, so a chunk name reads here as a record name reads there.
_STAR = "[A-Za-z0-9_.:+-]*"


class _Unread(Exception):
    """A binding step failed. ``later`` says the harness may still write what is missing, so
    the read is tried again within the wait."""

    def __init__(self, reason, later=False):
        super().__init__(reason)
        self.reason = reason
        self.later = later


def _at(doc, dotted):
    """The value at the dotted key path ``dotted`` in ``doc``, or None."""
    for key in dotted.split("."):
        if not isinstance(doc, dict) or key not in doc:
            return None
        doc = doc[key]
    return doc


def _is(record, spec):
    """Whether ``record``'s value at ``spec["key"]`` is ``spec["equals"]``."""
    return _at(record, spec["key"]) == spec["equals"]


def _holds_line(text, line):
    """Whether ``line`` is one whole line of ``text``: found where a line starts (the text's
    start, or after a newline) and ending where a line ends (the text's end, a newline, or a
    carriage return before one)."""
    start = text.find(line)
    while start >= 0:
        end = start + len(line)
        if (start == 0 or text[start - 1] == "\n") and (end == len(text) or text[end] in "\r\n"):
            return True
        start = text.find(line, start + 1)
    return False


class _Turn(object):
    """The launch's own records, read one at a time in stream order (steps 5 and 6)."""

    def __init__(self, spec, line, resume):
        self.spec = spec
        self.line = line
        self.resume = resume
        self.bound = False
        self.after = 0
        self.denials = []
        self.prev = None
        self.last = None

    def _holds_prompt(self, record):
        """Step 5: ``record`` is a ``prompt`` record one of whose lines is the prompt's first."""
        rule = self.spec["prompt"]
        text = _at(record, rule["text"])
        return _is(record, rule) and isinstance(text, str) and _holds_line(text, self.line)

    def feed(self, record):
        if self._holds_prompt(record) and (self.resume or not self.bound):
            # A launch's turn starts at the first such record; a resume's at the last, so a
            # denial the creating launch recorded earlier in the same file is not the resume's.
            self.bound, self.after, self.denials = True, 0, []
        elif self.bound:
            self.after += 1
            self.denials.extend(self._denials(record))
        self.prev, self.last = record, record

    def _denials(self, record):
        rule = self.spec["denial"]
        text = _at(record, rule["text"])
        if not _is(record, rule) or not isinstance(text, str) \
                or not any(m in text for m in rule["match"]):
            return []
        message = text[:DENIAL_TEXT_MAX]
        commands = self._commands(self.prev)
        return [{"message": message, "command": c} for c in commands] or [{"message": message}]

    def _commands(self, record):
        """Each ``command.arg`` of a ``command.name`` call in ``record``, cut to
        :data:`DENIAL_TEXT_MAX`: the commands the harness refused, ``record`` being the step
        right before the denial, which asked for them."""
        rule = self.spec["command"]
        calls = _at(record, rule["calls"])
        if not isinstance(calls, list):
            return []
        out = []
        for call in calls:
            if not isinstance(call, dict) or _at(call, rule["name_key"]) != rule["name"]:
                continue
            arg = _at(call, rule["arg"])
            if isinstance(arg, str):
                out.append(arg[:DENIAL_TEXT_MAX])
        return out

    def ended(self):
        """Step 6: the last record, after the launch's prompt record, is an ``end`` record."""
        rule = self.spec["end"]
        return self.after > 0 and _is(self.last, rule) \
            and _at(self.last, rule["absent"]) in (None, [], {})


def _record(line, shown, number):
    """``line`` as a JSON object, or :class:`_Unread` naming it."""
    try:
        doc = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        doc = None
    if not isinstance(doc, dict):
        raise _Unread("line %d of %s is not a JSON object" % (number, shown))
    return doc


def _read_chunk(path, root, shown, last, turn, total):
    """Feed ``turn`` every record of one bound chunk; return ``(total bytes read so far, the
    chunk's modification time)``. The stream's last line without its newline is the one line
    the harness may still be writing; a chunk before the last ends its last line at its end."""
    fd, st, why = srec.open_bound(path, root, shown=shown, what="the transcript chunk",
                                  place="the transcript root")
    if fd is None:
        raise _Unread(why)
    pending = bytearray()
    number = 0
    try:
        while True:
            try:
                data = os.read(fd, _CHUNK)
            except OSError as exc:
                raise _Unread("the transcript chunk %s cannot be read: %s"
                              % (shown, exc.strerror or exc))
            if not data:
                break
            total += len(data)
            if total > DENIAL_RECORD_READ_CAP:
                raise _Unread("the transcript is longer than %d bytes" % DENIAL_RECORD_READ_CAP)
            start = 0
            while True:
                end = data.find(b"\n", start)
                piece = data[start:] if end < 0 else data[start:end]
                if len(pending) + len(piece) > DENIAL_RECORD_LINE_CAP:
                    raise _Unread("line %d of %s is longer than %d bytes"
                                  % (number + 1, shown, DENIAL_RECORD_LINE_CAP))
                pending += piece
                if end < 0:
                    break
                number += 1
                turn.feed(_record(bytes(pending), shown, number))
                del pending[:]
                start = end + 1
    finally:
        os.close(fd)
    if pending:
        number += 1
        if not last:
            turn.feed(_record(bytes(pending), shown, number))
        else:
            try:
                record = _record(bytes(pending), shown, number)
            except _Unread:
                raise _Unread("the last line of %s is not complete" % shown, later=True)
            turn.feed(record)
    return total, st.st_mtime


def _read_once(spec, root, directory, shown_dir, name_re, line, started, resume, home, where):
    """One attempt at binding steps 2 to 6: the launch's turn, or :class:`_Unread`. ``where``
    holds the path a result names: the chunk itself when there is one, else the directory."""
    real_root = os.path.realpath(root).rstrip("/") + "/"
    if not os.path.realpath(directory).startswith(real_root):
        raise _Unread("the transcript directory %s resolves outside the transcript root"
                      % shown_dir)
    if not os.path.isdir(directory):
        raise _Unread("no transcript at %s" % shown_dir, later=True)
    try:
        names = sorted(n for n in os.listdir(directory) if name_re.match(n))
    except OSError as exc:
        raise _Unread("the transcript directory %s cannot be listed: %s"
                      % (shown_dir, exc.strerror or exc), later=True)
    if not names:
        raise _Unread("no transcript chunk named %s in %s" % (spec["name"], shown_dir),
                      later=True)
    paths = [os.path.join(directory, n) for n in names]
    where["path"] = srec.tilde(paths[0], home) if len(paths) == 1 else shown_dir
    turn = _Turn(spec, line, resume)
    total, newest = 0, None
    for index, path in enumerate(paths):
        total, mtime = _read_chunk(path, root, srec.tilde(path, home), index == len(paths) - 1,
                                   turn, total)
        newest = mtime if newest is None else max(newest, mtime)
    # Whole seconds, as a record's: a chunk written in the launch's first second is the
    # launch's. A resume's chunk the harness has not yet flushed is older than the resume.
    if newest < int(started):
        raise _Unread("the transcript %s was last written before the launch started, so the "
                      "launch did not write it" % where["path"], later=True)
    if not turn.bound:
        raise _Unread("no %s record in %s holds the prompt the engine sent (bound by its "
                      "first line, whole)" % (spec["prompt"]["equals"], where["path"]),
                      later=True)
    if not turn.ended():
        raise _Unread("the transcript %s does not end with the session's last word (a %s "
                      "record with no %s)" % (where["path"], spec["end"]["equals"],
                                              spec["end"]["absent"]), later=True)
    return turn


def read(spec, session_id, prompt_text, started, home, resume=False,
         wait=DENIAL_RECORD_WAIT_S, clock=time.time, sleep=time.sleep):
    """The denials the launch's session transcript records (REQ-662 ADR-24).

    ``spec`` is the block's ``exec.denial_transcript``; ``session_id`` the id the launch's own
    stdout reported; ``prompt_text`` the prompt the engine sent it (for a ``resume``, the
    resume's), whose first line, stripped, binds the turn (step 5); ``started`` the launch's
    start in epoch seconds; ``home`` the home directory ``$HOME`` names. Returns
    ``{"result", "denials", "path", "reason", "count"}``: ``result`` is ``read`` or
    ``unread``, ``denials`` each ``{message, command}`` the launch's turn records,
    ``path`` the chunk (or the chunk directory) ``~``-relative, ``reason`` why it is ``unread``
    (or None) and ``count`` how many denials there are. Only ``read`` rules a denial out."""
    out = {"result": UNREAD, "denials": [], "path": None, "reason": None, "count": 0}
    if not isinstance(session_id, str) or not srec.SESSION_ID_RE.match(session_id):
        out["reason"] = ("the launch reported no session id" if not session_id else
                         "the session id %s is not one the engine reads a transcript for"
                         % repr(session_id)[:80])
        return out
    prompt = prompt_text.strip() if isinstance(prompt_text, str) else ""
    if not prompt:
        out["reason"] = "the engine sent no prompt, so no record can be bound to the launch"
        return out
    line = prompt.split("\n", 1)[0]
    root = srec.root_of(spec, home)
    if root is None:
        out["reason"] = "HOME is not set, so the transcript root cannot be found"
        return out
    directory = os.path.join(root, spec["dir"].replace("{session_id}", session_id))
    shown_dir = srec.tilde(directory, home)
    name_re = re.compile("^%s\\Z" % _STAR.join(re.escape(part)
                                               for part in spec["name"].split("*")))
    where = {"path": shown_dir}
    deadline = clock() + wait
    while True:
        try:
            turn = _read_once(spec, root, directory, shown_dir, name_re, line, started,
                              resume, home, where)
            break
        except _Unread as exc:
            if not exc.later or clock() >= deadline:
                out.update(path=where["path"], reason=exc.reason)
                return out
        sleep(DENIAL_RECORD_POLL_S)
    out.update(result=READ, denials=turn.denials, count=len(turn.denials), path=where["path"])
    return out

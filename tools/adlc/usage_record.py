#!/usr/bin/env python3
"""usage_record — an exec session's own token usage, per phase, from its transcript (REQ-742).

The exec engine runs a whole ``/proceed`` in one harness session. The run-outcome line's
``phaseAgents`` (REQ-742 BR-4) needs that session's tokens per phase, and the only record of
them that the harness itself wrote is its session transcript: an adapter that declares
``exec.usage_transcript`` (``harness_adapter._exec_usage_transcript``) says where it lives and
which records carry usage. After the harness has exited, the engine reads it here.

The transcript is bound to the launch, never found by time or by a path the model names
(REQ-738 BR-3, LESSON-847, LESSON-934):

1. the session id is the one the launch's own stdout reported, matching
   ``session_record.SESSION_ID_RE``;
2. the file is ``root/<dir>/<name>``, ``name`` holding the session id, ``dir`` one directory
   level matched by its pattern (``*`` as ``session_record._STAR``); exactly one such file
   must exist, inside the root by real path;
3. it is bound as ``session_record.open_bound`` binds a record (no link, a regular file,
   opened without following a link, its real path re-checked against the inode opened), and
   it was modified at or after the launch's whole-second start;
4. it is read line by line, never whole: a line over :data:`USAGE_LINE_CAP` or a file over
   :data:`USAGE_READ_CAP` is unread. A line that is not a JSON object is skipped and counted:
   usage is telemetry, and one bad line does not void the rest (LESSON-334).

A record whose ``record.key`` is ``record.equals`` and that carries an ``id``, a
``timestamp`` and a ``usage`` object is a usage record. Its tokens are the sum of the
declared ``fields`` that are non-negative integers. A harness that writes one message's usage
on several records (Claude Code does) gives them one id: each id is counted once, by its last
record. Records are attributed to phases by ``run_outcome.phase_intervals``, the interval
rule the run-outcome line's ``phaseSeconds`` uses; a record outside every completed
interval (the phase in progress at the terminal) is counted as unattributed, never guessed.

The reader never writes, moves or deletes a file, and never raises to its caller for a
transcript it cannot use: the engine records nothing and logs one line. Standard library only.
"""

import importlib.util
import json
import os
import re

import session_record as srec

#: The longest line read, and the most of a transcript read, before the read is ``unread``.
USAGE_LINE_CAP = 16 * 1024 * 1024
USAGE_READ_CAP = 1024 * 1024 * 1024
#: The two results.
READ = "read"
UNREAD = "unread"
#: The one agent name the engine writes for the session's own usage.
SESSION_AGENT = "session"
_CHUNK = 65536
#: What a ``*`` in ``dir`` matches: ``session_record._STAR``'s charset, restated rather than
#: reached into (a test holds them equal).
_STAR = "[A-Za-z0-9_.:+-]*"


def _at(doc, dotted):
    for key in dotted.split("."):
        if not isinstance(doc, dict) or key not in doc:
            return None
        doc = doc[key]
    return doc


def _dir_regex(pattern):
    return re.compile("^%s$" % _STAR.join(re.escape(bit) for bit in pattern.split("*")))


def _unread(reason, path=None):
    return {"result": UNREAD, "records": [], "path": path, "reason": reason, "skipped": 0}


def locate(spec, root, session_id):
    """``(path, None)`` for the one transcript file the declaration names for ``session_id``,
    or ``(None, reason)``."""
    name = spec["name"].replace("{session_id}", session_id)
    real_root = os.path.realpath(root)
    inside = real_root.rstrip("/") + "/"
    places = [root]
    if spec["dir"]:
        pattern = _dir_regex(spec["dir"])
        try:
            listed = sorted(os.listdir(root))
        except OSError as exc:
            return None, "the transcript root cannot be listed: %s" % (exc.strerror or exc)
        places = [os.path.join(root, d) for d in listed if pattern.match(d)
                  and os.path.realpath(os.path.join(root, d)).startswith(inside)]
    found = [os.path.join(p, name) for p in places if os.path.lexists(os.path.join(p, name))]
    if not found:
        return None, "no transcript for session %s under the root" % session_id
    if len(found) > 1:
        return None, "%d transcripts for session %s under the root: none is read" % (
            len(found), session_id)
    return found[0], None


def _lines(fd):
    """Each complete line of the open file, as bytes; raises ``ValueError`` past a cap."""
    buf = b""
    total = 0
    while True:
        chunk = os.read(fd, _CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > USAGE_READ_CAP:
            raise ValueError("the transcript is over %d bytes" % USAGE_READ_CAP)
        buf += chunk
        while True:
            nl = buf.find(b"\n")
            if nl < 0:
                break
            line, buf = buf[:nl], buf[nl + 1:]
            yield line
        if len(buf) > USAGE_LINE_CAP:
            raise ValueError("a transcript line is over %d bytes" % USAGE_LINE_CAP)
    # A last line without its newline may still be being written: it is not read.


def tokens_of(usage, fields):
    """The sum of the declared counts that are non-negative integers (never a bool)."""
    if not isinstance(usage, dict):
        return None
    total = 0
    seen = False
    for key in fields:
        value = usage.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            total += value
            seen = True
    return total if seen else None


def read(spec, session_id, home, started):
    """The usage records of the launch's session: ``{result, records, path, reason, skipped}``,
    ``records`` a list of ``(timestamp text, tokens)``, one per message id, in first-seen
    order. ``home`` expands ``$HOME/``; ``started`` is the launch's start in epoch seconds."""
    if not isinstance(session_id, str) or not srec.SESSION_ID_RE.match(session_id):
        return _unread("the launch reported no usable session id")
    if not home or not os.path.isabs(home):
        return _unread("no home directory to find the transcript under")
    root = os.path.join(home, spec["root"][len("$HOME/"):])
    path, why = locate(spec, root, session_id)
    if path is None:
        return _unread(why)
    shown = srec.tilde(path, home)
    fd, _st, why = srec.open_bound(path, root, shown=shown, started=started,
                                   what="the transcript", place="the transcript root")
    if fd is None:
        return _unread(why, shown)
    by_id = {}
    order = []
    skipped = 0
    key, equals = spec["record"]["key"], spec["record"]["equals"]
    try:
        for raw in _lines(fd):
            if not raw.strip():
                continue
            try:
                record = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                skipped += 1
                continue
            if not isinstance(record, dict) or _at(record, key) != equals:
                continue
            ident = _at(record, spec["id"])
            stamp = _at(record, spec["timestamp"])
            tokens = tokens_of(_at(record, spec["usage"]), spec["fields"])
            if not isinstance(ident, str) or not ident or not isinstance(stamp, str) or tokens is None:
                skipped += 1
                continue
            if ident not in by_id:
                order.append(ident)
            by_id[ident] = (stamp, tokens)
    except (OSError, ValueError) as exc:
        return _unread("the transcript %s could not be read whole: %s" % (shown, exc), shown)
    finally:
        os.close(fd)
    return {"result": READ, "records": [by_id[i] for i in order], "path": shown,
            "reason": None, "skipped": skipped}


def load_run_outcome(toolkit):
    """``tools/delegate/run_outcome.py`` of ``toolkit``, loaded by path (it is not a package)."""
    path = os.path.join(toolkit, "tools", "delegate", "run_outcome.py")
    spec = importlib.util.spec_from_file_location("run_outcome", path)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load %s" % path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def attribute(records, started_at, history, run_outcome):
    """``({phase: tokens}, unattributed)``: each record added to the phase whose interval
    (``run_outcome.phase_intervals``, half-open ``(start, end]``) holds its timestamp. A
    record whose timestamp does not parse, or that falls in no completed interval, is
    counted in ``unattributed``."""
    intervals = run_outcome.phase_intervals(started_at, history)
    by_phase = {}
    unattributed = 0
    for stamp, tokens in records:
        at = run_outcome._whole(run_outcome._parse_iso(stamp))  # the intervals' own whole seconds
        phase = None
        if at is not None:
            for p, start, end in intervals:
                if start < at <= end:
                    phase = p
                    break
        if phase is None:
            unattributed += 1
            continue
        by_phase[phase] = by_phase.get(phase, 0) + tokens
    return by_phase, unattributed


def entries(by_phase):
    """The ``record-agent-usage`` input: one ``session`` entry per phase, in phase order."""
    return [{"phase": p, "agent": SESSION_AGENT, "tokens": by_phase[p]} for p in sorted(by_phase)]

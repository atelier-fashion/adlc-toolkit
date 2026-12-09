#!/usr/bin/env python3
"""session_record — the version a launch's own session record names (REQ-738).

The exec verdict (REQ-662 BR-11) is evidence for the version ``<binary> --version`` reports,
and only while that is the version running the session. An adapter that declares
``exec.session_record`` says where its harness files each session's record and which field
of the record's first line names the version of the process that created the session. After
every launch the engine reads that field here and compares it with the version the gate that
admitted the launch read: a difference is ``version-moved``, and a record that cannot be read
or bound to the launch is ``version-unconfirmed``. Neither is ever a match.

The record is bound to the launch the way REQ-725 BR-6 binds a probe transcript: the
session id is the one the launch's own stdout reported and must match ``SESSION_ID_RE``; the
file is looked for only in the dated directories the declaration names, for the dates of the
launch's start and of the read (the root itself where it names none), or, where the harness
files each session in a directory of its own (REQ-662 ADR-12), only in the sub-directories of
those whose name the declaration gives the session id; exactly one file may match; its real
path lies inside the real path of the declared root; it is a regular file, opened without
following a link; it was modified at or after the launch started; and only its first line is
read, at most ``SESSION_RECORD_READ_CAP`` bytes. The file is never written, moved or deleted.

Standard library only.
"""

import json
import os
import re
import stat
import time

#: The most of a record's first line that is read. A codex-cli 0.166.0 first record is about
#: 20 KiB (its ``base_instructions``), so this leaves room, and a longer one is refused by name.
SESSION_RECORD_READ_CAP = 1024 * 1024
#: How long a record absent at the harness's exit is looked for again before it reads absent.
SESSION_RECORD_WAIT_S = 2.0
SESSION_RECORD_POLL_S = 0.1
#: How far a time zone's date can stand from UTC's: UTC-12 to UTC+14. The dated directory is
#: named for the session's start in the harness's own zone, which may not be the engine's.
_ZONE_SPAN_S = 14 * 3600
#: A first line still being written is read again within the wait, not refused at once.
_UNFINISHED = ("is empty", "is not complete")
#: A session id the engine will put in a file name (REQ-725 BR-6's rule). ``\Z``, not ``$``,
#: which would also admit a trailing newline.
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9-]{1,64}\Z")
#: A version the record may name. Anything else, a control character or a line of prose among
#: them, is refused unread: the version reaches notes and a dashboard a person reads
#: (LESSON-917).
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}\Z")
#: What the declared name's ``*`` may stand for: Codex's local timestamp, and nothing that
#: could carry a control character into a path a person reads.
_STAR = "[A-Za-z0-9_.:+-]*"
#: The results a read can have. Only ``match`` lets the launch's outcome stand.
MATCH = "match"
MOVED = "version-moved"
UNCONFIRMED = "version-unconfirmed"
RESULTS = (MATCH, MOVED, UNCONFIRMED)
#: The keys an ``exec.session_record`` block holds, every one required.
KEYS = ("root", "dirs", "name", "record_type", "id_key", "version_key", "reported_as")


def _unread(version):
    """REQ-654's unread version: not a string, empty, or ``unknown``. It matches nothing."""
    return not isinstance(version, str) or version.strip().lower() in ("", "unknown")


def tilde(path, home):
    """``path`` with the home directory written ``~``, for a record a person reads."""
    if home and (path == home or path.startswith(home.rstrip("/") + "/")):
        return "~" + path[len(home.rstrip("/")):]
    return path


def root_of(spec, home):
    """The declared root, ``$HOME/...`` expanded with ``home``; None without a home."""
    if not home or not os.path.isabs(home):
        return None
    return os.path.join(home, spec["root"][len("$HOME/"):])


def dated_dirs(spec, root, instants):
    """The dated directories under ``root`` for each instant: its local date and every date it
    has in some time zone (UTC-12 to UTC+14), de-duplicated in first-seen order, so a harness
    whose zone is not the engine's is still found (the declared ``dirs`` is a ``strftime``
    pattern of ``%Y``, ``%m``, ``%d`` and ``/``). An empty ``dirs`` names no dated directory:
    the records sit under ``root`` itself, whatever the instants (REQ-662 ADR-12)."""
    if not spec["dirs"]:
        return [root]
    out = []
    for instant in instants:
        for stamp in (time.localtime(instant), time.gmtime(instant),
                      time.gmtime(instant - _ZONE_SPAN_S), time.gmtime(instant + _ZONE_SPAN_S)):
            path = os.path.join(root, time.strftime(spec["dirs"], stamp))
            if path not in out:
                out.append(path)
    return out


def layout(spec):
    """The declared ``name`` as ``(session directory, file name)``. The session directory is
    the part before the one ``/`` a per-session layout holds (REQ-662 ADR-12), whose name
    carries ``{session_id}``, or ``""`` when the record is a file of the dated directory."""
    directory, _, name = spec["name"].rpartition("/")
    return directory, name


def _part_regex(text, session_id):
    """``text`` as a full-match pattern: ``{session_id}`` is ``session_id``, ``*`` is a run of
    letters, digits and ``_.:+-`` (``_STAR``), and everything else is literal."""
    def part(bit_text):
        return _STAR.join(re.escape(bit) for bit in bit_text.split("*"))
    return re.compile("^%s$" % re.escape(session_id).join(
        part(piece) for piece in text.split("{session_id}")))


def name_regex(spec, session_id):
    """The file name the declaration names for ``session_id``: ``*`` is a run of letters,
    digits and ``_.:+-`` (``_STAR``); everything else is literal. Under a per-session layout
    this is the file inside the session directory (:func:`layout`)."""
    return _part_regex(layout(spec)[1], session_id)


def _listing(directory):
    """The names in ``directory``, sorted, or ``[]`` when it cannot be listed."""
    try:
        return sorted(os.listdir(directory))
    except OSError:
        return []


def candidates(spec, root, session_id, instants):
    """Every file in the dated directories whose name matches, by real path, de-duplicated.
    Under a per-session layout the file is looked for only in the dated directory's
    sub-directories whose name the declaration gives ``session_id``."""
    session_dir, _ = layout(spec)
    pattern = name_regex(spec, session_id)
    dir_pattern = _part_regex(session_dir, session_id) if session_dir else None
    found = []
    real_root = os.path.realpath(root)
    inside = real_root + os.sep
    for directory in dated_dirs(spec, root, instants):
        real = os.path.realpath(directory)
        if not (real.startswith(inside) or (not spec["dirs"] and real == real_root)):
            # A dated directory linked out of the root is not listed (BR-3).
            continue
        places = [directory]
        if dir_pattern is not None:
            # A session directory linked out of the root is not listed either.
            places = [os.path.join(directory, name) for name in _listing(directory)
                      if dir_pattern.match(name)
                      and os.path.realpath(os.path.join(directory, name)).startswith(inside)]
        for place in places:
            for name in _listing(place):
                if pattern.match(name):
                    path = os.path.join(place, name)
                    if os.path.realpath(path) not in [os.path.realpath(p) for p in found]:
                        found.append(path)
    return found


def _at(doc, dotted):
    for key in dotted.split("."):
        if not isinstance(doc, dict) or key not in doc:
            return None
        doc = doc[key]
    return doc


def read_first(path, root, started, cap=SESSION_RECORD_READ_CAP, shown=None):
    """``(record, None)`` for the bound file's first line as a JSON object, or
    ``(None, reason)``. ``started`` is the launch's start in epoch seconds; ``shown`` is how a
    reason names the file (its ``~``-relative path), ``path`` itself by default."""
    name = shown or path
    real_root = os.path.realpath(root)
    real = os.path.realpath(path)
    if not real.startswith(real_root.rstrip("/") + "/"):
        return None, "the record %s resolves outside the sessions root" % name
    try:
        st = os.lstat(path)
    except OSError as exc:
        return None, "the record %s cannot be read: %s" % (name, exc.strerror or exc)
    if stat.S_ISLNK(st.st_mode):
        return None, "the record %s is a symbolic link" % name
    if not stat.S_ISREG(st.st_mode):
        return None, "the record %s is not a regular file" % name
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
    except OSError as exc:
        return None, "the record %s cannot be opened: %s" % (name, exc.strerror or exc)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None, "the record %s is not a regular file" % name
        # The file opened is the one checked: a directory above it swapped for a link after
        # the real-path check would open another file, which this refuses.
        real = os.path.realpath(path)
        try:
            checked = os.stat(real)
        except OSError:
            checked = None
        if not real.startswith(real_root.rstrip("/") + "/") or checked is None \
                or (checked.st_dev, checked.st_ino) != (st.st_dev, st.st_ino):
            return None, "the record %s changed while it was opened" % name
        # Whole seconds: a file system that keeps a whole-second mtime stamps a record written
        # in the launch's first second with that second.
        if st.st_mtime < int(started):
            return None, ("the record %s was last written before the launch started, so the "
                          "launch did not write it" % name)
        data = b""
        while len(data) <= cap and b"\n" not in data:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            data += chunk
    finally:
        os.close(fd)
    line, newline, _ = data.partition(b"\n")
    if len(line) > cap:
        return None, "the record's first line is longer than %d bytes" % cap
    if not newline and not line:
        return None, "the record %s is empty" % name
    if not newline:
        return None, "the record's first line is not complete"
    try:
        doc = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None, "the record's first line is not JSON"
    if not isinstance(doc, dict):
        return None, "the record's first line is not a JSON object"
    return doc, None


def locate(spec, root, session_id, instants, wait=SESSION_RECORD_WAIT_S,
           poll=SESSION_RECORD_POLL_S, clock=time.time, sleep=time.sleep):
    """``(path, None)`` for the one file filed for ``session_id`` in the dated directories of
    ``instants`` and of the read, or ``(None, reason)``. A record absent at the first look is
    looked for again until ``wait`` seconds have passed."""
    deadline = clock() + wait
    while True:
        found = candidates(spec, root, session_id, tuple(instants) + (clock(),))
        if len(found) == 1:
            return found[0], None
        if len(found) > 1:
            return None, "%d session records match session %s" % (len(found), session_id)
        if clock() >= deadline:
            return None, ("no session record for session %s under %s within %gs"
                          % (session_id, spec["root"], wait))
        sleep(poll)


def check(spec, session_id, started, checked, home, wait=SESSION_RECORD_WAIT_S,
          clock=time.time, sleep=time.sleep, created=None):
    """Read the version ``session_id``'s record names and compare it with ``checked``.

    Returns ``{"result", "version", "record", "reason"}``: ``result`` is one of ``RESULTS``,
    ``version`` the version the record names (or None), ``record`` its ``~``-relative path (or
    None) and ``reason`` why the result is not ``match`` (or None). ``started`` is the launch's
    start in epoch seconds, which the record must have been written at or after; ``created``
    the start of the launch that created the session, when that was an earlier launch (a
    resume appends to the file the session was filed under on its first day); ``checked`` the
    version the gate read from ``--version``."""
    out = {"result": UNCONFIRMED, "version": None, "record": None, "reason": None}
    if not isinstance(session_id, str) or not SESSION_ID_RE.match(session_id):
        out["reason"] = ("the launch reported no session id" if not session_id else
                         "the session id %r is not one the engine reads a record for"
                         % session_id[:80])
        return out
    root = root_of(spec, home)
    if root is None:
        out["reason"] = "HOME is not set, so the sessions root cannot be found"
        return out
    deadline = clock() + wait
    instants = (started,) if created is None else (created, started)
    while True:
        path, why = locate(spec, root, session_id, instants, max(0.0, deadline - clock()),
                           clock=clock, sleep=sleep)
        if path is None:
            out["reason"] = why
            return out
        out["record"] = tilde(path, home)
        doc, why = read_first(path, root, started, shown=out["record"])
        if doc is not None:
            break
        if not why.endswith(_UNFINISHED) or clock() >= deadline:
            out["reason"] = why
            return out
        sleep(SESSION_RECORD_POLL_S)
    if doc.get("type") != spec["record_type"]:
        out["reason"] = "the record's first line is not a %s record" % spec["record_type"]
        return out
    if _at(doc, spec["id_key"]) != session_id:
        out["reason"] = "the record's first line names another session"
        return out
    version = _at(doc, spec["version_key"])
    if not isinstance(version, str) or not version.strip():
        out["reason"] = "the record's first line has no %s" % spec["version_key"]
        return out
    if not VERSION_RE.match(version):
        out["reason"] = "the record's %s is not a version string" % spec["version_key"]
        return out
    out["version"] = version
    if _unread(checked):
        out["reason"] = ("the gate that admitted the launch read no version (%r), and an unread "
                         "version matches nothing" % (checked,))
        return out
    reported = spec["reported_as"].replace("{version}", version)
    if reported != checked:
        out["result"] = MOVED
        out["reason"] = ("the session ran on %s by its own record, and the verdict that admitted "
                         "it checked %s" % (reported, checked if checked.isprintable()
                                            else repr(checked)))
        return out
    out["result"] = MATCH
    return out

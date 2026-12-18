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

That is the ``json-first-line`` format, every declaration's default. A declaration may name
``format: log-lines`` instead (REQ-662 ADR-25): the harness writes a log per launch under the
root, named for no session, so the file is bound by its content, a line naming the session and
one naming the version. :func:`validate` holds each format's keys and ``log-lines``' own rules,
and :func:`read_log_lines` reads it. :func:`open_bound` is the binding both formats share, and
``denial_record`` (REQ-662 ADR-24) binds a session transcript's chunks with it.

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
#: The keys an ``exec.session_record`` block of format ``json-first-line`` holds, every one
#: required (``format`` itself, which defaults to it, may be left out).
KEYS = ("root", "dirs", "name", "record_type", "id_key", "version_key", "reported_as")
#: ``exec.session_record.format`` (REQ-662 ADR-25): how the record is found and read.
JSON_FIRST_LINE = "json-first-line"
LOG_LINES = "log-lines"
FORMATS = (JSON_FIRST_LINE, LOG_LINES)
FORMAT_DEFAULT = JSON_FIRST_LINE
#: The keys a ``log-lines`` block holds, every one required but :data:`LOG_LINES_OPTIONAL`.
#: ``id_lines`` are the literal prefixes of a line naming the session, each holding
#: ``{session_id}`` once; ``version_line`` the literal prefix of the line whose remainder is the
#: version; ``line_header`` the header each line opens with, read before them.
LOG_LINES_KEYS = ("root", "dirs", "name", "format", "id_lines", "version_line", "line_header",
                  "reported_as")
LOG_LINES_OPTIONAL = ("line_header",)
#: ``line_header``'s values: ``none`` (the default), a line is read from its start; ``glog``, a
#: line is read only when it opens with :data:`LOG_HEADER_GLOG`, and from after it.
LINE_HEADERS = ("none", "glog")
LINE_HEADER_DEFAULT = "none"
#: The glog header (``I1209 05:15:29.069695      40 server.go:3178] ``): the engine's one
#: constant, never read from a block, so no adapter supplies a regular expression (REQ-662
#: ADR-25). ASCII only: a digit or a space is the ASCII one.
LOG_HEADER_GLOG = re.compile(r"^[IWEF]\d{4} \d{2}:\d{2}:\d{2}\.\d+ +\d+ [^\]\s]+\] ", re.ASCII)
#: A ``log-lines`` file name: exactly one ``*`` (validated apart) among letters, digits and
#: ``._-``, so no ``/``, ``[``, ``]``, ``?`` or placeholder.
_LOG_NAME_RE = re.compile(r"^[A-Za-z0-9_.*-]+\Z")


class SpecError(ValueError):
    """A malformed ``exec.session_record`` declaration. ``key`` names the key at fault, below
    ``exec.session_record``; the loader reports it as an ``AdapterError`` on that field."""

    def __init__(self, key, reason):
        self.key = key
        self.reason = reason
        super().__init__("%s: %s" % (key, reason))


def format_of(spec):
    """The declaration's ``format``: ``json-first-line`` when it names none."""
    return spec.get("format", FORMAT_DEFAULT)


def line_header_of(spec):
    """A ``log-lines`` declaration's ``line_header``: ``none`` when it names none."""
    return spec.get("line_header", LINE_HEADER_DEFAULT)


def validate(spec, fmt):
    """Hold the declaration ``spec`` to the keys of format ``fmt``, and a ``log-lines`` one to
    that format's own rules (REQ-662 ADR-25); raises :class:`SpecError` naming the key. The
    loader reads ``format`` and passes it here, then holds ``root``, ``dirs`` and
    ``reported_as``, which both formats share, and ``json-first-line``'s ``name`` and key paths,
    whose rules are REQ-738 BR-1's, unchanged.

    Under ``log-lines``: ``record_type``, ``id_key`` and ``version_key`` are refused; ``dirs``
    is empty, the logs being files of the root itself; ``name`` holds exactly one ``*`` and no
    ``{session_id}`` (the file is bound by its content); ``id_lines`` is a non-empty list of
    strings each holding ``{session_id}`` once and no other placeholder; ``version_line`` is a
    non-empty string with no ``{``; ``line_header``, if present, is one of
    :data:`LINE_HEADERS`, never a pattern."""
    if fmt == JSON_FIRST_LINE:
        allowed, required = set(KEYS) | {"format"}, KEYS
    else:
        allowed = set(LOG_LINES_KEYS)
        required = tuple(k for k in LOG_LINES_KEYS if k not in LOG_LINES_OPTIONAL)
    for key in spec:
        if key not in allowed:
            if key in KEYS:
                raise SpecError(key, "is read only with format: %s: a %s record is bound by its "
                                "content, not by the keys of a JSON first line (REQ-662 ADR-25)"
                                % (JSON_FIRST_LINE, fmt))
            raise SpecError(key, "unknown key (the schema has %s)" % ", ".join(sorted(allowed)))
    for key in required:
        if key not in spec:
            raise SpecError(key, "is required")
        if key == "dirs":
            if not isinstance(spec[key], str):
                raise SpecError(key, "must be a string (empty when the records sit under root "
                                "itself)")
            continue
        if key == "id_lines":
            continue
        if not isinstance(spec[key], str) or not spec[key]:
            raise SpecError(key, "must be a non-empty string")
    if fmt == LOG_LINES:
        _validate_log_lines(spec)


def _validate_log_lines(spec):
    if spec["dirs"]:
        raise SpecError("dirs", "%r must be empty under format: %s: the logs are files of root "
                        "itself, and no dated directory is read (REQ-662 ADR-25)"
                        % (spec["dirs"], LOG_LINES))
    name = spec["name"]
    if "{session_id}" in name:
        raise SpecError("name", "%r holds {session_id}: a %s record is bound by its content, "
                        "and its file name names no session (REQ-662 ADR-25)" % (name, LOG_LINES))
    if not _LOG_NAME_RE.match(name) or name.count("*") != 1:
        raise SpecError("name", "%r must hold exactly one `*` and otherwise letters, digits, "
                        "`.`, `_` and `-`: no `/`, `[`, `]`, `?` or placeholder (REQ-662 ADR-25)"
                        % name)
    lines = spec["id_lines"]
    if not isinstance(lines, list) or not lines:
        raise SpecError("id_lines", "must be a non-empty list of the prefixes of a line that "
                        "names the session (REQ-662 ADR-25)")
    for k, line in enumerate(lines):
        key = "id_lines[%d]" % k
        if not isinstance(line, str) or not line:
            raise SpecError(key, "must be a non-empty string")
        rest = line.replace("{session_id}", "")
        if line.count("{session_id}") != 1 or "{" in rest or "}" in rest:
            raise SpecError(key, "%r must hold {session_id} once and no other placeholder: the "
                            "line is the launch's own session's (REQ-662 ADR-25)" % line)
    if "{" in spec["version_line"]:
        raise SpecError("version_line", "%r holds `{`: it is a literal prefix, and what follows "
                        "it on the line is the version (REQ-662 ADR-25)" % spec["version_line"])
    if "line_header" in spec and spec["line_header"] not in LINE_HEADERS:
        raise SpecError("line_header", "%r is not one of %s: the header is the engine's "
                        "constant (LOG_HEADER_GLOG), never a pattern read from the block "
                        "(REQ-662 ADR-25)" % (spec["line_header"], ", ".join(LINE_HEADERS)))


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


def open_bound(path, root, shown=None, started=None, what="the record",
               place="the sessions root"):
    """``(fd, stat, None)`` for ``path`` opened read-only, or ``(None, None, reason)``: its
    real path lies inside the real path of ``root``; it is ``lstat``ed, a link or anything but
    a regular file refused; it is opened without following a link and without blocking,
    ``fstat``ed, and its real path re-checked against the inode opened, so a directory above
    it swapped for a link after the first check opens nothing. With ``started`` (epoch
    seconds) it was also modified at or after that whole second. The caller closes ``fd``.

    REQ-738 BR-3's binding, shared by the record's first line (:func:`read_first`), a
    ``log-lines`` log and a session transcript's chunks (``denial_record``, REQ-662 ADR-24).
    ``shown`` is how a reason names the file (its ``~``-relative path), ``what`` the noun before
    it and ``place`` the root's name."""
    name = shown or path
    real_root = os.path.realpath(root)
    real = os.path.realpath(path)
    if not real.startswith(real_root.rstrip("/") + "/"):
        return None, None, "%s %s resolves outside %s" % (what, name, place)
    try:
        st = os.lstat(path)
    except OSError as exc:
        return None, None, "%s %s cannot be read: %s" % (what, name, exc.strerror or exc)
    if stat.S_ISLNK(st.st_mode):
        return None, None, "%s %s is a symbolic link" % (what, name)
    if not stat.S_ISREG(st.st_mode):
        return None, None, "%s %s is not a regular file" % (what, name)
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
    except OSError as exc:
        return None, None, "%s %s cannot be opened: %s" % (what, name, exc.strerror or exc)
    why = None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            why = "%s %s is not a regular file" % (what, name)
        else:
            # The file opened is the one checked: a directory above it swapped for a link after
            # the real-path check would open another file, which this refuses.
            real = os.path.realpath(path)
            try:
                checked = os.stat(real)
            except OSError:
                checked = None
            if not real.startswith(real_root.rstrip("/") + "/") or checked is None \
                    or (checked.st_dev, checked.st_ino) != (st.st_dev, st.st_ino):
                why = "%s %s changed while it was opened" % (what, name)
            # Whole seconds: a file system that keeps a whole-second mtime stamps a file
            # written in the launch's first second with that second.
            elif started is not None and st.st_mtime < int(started):
                why = ("%s %s was last written before the launch started, so the launch did "
                       "not write it" % (what, name))
    except OSError as exc:
        why = "%s %s cannot be read: %s" % (what, name, exc.strerror or exc)
    if why is not None:
        os.close(fd)
        return None, None, why
    return fd, st, None


def read_first(path, root, started, cap=SESSION_RECORD_READ_CAP, shown=None):
    """``(record, None)`` for the bound file's first line as a JSON object, or
    ``(None, reason)``. ``started`` is the launch's start in epoch seconds; ``shown`` is how a
    reason names the file (its ``~``-relative path), ``path`` itself by default."""
    name = shown or path
    fd, _st, why = open_bound(path, root, shown=name, started=started)
    if fd is None:
        return None, why
    try:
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


def _read_log(path, root, started, header, shown=None, cap=SESSION_RECORD_READ_CAP):
    """``(messages, first, mtime, None)`` for the log ``path``, bound as :func:`open_bound`
    binds it, at or after ``started``; ``(messages, first, mtime, reason)`` for a log longer
    than ``cap``, ``messages`` then being only the lines that end within the cap; or ``(None,
    None, None, reason)`` for a log that cannot be bound or read. At most ``cap`` bytes and one
    more are read, all through the bound descriptor: ``first`` is the head of the first line
    (its first 64 bytes, decoded), ``mtime`` the modification time the descriptor's ``fstat``
    gave. Lines and messages are as :func:`log_messages` reads them."""
    name = shown or path
    fd, st, why = open_bound(path, root, shown=name, started=started, what="the log",
                             place="the log root")
    if fd is None:
        return None, None, None, why
    try:
        data = b""
        while len(data) <= cap:
            chunk = os.read(fd, min(65536, cap + 1 - len(data)))
            if not chunk:
                break
            data += chunk
    except OSError as exc:
        return None, None, None, "the log %s cannot be read: %s" % (name, exc.strerror or exc)
    finally:
        os.close(fd)
    why = None
    if len(data) > cap:
        why = "the log %s is longer than %d bytes, so it was not read whole" % (name, cap)
        data = data[:cap]
    out = []
    for raw in data.split(b"\n")[:-1]:
        line = raw.decode("utf-8", "replace")
        if header == "glog":
            found = LOG_HEADER_GLOG.match(line)
            if not found:
                continue
            line = line[found.end():]
        out.append(line)
    first = data[:64].split(b"\n", 1)[0].decode("utf-8", "replace")
    return out, first, st.st_mtime, why


def log_messages(path, root, started, header, shown=None, cap=SESSION_RECORD_READ_CAP):
    """``(messages, None)``: each line of the bound log ``path`` that is read, as its message,
    or ``(None, reason)``. The file is bound as :func:`open_bound` binds it, at or after
    ``started``, and at most ``cap`` bytes of it are read: a longer log is refused here, since a
    line past the cap could name the session or a second version (:func:`read_log_lines` reads
    such a log to the cap, and skips it when it names no session there). Lines end at a newline
    byte only (LESSON-918), and a last line without one, still being written, is not read.
    Under ``header`` ``glog`` a line is read only when it opens with :data:`LOG_HEADER_GLOG`,
    and its message is what follows the header; under ``none`` the whole line is its
    message."""
    messages, _first, _mtime, why = _read_log(path, root, started, header, shown=shown,
                                              cap=cap)
    if why is not None:
        return None, why
    return messages, None


#: The month, day and time of a glog header (``I1209 05:15:29.069695 ...``): the local time the
#: line was written, with no year.
_GLOG_TIME = re.compile(r"^[IWEF](\d{2})(\d{2}) (\d{2}):(\d{2}):(\d{2})\.", re.ASCII)
#: How far a log's first line may be dated after the log's own modification time: a log
#: begins before its last write, so a year that dates it later is not its year. A day allows for
#: a clock stepped back, or a zone changed, between the two.
_GLOG_AHEAD_S = 24 * 3600
#: How many of the logs a read skipped unread its reason names, when no log names the session.
_UNREAD_SHOWN = 3


def _glog_began(first, reference):
    """The local time, in seconds since the epoch, of the glog header that opens ``first``, the
    head of a log's first line as :func:`_read_log` read it through the bound descriptor, or
    None when it opens with none. The file is never opened again here.

    The header names no year. Of ``reference``'s year, the year after and the year before, the
    time nearest ``reference`` is taken, ``reference`` being the log's own modification time:
    at or after the floor for every candidate, so a log begun just after a New Year the floor
    is just before is dated in the new year, and, unlike the floor, which a caller may set to
    0 to accept every log, never years from the line. A year that dates the line more than
    :data:`_GLOG_AHEAD_S` after ``reference`` is never taken, however near: a log begins before
    its last write, so a log begun in March and last written in December began that March, not
    the next. A wall time the zone repeats, as its clock goes back, is read both ways and the
    one nearest ``reference`` taken; one it skips, or a 29 February outside a leap year, reads
    no time in that year, and where no year reads one the result is None."""
    found = _GLOG_TIME.match(first or "")
    if not found:
        return None
    wall = tuple(int(g) for g in found.groups())
    year = time.localtime(reference).tm_year
    best = None
    for y in (year + 1, year, year - 1):
        for dst in (0, 1):
            try:
                at = time.mktime((y,) + wall + (0, 0, dst))
                back = time.localtime(at)
            except (OverflowError, ValueError):
                continue
            # mktime normalizes a time the zone does not have; the round trip refuses it.
            if tuple(back)[:6] != (y,) + wall:
                continue
            if at > reference + _GLOG_AHEAD_S:
                continue
            if best is None or abs(at - reference) < abs(best - reference):
                best = at
    return best


def _bind_log(spec, root, session_id, started, home):
    """One look for the ``log-lines`` record: ``(path, version, None, False)``, or ``(None,
    None, reason, later)``, where ``later`` says the harness may still write what is missing.
    See :func:`read_log_lines`."""
    header = line_header_of(spec)
    prefixes = [line.replace("{session_id}", session_id) for line in spec["id_lines"]]
    version_line = spec["version_line"]
    pattern = name_regex(spec, session_id)
    floor = int(started)
    holding = []
    began_before = False
    unread = []
    for name in _listing(root):
        if not pattern.match(name):
            continue
        path = os.path.join(root, name)
        try:
            st = os.lstat(path)
        except OSError:
            continue
        # A link, or anything but a regular file, named like a log is skipped unread and never
        # followed: the harness writes its log as a regular file, so this is not the launch's.
        if not stat.S_ISREG(st.st_mode) or st.st_mtime < floor:
            continue
        messages, first, mtime, why = _read_log(path, root, started, header,
                                                shown=tilde(path, home))
        if messages is None:
            # Not bound, so not read: it cannot be shown to name the session, and another
            # session's log (an interactive one, a parallel run's) must not refuse this read.
            # Its cause is kept for the reason, should no log name the session.
            unread.append(why)
            continue
        if not any(m.startswith(p) for m in messages for p in prefixes):
            # Over the cap or not, it names no session within what was read.
            continue
        if header == "glog":
            # A log written to since the floor may have begun before it: the creating
            # launch's log takes its last line as the harness shuts down, a moment after the
            # resume's start was read (the third recorded run). Its first line's own time says
            # when it began, and one begun before the floor is not this launch's, whatever
            # the count. A first line with no time, or a time no year reads, keeps the log.
            began = _glog_began(first, mtime)
            if began is not None and began < floor:
                began_before = True
                continue
        if why is not None:
            # It names the session within the cap, so it is this launch's log, and it cannot
            # be read whole: a line past the cap could name a second version.
            return None, None, why, False
        holding.append((path, messages))
    if not holding:
        why = ("no log under %s written since the launch started names session %s"
               % (spec["root"], session_id))
        if began_before:
            why = ("no log under %s begun since the launch started names session %s: each log "
                   "written since then that names it began before the launch, by the time on "
                   "its first line" % (spec["root"], session_id))
        if unread:
            # The launch's own log may be among them: say what was not read, and why.
            shown = "; ".join(unread[:_UNREAD_SHOWN])
            if len(unread) > _UNREAD_SHOWN:
                shown += "; and %d more" % (len(unread) - _UNREAD_SHOWN)
            why += "; skipped unread (%d): %s" % (len(unread), shown)
        return None, None, why, True
    if len(holding) > 1:
        return None, None, ("%d logs under %s name session %s"
                            % (len(holding), spec["root"], session_id)), False
    path, messages = holding[0]
    versions = [m[len(version_line):] for m in messages if m.startswith(version_line)]
    shown = tilde(path, home)
    if not versions:
        return path, None, "the log %s has no %r line" % (shown, version_line), True
    if len(versions) > 1:
        return path, None, ("the log %s has %d %r lines, and a session's log names one version"
                            % (shown, len(versions), version_line)), False
    return path, versions[0], None, False


def read_log_lines(spec, root, session_id, started, home, wait=SESSION_RECORD_WAIT_S,
                   clock=time.time, sleep=time.sleep):
    """The ``log-lines`` record (REQ-662 ADR-25): ``(path, version, None)`` or ``(path or None,
    None, reason)``.

    The candidates are the regular files of ``root`` itself whose name matches ``name`` (its
    ``*`` as ``_STAR``) and that were modified at or after ``started``, the launch's start. A
    link, or anything but a regular file, named like a log is skipped unread and never
    followed: the harness writes its log as a regular file. Each candidate is bound as
    :func:`open_bound` binds a record, and only through that binding read; one it refuses is
    skipped, since it cannot be read to name the session, so another session's log never
    refuses this read; where no log names the session, the reason names the first
    ``_UNREAD_SHOWN`` skipped so, each with its cause. A candidate longer than
    ``SESSION_RECORD_READ_CAP`` is read to the cap: naming no session there it is skipped, and
    naming this one it refuses the read, being this launch's log and not readable whole. Under
    ``line_header: glog`` a candidate whose first line's own time (:func:`_glog_began`) is
    before ``started``'s whole second began before the launch and is dropped, whatever the
    count; one whose first line has no time, or a time no year reads, is kept.

    Exactly one candidate left must hold a line whose message begins with an ``id_lines`` entry
    for ``session_id``, and that file exactly one message beginning with ``version_line``,
    whose remainder, to the end of the line, is the version. A log that names the session, or
    the version, not yet, and a read whose only logs naming the session began before the
    launch, are looked for again until ``wait`` seconds have passed, for the launch's own log;
    every other failure is at once. The files are never written, moved or deleted."""
    deadline = clock() + wait
    while True:
        path, version, why, later = _bind_log(spec, root, session_id, started, home)
        if why is None or not later or clock() >= deadline:
            return path, version, why
        sleep(SESSION_RECORD_POLL_S)


def check(spec, session_id, started, checked, home, wait=SESSION_RECORD_WAIT_S,
          clock=time.time, sleep=time.sleep, created=None):
    """Read the version ``session_id``'s record names and compare it with ``checked``.

    Returns ``{"result", "version", "record", "reason"}``: ``result`` is one of ``RESULTS``,
    ``version`` the version the record names (or None), ``record`` its ``~``-relative path (or
    None) and ``reason`` why the result is not ``match`` (or None). ``started`` is the launch's
    start in epoch seconds, which the record must have been written at or after; ``created``
    the start of the launch that created the session, when that was an earlier launch (a
    resume appends to the file the session was filed under on its first day); ``checked`` the
    version the gate read from ``--version``.

    Under ``format: log-lines`` (REQ-662 ADR-25) the record is the one log under the root,
    written at or after ``started``, that names the session (:func:`read_log_lines`).
    ``created`` is ignored there and no second instant is searched: a resume writes its own
    log, so the floor is the resume's own start, and the creating launch's log never satisfies
    the resume, neither when it was last written before the resume started nor, under
    ``line_header: glog``, when it began before it and took its last line after."""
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
    if format_of(spec) == LOG_LINES:
        path, version, why = read_log_lines(spec, root, session_id, started, home, wait=wait,
                                            clock=clock, sleep=sleep)
        if path is not None:
            out["record"] = tilde(path, home)
        if why is not None:
            out["reason"] = why
            return out
        if not VERSION_RE.match(version):
            out["reason"] = "the log's %r line is not followed by a version string" \
                % spec["version_line"]
            return out
        return _judge(spec, out, version, checked)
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
    return _judge(spec, out, version, checked)


def _judge(spec, out, version, checked):
    """``out`` with the record's ``version``, judged against ``checked``, the version the gate
    that admitted the launch read: ``match`` only when the record's version, formatted through
    ``reported_as``, is that one (REQ-738 BR-4)."""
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

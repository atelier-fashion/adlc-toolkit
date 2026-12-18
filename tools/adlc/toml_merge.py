#!/usr/bin/env python3
"""toml_merge — own a few keys in a TOML file someone else owns (REQ-655 BR-5).

Not a TOML parser. A reader that walks the text by offset, classifies top-level keys
and table headers, and fails closed on any construct it cannot classify unambiguously:
a reader that skips what it does not understand fails open, and this one decides
whether a sandbox posture took effect (LESSON-716). So every refusal names the
construct and writes nothing, and every merge re-classifies its own output before
returning it.

One function, :func:`_follow`, decides where a value ends, for :func:`scan` and for
the lenient :func:`outline` alike (REQ-721 ADR-1, ADR-4). It follows a multi-line
array, a multi-line basic string and a multi-line literal string to their end by
TOML's own rules for strings, comments and brackets, so no line inside one is a key
or a header. It does not interpret what is inside a value. Lines are split on a
newline only: a form feed or a line separator inside a string or a comment starts
no line.

A table, and a key inside a table, is named by the tuple of its parts (REQ-721
BR-25): ``[projects."/a".b]`` and ``[projects."/a.b"]`` are two tables.
``[projects."<path>"]`` is a quoted header the trust step itself writes, so a quoted
header naming another table is classified. Only a spelling of the owned table is
refused, because a literal search would miss it.

Pure standard library, on Python 3.9: no ``tomllib`` (LESSON-395).
"""

import json
import re
from collections import OrderedDict, namedtuple

_BARE_KEY_RE = re.compile(r"[A-Za-z0-9_-]+")
#: What TOML forbids in a comment: every control character but a tab. A line's newline is
#: never part of the comment text this is matched against.
_COMMENT_CONTROL_RE = re.compile(r"[\x00-\x08\x0a-\x1f\x7f]")
_MULTI_QUOTES = ('"""', "'''")

#: What the operator can write instead, by the kind of a refusal (REQ-721 ADR-5). The
#: bypass scan and the trust check both read it, so one construct gets one piece of
#: advice (BR-16). A refusal only the renderer's merge raises has no kind and no action.
ACTIONS = OrderedDict([
    ("top-level inline table",
     "write that table as a [table] header with each key on a line of its own"),
    ("top-level dotted key", "write that key under its [table] header"),
    ("array of tables",
     "write those entries as one array of inline tables, each on one line, under the "
     "parent table's key"),
    ("inline table spanning lines", "put the inline table on one line, or write it as a [table]"),
    ("never closed", "close it"),
    ("line", "write that line as key = value, a [table] header, a comment or a blank line"),
    ("no value", "start the value on the key's line"),
    ("duplicate", "keep one"),
    ("escaped key", "spell the key without an escape"),
    ("encoding", "save the file as UTF-8 with no BOM and with LF line endings"),
    ("owned list", "write that array on one line, each entry a plain quoted string"),
])

#: The kind of each refusal whose construct text is fixed.
_KINDS = {
    "BOM": "encoding",
    "CRLF line endings": "encoding",
    "[[array-of-tables]]": "array of tables",
    "top-level inline table": "top-level inline table",
    "inline table spanning lines": "inline table spanning lines",
    "multi-line string never closed": "never closed",
    "multi-line array never closed": "never closed",
    "unclassifiable line": "line",
    "unbalanced bracket": "line",
    "unterminated string": "line",
    "unterminated table header": "line",
    "control character in a comment": "line",
    "key with no value": "no value",
    "escaped key": "escaped key",
}


class TomlConstructError(ValueError):
    """A construct the scanner will not classify; ``construct`` names it, ``kind`` is its
    stable category (``None`` for a refusal only the renderer's merge raises) and
    ``action`` what the operator can write instead, from :data:`ACTIONS`."""

    def __init__(self, construct, line=None, kind=None):
        self.construct = construct
        self.line = line
        self.kind = kind
        self.action = ACTIONS.get(kind)
        where = " at line %d" % line if line else ""
        super().__init__("%s%s" % (construct, where))

    def where(self):
        """``at line N``, or ``in the whole file`` for a refusal that has no line."""
        return "at line %d" % self.line if self.line else "in the whole file"

    def advice(self):
        """The action for this refusal, for a caller that scans with no owned arguments
        (the bypass scan, the trust check): every refusal it can meet has one, and one
        that did not would get the action for a line."""
        return self.action or ACTIONS["line"]


def _refusal(construct, line=None):
    """A :class:`TomlConstructError` for a construct whose kind is fixed."""
    return TomlConstructError(construct, line, _KINDS.get(construct))


class PostureRefused(ValueError):
    """An owned key already holds a value the adapter refuses."""

    def __init__(self, key, value):
        self.key = key
        self.value = value
        super().__init__("%s = %s" % (key, value))


class Value(namedtuple("Value", "raw line end_line begin end")):
    """A key's value (REQ-721 ADR-2).

    ``raw`` is its text when it sits on one line and meets no ``\"\"\"`` or ``'''``
    delimiter, else ``None``: nothing from inside a multi-line value is kept, so no
    caller can quote it (BR-17), and a value with no ``raw`` equals nothing (BR-9).
    ``line`` and ``end_line`` are its first and last lines, ``begin`` the offset of the
    key's line and ``end`` the offset of the end of the value's last line, newline
    excluded.
    """

    __slots__ = ()

    def where(self):
        """``line N`` or ``lines N to M``."""
        if self.end_line == self.line:
            return "line %d" % self.line
        return "lines %d to %d" % (self.line, self.end_line)


def describe(value):
    """``value``'s text in one-line form, else the lines it is on."""
    if value.raw is not None:
        return value.raw
    return "a value on %s" % value.where()


def name(parts):
    """A table's or a key's ``parts`` spelled for a message: joined with dots, each part
    that is not a bare key quoted."""
    return ".".join(part if _BARE_KEY_RE.fullmatch(part) else json.dumps(part, ensure_ascii=False)
                    for part in parts)


class Scan(object):
    """What :func:`scan` saw: top-level keys, headers, and each table's keys. A table and
    a key inside a table are tuples of their parts; a top-level key is a string."""

    def __init__(self):
        self.top = OrderedDict()        # key -> Value
        self.headers = []               # table tuples, in order
        self.first_header_offset = None
        self.table_keys = {}            # table -> OrderedDict(key tuple -> Value)
        self.table_begin = {}           # table -> offset of its header line
        self.table_end = {}             # table -> offset just past its header line
        self.table_line = {}            # table -> the line of its header
        # Every name the file has defined, as a full path of parts, by how it was defined:
        # a key's value, a table a header's longer name implies, a table a dotted key made.
        # A name defined one way cannot be defined another (see _define_table, _define_key).
        self._values = set()
        self._implied = set()
        self._dotted = set()

    def line_of(self, parts):
        """The line of the first header or in-table key whose full name is ``parts`` or
        lies under it, or ``None`` when no table says anything about that name.

        ``[a.b]``, ``[a.b.c]`` and ``b.c = 1`` under ``[a]`` each define ``("a", "b")`` for a
        parser, whichever way it is written (REQ-721 ADR-8). A caller that found no value
        for a name asks this before it concludes the name is absent.
        """
        size = len(parts)
        for table in self.headers:
            if table[:size] == parts:
                return self.table_line[table]
            for key, value in self.table_keys[table].items():
                if (table + key)[:size] == parts:
                    return value.line
        return None


class _Fault(Exception):
    """Where :func:`_follow` cannot follow a value: ``construct`` and ``line`` as a refusal
    names them, ``open`` true when a multi-line string or a bracket was open at it."""

    def __init__(self, construct, line, open_):
        super().__init__(construct)
        self.construct = construct
        self.line = line
        self.open = open_


def _follow(text, i, lineno, strict=True):
    """Follow the value whose first character is ``text[i]``, on line ``lineno`` (ADR-1).

    Returns ``(j, end_line, multi)``: ``j`` the offset just past the value's last
    character, ``end_line`` the line that character is on, and ``multi`` true when a
    ``\"\"\"`` or ``'''`` delimiter was met anywhere in the value. The first character
    decides: a multi-line string runs to its closing delimiter, a one-line string to its
    closing quote on its line, a ``[`` or ``{`` to the closer that empties the stack, and
    anything else is a bare scalar running to ``#`` or the end of its line. ``strict``
    refuses a newline while a ``{`` is open. This is the only code that decides where a
    value ends; it raises :class:`_Fault` and nothing else.
    """
    if text.startswith(_MULTI_QUOTES, i):
        j, end_line = _multi_line_string(text, i, lineno, None)
        return j, end_line, True
    ch = text[i:i + 1]
    if ch and ch in "\"'":
        return _one_line_string(text, i, lineno, False), lineno, False
    if ch and ch in "[{":
        return _bracketed(text, i, lineno, strict)
    return _bare(text, i, lineno), lineno, False


def _multi_line_string(text, i, lineno, brace_line):
    """``(j, end_line)`` of the multi-line string whose delimiter opens at ``text[i]``.

    In a basic string a backslash consumes the character after it, a newline included,
    so ``\\\"\"\"`` does not close and ``\\\\\"\"\"`` does; a literal string has no
    escapes. A run of three to five delimiter quotes closes it, the first one or two of
    four or five belonging to the string; a sixth is text after the delimiter.
    ``brace_line`` is the line of an open ``{`` in a strict walk: a newline in the string
    then spans that inline table across lines.
    """
    quote = text[i]
    k = i + 3
    line = lineno
    n = len(text)
    while k < n:
        ch = text[k]
        step = 1
        if ch == "\\" and quote == '"':
            step = 2
            ch = text[k + 1:k + 2]
        if ch == "\n":
            if brace_line is not None:
                raise _Fault("inline table spanning lines", brace_line, True)
            line += 1
        elif step == 1 and ch == quote and text.startswith(quote * 3, k):
            run = 3
            while run < 5 and text[k + run:k + run + 1] == quote:
                run += 1
            return k + run, line
        k += step
    raise _Fault("multi-line string never closed", lineno, True)


def _one_line_string(text, i, lineno, open_):
    """The offset just past the one-line string opening at ``text[i]``. A backslash
    escapes the next character in a basic string only; a newline before the closing
    quote is ``unterminated string``. ``open_`` says whether a bracket is open around it."""
    quote = text[i]
    k = i + 1
    n = len(text)
    while k < n and text[k] != "\n":
        ch = text[k]
        if ch == quote:
            return k + 1
        if ch == "\\" and quote == '"' and text[k + 1:k + 2] != "\n":
            k += 2
        else:
            k += 1
    raise _Fault("unterminated string", lineno, open_)


def _bracketed(text, i, lineno, strict):
    """``(j, end_line, multi)`` of the array or inline table opening at ``text[i]``.

    A stack of open brackets. Inside: the four string forms, ``#`` to the end of its line
    (it opens nothing, whatever it holds), a newline, nested ``[`` and ``{``. A closer must
    match the top of the stack. A bare token is skipped character by character and not
    checked. The value ends when the stack empties.

    ``braces`` counts the open ``{`` and ``brace_line`` is the line of the outermost one, kept
    as the stack moves so that a newline costs nothing however deep the nesting (a strict
    walk refuses the first newline inside a ``{``, so every open one is on that line). In a
    strict walk a comment holding a control character other than a tab is refused, as a
    parser rejects it; the lenient walk only needs where the value ends.
    """
    stack = []
    braces = 0
    brace_line = None
    multi = False
    line = lineno
    k = i
    n = len(text)
    while k < n:
        ch = text[k]
        if ch == "\n":
            if strict and braces:
                raise _Fault("inline table spanning lines", brace_line, True)
            line += 1
            k += 1
        elif ch == "#":
            newline = text.find("\n", k)
            end = n if newline < 0 else newline
            if strict and _COMMENT_CONTROL_RE.search(text, k, end):
                raise _Fault("control character in a comment", line, True)
            k = end
        elif text.startswith(_MULTI_QUOTES, k):
            k, line = _multi_line_string(text, k, line, brace_line if strict else None)
            multi = True
        elif ch in "\"'":
            k = _one_line_string(text, k, line, True)
        elif ch in "[{":
            if ch == "{":
                if not braces:
                    brace_line = line
                braces += 1
            stack.append(ch)
            k += 1
        elif ch in "]}":
            if stack[-1] != ("[" if ch == "]" else "{"):
                raise _Fault("unbalanced bracket", line, True)
            stack.pop()
            if ch == "}":
                braces -= 1
                if not braces:
                    brace_line = None
            k += 1
            if not stack:
                return k, line, multi
        else:
            k += 1
    raise _Fault("multi-line array never closed", lineno, True)


def _bare(text, i, lineno):
    """The offset just past a bare scalar: it runs to ``#`` or the end of its line, trailing
    blanks excluded, and a quote, bracket or brace in it is ``unclassifiable line``."""
    k = i
    n = len(text)
    while k < n and text[k] not in "#\n":
        if text[k] in "\"'[]{}":
            raise _Fault("unclassifiable line", lineno, False)
        k += 1
    while k > i and text[k - 1] in " \t":
        k -= 1
    return k


def _comment(comment, lineno):
    """Refuse the comment text ``comment`` (from its ``#``, its line's newline excluded)
    when it holds a control character other than a tab: TOML forbids one there, so a
    parser rejects the file and this reader must not read it (REQ-721 BR-21 (c))."""
    if _COMMENT_CONTROL_RE.search(comment):
        raise _refusal("control character in a comment", lineno)


def _quoted_end(text, start, lineno):
    quote = text[start]
    i = start + 1
    while i < len(text):
        if text[i] == "\\" and quote == '"':
            i += 2
            continue
        if text[i] == quote:
            return i + 1
        i += 1
    raise _refusal("unterminated string", lineno)


def _key_parts(text, lineno):
    """``(parts, quoted, offset past the key)`` of the key opening ``text``."""
    parts = []
    quoted = False
    i = 0
    while True:
        while i < len(text) and text[i] in " \t":
            i += 1
        if i >= len(text):
            raise _refusal("unclassifiable line", lineno)
        if text[i] in "\"'":
            end = _quoted_end(text, i, lineno)
            if "\\" in text[i:end]:
                raise _refusal("escaped key", lineno)
            parts.append(text[i + 1:end - 1])
            quoted = True
            i = end
        else:
            match = _BARE_KEY_RE.match(text, i)
            if not match:
                raise _refusal("unclassifiable line", lineno)
            parts.append(match.group(0))
            i = match.end()
        while i < len(text) and text[i] in " \t":
            i += 1
        if i < len(text) and text[i] == ".":
            i += 1
            continue
        return parts, quoted, i


def _header(stripped, lineno, owned_table):
    """The table a ``[header]`` line names, as the tuple of its parts."""
    inner_end = None
    i = 1
    while i < len(stripped):
        ch = stripped[i]
        if ch in "\"'":
            i = _quoted_end(stripped, i, lineno)
            continue
        if ch == "]":
            inner_end = i
            break
        i += 1
    if inner_end is None:
        raise _refusal("unterminated table header", lineno)
    tail = stripped[inner_end + 1:].strip(" \t")
    if tail and not tail.startswith("#"):
        raise _refusal("unclassifiable line", lineno)
    _comment(tail, lineno)
    inner = stripped[1:inner_end]
    parts, quoted, end = _key_parts(inner, lineno)
    if end != len(inner):
        raise _refusal("unclassifiable line", lineno)
    table = tuple(parts)
    if owned_table and table == tuple(owned_table.split(".")):
        if quoted:
            raise TomlConstructError("quoted [%s] header" % owned_table, lineno)
        if inner != owned_table:
            raise TomlConstructError("spaced [%s] header" % owned_table, lineno)
    return table


def header_parts(line):
    """The tuple of parts the one line ``line`` names as a ``[table]`` header, read as
    :func:`scan` reads a header, or ``None`` when it is not one ``scan`` would take. For a
    caller walking the lines :func:`outline` gives it, so that it and ``scan`` cannot
    disagree on which spellings name a table. Never raises."""
    stripped = line.strip(" \t")
    if not stripped.startswith("[") or stripped.startswith("[["):
        return None
    try:
        return _header(stripped, None, None)
    except TomlConstructError:
        return None


def _key_value(text, begin, body, lineno, top):
    """``(parts, quoted, value)`` of the key line ``body`` that starts at ``begin``.

    ``value`` is ``None`` for a top-level value opening with ``{`` that closes on its
    line: a top-level inline table, refused by the caller after the key's own checks. One
    that does not close on its line is an inline table spanning lines here as anywhere
    (REQ-721 BR-6, AC-7), and one with another fault (a string in it never closed) is
    refused as that fault. After a value only blanks and a comment may follow on its last
    line.
    """
    parts, quoted, end = _key_parts(body, lineno)
    if end >= len(body) or body[end] != "=":
        raise _refusal("unclassifiable line", lineno)
    value_at = end + 1
    while value_at < len(body) and body[value_at] in " \t":
        value_at += 1
    if value_at >= len(body) or body[value_at] == "#":
        raise _refusal("key with no value", lineno)
    at = begin + value_at
    if top and text[at] == "{":
        try:
            _follow(text, at, lineno, True)
        except _Fault as fault:
            raise _refusal(fault.construct, fault.line) from None
        return parts, quoted, None
    try:
        j, end_line, multi = _follow(text, at, lineno, True)
    except _Fault as fault:
        raise _refusal(fault.construct, fault.line) from None
    k = j
    while k < len(text) and text[k] in " \t":
        k += 1
    if k < len(text) and text[k] not in "#\n":
        raise _refusal("unclassifiable line", end_line)
    eol = text.find("\n", k)
    if eol < 0:
        eol = len(text)
    _comment(text[k:eol], end_line)
    raw = text[at:j] if end_line == lineno and not multi else None
    return parts, quoted, Value(raw, lineno, end_line, begin, eol)


def scan(text, owned_keys=(), owned_table=None, refuse_keys=()):
    """Classify ``text``; :class:`TomlConstructError` on anything ambiguous."""
    if text.startswith("﻿"):
        raise _refusal("BOM")
    if "\r" in text:
        raise _refusal("CRLF line endings")
    if text and not text.endswith("\n"):
        raise TomlConstructError("missing trailing newline")
    owned_parts = tuple(owned_table.split(".")) if owned_table else None
    result = Scan()
    table = None
    pos = 0
    lineno = 1
    while pos < len(text):
        eol = text.index("\n", pos)
        body = text[pos:eol]
        stripped = body.strip(" \t")
        last = lineno
        if not stripped:
            pass
        elif stripped.startswith("#"):
            _comment(stripped, lineno)
        elif stripped.startswith("[["):
            raise _refusal("[[array-of-tables]]", lineno)
        elif stripped.startswith("["):
            table = _header(stripped, lineno, owned_table)
            _define_table(result, table, lineno)
            result.headers.append(table)
            if result.first_header_offset is None:
                result.first_header_offset = pos
            result.table_keys[table] = OrderedDict()
            result.table_begin[table] = pos
            result.table_end[table] = eol + 1
            result.table_line[table] = lineno
        else:
            parts, quoted, value = _key_value(text, pos, body, lineno, table is None)
            if table is None:
                _top_key(result, parts, quoted, value, lineno, owned_keys, refuse_keys)
            else:
                _table_key(result, table, parts, value, lineno, owned_keys, owned_parts)
            eol, last = value.end, value.end_line
        pos = eol + 1
        lineno = last + 1
    return result


def _define_table(result, table, lineno):
    """Record the header ``table``, or refuse a name already defined another way.

    A table may be named by one header. It may not be a name a key already holds as its
    value, lie under such a name (a value has nothing under it, an inline table and an
    array included), or be a table a dotted key made. A TOML parser rejects each of these,
    so a reader that took them would report a table the parser never yields (LESSON-716).
    A table a longer header implied (``[a.b]`` before ``[a]``) may be named once.
    """
    taken = (table in result.table_keys or table in result._values or table in result._dotted
             or any(table[:i] in result._values for i in range(1, len(table))))
    if taken:
        raise TomlConstructError("duplicate [%s] header" % name(table), lineno, "duplicate")
    for i in range(1, len(table)):
        result._implied.add(table[:i])


def _define_key(result, table, key, lineno):
    """Record the key ``key`` of ``table``, or refuse a name already defined another way.

    Its full name may not be a table (named by a header, implied by one, or made by a
    dotted key), and no part of a dotted key may pass through a value or re-open a table a
    header named. The tables a dotted key makes are recorded, so no later header names one.
    """
    full = table + key
    passed = [table + key[:i] for i in range(1, len(key))]
    taken = (full in result.table_keys or full in result._implied or full in result._dotted
             or full in result._values
             or any(part in result._values or part in result.table_keys for part in passed))
    if taken:
        raise TomlConstructError("duplicate key %s" % name(key), lineno, "duplicate")
    result._dotted.update(passed)
    result._values.add(full)


def _top_key(result, parts, quoted, value, lineno, owned_keys, refuse_keys):
    if len(parts) > 1:
        raise TomlConstructError("dotted key", lineno, "top-level dotted key")
    key = parts[0]
    if quoted and key in owned_keys:
        raise TomlConstructError("quoted key spelling of %s" % key, lineno)
    if key in refuse_keys:
        raise TomlConstructError("top-level %s" % key, lineno)
    if value is None:
        raise _refusal("top-level inline table", lineno)
    if key in result.top:
        raise TomlConstructError("duplicate key %s" % key, lineno, "duplicate")
    result.top[key] = value
    result._values.add((key,))


def _table_key(result, table, parts, value, lineno, owned_keys, owned_parts):
    if len(parts) == 1 and parts[0] in owned_keys:
        raise TomlConstructError("owned key %s inside a table" % parts[0], lineno)
    if table == owned_parts and len(parts) > 1:
        raise TomlConstructError("dotted key", lineno)
    key = tuple(parts)
    if key in result.table_keys[table]:
        raise TomlConstructError("duplicate key %s" % name(key), lineno, "duplicate")
    _define_key(result, table, key, lineno)
    result.table_keys[table][key] = value


#: What :func:`outline` found: ``starts`` the offsets of the lines that begin outside every
#: multi-line value, ``unknown_from`` ``None`` or the offset from which nothing is known.
Outline = namedtuple("Outline", "starts unknown_from")


def _equals(body):
    """The offset of the first ``=`` outside quotes in ``body``, or ``None``. A ``#``
    outside quotes before it starts a comment, so the line has no ``=``: :func:`scan`
    refuses such a line, and it opens no value here either."""
    quote = None
    k = 0
    while k < len(body):
        ch = body[k]
        if quote:
            if ch == "\\" and quote == '"':
                k += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            return None
        elif ch == "=":
            return k
        k += 1
    return None


def outline(text):
    """Which lines of ``text`` begin outside every multi-line value (REQ-721 ADR-4).

    For a caller that must act on a file :func:`scan` refuses. A blank line, a comment and
    a line opening with ``[`` are one line each; any other line is followed from its first
    ``=`` outside quotes with the same :func:`_follow`, not strict, so the two walks cannot
    disagree where a value ends. A fault with nothing open is confined to its line; one
    with a string or bracket open ends the walk at the line its value began on. Never
    raises.
    """
    starts = []
    pos = 0
    lineno = 1
    n = len(text)
    while pos < n:
        eol = text.find("\n", pos)
        if eol < 0:
            eol = n
        body = text[pos:eol]
        stripped = body.strip(" \t")
        last = lineno
        equals = None
        if stripped and not stripped.startswith(("#", "[")):
            equals = _equals(body)
        if equals is not None:
            at = pos + equals + 1
            while at < eol and text[at] in " \t":
                at += 1
            try:
                j, last, _multi = _follow(text, at, lineno, False)
            except _Fault as fault:
                if fault.open:
                    return Outline(starts, pos)
                j, last = at, fault.line
            eol = text.find("\n", j)
            if eol < 0:
                eol = n
        starts.append(pos)
        pos = eol + 1
        lineno = last + 1
    return Outline(starts, None)


def plain_string(raw):
    """The string a raw value spells, or ``None`` when it is not a plain one-line string."""
    if raw is None or raw.startswith(_MULTI_QUOTES):
        return None
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'" and "\\" not in raw:
        return raw[1:-1]
    return None


class Merge(object):
    __slots__ = ("text", "added", "kept", "conflicts")

    def __init__(self, text, added, kept, conflicts):
        self.text = text
        self.added = added
        self.kept = kept
        self.conflicts = conflicts


def render_values(values):
    return "".join("%s = %s\n" % (k, json.dumps(v)) for k, v in values.items())


def merge_owned(text, values, refuse=None, refuse_keys=(), owned_table=None):
    """Add or keep the owned ``values``; every other byte stays where it is.

    An owned key holding another value is left and reported; one holding a value in
    ``refuse`` raises :class:`PostureRefused`, because a merge then cannot say the
    posture is set. The keys go before the first real header, which :func:`scan` finds
    past any multi-line value.
    """
    owned = tuple(values)
    found = scan(text, owned, owned_table, refuse_keys)
    refuse = refuse or {}
    added, kept, conflicts = [], [], []
    for key, want in values.items():
        if key not in found.top:
            added.append(key)
            continue
        raw = found.top[key].raw
        have = plain_string(raw)
        if have is None:
            # An escape can spell a refused value, and a value with no one-line form
            # equals nothing (REQ-721 BR-9), so neither can be left as a conflict.
            raise TomlConstructError("%s is not a plain string" % key)
        if have in refuse.get(key, ()):
            raise PostureRefused(key, have)
        if have == want:
            kept.append(key)
        else:
            conflicts.append("%s = %s (the render says %s)" % (key, raw, json.dumps(want)))
    if not added:
        return Merge(text, added, kept, conflicts)
    for key in added:
        _not_a_table(found, (key,), key)
    block = render_values(OrderedDict((k, values[k]) for k in added))
    at = found.first_header_offset
    if at is None:
        at = len(text)
    else:
        block += "\n"
    out = text[:at] + block + text[at:]
    again = _rescan(out, owned, owned_table, refuse_keys)
    if any(k not in again.top for k in owned) or out[:at] + out[at + len(block):] != text:
        raise TomlConstructError("re-classification failed")
    return Merge(out, added, kept, conflicts)


def _not_a_table(found, parts, key):
    """Refuse to add the key ``key`` (full name ``parts``) to a file that already writes
    that name as a table. The key the merge added would be the second definition, and
    the refusal would then name a line of output nobody wrote (REQ-721 BR-16, BR-18)."""
    line = found.line_of(parts)
    if line is not None:
        raise TomlConstructError("%s is written as a table" % key, line)


def _rescan(out, *args, **kwargs):
    """:func:`scan` of a merge's own output. A refusal here is the merge's fault, at a
    line of text that was never written, so it carries no line and no advice."""
    try:
        return scan(out, *args, **kwargs)
    except TomlConstructError:
        raise TomlConstructError("re-classification failed") from None


def _array_items(raw):
    """The strings of a one-line array of strings, or ``None`` for anything else."""
    if raw is None or not (raw.startswith("[") and raw.endswith("]")):
        return None
    inner = raw[1:-1].strip()
    items = []
    i = 0
    while i < len(inner):
        if inner[i] not in "\"'":
            return None
        end = _quoted_end(inner, i, None)
        items.append(inner[i + 1:end - 1])
        i = end
        while i < len(inner) and inner[i] in " \t":
            i += 1
        if i < len(inner):
            if inner[i] != ",":
                return None
            i += 1
            while i < len(inner) and inner[i] in " \t":
                i += 1
    return items


def union_list(text, table, key, item):
    """``text`` with ``item`` in the ``key`` array of ``[table]``; nothing is removed."""
    found = scan(text, owned_table=table)
    parts = tuple(table.split("."))
    spelled = json.dumps(item)
    if parts not in found.table_keys:
        _not_a_table(found, parts + (key,), key)
        block = "[%s]\n%s = [%s]\n" % (table, key, spelled)
        out = text + ("\n" if text else "") + block
    elif (key,) not in found.table_keys[parts]:
        _not_a_table(found, parts + (key,), key)
        at = found.table_end[parts]
        out = text[:at] + "%s = [%s]\n" % (key, spelled) + text[at:]
    else:
        value = found.table_keys[parts][(key,)]
        items = _array_items(value.raw)
        if items is None:
            # The advice is true only of a value with no one-line form (REQ-721 BR-18): a
            # number or a string on one line is not an array to rewrite.
            raise TomlConstructError("%s is not a one-line array of strings" % key,
                                     kind="owned list" if value.raw is None else None)
        if item in items:
            return text
        close = text.index(value.raw, value.begin, value.end) + len(value.raw) - 1
        body = value.raw[1:-1].strip()
        out = text[:close].rstrip(" \t") + (", " if body else "") + spelled + text[close:]
    again = _rescan(out, owned_table=table)
    after = _array_items(again.table_keys[parts][(key,)].raw)
    before = []
    if parts in found.table_keys and (key,) in found.table_keys[parts]:
        before = _array_items(found.table_keys[parts][(key,)].raw)
    if after is None or item not in after or any(old not in after for old in before):
        raise TomlConstructError("re-classification failed")
    return out

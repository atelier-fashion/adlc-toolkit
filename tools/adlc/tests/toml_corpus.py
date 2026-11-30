"""toml_corpus: TOML configs, each with its recorded reading or refusal (REQ-721 BR-20, ADR-7).

This module is data. Each :class:`Case` is a config text and either the reading the reader must
report or the refusal it must raise. Every expectation is written here, beside its text, or
composed from parts that each carry their own. No part comes from the reader, and this module
imports no part of it. ``test_toml_corpus.py`` holds the reader to every case on every interpreter.
``test_toml_differential.py`` holds the same cases to ``tomllib`` where the interpreter has it.

**A reading** is ``{"tables": [table, ...], "keys": {table: {key: form}}}``. ``tables`` holds the
header tuples in file order. ``keys`` has the top level as ``()`` and then every table in order.
A key is the tuple of its parts, and a top-level key is the one-part tuple of its name. A form is
``("one-line", <the value's text>)`` or ``("spans-lines", None)``. A value has the second form
whenever the reader keeps no text for it (ADR-2). That covers a value that closes on a later
line, and also one that meets a ``\"\"\"`` or ``'''`` delimiter anywhere, even closed on its own
line.

**A refusal** is ``(construct, line)``. The line is 1-based and is ``None`` for a whole-file
construct (a BOM, a carriage return).

**Composition.** A :class:`Part` is a piece of text and the events it adds to a reading: a
header, or a key in whatever table is open. :func:`cat` joins parts by string and list
concatenation, so a composed case's expectation is the sum of its parts' own.

``unparsed_value=True`` marks a case ``tomllib`` rejects and the reader reads. In such a case
the only fault is inside a value the reader does not interpret (BR-21 (c), ADR-1's declared
residual). A case with no final newline is read as its callers read it: one newline added.

Placeholders only (BR-23): ``/srv/work/repo``, ``/elsewhere``, ``/opt/tools/bin/server``,
``PLACEHOLDER`` and ``MARKER-721``.
"""

from collections import OrderedDict, namedtuple

ONE_LINE = "one-line"
SPANS_LINES = "spans-lines"
#: The form of a value the reader keeps no text for.
SPANS = (SPANS_LINES, None)

#: The run's path in the corpus, a placeholder; the end-to-end tests use a real one.
REPO = "/srv/work/repo"

Case = namedtuple("Case", "name text reading refusal unparsed_value tags")
Part = namedtuple("Part", "text events")


def one(raw):
    """The form of a value whose text is ``raw``, on one line."""
    return (ONE_LINE, raw)


def key(text, parts, form):
    """A key line (and the lines its value spans), and the key it adds."""
    return Part(text, (("key", tuple(parts), form),))


def table(text, parts):
    """A header line, and the table it opens."""
    return Part(text, (("table", tuple(parts)),))


def raw(text):
    """Blank lines and comments: text that adds nothing to a reading."""
    return Part(text, ())


def cat(*parts):
    """The parts joined: their texts concatenated, and their events."""
    return Part("".join(p.text for p in parts), tuple(e for p in parts for e in p.events))


def expect(events):
    """The reading ``events`` record, in this module's shape."""
    keys = OrderedDict([((), OrderedDict())])
    tables = []
    current = ()
    for event in events:
        if event[0] == "table":
            current = event[1]
            tables.append(current)
            keys[current] = OrderedDict()
        else:
            keys[current][event[1]] = event[2]
    return {"tables": tables, "keys": keys}


def reading_of(found):
    """A ``toml_merge.Scan`` turned into this module's shape, so the tests can compare it."""
    keys = OrderedDict([((), OrderedDict(((name,), _form(value))
                                         for name, value in found.top.items()))])
    for parts in found.headers:
        keys[parts] = OrderedDict((k, _form(v)) for k, v in found.table_keys[parts].items())
    return {"tables": list(found.headers), "keys": keys}


def _form(value):
    return SPANS if value.raw is None else one(value.raw)


def as_callers_read(text):
    """``text`` as the bypass scan and the trust check hand it to the reader."""
    return text + "\n" if text and not text.endswith("\n") else text


CASES = []


def _reads(name, part, tags, unparsed_value=False):
    CASES.append(Case(name, part.text, expect(part.events), None, unparsed_value, tuple(tags)))


def _refuses(name, text, construct, line, tags):
    CASES.append(Case(name, text, None, (construct, line), False, tuple(tags)))


# ---- shared parts --------------------------------------------------------------------------
BLOCK_COMMENT = "# adlc exec trust (REQ-662) \u2014 removed when the run ends\n"


def trust_block(path):
    """The trust grant's block for ``path``, as REQ-662 BR-5 spells it. A test holds it equal
    to ``exec_trust.trust_block``."""
    return "\n" + BLOCK_COMMENT + '[projects."%s"]\ntrust_level = "trusted"\n\n' % path


def trust(path=REPO):
    """The trust block as a part: a ``[projects."<path>"]`` table whose ``trust_level`` is
    ``"trusted"``."""
    return cat(raw("\n" + BLOCK_COMMENT),
               table('[projects."%s"]\n' % path, ["projects", path]),
               key('trust_level = "trusted"\n', ["trust_level"], one('"trusted"')),
               raw("\n"))


MODEL = key('model = "fake-mid-1"\n', ["model"], one('"fake-mid-1"'))
#: A watched key at the top level, set to a value that relaxes the sandbox.
WATCHED = key('sandbox_mode = "danger-full-access"\n', ["sandbox_mode"],
              one('"danger-full-access"'))
SWW = table("[sandbox_workspace_write]\n", ["sandbox_workspace_write"])
NETWORK = key("network_access = true\n", ["network_access"], one("true"))
#: A watched table header and a watched key under it.
WATCHED_TABLE = cat(SWW, NETWORK)
SERVER = key('command = "/opt/tools/bin/server"\n', ["command"], one('"/opt/tools/bin/server"'))
#: An MCP server's table, holding one key.
TOOL = cat(table("[mcp_servers.tool]\n", ["mcp_servers", "tool"]), SERVER)


# ---- AC-1: the realistic config --------------------------------------------------------------
REALISTIC = cat(
    raw("# placeholders only\n"),
    MODEL,
    key('approval_policy = "on-request"\n', ["approval_policy"], one('"on-request"')),
    key('sandbox_mode = "workspace-write"\n', ["sandbox_mode"], one('"workspace-write"')),
    key('notify = [\n  "/opt/tools/bin/server",\n  "--quiet",\n]\n', ["notify"], SPANS),
    key('instructions = """\nKeep it short.\nAsk before a network call.\n"""\n', ["instructions"],
        SPANS),
    raw("\n"),
    table("[mcp_servers.docs]\n", ["mcp_servers", "docs"]),
    SERVER,
    key('args = [\n  "--port",  # the port\n  "8080",\n]\n', ["args"], SPANS),
    key('env = { DOCS_MODE = "PLACEHOLDER" }\n', ["env"], one('{ DOCS_MODE = "PLACEHOLDER" }')),
    raw("\n"),
    table("[mcp_servers.search]\n", ["mcp_servers", "search"]),
    SERVER,
    key("args = [\n  '--root',\n  '/srv/work/repo'\n]\n", ["args"], SPANS),
    key("description = '''\nSearches the repository.\n'''\n", ["description"], SPANS),
    raw("\n"),
    table('[projects."/elsewhere"]\n', ["projects", "/elsewhere"]),
    key('trust_level = "trusted"\n', ["trust_level"], one('"trusted"')),
)
_reads("ac1-realistic", REALISTIC, ["AC-1"])


# ---- AC-2: arrays, and AC-3: strings, each the value of ``v``, which spans lines -------------
AC2 = OrderedDict([
    ("nested", 'v = [\n  [1, 2],\n  [\n    3,\n  ],\n]\n'),
    ("literal-holds-brackets", "v = [\n  'a]b[c#d=e\"\"\"f',\n]\n"),
    ("comment-and-blank-lines", 'v = [\n  "a",\n  # note\n\n  "b",\n]\n'),
    ("comment-holds-delimiters", 'v = [\n  "a",  # it\'s ] """ \'\'\'\n  "b",\n]\n'),
    ("comment-after-open", 'v = [  # a ] and a "\n  "a",\n]\n'),
    ("comment-after-close", 'v = [\n  "a",\n]  # done\n'),
    ("inline-table-element", 'v = [\n  { a = 1, b = "x" },\n]\n'),
    ("multi-line-string-element", 'v = [\n  """\nline\n""",\n]\n'),
    # BR-1's must-not-refuse case: an MCP server's args, one per line, a comment, a trailing comma.
    ("mcp-args", 'v = [\n  "-y",  # a flag\n  "--root",\n  "/srv/work/repo",\n]\n'),
])
AC3 = OrderedDict([
    ("basic-same-line", 'v = """x"""\n'),
    ("literal-same-line", "v = '''x'''\n"),
    ("basic-later-line", 'v = """\nx\n"""\n'),
    ("literal-later-line", "v = '''\nx\n'''\n"),
    ("basic-escaped-quote", 'v = """a\\"""b\n"""\n'),          # \""" does not close
    ("basic-escaped-backslash", 'v = """a\\\\"""\n'),           # \\""" does
    ("basic-four-quotes", 'v = """a""""\n'),
    ("basic-five-quotes", 'v = """a"""""\n'),
    ("basic-line-ending-backslash", 'v = """a \\\n  b"""\n'),
    ("basic-escaped-backslash-at-line-end", 'v = """a\\\\\nb"""\n'),
    ("literal-four-apostrophes", "v = '''a''''\n"),
    ("literal-five-apostrophes", "v = '''a'''''\n"),
    ("literal-backslash-before-quote", "v = '''it\\'s'''\n"),
    ("literal-backslash-before-delimiter", "v = '''a\\'''\n"),   # no escape: \''' closes
    ("basic-holds-literal-delimiter", "v = \"\"\"\n'''\nb = 1\n\"\"\"\n"),
    ("literal-holds-basic-delimiter", "v = '''\n\"\"\"\nb = 1\n'''\n"),
])
for _name, _text in AC2.items():
    _reads("ac2-" + _name, key(_text, ["v"], SPANS), ["AC-2"])
for _name, _text in AC3.items():
    _reads("ac3-" + _name, key(_text, ["v"], SPANS), ["AC-3"])

# ---- AC-5: the key after the value is seen -----------------------------------------------------
for _name, _text in list(AC2.items()) + list(AC3.items()):
    _reads("ac5-%s-then-key" % _name, cat(key(_text, ["v"], SPANS), WATCHED), ["AC-5"])
    _reads("ac5-%s-then-table" % _name, cat(key(_text, ["v"], SPANS), WATCHED_TABLE), ["AC-5"])


# ---- AC-4: content is not structure ------------------------------------------------------------
#: What AC-4 writes inside each construct, before the whole trust block for the run's path.
CONTENT = ['sandbox_mode = "danger-full-access"',
           "[sandbox_workspace_write]",
           'writable_roots = ["/elsewhere"]',
           'approval_policy = "never"',
           "# a comment"]


def _element(line):
    if not line:
        return "\n"
    if line.startswith("#"):
        return "  %s\n" % line
    return "  '%s',\n" % line


def content_cases(path):
    """AC-4's configs for the run's ``path``. The lines of :data:`CONTENT` and the whole trust
    block for ``path`` sit inside each construct, at the top level and in a table. Each reads
    as the one key ``doc`` that spans lines. In ``array-strings`` they are elements and comments.
    In ``array-raw`` they are bare lines, which the reader follows and ``tomllib`` rejects."""
    body = "\n".join(CONTENT) + "\n" + trust_block(path)
    values = OrderedDict([
        ("basic", ('doc = """\n' + body + '"""\n', False)),
        ("literal", ("doc = '''\n" + body + "'''\n", False)),
        ("array-strings", ("doc = [\n" + "".join(_element(line) for line in body.split("\n")[:-1])
                           + "]\n", False)),
        ("array-raw", ("doc = [\n" + body + "]\n", True)),
    ])
    out = []
    for name, (text, unparsed) in values.items():
        value = key(text, ["doc"], SPANS)
        for where, part in (("top", cat(value, MODEL)), ("table", cat(TOOL, value))):
            out.append(Case("ac4-%s-%s" % (name, where), part.text, expect(part.events), None,
                            unparsed, ("AC-4",)))
    return out


CASES.extend(content_cases(REPO))


# ---- AC-6: refusals that stay, and the readings beside them -----------------------------------
_refuses("ac6-top-level-inline-table",
         'sandbox_workspace_write = { writable_roots = ["/elsewhere"] }\n',
         "top-level inline table", 1, ["AC-6"])
_refuses("ac6-top-level-dotted-key", 'sandbox_workspace_write.writable_roots = ["/elsewhere"]\n',
         "dotted key", 1, ["AC-6"])
_refuses("ac6-array-of-tables", '[[profiles]]\nname = "fast"\n', "[[array-of-tables]]", 1,
         ["AC-6"])
_refuses("ac6-text-after-basic", 'model = """\nx\n""" y\n', "unclassifiable line", 3, ["AC-6"])
_refuses("ac6-text-after-literal", "model = '''x''' y\n", "unclassifiable line", 1, ["AC-6"])
_refuses("ac6-text-after-array", 'args = [\n  "a",\n] y\n', "unclassifiable line", 3, ["AC-6"])
_refuses("ac6-value-on-next-line", 'approval_policy =\n"never"\n', "key with no value", 1,
         ["AC-6"])
_refuses("ac6-duplicate-key", 'model = "a"\nmodel = "b"\n', "duplicate key model", 2, ["AC-6"])
_refuses("ac6-duplicate-header", '[tui]\ntheme = "dark"\n[tui]\n', "duplicate [tui] header", 3,
         ["AC-6"])
_refuses("ac6-escaped-key", '"approval\\u0070olicy" = "never"\n', "escaped key", 1, ["AC-6"])
_refuses("ac6-bom", '\ufeffmodel = "x"\n', "BOM", None, ["AC-6"])
_refuses("ac6-carriage-return", 'model = "x"\r\n', "CRLF line endings", None, ["AC-6"])
_refuses("ac6-carriage-return-in-string", 'notes = """\nx\r\n"""\n', "CRLF line endings", None,
         ["AC-6"])
MCP_X = table("[mcp_servers.x]\n", ["mcp_servers", "x"])
_reads("ac6-inline-table-in-table", cat(MCP_X, key('env = { A = "1" }\n', ["env"],
                                                   one('{ A = "1" }'))), ["AC-6"])
_reads("ac6-dotted-key-in-mcp-table", cat(MCP_X, key('env.A = "1"\n', ["env", "A"], one('"1"'))),
       ["AC-6"])
_reads("ac6-quoted-header", trust(), ["AC-6"])
_reads("ac6-quoted-header-holding-a-dot",
       cat(table('[mcp_servers."docs.v2"]\n', ["mcp_servers", "docs.v2"]), SERVER), ["AC-6"])


# ---- AC-7: an inline table that spans lines ------------------------------------------------------
_SPANNING = "inline table spanning lines"
_refuses("ac7-top-level", "t = {\n  a = 1 }\n", _SPANNING, 1, ["AC-7"])
_refuses("ac7-top-level-after-a-key", 'model = "x"\nt = {\n  a = 1,\n}\n', _SPANNING, 2, ["AC-7"])
_refuses("ac7-in-table", '[mcp_servers.x]\nenv = {\n  A = "1" }\n', _SPANNING, 2, ["AC-7"])
_refuses("ac7-in-array", "[mcp_servers.x]\nargs = [\n  { a = 1,\n  b = 2 },\n]\n", _SPANNING, 3,
         ["AC-7"])
_refuses("ac7-in-top-level-array", 'args = [\n  "a",\n  { a = 1,\n    b = 2 },\n]\n', _SPANNING, 3,
         ["AC-7"])
_refuses("ac7-top-level-on-one-line", "t = { a = 1 }\n", "top-level inline table", 1, ["AC-7"])
# Valid TOML the reader refuses on purpose: an inline table holding a value that spans lines.
_refuses("ac7-holds-multi-line-string-top", 't = { a = """\nb""" }\n', _SPANNING, 1, ["AC-7"])
_refuses("ac7-holds-multi-line-array-in-table", '[mcp_servers.x]\nenv = { A = [\n  "1"] }\n',
         _SPANNING, 2, ["AC-7"])
_refuses("ac7-holds-multi-line-literal-in-table", "[t]\nx = { a = '''\nb''' }\n", _SPANNING, 2,
         ["AC-7"])
_refuses("ac7-holds-multi-line-string-in-array", 'args = [\n  { a = """\nb""" },\n]\n',
         _SPANNING, 2, ["AC-7"])
_reads("ac7-on-one-line-in-array",
       cat(MCP_X, key("args = [\n  { a = 1, b = 2 },\n]\n", ["args"], SPANS)), ["AC-7"])
_reads("ac7-holds-a-string-closed-on-its-line",
       cat(MCP_X, key('env = { A = """1""" }\n', ["env"], SPANS)), ["AC-7"])


# ---- AC-8: never closed, with and without a final newline ---------------------------------------
_NEVER = OrderedDict([
    ("basic", ('notes = """\nx\n', "multi-line string never closed")),
    ("literal", ("notes = '''\nx\n", "multi-line string never closed")),
    ("array", ('args = [\n  "a",\n', "multi-line array never closed")),
])
for _name, (_text, _construct) in _NEVER.items():
    _refuses("ac8-%s-newline" % _name, _text, _construct, 1, ["AC-8"])
    _refuses("ac8-%s-no-newline" % _name, _text.rstrip("\n"), _construct, 1, ["AC-8"])
    _refuses("ac8-%s-in-table-newline" % _name, "[t]\n" + _text, _construct, 2, ["AC-8"])
    _refuses("ac8-%s-in-table-no-newline" % _name, "[t]\n" + _text.rstrip("\n"), _construct, 2,
             ["AC-8"])
_refuses("ac8-basic-opener-only", 'notes = """', "multi-line string never closed", 1, ["AC-8"])
_refuses("ac8-string-in-array", 'args = [\n  "a",\n  """\n  x\n',
         "multi-line string never closed", 3, ["AC-8"])
_refuses("ac8-escaped-closer", '[t]\nnotes = """x\\"""\n', "multi-line string never closed", 2,
         ["AC-8"])


# ---- AC-9: watched keys whose value spans lines, and the keys beside them that are no hit -------
_ROOTS = 'writable_roots = [\n  "/elsewhere",\n]\n'
_PERMISSIONS = 'sandbox_permissions = [\n  "disk-full-read-access",\n]\n'
_reads("ac9-writable-roots", cat(SWW, key(_ROOTS, ["writable_roots"], SPANS)), ["AC-9", "hit"])
_reads("ac9-writable-roots-empty", cat(SWW, key("writable_roots = [\n]\n", ["writable_roots"],
                                                SPANS)), ["AC-9", "hit"])
_reads("ac9-sandbox-permissions", key(_PERMISSIONS, ["sandbox_permissions"], SPANS),
       ["AC-9", "hit"])
_reads("ac9-sandbox-mode-basic", key('sandbox_mode = """workspace-write"""\n', ["sandbox_mode"],
                                     SPANS), ["AC-9", "hit"])
_reads("ac9-approval-policy-literal", key("approval_policy = '''\nnever\n'''\n",
                                          ["approval_policy"], SPANS), ["AC-9", "hit"])
_reads("ac9-profiles", cat(table("[profiles.fast]\n", ["profiles", "fast"]),
                           key(_PERMISSIONS, ["sandbox_permissions"], SPANS),
                           key('approval_policy = """\nnever\n"""\n', ["approval_policy"], SPANS)),
       ["AC-9"])
_reads("ac9-unlisted", cat(SWW, key('unlisted = [\n  "/elsewhere",\n]\n', ["unlisted"], SPANS)),
       ["AC-9"])
_reads("ac9-sandbox-mode-one-line", key('sandbox_mode = "workspace-write"\n', ["sandbox_mode"],
                                        one('"workspace-write"')), ["AC-9"])


# ---- AC-26: a header's parts stay parts ----------------------------------------------------------
_TRUSTED = key('trust_level = "trusted"\n', ["trust_level"], one('"trusted"'))
_PART_B = cat(table('[projects."/a".b]\n', ["projects", "/a", "b"]), _TRUSTED)
_DOTTED = cat(table('[projects."/a.b"]\n', ["projects", "/a.b"]), _TRUSTED)
_PROJECTS = table("[projects]\n", ["projects"])
_reads("ac26-part-then-b", _PART_B, ["AC-26"])
_reads("ac26-part-holding-a-dot", _DOTTED, ["AC-26"])
_reads("ac26-both", cat(_PART_B, _DOTTED), ["AC-26"])
_refuses("ac26-twice", _DOTTED.text + '[projects."/a.b"]\n', 'duplicate [projects."/a.b"] header',
         3, ["AC-26"])
_reads("ac26-quoted-watched-table",
       cat(table('["sandbox_workspace_write.x"]\n', ["sandbox_workspace_write.x"]),
           key(_ROOTS, ["writable_roots"], SPANS), NETWORK), ["AC-26"])
_reads("ac26-dotted-key-under-projects",
       cat(_PROJECTS, key('"/a".b.trust_level = "trusted"\n', ["/a", "b", "trust_level"],
                          one('"trusted"'))), ["AC-26"])
_reads("ac26-dotted-key-for-the-path",
       cat(_PROJECTS, key('"/a.b".trust_level = "trusted"\n', ["/a.b", "trust_level"],
                          one('"trusted"'))), ["AC-26"])
_reads("ac26-inline-table-under-projects",
       cat(_PROJECTS, key('"/a.b" = { trust_level = "trusted" }\n', ["/a.b"],
                          one('{ trust_level = "trusted" }'))), ["AC-26"])
# BR-25: any other key for the path under [projects] is the operator's own entry.
_reads("ac26-deeper-dotted-key-for-the-path",
       cat(_PROJECTS, key('"/a.b".trust_level.deep = 1\n', ["/a.b", "trust_level", "deep"],
                          one("1"))), ["AC-26"])
# BR-21 (b): trust_level written as a table is a trust_level to a parser, so it is the operator's
# own entry too; another table under the path is not one.
_reads("ac26-trust-level-as-a-table",
       table('[projects."/a.b".trust_level]\n', ["projects", "/a.b", "trust_level"]), ["AC-26"])
_reads("ac26-table-under-trust-level",
       table('[projects."/a.b".trust_level.deep]\n', ["projects", "/a.b", "trust_level", "deep"]),
       ["AC-26"])


# ---- BR-21 (c): a name defined two ways, and the names defined once beside them ----------------
#: Each a duplicate the reader refuses, as ``tomllib`` rejects it: a table header over a key's
#: value or under one, over a table a dotted key made, or naming a table twice; a key over a
#: table (named, implied by a longer header, or made by a dotted key), or one whose dotted parts
#: pass through a value or re-open a table a header named.
_CONFLICTS = [
    ("conflict-value-then-header", "a = 1\n[a]\nb = 1\n", "duplicate [a] header", 2),
    ("conflict-value-then-header-under-it", "a = 1\n[a.b]\n", "duplicate [a.b] header", 2),
    ("conflict-dotted-key-then-header", "[t]\nx.y = 1\n[t.x]\nz = 2\n", "duplicate [t.x] header",
     3),
    ("conflict-deep-dotted-key-then-header", "[a]\nb.c.d = 1\n[a.b]\n", "duplicate [a.b] header",
     3),
    ("conflict-key-then-sub-table", "[t]\na = 1\n[t.a]\n", "duplicate [t.a] header", 3),
    ("conflict-projects-key-then-header",
     '[projects]\n"%s" = 1\n[projects."%s"]\ntrust_level = "trusted"\n' % (REPO, REPO),
     'duplicate [projects."%s"] header' % REPO, 3),
    ("conflict-inline-table-then-sub-table", "[t]\nx = { a = 1 }\n[t.x.b]\n",
     "duplicate [t.x.b] header", 3),
    ("conflict-array-then-header", "[t]\nx = [1]\n[t.x]\n", "duplicate [t.x] header", 3),
    ("conflict-implied-table-named-twice", "[a.b]\n[a]\n[a]\n", "duplicate [a] header", 3),
    ("conflict-dotted-into-implied-then-header", "[a.b.c]\n[a]\nb.x = 1\n[a.b]\n",
     "duplicate [a.b] header", 4),
    ("conflict-value-then-dotted-key-through-it", "[t]\nx = 1\nx.y = 2\n", "duplicate key x.y", 3),
    ("conflict-dotted-key-then-value", "[t]\nx.y = 1\nx = 2\n", "duplicate key x", 3),
    ("conflict-inline-table-then-dotted-key", "[a]\nb = { c = 1 }\nb.d = 2\n",
     "duplicate key b.d", 3),
    ("conflict-implied-table-then-value", "[a.b.c]\n[a]\nb = 1\n", "duplicate key b", 3),
    ("conflict-named-table-then-value", "[a.b]\n[a]\nb = 1\n", "duplicate key b", 3),
    ("conflict-named-table-then-dotted-key", "[a.b]\nx = 1\n[a]\nb.y = 2\n",
     "duplicate key b.y", 4),
]
for _name, _text, _construct, _line in _CONFLICTS:
    _refuses(_name, _text, _construct, _line, ["AC-6", "BR-21"])
# BR-21 (c): a control character other than a tab in a comment. TOML forbids it there, so a
# parser rejects the file; a comment is not inside a value, so the reader refuses it too.
_CONTROL_COMMENTS = [
    ("control-comment-on-its-own-line", '# note \x00\nmodel = "x"\n', 1),
    ("control-comment-after-a-value", 'model = "x"  # note \x01\n', 1),
    ("control-comment-after-a-header", '[tui] # note \x1f\ntheme = "dark"\n', 1),
    ("control-comment-in-an-array", 'args = [\n  "a",  # note \x7f\n]\n', 2),
    ("control-comment-after-a-multi-line-string", 'notes = """\nx\n"""  # note \x0c\n', 3),
]
for _name, _text, _line in _CONTROL_COMMENTS:
    _refuses(_name, _text, "control character in a comment", _line, ["AC-6", "BR-21"])
_reads("control-ok-tab-in-a-comment",
       cat(raw("# a\ttab\n"), key('model = "x"  # and\tanother\n', ["model"], one('"x"'))),
       ["BR-21"])
_reads("control-ok-other-separators-in-a-comment",
       cat(raw("# a no-break space\u00a0a next line\u0085a line separator\u2028\n"),
           key('model = "x"\n', ["model"], one('"x"'))), ["BR-21"])
_A = table("[a]\n", ["a"])
_AB = table("[a.b]\n", ["a", "b"])
_T = table("[t]\n", ["t"])
_ONE = key("x = 1\n", ["x"], one("1"))
_reads("conflict-ok-implied-table-named-once", cat(_AB, _A), ["BR-21"])
_reads("conflict-ok-implied-table-named-at-depth",
       cat(table("[a.b.c]\n", ["a", "b", "c"]), _AB), ["BR-21"])
_reads("conflict-ok-implied-table-with-other-keys",
       cat(_AB, _ONE, _A, key("y = 1\n", ["y"], one("1"))), ["BR-21"])
_reads("conflict-ok-sub-table-of-a-dotted-key",
       cat(_A, key("b.c = 1\n", ["b", "c"], one("1")), table("[a.b.x]\n", ["a", "b", "x"])),
       ["BR-21"])
_reads("conflict-ok-sub-table-of-a-dotted-key-with-a-key",
       cat(_T, key("x.y = 1\n", ["x", "y"], one("1")), table("[t.x.w]\n", ["t", "x", "w"]),
           key("z = 2\n", ["z"], one("2"))), ["BR-21"])
_reads("conflict-ok-dotted-key-into-an-implied-table",
       cat(table("[a.b.c]\n", ["a", "b", "c"]), _A, key("b.x = 1\n", ["b", "x"], one("1"))),
       ["BR-21"])
_reads("conflict-ok-dotted-keys-sharing-a-prefix",
       cat(_T, key("x.y = 1\n", ["x", "y"], one("1")), key("x.z = 2\n", ["x", "z"], one("2"))),
       ["BR-21"])
_reads("conflict-ok-inline-table-then-another-table",
       cat(_T, key("x = { a = 1 }\n", ["x"], one("{ a = 1 }")), table("[t.y]\n", ["t", "y"])),
       ["BR-21"])
_reads("conflict-ok-projects-entry-then-parent",
       cat(table('[projects."%s"]\n' % REPO, ["projects", REPO]), _TRUSTED, _PROJECTS,
           key('"/elsewhere".trust_level = "trusted"\n', ["/elsewhere", "trust_level"],
               one('"trusted"'))), ["BR-21"])


# ---- BR-21 (b): a watched key written as a table, which tomllib yields as that key ------------
_reads("watched-table-sandbox-mode", table("[sandbox_mode]\n", ["sandbox_mode"]),
       ["BR-21", "hit"])
_reads("watched-table-profile", cat(table("[profile]\n", ["profile"]), _ONE), ["BR-21", "hit"])
_reads("watched-table-writable-roots",
       table("[sandbox_workspace_write.writable_roots]\n",
             ["sandbox_workspace_write", "writable_roots"]), ["BR-21", "hit"])
_reads("watched-table-dotted-writable-roots",
       cat(SWW, key("writable_roots.x = 1\n", ["writable_roots", "x"], one("1"))),
       ["BR-21", "hit"])
_reads("watched-table-under-network-access",
       cat(_A, table("[sandbox_workspace_write.network_access.deep]\n",
                     ["sandbox_workspace_write", "network_access", "deep"])), ["BR-21", "hit"])
_reads("watched-table-ok-other-key", cat(SWW, key("other = 1\n", ["other"], one("1"))),
       ["BR-21"])
_reads("watched-table-ok-profiles-fast",
       cat(table("[profiles.fast]\n", ["profiles", "fast"]),
           key('sandbox_mode = "x"\n', ["sandbox_mode"], one('"x"'))), ["BR-21"])
_reads("watched-table-ok-quoted-part-holding-a-dot",
       table('["sandbox_workspace_write.writable_roots"]\n',
             ["sandbox_workspace_write.writable_roots"]), ["BR-21"])
_reads("watched-table-ok-quoted-key-holding-a-dot",
       cat(SWW, key('"writable_roots.x" = 1\n', ["writable_roots.x"], one("1"))), ["BR-21"])
_reads("watched-table-ok-profiles", table("[profiles]\n", ["profiles"]), ["BR-21"])


# ---- BR-20: each construct at the top level, in a table and last, and what follows it ----------
CONSTRUCTS = OrderedDict([
    ("array", key('args = [\n  "--one",  # a comment\n  "--two",\n]', ["args"], SPANS)),
    ("basic", key('notes = """\nfirst line\nsecond line\n"""', ["notes"], SPANS)),
    ("literal", key("notes = '''\nC:\\no\\escapes\n'''", ["notes"], SPANS)),
])
#: What follows a construct, at the top level and in a table: the context the construct sits in
#: there, and the follower. A watched key in a table is the watched table's own.
FOLLOWERS = OrderedDict([
    ("watched-key", ((MODEL, WATCHED),
                     (cat(SWW, key("exclude_slash_tmp = true\n", ["exclude_slash_tmp"],
                                   one("true"))), NETWORK))),
    ("header", ((MODEL, WATCHED_TABLE), (TOOL, WATCHED_TABLE))),
    ("trust-block", ((MODEL, trust()), (TOOL, trust()))),
])
for _name, _construct in CONSTRUCTS.items():
    for _follower, ((_top, _top_next), (_in, _in_next)) in FOLLOWERS.items():
        _reads("place-%s-top-then-%s" % (_name, _follower),
               cat(_top, _construct, raw("\n"), _top_next), ["BR-20"])
        _reads("place-%s-table-then-%s" % (_name, _follower),
               cat(_in, _construct, raw("\n"), _in_next), ["BR-20"])
    for _where, _before in (("top", MODEL), ("table", TOOL)):
        _reads("place-%s-last-%s-newline" % (_name, _where), cat(_before, _construct, raw("\n")),
               ["BR-20"])
        _reads("place-%s-last-%s-no-newline" % (_name, _where), cat(_before, _construct),
               ["BR-20"])


# ---- AC-18: for each ending rule, two cases whose readings differ because of it ----------------
def _then_watched(text):
    return cat(key(text, ["v"], SPANS), WATCHED)


_ESCAPED_QUOTE = 'v = """x\\"""\nsandbox_mode = "danger-full-access"\n"""\n'
_reads("pair-basic-escaped-quote", key(_ESCAPED_QUOTE, ["v"], SPANS), ["AC-18"])
_reads("pair-basic-escaped-backslash", _then_watched('v = """x\\\\"""\n'), ["AC-18"])
_reads("pair-basic-four-quotes", _then_watched('v = """x""""\n'), ["AC-18"])
_refuses("pair-basic-quote-after-delimiter",
         'v = """x""" "\nsandbox_mode = "danger-full-access"\n', "unclassifiable line", 1,
         ["AC-18"])
_reads("pair-basic-five-quotes", _then_watched('v = """x"""""\n'), ["AC-18"])
_refuses("pair-basic-six-quotes", 'v = """x""""""\nsandbox_mode = "danger-full-access"\n',
         "unclassifiable line", 1, ["AC-18"])
_reads("pair-basic-line-ending-backslash", _then_watched('v = """x\\\n"""\n'), ["AC-18"])
_reads("pair-basic-escaped-quote-on-the-next-line",
       key('v = """x\\\n\\"""\nsandbox_mode = "danger-full-access"\n"""\n', ["v"], SPANS),
       ["AC-18"])
_reads("pair-literal-backslash-closes", _then_watched("v = '''x\\'''\n"), ["AC-18"])
_reads("pair-literal-four-apostrophes", _then_watched("v = '''x''''\n"), ["AC-18"])
_refuses("pair-literal-apostrophe-after-delimiter",
         "v = '''x''' '\nsandbox_mode = \"danger-full-access\"\n", "unclassifiable line", 1,
         ["AC-18"])
_reads("pair-literal-five-apostrophes", _then_watched("v = '''x'''''\n"), ["AC-18"])
_refuses("pair-literal-six-apostrophes", "v = '''x''''''\nsandbox_mode = \"danger-full-access\"\n",
         "unclassifiable line", 1, ["AC-18"])
for _name, _open, _close in (("array", "[\n  1,\n", "]"), ("basic", '"""\nx\n', '"""'),
                             ("literal", "'''\nx\n", "'''")):
    _reads("pair-%s-comment-after-close" % _name,
           _then_watched("v = %s%s  # done\n" % (_open, _close)), ["AC-18"])
    _refuses("pair-%s-text-after-close" % _name,
             'v = %s%s sandbox_mode = "danger-full-access"\n' % (_open, _close),
             "unclassifiable line", 3, ["AC-18"])
_reads("pair-array-comment-holds-a-closer", _then_watched('v = [  # ] "\n  1,\n]\n'), ["AC-18"])
_refuses("pair-array-closer-before-the-comment", 'v = [ ]  # "\n  1,\n]\n'
         'sandbox_mode = "danger-full-access"\n', "unclassifiable line", 2, ["AC-18"])

#: Each ending rule of BR-2 and BR-3, and BR-4 (and one of BR-1's), with two cases that differ by
#: a character or two and whose recorded readings differ. The difference is the rule's: the
#: first case reads as it does only because the rule holds, and each is followed by a watched key
#: whose presence in the reading the rule decides.
PAIRS = [
    ("BR-2: a backslash escapes the character after it, so \\\"\"\" does not close",
     "pair-basic-escaped-quote", "pair-basic-escaped-backslash"),
    ("BR-2: one quote directly before the closing delimiter belongs to the string",
     "pair-basic-four-quotes", "pair-basic-quote-after-delimiter"),
    ("BR-2: two quotes may, and no more",
     "pair-basic-five-quotes", "pair-basic-six-quotes"),
    ("BR-2: a backslash that ends a line consumes the newline, not the next line's quote",
     "pair-basic-line-ending-backslash", "pair-basic-escaped-quote-on-the-next-line"),
    ("BR-3: nothing in a literal string is an escape, so \\''' closes",
     "pair-literal-backslash-closes", "pair-basic-escaped-quote"),
    ("BR-3: one apostrophe directly before the closing delimiter belongs to the string",
     "pair-literal-four-apostrophes", "pair-literal-apostrophe-after-delimiter"),
    ("BR-3: two apostrophes may, and no more",
     "pair-literal-five-apostrophes", "pair-literal-six-apostrophes"),
    ("BR-4: after a closing ], a comment, and the next line is read",
     "pair-array-comment-after-close", "pair-array-text-after-close"),
    ('BR-4: after a closing """, a comment, and the next line is read',
     "pair-basic-comment-after-close", "pair-basic-text-after-close"),
    ("BR-4: after a closing ''', a comment, and the next line is read",
     "pair-literal-comment-after-close", "pair-literal-text-after-close"),
    ("BR-1: a comment inside an array opens and closes nothing",
     "pair-array-comment-holds-a-closer", "pair-array-closer-before-the-comment"),
]


# ---- BR-21 (c): a fault inside a value the reader does not interpret ---------------------------
_reads("value-malformed-number", key("timeout = 12abc\n", ["timeout"], one("12abc")), ["BR-21"],
       unparsed_value=True)
_reads("value-malformed-date", key("since = 1979-02-30\n", ["since"], one("1979-02-30")),
       ["BR-21"], unparsed_value=True)
_reads("value-missing-comma", key("ports = [1 2]\n", ["ports"], one("[1 2]")), ["BR-21"],
       unparsed_value=True)
_reads("value-missing-comma-across-lines", key('args = [\n  "a"\n  "b"\n]\n', ["args"], SPANS),
       ["BR-21"], unparsed_value=True)
_reads("value-escape-not-allowed", key('name = "\\q"\n', ["name"], one('"\\q"')), ["BR-21"],
       unparsed_value=True)
_reads("value-escape-not-allowed-across-lines", key('notes = """\n\\q\n"""\n', ["notes"], SPANS),
       ["BR-21"], unparsed_value=True)
_reads("value-malformed-watched", cat(SWW, key("network_access = yes\n", ["network_access"],
                                               one("yes"))), ["BR-21", "hit"], unparsed_value=True)

# ---- a line the reader cannot place ----------------------------------------------------------
_refuses("line-not-toml", "this is not toml\n", "unclassifiable line", 1, ["BR-7"])
_refuses("line-unterminated-string", 'model = "x\n', "unterminated string", 1, ["BR-7"])
_refuses("line-unbalanced-bracket", "ports = [1}\n", "unbalanced bracket", 1, ["BR-7"])
_refuses("line-unterminated-header", "[tui\n", "unterminated table header", 1, ["BR-7"])
_refuses("line-after-a-value-is-placed-too", 'v = [\n  1,\n]\nthis is not toml\n',
         "unclassifiable line", 4, ["BR-7"])

#: Every case by name.
BY_NAME = OrderedDict((case.name, case) for case in CASES)

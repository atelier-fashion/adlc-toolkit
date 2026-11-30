"""REQ-655 BR-5 and REQ-721: the TOML reader fails closed, follows a multi-line array or
string to the end TOML gives it, names a table by its parts, and a merge moves no byte it
does not own. Every refusing case stands beside one that must read (LESSON-440)."""

import pytest

import toml_merge as tm

VALUES = {"sandbox_mode": "workspace-write", "approval_policy": "on-request"}
REFUSE = {"sandbox_mode": ["danger-full-access"], "approval_policy": ["never"]}
TABLE = "sandbox_workspace_write"
REPO = "/srv/work/repo"


def merge(text):
    return tm.merge_owned(text, VALUES, REFUSE, ("profile",), TABLE)


def refusal(text, **kwargs):
    with pytest.raises(tm.TomlConstructError) as err:
        tm.scan(text, **kwargs)
    return err.value


def spans(text):
    """Each top-level key with the first and last line of its value."""
    return [(key, value.line, value.end_line) for key, value in tm.scan(text).top.items()]


def line_offsets(text):
    offsets, pos = [], 0
    while pos < len(text):
        offsets.append(pos)
        newline = text.find("\n", pos)
        pos = len(text) if newline < 0 else newline + 1
    return offsets


def test_fresh_file_gets_exactly_the_owned_keys():
    out = merge("")
    assert out.text == 'sandbox_mode = "workspace-write"\napproval_policy = "on-request"\n'
    assert out.added == ["sandbox_mode", "approval_policy"]


def test_merge_keeps_every_other_key():
    out = merge('model = "x"\n')
    assert out.text.startswith('model = "x"\n') and "sandbox_mode" in out.text
    assert out.conflicts == []


def test_a_second_merge_changes_nothing():
    once = merge('model = "x"\n').text
    assert merge(once).text == once


def test_keys_go_above_the_first_header_and_the_table_stays_byte_identical():
    table = '[tui]\ntheme = "dark"   # a comment\n\n[projects."%s"]\ntrust_level = "trusted"\n' % REPO
    text = 'model = "x"\n\n' + table
    out = merge(text)
    assert out.text.endswith(table)
    assert out.text.index("sandbox_mode") < out.text.index("[tui]")
    found = tm.scan(out.text, tuple(VALUES), TABLE)
    assert list(found.top) == ["model", "sandbox_mode", "approval_policy"]


def test_an_owned_key_with_another_value_is_reported_and_left():
    text = 'sandbox_mode = "read-only"\n'
    out = merge(text)
    assert 'sandbox_mode = "read-only"' in out.text
    assert out.conflicts and "read-only" in out.conflicts[0]


@pytest.mark.parametrize("line", ['sandbox_mode = "danger-full-access"\n',
                                  'approval_policy = "never"\n'])
def test_a_refused_posture_raises(line):
    with pytest.raises(tm.PostureRefused):
        merge(line)


#: ``None`` is a case that must read: each refusal stands beside a reading (LESSON-440).
@pytest.mark.parametrize("text,construct", [
    ('sandbox_mode = "a"\nsandbox_mode = "b"\n', "duplicate key"),
    ('sandbox_mode = "a"\nmodel = "b"\n', None),
    ('[t]\nsandbox_mode = "x"\n', "inside a table"),
    ('[t]\nmodel = "x"\n', None),
    ('a.b = 1\n', "dotted key"),
    ('sandbox_workspace_write.writable_roots = []\n', "dotted key"),
    ('[mcp_servers.docs]\nenv.LEVEL = "debug"\n', None),
    ('"sandbox_mode" = "x"\n', "quoted key spelling"),
    ("'approval_policy' = 'x'\n", "quoted key spelling"),
    ('"model" = "x"\n', None),
    ('x = { a = 1 }\n', "top-level inline table"),
    ('x = {\n  a = 1,\n}\n', "inline table spanning lines"),
    ('[t]\nx = { a = 1 }\n', None),
    ('[t]\nx = {\n  a = 1 }\n', "inline table spanning lines"),
    ('[t]\nroots = [\n  { a = 1 },\n]\n', None),
    ('[[a]]\nb = 1\n', "[[array-of-tables]]"),
    ('[a]\nb = 1\n', None),
    ('[sandbox_workspace_write]\na = 1\n[sandbox_workspace_write]\nb = 2\n',
     "duplicate [sandbox_workspace_write]"),
    ('[sandbox_workspace_write]\na = 1\n[sandbox_workspace_write.x]\nb = 2\n', None),
    ('["sandbox_workspace_write"]\na = 1\n', "quoted [sandbox_workspace_write]"),
    ('[ sandbox_workspace_write ]\na = 1\n', "spaced [sandbox_workspace_write]"),
    ('[projects."%s"]\ntrust_level = "trusted"\n' % REPO, None),
    ('[mcp_servers."docs.v2"]\ncommand = "x"\n', None),
    ('profile = "x"\n', "top-level profile"),
    ('[profiles.fast]\nprofile = "x"\n', None),
    # The three that REQ-721 turned from refusals into readings (AC-25).
    ('note = """\nx\n"""\n', None),
    ("note = '''x'''\n", None),
    ('roots = [\n  "a",\n]\n', None),
    # Text after a closing delimiter refuses; a comment after it reads (BR-4).
    ('note = """x"""  y\n', "unclassifiable line at line 1"),
    ("note = '''\nx\n''' y\n", "unclassifiable line at line 3"),
    ('roots = [\n  "a",\n] y\n', "unclassifiable line at line 3"),
    ('note = """x"""  # a comment\n', None),
    ('roots = [\n  "a",\n]  # a comment\n', None),
    ('note =\n  "x"\n', "key with no value"),
    ('note = """\nx\n', "multi-line string never closed at line 1"),
    ('roots = [\n  "a",\n', "multi-line array never closed at line 1"),
    ('a = 1\r\n', "CRLF"),
    ('\ufeffa = 1\n', "BOM"),
    ('a = 1', "missing trailing newline"),
    ('a = 1\n', None),
])
def test_each_fail_closed_construct(text, construct):
    if construct is None:
        out = merge(text)
        assert set(VALUES) <= set(tm.scan(out.text, tuple(VALUES), TABLE).top)
        return
    with pytest.raises(tm.TomlConstructError) as err:
        merge(text)
    assert construct in str(err.value)


@pytest.mark.parametrize("text,construct", [
    ('sandbox_mode = "danger\\u002dfull-access"\n', "not a plain string"),
    ('sandbox_mode = 5\n', "not a plain string"),
    ('["sandbox_workspace\\u005fwrite"]\n', "escaped key"),
    ('note =\n', "key with no value"),
    ('note = # a comment\n', "key with no value"),
])
def test_what_would_hide_a_refused_value_fails_closed(text, construct):
    with pytest.raises(tm.TomlConstructError) as err:
        merge(text)
    assert construct in str(err.value)


def test_a_literal_string_is_still_refused():
    with pytest.raises(tm.PostureRefused):
        merge("sandbox_mode = 'danger-full-access'\n")


def test_strings_and_arrays_hide_nothing():
    text = ('note = "a [b] # c = d"\n'
            "lit = 'sandbox_mode = \"x\"'\n"
            'arr = ["x]", "#y", "=z", ["n"]]  # a comment with = and [\n'
            '[t]\nv = "[not] a header"\n')
    found = tm.scan(text, tuple(VALUES), TABLE)
    assert list(found.top) == ["note", "lit", "arr"]
    assert found.headers == [("t",)]
    assert merge(text).text.endswith('[t]\nv = "[not] a header"\n')


def test_a_quoted_header_naming_another_table_is_classified():
    text = '[projects."%s"]\ntrust_level = "trusted"\n' % REPO
    found = tm.scan(text, tuple(VALUES), TABLE)
    assert found.headers == [("projects", REPO)]
    assert found.table_keys[("projects", REPO)][("trust_level",)].raw == '"trusted"'


# --- REQ-721: what the reader understands ------------------------------------------------

#: AC-2: each array reads and reports its key once, spanning lines. The last is BR-1's
#: must-not-refuse case: an MCP server's args, one per line, a trailing comma and a comment.
ARRAYS = [
    'args = [\n  ["a", "b"],\n  [\n    "c",\n  ],\n]\n',
    "args = [\n  '] [ # = \"\"\"',\n]\n",
    'args = [\n  "a",\n  # a comment line\n\n  "b",\n]\n',
    'args = [\n  "a",  # it\'s ] """ \'\'\'\n  "b",\n]\n',
    # a comment opens nothing: read as text, its ] or its quote would end the array early
    'args = [  # a ] and a "\n  "a",\n]\n',
    'args = [\n  "a",  # it\'s\n  "b",\n]\n',
    'args = [\n  "a",\n]  # closed\n',
    'args = [\n  { name = "a", value = 1 },\n]\n',
    'args = [\n  """\n  a\n  """,\n]\n',
    'args = [\n  "-y",  # npx flag\n  "@example/server",\n  "--root",\n  "%s",\n]\n' % REPO,
]


@pytest.mark.parametrize("array", ARRAYS)
def test_multi_line_arrays_read(array):
    lines = array.count("\n")
    assert spans(array) == [("args", 1, lines)]
    assert tm.scan(array).top["args"].raw is None
    in_table = "[mcp_servers.docs]\ncommand = \"npx\"\n" + array + "[tui]\n"
    found = tm.scan(in_table)
    assert found.headers == [("mcp_servers", "docs"), ("tui",)]
    value = found.table_keys[("mcp_servers", "docs")][("args",)]
    assert (value.raw, value.line, value.end_line) == (None, 3, 2 + lines)
    assert list(found.table_keys[("mcp_servers", "docs")]) == [("command",), ("args",)]


def test_a_one_line_array_keeps_its_text():
    assert tm.scan('args = ["a", \'b\', 1]  # c\n').top["args"].raw == '["a", \'b\', 1]'


#: AC-3 and AC-18: where a ``\"\"\"`` string ends. Each case is followed by a key whose line,
#: or whose presence, a reader without that ending rule would report differently.
BASIC = [
    ('a = """x"""\nb = 1\n', [("a", 1, 1), ("b", 2, 2)]),
    ('a = """\nx\n"""\nb = 1\n', [("a", 1, 3), ("b", 4, 4)]),
    # \" consumes the quote, so \""" does not close: b = 1 is inside the string.
    ('a = """x\\"""\nb = 1\n"""\nc = 2\n', [("a", 1, 3), ("c", 4, 4)]),
    # \\ consumes the backslash, so \\""" closes.
    ('a = """x\\\\"""\nb = 1\n', [("a", 1, 1), ("b", 2, 2)]),
    # four and five quotes close, the first one or two belonging to the string.
    ('a = """x""""\nb = 1\n', [("a", 1, 1), ("b", 2, 2)]),
    ('a = """x"""""\nb = 1\n', [("a", 1, 1), ("b", 2, 2)]),
    ('a = """\nx""""\nb = 1\n', [("a", 1, 2), ("b", 3, 3)]),
    ('a = """"""\nb = 1\n', [("a", 1, 1), ("b", 2, 2)]),
    # a backslash ending a line consumes the newline, which still counts as a line.
    ('a = """x\\\n"""\nb = 1\n', [("a", 1, 2), ("b", 3, 3)]),
    ('a = """x\\\n\n  y"""\nb = 1\n', [("a", 1, 3), ("b", 4, 4)]),
    # an escaped backslash at a line end leaves the newline a newline.
    ('a = """x\\\\\n"""\nb = 1\n', [("a", 1, 2), ("b", 3, 3)]),
    # an apostrophe delimiter inside a basic string is text.
    ("a = \"\"\"\n'''\nb = 1\n\"\"\"\nc = 2\n", [("a", 1, 4), ("c", 5, 5)]),
]


@pytest.mark.parametrize("text,expected", BASIC)
def test_multi_line_basic_strings_end_where_toml_ends_them(text, expected):
    found = tm.scan(text)
    assert spans(text) == expected
    assert found.top["a"].raw is None


def test_a_sixth_quote_is_text_after_the_delimiter():
    assert str(refusal('a = """x""""""\n')) == "unclassifiable line at line 1"
    assert str(refusal("a = '''x''''''\n")) == "unclassifiable line at line 1"


LITERAL = [
    ("a = '''x'''\nb = 1\n", [("a", 1, 1), ("b", 2, 2)]),
    ("a = '''\nx\n'''\nb = 1\n", [("a", 1, 3), ("b", 4, 4)]),
    # nothing escapes, so \''' closes.
    ("a = '''x\\'''\nb = 1\n", [("a", 1, 1), ("b", 2, 2)]),
    ("a = '''\nC:\\dir\\'''\nb = 1\n", [("a", 1, 2), ("b", 3, 3)]),
    # four and five apostrophes close.
    ("a = '''x''''\nb = 1\n", [("a", 1, 1), ("b", 2, 2)]),
    ("a = '''x'''''\nb = 1\n", [("a", 1, 1), ("b", 2, 2)]),
    # a backslash before an apostrophe inside the string.
    ("a = '''it\\'s'''\nb = 1\n", [("a", 1, 1), ("b", 2, 2)]),
    # a basic delimiter inside a literal string is text.
    ("a = '''\n\"\"\"\nb = 1\n'''\nc = 2\n", [("a", 1, 4), ("c", 5, 5)]),
]


@pytest.mark.parametrize("text,expected", LITERAL)
def test_multi_line_literal_strings_end_where_toml_ends_them(text, expected):
    assert spans(text) == expected
    assert tm.scan(text).top["a"].raw is None


@pytest.mark.parametrize("text,expected", [
    ('a = "x\\"y"\nb = 1\n', '"x\\"y"'),
    ("a = 'x\\'\nb = 1\n", "'x\\'"),
    ('a = "x\'\'\'y"\n', '"x\'\'\'y"'),
])
def test_one_line_strings_end_where_toml_ends_them(text, expected):
    assert tm.scan(text).top["a"].raw == expected


@pytest.mark.parametrize("text", ['a = "x\nb = 1\n', 'a = "x\\\ny"\n', "a = 'x\ny'\n"])
def test_a_newline_before_the_closing_quote_is_an_unterminated_string(text):
    err = refusal(text)
    assert str(err) == "unterminated string at line 1"
    assert err.kind == "line"


#: BR-4 and AC-5: after each multi-line value the next line reads as any line does. The
#: strings are AC-3's cases cut at the key ``b`` that follows them.
AFTER = ARRAYS + [text[:text.index("\nb = 1\n") + 1] for text, expected in BASIC + LITERAL
                  if "b" in [key for key, _first, _last in expected]]


@pytest.mark.parametrize("value", AFTER)
def test_the_line_after_a_multi_line_value_is_read(value):
    key = next(iter(tm.scan(value).top))
    hit = tm.scan(value + 'sandbox_mode = "danger-full-access"\n')
    assert hit.top["sandbox_mode"].raw == '"danger-full-access"'
    assert list(hit.top) == [key, "sandbox_mode"]
    table = tm.scan(value + "[sandbox_workspace_write]\nnetwork_access = true\n")
    assert table.headers == [("sandbox_workspace_write",)]
    assert table.table_keys[("sandbox_workspace_write",)][("network_access",)].raw == "true"
    closing = value.rstrip("\n").split("\n")[-1]
    commented = value.rstrip("\n") + "   # closed here\n"
    assert list(tm.scan(commented + "model = \"x\"\n").top) == [key, "model"]
    if "#" not in closing:
        with pytest.raises(tm.TomlConstructError) as err:
            tm.scan(value.rstrip("\n") + ' model = "x"\n')
        assert (err.value.construct, err.value.line) == ("unclassifiable line",
                                                         value.count("\n"))


def test_lines_split_on_newline_only():
    text = ('# a note\xa0sandbox_mode = "danger-full-access"\n'
            '# a note\x85approval_policy = "never"\n'
            '# a note\u2028[sandbox_workspace_write]\n'
            'a = "x\u2028y = 1"\n'
            'b = """\x0c\n[t]\u2028c = 1\n"""\n')
    found = tm.scan(text)
    assert list(found.top) == ["a", "b"]
    assert found.headers == []
    assert found.top["a"].raw == '"x\u2028y = 1"'
    assert (found.top["b"].line, found.top["b"].end_line) == (5, 7)
    # A form feed in a comment starts no line either, and TOML forbids it there: the file
    # is refused, so nothing after it is read as a key.
    err = refusal('# a note\x0csandbox_mode = "danger-full-access"\n')
    assert (err.construct, err.line) == ("control character in a comment", 1)


@pytest.mark.parametrize("line,construct", [
    (" \t", None), ("\x0c", "unclassifiable line at line 2"),
    ("\xa0", "unclassifiable line at line 2"), ("[t]\x0c", "unclassifiable line at line 2"),
])
def test_a_blank_is_a_space_or_a_tab(line, construct):
    """A line split on a newline only may hold a form feed alone; TOML's blanks are a space
    and a tab, so that line is not blank and refuses, as a TOML parser rejects it."""
    text = "a = 1\n%s\nb = 2\n" % line
    if construct is None:
        assert list(tm.scan(text).top) == ["a", "b"]
    else:
        assert str(refusal(text)) == construct


# --- REQ-721: what stays a refusal ----------------------------------------------------------

@pytest.mark.parametrize("text", [
    '[t]\nx = {\n  a = 1 }\n',
    '[t]\nx = { a = 1,\n  b = 2 }\n',
    '[t]\nx = { a = 1 # a comment\n}\n',
    '[t]\nx = { a = """\nb""" }\n',
    '[t]\nx = { a = [\n  1] }\n',
    '[t]\nargs = [\n  { a = 1,\n    b = 2 },\n]\n',
    'args = [\n  "a",\n  { a = 1,\n    b = 2 },\n]\n',
])
def test_an_inline_table_spanning_lines_is_named_as_that(text):
    err = refusal(text)
    opening = [n for n, line in enumerate(text.split("\n"), 1) if "{" in line][0]
    assert str(err) == "inline table spanning lines at line %d" % opening
    assert err.kind == "inline table spanning lines"
    assert err.action == tm.ACTIONS["inline table spanning lines"]
    assert "multi-line array" not in str(err)


def test_an_inline_table_on_one_line_reads():
    found = tm.scan('[t]\nx = { a = 1, b = [1, 2], c = "}" }\ny = { a = """z""" }\n'
                    'args = [\n  { a = 1 },\n  { b = { c = 2 } },\n]\n')
    keys = found.table_keys[("t",)]
    assert keys[("x",)].raw == '{ a = 1, b = [1, 2], c = "}" }'
    assert (keys[("y",)].raw, keys[("y",)].where()) == (None, "line 3")
    assert keys[("args",)].where() == "lines 4 to 7"


def test_a_top_level_inline_table_is_named_by_whether_it_spans_lines():
    """AC-7: at the top level too, an inline table that spans lines is refused as that; one
    on its line is a top-level inline table. The key's own refusals still come first for
    the one-line form."""
    err = refusal('a = 1\nx = {\n  a = 1,\n}\n')
    assert (str(err), err.kind) == ("inline table spanning lines at line 2",
                                    "inline table spanning lines")
    err = refusal('x = { a = 1 }\n')
    assert (str(err), err.kind) == ("top-level inline table at line 1", "top-level inline table")


@pytest.mark.parametrize("text,construct,line,key_line", [
    ('a = 1\nnote = """\nx\n', "multi-line string never closed", 2, 2),
    ('a = 1\nnote = """\nx', "multi-line string never closed", 2, 2),
    ("a = 1\nnote = '''\nx\n", "multi-line string never closed", 2, 2),
    ("a = 1\nnote = '''x", "multi-line string never closed", 2, 2),
    ('a = 1\nargs = [\n  "x",\n', "multi-line array never closed", 2, 2),
    ('a = 1\nargs = [\n  "x",', "multi-line array never closed", 2, 2),
    ('[t]\nargs = [\n  [\n    "x",\n  ],\n', "multi-line array never closed", 2, 2),
    ('[t]\nnote = """x\\"""\n', "multi-line string never closed", 2, 2),
    # a string never closed inside an array is named, at the line the string opens on
    ('args = [\n  "a",\n  """\n  x\n', "multi-line string never closed", 3, 1),
])
def test_never_closed_names_the_opening_line(text, construct, line, key_line):
    # A caller reads a file with no final newline as if it had one, as the exec checks do.
    err = refusal(text if text.endswith("\n") else text + "\n")
    assert str(err) == "%s at line %d" % (construct, line)
    assert (err.kind, err.action) == ("never closed", "close it")
    assert tm.outline(text).unknown_from == line_offsets(text)[key_line - 1]


@pytest.mark.parametrize("text", [
    'a = 1\nnote = """\nx"""', "a = 1\nnote = '''\nx'''", 'a = 1\nargs = [\n  "x"]',
])
def test_closed_on_the_last_line_with_no_final_newline_reads(text):
    assert spans(text + "\n") == [("a", 1, 1), (text.split("\n")[1].split(" ")[0], 2, 3)]
    assert tm.outline(text) == tm.Outline([0, 6], None)


@pytest.mark.parametrize("text,construct,line", [
    # a line the reader cannot place refuses after a multi-line value as anywhere else
    ('a = [\n  1,\n]\nthis is not toml\n', "unclassifiable line", 4),
    ('a = """\nx\n"""\n= 1\n', "unclassifiable line", 4),
    ("a = '''\nx\n'''\n[t\n", "unterminated table header", 4),
    ('a = [\n  1,\n]\nb\n', "unclassifiable line", 4),
    ('a = [\n  1,\n]\n[[b]]\n', "[[array-of-tables]]", 4),
    # a stray closer, a quote in a bare value
    ('a = [1]]\n', "unclassifiable line", 1),
    ('a = true]\n', "unclassifiable line", 1),
    ('a = 1"x"\n', "unclassifiable line", 1),
    ('a = [1}\n', "unbalanced bracket", 1),
    ('a = [\n  {b = 1]\n]\n', "unbalanced bracket", 2),
    # nothing is read past a refused construct: the first one is named
    ('a = "x" junk\nb = """\n', "unclassifiable line", 1),
    ('x = { a = 1 }\nb = [\n', "top-level inline table", 1),
    ('[[a]]\nb = """\n', "[[array-of-tables]]", 1),
    ('args = [\n  {b = 1,\n  c = 2},\n]\nd = """\n', "inline table spanning lines", 2),
    ('a = """\nx\n"""\na = 1\nb = [\n', "duplicate key a", 4),
])
def test_nothing_is_skipped_or_guessed(text, construct, line):
    err = refusal(text)
    assert (err.construct, err.line) == (construct, line)


def test_a_config_of_understood_forms_reads_whole():
    """BR-7's must-not-refuse case, and AC-1's realistic config as the reader sees it."""
    text = ('model = "gpt-x"\n'
            'notify = [\n  "notify-send",\n  "done",\n]\n'
            'instructions = """\nBe brief.\n[not] a header = "x"\n"""\n'
            '\n[mcp_servers.docs]\ncommand = "npx"\n'
            'args = [\n  "-y",  # npx flag\n  "@example/docs",\n]\n'
            'env = { LEVEL = "debug" }\n'
            '\n[mcp_servers.files]\ncommand = "files"\nargs = [\n  "--root",\n  "%s"\n]\n'
            '\n[projects."/srv/work/other"]\ntrust_level = "trusted"\n' % REPO)
    found = tm.scan(text)
    assert list(found.top) == ["model", "notify", "instructions"]
    assert found.headers == [("mcp_servers", "docs"), ("mcp_servers", "files"),
                             ("projects", "/srv/work/other")]
    assert list(found.table_keys[("mcp_servers", "docs")]) == [("command",), ("args",), ("env",)]
    assert found.table_keys[("mcp_servers", "docs")][("env",)].raw == '{ LEVEL = "debug" }'


def test_what_is_inside_a_value_is_not_interpreted():
    """ADR-1's declared residual: the reader knows where a value ends, not whether its
    content is well formed, so these read here and a TOML parser rejects them whole."""
    found = tm.scan('a = [1 2]\nb = 12abc\nc = "\\q"\n')
    assert [v.raw for v in found.top.values()] == ["[1 2]", "12abc", '"\\q"']


# --- REQ-721: names -------------------------------------------------------------------------

def test_tables_and_keys_are_named_by_their_parts():
    text = ('[projects."/a".b]\ntrust_level = "trusted"\n'
            '[projects."/a.b"]\ntrust_level = "trusted"\n'
            '[mcp_servers.docs]\n"/a".b = 1\n"/a.b" = 1\nenv.LEVEL = "debug"\n'
            '["sandbox_workspace_write.x"]\na = 1\n')
    found = tm.scan(text, owned_table=TABLE)
    assert found.headers == [("projects", "/a", "b"), ("projects", "/a.b"),
                             ("mcp_servers", "docs"), ("sandbox_workspace_write.x",)]
    assert list(found.table_keys[("mcp_servers", "docs")]) == [("/a", "b"), ("/a.b",),
                                                               ("env", "LEVEL")]
    assert ("sandbox_workspace_write",) not in found.table_keys
    # the same header twice still refuses, named by its parts
    twice = text + '[projects."/a.b"]\n'
    assert str(refusal(twice)) == 'duplicate [projects."/a.b"] header at line 11'
    # and the same key twice in a table
    err = refusal('[t]\n"/a".b = 1\n"/a".b = 2\n')
    assert (str(err), err.kind) == ('duplicate key "/a".b at line 3', "duplicate")
    # the offsets of a table are its header line's
    assert found.table_begin[("projects", "/a.b")] == text.index('[projects."/a.b"]')
    assert found.table_end[("projects", "/a.b")] == text.index('trust_level', 30)
    assert found.first_header_offset == 0


@pytest.mark.parametrize("parts,spelled", [
    (("sandbox_workspace_write",), "sandbox_workspace_write"),
    (("mcp_servers", "docs"), "mcp_servers.docs"),
    (("projects", "/a.b"), 'projects."/a.b"'),
    (("projects", "/a", "b"), 'projects."/a".b'),
    (("a b", ""), '"a b".""'),
])
def test_name_quotes_a_part_that_is_not_bare(parts, spelled):
    assert tm.name(parts) == spelled


@pytest.mark.parametrize("text,construct", [
    ('["sandbox_workspace_write"]\na = 1\n', "quoted [sandbox_workspace_write] header at line 1"),
    ("['sandbox_workspace_write']\na = 1\n", "quoted [sandbox_workspace_write] header at line 1"),
    ('[ sandbox_workspace_write ]\na = 1\n', "spaced [sandbox_workspace_write] header at line 1"),
    ('[sandbox_workspace_write]\na.b = 1\n', "dotted key at line 2"),
    ('[sandbox_workspace_write]\n"a.b" = 1\n', None),
    ('[sandbox_workspace_write.x]\na.b = 1\n', None),
    ('["sandbox_workspace_write.x"]\na.b = 1\n', None),
    ('[sandbox_workspace_write]  # mine\na = 1\n', None),
])
def test_the_owned_table_is_compared_by_its_parts(text, construct):
    if construct is None:
        tm.scan(text, owned_table=TABLE)
        return
    err = refusal(text, owned_table=TABLE)
    assert (str(err), err.kind, err.action) == (construct, None, None)


# --- REQ-721: values and refusals -----------------------------------------------------------

def test_a_value_carries_its_text_only_in_one_line_form():
    text = ('a = "x"  # c\n'
            'b = [\n  "MARKER-one",\n]  # c\n'
            'c = """MARKER-two"""\n'
            'd = ["""MARKER-three"""]\n'
            "e = '''\nMARKER-four\n'''\n")
    found = tm.scan(text)
    a, b, c, d, e = found.top.values()
    assert a == tm.Value('"x"', 1, 1, 0, len('a = "x"  # c'))
    assert (a.where(), tm.describe(a)) == ("line 1", '"x"')
    assert (b.raw, b.where(), tm.describe(b)) == (None, "lines 2 to 4", "a value on lines 2 to 4")
    assert (b.begin, b.end) == (text.index("b ="), text.index("  # c\nc") + 5)
    assert (c.raw, c.where(), d.raw, e.where()) == (None, "line 5", None, "lines 7 to 9")
    assert "MARKER" not in repr(vars(found))


def test_no_refusal_quotes_text_from_inside_a_value():
    for text in ('a = """\nMARKER\n""" x\n', 'a = [\n  "MARKER",\n] x\n',
                 'a = """\nMARKER\n', '[t]\nx = { a = "MARKER",\n  b = 1 }\n'):
        assert "MARKER" not in str(refusal(text))


@pytest.mark.parametrize("raw,spelled", [
    (None, None), ('"""x"""', None), ("'''x'''", None), ('"x"', "x"), ("'x'", "x"),
    ('"x\\"y"', None), ("5", None),
])
def test_plain_string(raw, spelled):
    assert tm.plain_string(raw) == spelled


@pytest.mark.parametrize("text,message,kind", [
    ('\ufeffa = 1\n', "BOM", "encoding"),
    ('a = 1\r\n', "CRLF line endings", "encoding"),
    ('[[a]]\n', "[[array-of-tables]] at line 1", "array of tables"),
    ('x = { a = 1 }\n', "top-level inline table at line 1", "top-level inline table"),
    ('a.b = 1\n', "dotted key at line 1", "top-level dotted key"),
    ('[t]\nx = {\n}\n', "inline table spanning lines at line 2", "inline table spanning lines"),
    ('a = """\n', "multi-line string never closed at line 1", "never closed"),
    ('a = [\n', "multi-line array never closed at line 1", "never closed"),
    ('a b\n', "unclassifiable line at line 1", "line"),
    ('a = [1}\n', "unbalanced bracket at line 1", "line"),
    ('a = "x\n', "unterminated string at line 1", "line"),
    ('[a\n', "unterminated table header at line 1", "line"),
    ('a =\n', "key with no value at line 1", "no value"),
    ('a = 1\na = 2\n', "duplicate key a at line 2", "duplicate"),
    ('[a]\n[a]\n', "duplicate [a] header at line 2", "duplicate"),
    ('"a\\u0062" = 1\n', "escaped key at line 1", "escaped key"),
])
def test_each_refusal_carries_its_kind_and_action(text, message, kind):
    err = refusal(text)
    assert (str(err), err.kind, err.action) == (message, kind, tm.ACTIONS[kind])


#: A name defined two ways, and beside each shape a name defined once that must read, with the
#: tables it reads as. ``None`` is a refusal's place in the second column.
@pytest.mark.parametrize("text,message,tables", [
    # a header over a key's value, or under one
    ("a = 1\n[a]\nb = 1\n", "duplicate [a] header at line 2", None),
    ("a = 1\n[a.b]\n", "duplicate [a.b] header at line 2", None),
    ("[t]\na = 1\n[t.a]\n", "duplicate [t.a] header at line 3", None),
    ('[projects]\n"%s" = 1\n[projects."%s"]\ntrust_level = "trusted"\n' % (REPO, REPO),
     'duplicate [projects."%s"] header at line 3' % REPO, None),
    ("[t]\nx = { a = 1 }\n[t.x.b]\n", "duplicate [t.x.b] header at line 3", None),
    ("[t]\nx = [1]\n[t.x]\n", "duplicate [t.x] header at line 3", None),
    ("[t]\nx = { a = 1 }\n[t.y]\n", None, [("t",), ("t", "y")]),
    ('[projects."%s"]\ntrust_level = "trusted"\n[projects]\n"/elsewhere".trust_level = "x"\n'
     % REPO, None, [("projects", REPO), ("projects",)]),
    # a header over a table a dotted key made, or naming a table twice
    ("[t]\nx.y = 1\n[t.x]\nz = 2\n", "duplicate [t.x] header at line 3", None),
    ("[a]\nb.c.d = 1\n[a.b]\n", "duplicate [a.b] header at line 3", None),
    ("[a.b.c]\n[a]\nb.x = 1\n[a.b]\n", "duplicate [a.b] header at line 4", None),
    ("[a.b]\n[a]\n[a]\n", "duplicate [a] header at line 3", None),
    ("[t]\nx.y = 1\n[t.x.w]\nz = 2\n", None, [("t",), ("t", "x", "w")]),
    ("[a]\nb.c = 1\n[a.b.x]\n", None, [("a",), ("a", "b", "x")]),
    ("[a.b]\n[a]\n", None, [("a", "b"), ("a",)]),
    ("[a.b.c]\n[a.b]\n", None, [("a", "b", "c"), ("a", "b")]),
    # a key over a table, or a dotted key through a value or into a table a header named
    ("[t]\nx = 1\nx.y = 2\n", "duplicate key x.y at line 3", None),
    ("[t]\nx.y = 1\nx = 2\n", "duplicate key x at line 3", None),
    ("[a]\nb = { c = 1 }\nb.d = 2\n", "duplicate key b.d at line 3", None),
    ("[a.b.c]\n[a]\nb = 1\n", "duplicate key b at line 3", None),
    ("[a.b]\n[a]\nb = 1\n", "duplicate key b at line 3", None),
    ("[a.b]\nx = 1\n[a]\nb.y = 2\n", "duplicate key b.y at line 4", None),
    ("[t]\nx.y = 1\nx.z = 2\n", None, [("t",)]),
    ("[a.b.c]\n[a]\nb.x = 1\n", None, [("a", "b", "c"), ("a",)]),
    ("[a.b]\nx = 1\n[a]\ny = 1\n", None, [("a", "b"), ("a",)]),
])
def test_a_name_defined_two_ways_is_refused(text, message, tables):
    """REQ-721 BR-7, BR-21 (c): a name the file defines two ways (a table over a key's value or
    under one, a header over a table a dotted key made or naming a table twice, a key over a
    table, a dotted key through a value or into a table a header named) is refused as a
    duplicate, as a TOML parser rejects it, with the action to keep one. Beside each shape, a
    name defined once reads (the must-not-refuse cases). A table a longer header implied may be
    named once, a header may add a table under one a dotted key made, a dotted key may go into a
    table only a header implied, and two dotted keys may share a prefix."""
    if message is None:
        assert tm.scan(text).headers == tables
        return
    err = refusal(text)
    assert (str(err), err.kind, err.action) == (message, "duplicate", "keep one")
    assert err.construct.startswith(("duplicate [", "duplicate key "))


def test_actions_are_the_table_of_adr_5():
    assert list(tm.ACTIONS) == [
        "top-level inline table", "top-level dotted key", "array of tables",
        "inline table spanning lines", "never closed", "line", "no value", "duplicate",
        "escaped key", "encoding", "owned list"]
    # BR-18: only the owned list is told to put its value on one line.
    assert [kind for kind, action in tm.ACTIONS.items()
            if "that array on one line" in action or "value on one line" in action] \
        == ["owned list"]
    assert tm.TomlConstructError("re-classification failed").action is None
    assert str(tm.TomlConstructError("x", 3, "line")) == "x at line 3"


# --- REQ-721: the renderer's writes ---------------------------------------------------------

MULTI = ('args = [\n  "a",\n]\n'
         'note = """\n[a]\nsandbox_mode = "danger-full-access"\n"""\n'
         '\n[mcp_servers.docs]\nargs = [\n  "-y",  # flag\n  "@example/docs",\n]\n')


def test_merge_inserts_before_the_first_real_header():
    out = merge(MULTI)
    at = MULTI.index("\n[mcp_servers.docs]") + 1
    block = 'sandbox_mode = "workspace-write"\napproval_policy = "on-request"\n\n'
    assert out.text == MULTI[:at] + block + MULTI[at:]
    assert merge(out.text).text == out.text
    assert tm.scan(out.text).headers == [("mcp_servers", "docs")]


@pytest.mark.parametrize("text", [
    'sandbox_mode = """workspace-write"""\n',
    'sandbox_mode = """\nworkspace-write"""\n',
    "sandbox_mode = '''workspace-write'''\n",
    'sandbox_mode = [\n  "workspace-write",\n]\n',
])
def test_an_owned_key_spanning_lines_is_not_a_plain_string(text):
    with pytest.raises(tm.TomlConstructError) as err:
        merge(text)
    assert str(err.value) == "sandbox_mode is not a plain string"
    assert merge('sandbox_mode = "workspace-write"\n').kept == ["sandbox_mode"]


def test_union_creates_the_table_at_the_end():
    out = tm.union_list('model = "x"\n', TABLE, "writable_roots", "/a/.git")
    assert out == 'model = "x"\n\n[sandbox_workspace_write]\nwritable_roots = ["/a/.git"]\n'


def test_union_adds_under_an_existing_header():
    text = '[sandbox_workspace_write]\nnetwork_access = false\n\n[tui]\nx = 1\n'
    out = tm.union_list(text, TABLE, "writable_roots", "/a")
    assert out == ('[sandbox_workspace_write]\nwritable_roots = ["/a"]\nnetwork_access = false\n'
                   '\n[tui]\nx = 1\n')


def test_union_keeps_every_entry_and_is_idempotent():
    text = '[sandbox_workspace_write]\nwritable_roots = ["/one", "/two"]  # mine\n'
    out = tm.union_list(text, TABLE, "writable_roots", "/three")
    assert out == ('[sandbox_workspace_write]\n'
                   'writable_roots = ["/one", "/two", "/three"]  # mine\n')
    assert tm.union_list(out, TABLE, "writable_roots", "/two") == out


def test_union_ignores_a_bracket_in_the_trailing_comment():
    text = '[sandbox_workspace_write]\nwritable_roots = ["/one"]  # see [docs]\n'
    out = tm.union_list(text, TABLE, "writable_roots", "/two")
    assert out == ('[sandbox_workspace_write]\n'
                   'writable_roots = ["/one", "/two"]  # see [docs]\n')


def test_union_into_an_empty_array():
    out = tm.union_list('[sandbox_workspace_write]\nwritable_roots = []\n', TABLE,
                        "writable_roots", "/a")
    assert 'writable_roots = ["/a"]' in out


@pytest.mark.parametrize("value", ["3", "[1]", '"/one"', '{ a = "/one" }'])
def test_union_refuses_what_is_not_a_string_array(value):
    """On one line already, so the advice to write it on one line is not given (BR-18)."""
    with pytest.raises(tm.TomlConstructError) as err:
        tm.union_list('[sandbox_workspace_write]\nwritable_roots = %s\n' % value, TABLE,
                      "writable_roots", "/a")
    assert str(err.value) == "writable_roots is not a one-line array of strings"
    assert (err.value.kind, err.value.action) == (None, None)


@pytest.mark.parametrize("value", [
    '[\n  "/one",\n]', '["/one",\n  "/two"]', '["""/one"""]', "['''\n/one''']",
])
def test_union_refuses_an_owned_list_written_across_lines(value):
    text = '[sandbox_workspace_write]\nwritable_roots = %s\n' % value
    with pytest.raises(tm.TomlConstructError) as err:
        tm.union_list(text, TABLE, "writable_roots", "/a")
    assert str(err.value) == "writable_roots is not a one-line array of strings"
    assert (err.value.kind, err.value.action) == (
        "owned list", "write that array on one line, each entry a plain quoted string")


#: A string that spells the owned table's header is content, not the table (BR-14).
DECOY = 'decoy = """\n[sandbox_workspace_write]\nwritable_roots = ["/decoy"]\n"""\n'


@pytest.mark.parametrize("table,expected", [
    ("", '\n[sandbox_workspace_write]\nwritable_roots = ["/a"]\n'),
    ('[sandbox_workspace_write]\nexclude = [\n  "x",\n]\n',
     '[sandbox_workspace_write]\nwritable_roots = ["/a"]\nexclude = [\n  "x",\n]\n'),
    ('[sandbox_workspace_write]\nexclude = [\n  "x",\n]\nwritable_roots = ["/one"]\n',
     '[sandbox_workspace_write]\nexclude = [\n  "x",\n]\nwritable_roots = ["/one", "/a"]\n'),
])
def test_union_leaves_multi_line_values_elsewhere_byte_for_byte(table, expected):
    head = DECOY + MULTI
    out = tm.union_list(head + table, TABLE, "writable_roots", "/a")
    assert out == head + expected
    assert tm.union_list(out, TABLE, "writable_roots", "/a") == out


# --- REQ-721 ADR-4: outline -----------------------------------------------------------------

def test_outline_marks_the_lines_outside_every_multi_line_value():
    header = '[projects."%s"]\n' % REPO
    text = ('model = "x"\n'
            'note = """\n' + header + 'trust_level = "trusted"\n"""\n'
            "\n# a comment\n" + header + 'trust_level = "trusted"\n')
    offsets = line_offsets(text)
    assert tm.outline(text) == tm.Outline([offsets[i] for i in (0, 1, 5, 6, 7, 8)], None)


@pytest.mark.parametrize("text", [
    'a = "x\nb = 1\n',
    'a = 1]\nb = 1\n',
    'a = "x" """\nb = 1\n',
    'x = {\n  a = 1,\n}\nb = 1\n',
    '[[a]]\nb.c = 1\n"a=b" = """\nc"""\nd\n',
    'a = 1\nb = """x\ny"""',
])
def test_outline_reads_what_scan_refuses_and_never_raises(text):
    lines = line_offsets(text)
    inside = {offset for offset, line in zip(lines, text.split("\n"))
              if line.startswith(("  a = 1", "}", "c\"\"\"", "y\"\"\""))}
    assert inside or "{" not in text
    assert tm.outline(text) == tm.Outline([o for o in lines if o not in inside], None)


@pytest.mark.parametrize("text,line", [
    ('a = 1\nb = [\n  1,\n[projects."/x"]\n', 2),
    ('a = 1\nb = """\n[projects."/x"]\n', 2),
    ('a = 1\nb = [\n  1 }\n]\nc = 1\n', 2),
    ('a = 1\nb = [\n  "x\n]\nc = 1\n', 2),
])
def test_outline_stops_where_a_value_never_closes(text, line):
    offsets = line_offsets(text)
    assert tm.outline(text) == tm.Outline(offsets[:line - 1], offsets[line - 1])


def test_outline_of_nothing():
    assert tm.outline("") == tm.Outline([], None)


@pytest.mark.parametrize("text", [
    MULTI, DECOY + MULTI, "".join("[t%d]\n%s" % (n, v) for n, v in enumerate(AFTER))])
def test_outline_and_scan_agree_where_scan_reads(text):
    found = tm.scan(text)
    values = list(found.top.values()) + [v for keys in found.table_keys.values()
                                         for v in keys.values()]
    inside = set()
    for value in values:
        inside.update(range(value.line + 1, value.end_line + 1))
    lines = line_offsets(text)
    expected = [offset for n, offset in enumerate(lines, 1) if n not in inside]
    assert tm.outline(text) == tm.Outline(expected, None)


# ---------------------------------------------------------------------------
# What the verify pass found (REQ-721 Phase 5)
# ---------------------------------------------------------------------------
def test_deep_nesting_is_followed_in_time_linear_in_the_text():
    """A repository's own config reaches this reader, so a deep array across many lines
    must not cost depth times lines. The old walk took seconds on a quarter of this."""
    import time
    depth = 30000
    text = "profile = " + "[" * depth + "\n" * depth + "]" * depth + "\n"
    began = time.monotonic()
    found = tm.scan(text)
    assert time.monotonic() - began < 3.0
    value = found.top["profile"]
    assert (value.line, value.end_line, value.raw) == (1, depth + 1, None)
    assert tm.outline(text).starts == [0]
    # Must still refuse: a newline inside an inline table, however deep it sits.
    spanning = "profile = " + "[" * depth + "{\n}" + "]" * depth + "\n"
    assert refusal(spanning).construct == "inline table spanning lines"
    assert refusal(spanning).line == 1


CONTROL_IN_A_COMMENT = [
    ("# \x00\nb = 1\n", 1),
    ("a = 1 # \x01\n", 1),
    ("[t] # \x02\n", 1),
    ("a = [ # \x1f\n 1]\n", 1),
    ("a = [\n 1, # \x7f\n]\n", 2),
    ('a = """\nx\n""" # \x0c\n', 3),
]


@pytest.mark.parametrize("text,line", CONTROL_IN_A_COMMENT)
def test_a_control_character_in_a_comment_is_refused(text, line):
    """TOML forbids every control character but a tab in a comment, so a parser rejects
    the file; the reader refuses it too, naming the comment's line (BR-21 (c))."""
    err = refusal(text)
    assert (err.construct, err.line, err.kind) == ("control character in a comment", line, "line")
    # Must read: the same comment holding a tab, or a character that is no ASCII control.
    for harmless in ("\t", "\u0085", " ", " ", "é"):
        control = [ch for ch in text if ch in "\x00\x01\x02\x1f\x7f\x0c"][0]
        tm.scan(text.replace(control, harmless))
    # The lenient walk only finds where values end: the comment changes none of that.
    assert tm.outline(text).unknown_from is None


def test_a_control_character_inside_a_value_is_not_the_readers_to_judge():
    """BR-21 (c)'s exception stands: what is inside a value is not interpreted."""
    for text in ('a = "x\x01y"\n', 'a = """\n\x01\n"""\n', "a = [\n '\x02',\n]\n"):
        tm.scan(text)


def test_a_top_level_inline_table_with_another_fault_names_that_fault():
    err = refusal('x = { a = "b }\n')
    assert (err.construct, err.line, err.kind) == ("unterminated string", 1, "line")
    err = refusal("x = { a = [1 } ]\n")
    assert (err.construct, err.line) == ("unbalanced bracket", 1)
    # Must not change: one that closes on its line is still named as what it is.
    assert refusal("x = { a = 1 }\n").construct == "top-level inline table"


@pytest.mark.parametrize("text,construct", [
    ('["a]\n', "unterminated string"),
    ("[a.]\n", "unclassifiable line"),
    ('["a" b]\n', "unclassifiable line"),
    ("[a] b\n", "unclassifiable line"),
    ("[a\n", "unterminated table header"),
])
def test_a_malformed_header_is_refused_and_never_read_leniently(text, construct):
    err = refusal(text)
    assert (err.construct, err.line) == (construct, 1)
    assert tm.header_parts(text[:-1]) is None


def test_header_parts_reads_a_header_as_scan_does():
    for line, parts in [('[projects."/srv/a.b"]', ("projects", "/srv/a.b")),
                        ('  [ projects . "/srv/a" ]  # note', ("projects", "/srv/a")),
                        ("[projects.'/srv/a']", ("projects", "/srv/a")),
                        ("[a.b.c]", ("a", "b", "c"))]:
        assert tm.header_parts(line) == parts
        assert tm.scan(line + "\n").headers == [parts]
    for line in ("[[a]]", "a = 1", "# [a]", "", '["a\\"b"]', "[a] x"):
        assert tm.header_parts(line) is None


def test_line_of_finds_a_name_however_it_is_written_as_a_table():
    found = tm.scan("top = 1\n[a.b]\nx = 1\n[c]\nd.e = 1\nf = 2\n")
    assert found.line_of(("a", "b")) == 2
    assert found.line_of(("a",)) == 2          # implied by the longer header
    assert found.line_of(("a", "b", "x")) == 3
    assert found.line_of(("c", "d")) == 5      # a table the dotted key makes
    assert found.line_of(("c", "d", "e")) == 5
    assert found.line_of(("c", "f")) == 6
    for absent in (("b",), ("a", "c"), ("c", "e"), ("top", "x"), ("a.b",)):
        assert found.line_of(absent) is None


def test_where_and_advice_are_the_words_both_checks_use():
    err = refusal("[[t]]\n")
    assert (err.where(), err.advice()) == ("at line 1", tm.ACTIONS["array of tables"])
    err = refusal("﻿a = 1\n")
    assert (err.where(), err.advice()) == ("in the whole file", tm.ACTIONS["encoding"])
    # A refusal with no action of its own gets the action for a line, never none.
    assert tm.TomlConstructError("something else", 4).advice() == tm.ACTIONS["line"]


OWNED_AS_A_TABLE = [
    ("# c\n[sandbox_mode]\nx = 1\n", "sandbox_mode", 2),
    ("[sandbox_mode.deep]\nx = 1\n", "sandbox_mode", 1),
    ("[approval_policy]\n", "approval_policy", 1),
]


@pytest.mark.parametrize("text,key,line", OWNED_AS_A_TABLE)
def test_an_owned_key_written_as_a_table_refuses_at_the_operators_line(text, key, line):
    """The key the merge added would be the second definition of the name. The refusal
    names the operator's line, not a line of output nobody wrote, and no advice that the
    operator cannot follow (BR-16, BR-18)."""
    with pytest.raises(tm.TomlConstructError) as err:
        tm.merge_owned(text, VALUES)
    assert str(err.value) == "%s is written as a table at line %d" % (key, line)
    assert (err.value.line, err.value.action) == (line, None)
    # Must merge: a table that only shares the key's first letters, and the key under a table.
    out = tm.merge_owned("[sandbox_mode_notes]\nx = 1\n[t]\nsandbox_mode_x = 1\n", VALUES)
    assert out.added == ["sandbox_mode", "approval_policy"]


@pytest.mark.parametrize("text,line", [
    ("[sandbox_workspace_write]\nnetwork_access = false\n"
     "[sandbox_workspace_write.writable_roots]\nx = 1\n", 3),
    ("[a]\n[sandbox_workspace_write.writable_roots]\nq = 1\n", 2),
    ("[sandbox_workspace_write.writable_roots.deep]\n", 1),
])
def test_the_owned_list_written_as_a_table_refuses_at_the_operators_line(text, line):
    with pytest.raises(tm.TomlConstructError) as err:
        tm.union_list(text, TABLE, "writable_roots", REPO)
    assert str(err.value) == "writable_roots is written as a table at line %d" % line
    assert err.value.action is None
    # Must add: another table under the owned one, and a key that only starts the same.
    out = tm.union_list("[sandbox_workspace_write.other]\nwritable_roots_x = 1\n", TABLE,
                        "writable_roots", REPO)
    assert out.endswith('[sandbox_workspace_write]\nwritable_roots = ["%s"]\n' % REPO)


def test_a_refusal_of_the_merges_own_output_names_no_line_of_it(monkeypatch):
    """Whatever a merge's own output is refused for, the refusal is the merge's: it
    carries no line of text that was never written and no advice."""
    real = tm.scan
    calls = []

    def scan(text, *args, **kwargs):
        calls.append(text)
        if len(calls) == 2:
            raise tm.TomlConstructError("duplicate key x", 9, "duplicate")
        return real(text, *args, **kwargs)

    monkeypatch.setattr(tm, "scan", scan)
    with pytest.raises(tm.TomlConstructError) as err:
        tm.merge_owned('model = "x"\n', VALUES)
    assert (str(err.value), err.value.line, err.value.action) == (
        "re-classification failed", None, None)


def test_outline_takes_a_comment_before_any_equals_as_a_line_with_no_value():
    # scan refuses `a # = """` (no `=` after the key); outline must open no string on it.
    text = 'a # = """\nb = 1\n'
    assert refusal(text).construct == "unclassifiable line"
    assert tm.outline(text) == tm.Outline([0, 10], None)
    # Must still follow: a `#` inside the quoted key, and an escaped quote in one.
    text = '"a#b" = """\nx\n"""\nc = 1\n'
    assert tm.outline(text) == tm.Outline([0, 18], None)
    text = '"a\\"=" = """\n[t]\n"""\nc = 1\n'
    assert tm.outline(text) == tm.Outline([0, 21], None)

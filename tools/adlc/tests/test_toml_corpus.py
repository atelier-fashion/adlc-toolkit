"""The reader against its corpus, on every interpreter (REQ-721 BR-20, AC-18, AC-25).

``toml_corpus`` holds each config with its recorded reading or refusal, written beside the text
and never computed by the reader. Here every case is read with ``toml_merge.scan`` as the bypass
scan and the trust check read it, so a case with no final newline gets one. The reading or the
refusal must be the recorded one. This runs on Python 3.9, so the reader the engine uses there is
held to the same expectations as anywhere else.

The coverage test states what the corpus owes (BR-20). It names the cases and checks that each
holds what its name says. The pairs test holds, for each ending rule of BR-2 and BR-3 and for
BR-4, two cases whose readings differ because the rule holds (AC-18).
"""

import ast
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exec_trust as et  # noqa: E402
import toml_corpus as corpus  # noqa: E402
import toml_merge as tm  # noqa: E402

SPANS = ("spans-lines", None)
WATCHED = ("sandbox_mode",)
DANGER = ("one-line", '"danger-full-access"')
SWW = ("sandbox_workspace_write",)
NETWORK = ("network_access",)


def _actual(case):
    """``(reading, refusal)`` as the reader gives them for ``case``, read as the callers read."""
    try:
        found = tm.scan(corpus.as_callers_read(case.text))
    except tm.TomlConstructError as exc:
        return None, (exc.construct, exc.line)
    return corpus.reading_of(found), None


@pytest.mark.parametrize("name", list(corpus.BY_NAME))
def test_every_case_reads_as_recorded(name):
    """BR-20, AC-18, AC-25: the reader gives each case's recorded reading (its tables in order,
    each table's keys in order, each key's form and one-line text) or its recorded refusal
    (construct and line). A case with no final newline is read with one added, as the bypass
    scan and the trust check read it."""
    case = corpus.BY_NAME[name]
    reading, refusal = _actual(case)
    if case.refusal is not None:
        assert (reading, refusal) == (None, case.refusal)
    else:
        assert (reading, refusal) == (case.reading, None)


def test_each_case_is_a_recorded_expectation():
    """BR-20: each case has a unique name and exactly one of a reading and a refusal.
    ``unparsed_value`` marks only a reading. A refusal's line is 1-based, or ``None`` for a
    whole-file construct. The corpus module imports nothing from the reader or its callers, so
    no expectation can have come from them. Its trust block is the grant's own bytes."""
    names = [case.name for case in corpus.CASES]
    assert len(names) == len(set(names)) == len(corpus.BY_NAME)
    for case in corpus.CASES:
        assert (case.reading is None) != (case.refusal is None), case.name
        assert not (case.unparsed_value and case.reading is None), case.name
        if case.refusal is not None:
            construct, line = case.refusal
            assert isinstance(construct, str) and construct, case.name
            assert line is None or (isinstance(line, int) and line >= 1), case.name
            assert (line is None) == (construct in ("BOM", "CRLF line endings")), case.name
        else:
            assert case.reading["keys"] and list(case.reading["keys"])[0] == ()
            assert list(case.reading["keys"])[1:] == case.reading["tables"], case.name
    with open(corpus.__file__, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {"collections"}
    for path in (corpus.REPO, "/elsewhere", "/a.b"):
        assert corpus.trust_block(path) == et.trust_block(path)
        assert corpus.trust(path).text == et.trust_block(path)


#: What the corpus owes (BR-20), by the criterion that asks for it. Written here, not read from
#: the corpus, so a case dropped from the corpus is seen.
AC2 = ["nested", "literal-holds-brackets", "comment-and-blank-lines", "comment-holds-delimiters",
       "comment-after-close", "inline-table-element", "multi-line-string-element"]
AC3 = ["basic-same-line", "literal-same-line", "basic-later-line", "literal-later-line",
       "basic-escaped-quote", "basic-escaped-backslash", "basic-four-quotes", "basic-five-quotes",
       "basic-line-ending-backslash", "basic-escaped-backslash-at-line-end",
       "literal-four-apostrophes", "literal-five-apostrophes", "literal-backslash-before-quote"]
OWED_REFUSALS = {
    "AC-6": ["ac6-top-level-inline-table", "ac6-top-level-dotted-key", "ac6-array-of-tables",
             "ac6-text-after-basic", "ac6-text-after-literal", "ac6-text-after-array",
             "ac6-value-on-next-line", "ac6-duplicate-key", "ac6-duplicate-header",
             "ac6-escaped-key", "ac6-bom", "ac6-carriage-return"],
    "AC-7": ["ac7-top-level", "ac7-in-table", "ac7-in-array", "ac7-top-level-on-one-line"],
    "AC-8": ["ac8-%s-%s" % (construct, ending) for construct in ("basic", "literal", "array")
             for ending in ("newline", "no-newline")],
    "AC-26": ["ac26-twice"],
    # A name defined two ways (BR-21 (c)): each a duplicate, so AC-6's too.
    "BR-21": ["conflict-value-then-header", "conflict-dotted-key-then-header",
              "conflict-key-then-sub-table", "conflict-projects-key-then-header",
              "conflict-value-then-dotted-key-through-it", "conflict-dotted-key-then-value",
              "conflict-implied-table-then-value", "conflict-named-table-then-dotted-key",
              "conflict-inline-table-then-sub-table", "conflict-implied-table-named-twice"],
}
OWED_READINGS = {
    "AC-1": ["ac1-realistic"],
    "AC-6": ["ac6-inline-table-in-table", "ac6-dotted-key-in-mcp-table", "ac6-quoted-header"],
    "AC-7": ["ac7-on-one-line-in-array"],
    "AC-9": ["ac9-writable-roots", "ac9-writable-roots-empty", "ac9-sandbox-permissions",
             "ac9-sandbox-mode-basic", "ac9-approval-policy-literal", "ac9-profiles",
             "ac9-unlisted", "ac9-sandbox-mode-one-line"],
    "AC-26": ["ac26-part-then-b", "ac26-part-holding-a-dot", "ac26-both",
              "ac26-quoted-watched-table", "ac26-dotted-key-under-projects"],
    # The names defined once beside the conflicts, and a watched key written as a table (BR-21
    # (b)) with the spellings beside it that are not the watched key.
    "BR-21": ["conflict-ok-implied-table-named-once", "conflict-ok-sub-table-of-a-dotted-key",
              "conflict-ok-dotted-key-into-an-implied-table",
              "conflict-ok-dotted-keys-sharing-a-prefix", "conflict-ok-projects-entry-then-parent",
              "watched-table-sandbox-mode", "watched-table-profile",
              "watched-table-writable-roots", "watched-table-dotted-writable-roots",
              "watched-table-under-network-access", "watched-table-ok-other-key",
              "watched-table-ok-profiles-fast", "watched-table-ok-quoted-part-holding-a-dot",
              "watched-table-ok-quoted-key-holding-a-dot", "watched-table-ok-profiles"],
}
#: A control character in a comment, in each place a comment can stand (BR-21 (c)), and the
#: comments beside them that must read.
CONTROL_COMMENTS = ["control-comment-on-its-own-line", "control-comment-after-a-value",
                    "control-comment-after-a-header", "control-comment-in-an-array",
                    "control-comment-after-a-multi-line-string"]
CONTROL_COMMENTS_OK = ["control-ok-tab-in-a-comment", "control-ok-other-separators-in-a-comment"]
#: The watched keys written as a table, each a hit.
WATCHED_TABLES = ["watched-table-sandbox-mode", "watched-table-profile",
                  "watched-table-writable-roots", "watched-table-dotted-writable-roots",
                  "watched-table-under-network-access"]


def _case(name):
    assert name in corpus.BY_NAME, "the corpus owes %s" % name
    return corpus.BY_NAME[name]


def test_the_corpus_holds_the_cases_it_owes():
    """BR-20: the corpus holds AC-1's realistic config, every case AC-2 to AC-9 and AC-26 name,
    and each understood construct at the top level, in a table and last in the file, with and
    without a final newline. Each of the first two is followed by a watched key, a table header
    and the trust block. Each case holds what its name says."""
    for group in (OWED_REFUSALS, OWED_READINGS):
        for criterion, names in group.items():
            for name in names:
                case = _case(name)
                assert criterion in case.tags, name
                assert (case.refusal is not None) == (group is OWED_REFUSALS), name

    # AC-1: top-level scalars, a top-level multi-line array and string, two MCP tables whose
    # args span lines (one with a trailing comma and a comment), an env inline table on one
    # line, and another path's projects table.
    real = _case("ac1-realistic")
    top = real.reading["keys"][()]
    assert top[("sandbox_mode",)] == ("one-line", '"workspace-write"')
    assert top[("approval_policy",)] == ("one-line", '"on-request"')
    assert top[("notify",)] == SPANS and top[("instructions",)] == SPANS
    assert "notify = [\n" in real.text and 'instructions = """\n' in real.text
    servers = [t for t in real.reading["tables"] if t[0] == "mcp_servers"]
    assert len(servers) == 2 and all(real.reading["keys"][t][("args",)] == SPANS for t in servers)
    assert '",  # the port\n  "8080",\n]\n' in real.text
    assert real.reading["keys"][servers[0]][("env",)][1].startswith("{ ")
    others = [t for t in real.reading["tables"] if t[0] == "projects"]
    assert others == [("projects", "/elsewhere")]

    # AC-2, AC-3: each reads as the one key v, spanning lines; AC-5: followed by a watched key,
    # and by a watched header and key, each read.
    for prefix, names in (("ac2-", AC2), ("ac3-", AC3)):
        for name in names:
            case = _case(prefix + name)
            assert case.reading == {"tables": [], "keys": {(): {("v",): SPANS}}}, name
            then_key = _case("ac5-%s-then-key" % name)
            assert then_key.text == case.text + 'sandbox_mode = "danger-full-access"\n'
            assert then_key.reading["keys"][()] == {("v",): SPANS, WATCHED: DANGER}
            then_table = _case("ac5-%s-then-table" % name)
            assert then_table.text == (case.text +
                                       "[sandbox_workspace_write]\nnetwork_access = true\n")
            assert then_table.reading["tables"] == [SWW]
            assert then_table.reading["keys"][SWW] == {NETWORK: ("one-line", "true")}

    # AC-4: inside each construct, at the top level and in a table, the watched lines, a watched
    # table, a comment and the whole trust block; the reading is the one key holding them.
    for construct in ("basic", "literal", "array-strings", "array-raw"):
        for where in ("top", "table"):
            case = _case("ac4-%s-%s" % (construct, where))
            for line in corpus.CONTENT:
                assert line in case.text, case.name
            assert construct == "array-strings" or corpus.trust_block(corpus.REPO) in case.text
            assert ('[projects."%s"]' % corpus.REPO) in case.text
            assert case.reading["tables"] == ([] if where == "top" else [("mcp_servers", "tool")])
            keys = case.reading["keys"]
            assert keys[()].get(("doc",), keys.get(("mcp_servers", "tool"), {}).get(("doc",))) \
                == SPANS
            assert case.unparsed_value == (construct == "array-raw")

    # AC-7: an inline table that spans lines is named as that, at the line its brace opens on.
    for name in OWED_REFUSALS["AC-7"][:3]:
        case = _case(name)
        brace = [n for n, line in enumerate(case.text.split("\n"), 1) if "{" in line][0]
        assert case.refusal == ("inline table spanning lines", brace), name
    assert _case("ac7-top-level-on-one-line").refusal == ("top-level inline table", 1)

    # AC-8: never closed, named at the opening line, with and without a final newline.
    for construct in ("basic", "literal", "array"):
        with_newline = _case("ac8-%s-newline" % construct)
        without = _case("ac8-%s-no-newline" % construct)
        assert with_newline.text.endswith("\n") and not without.text.endswith("\n")
        assert with_newline.refusal == without.refusal
        assert with_newline.refusal[0].endswith("never closed") and with_newline.refusal[1] == 1

    # AC-26: the two headers are two tables; the same one twice refuses.
    assert _case("ac26-both").reading["tables"] == [("projects", "/a", "b"), ("projects", "/a.b")]
    assert _case("ac26-quoted-watched-table").reading["tables"] == [("sandbox_workspace_write.x",)]

    # BR-21: a name defined two ways refuses as a duplicate; a watched key written as a table
    # reads, and is a hit.
    for name in OWED_REFUSALS["BR-21"]:
        assert _case(name).refusal[0].startswith("duplicate "), name
    # BR-21 (c): a control character in a comment refuses, on the comment's line; a tab, and
    # a character that is no ASCII control, reads.
    for name in CONTROL_COMMENTS:
        case = _case(name)
        assert case.refusal[0] == "control character in a comment" and not case.unparsed_value
        assert "#" in case.text.split("\n")[case.refusal[1] - 1], name
    for name in CONTROL_COMMENTS_OK:
        assert _case(name).refusal is None and "BR-21" in _case(name).tags, name
    for name in WATCHED_TABLES:
        assert "hit" in _case(name).tags, name
    assert not [name for name in OWED_READINGS["BR-21"]
                if name.startswith("watched-table-ok-") and "hit" in _case(name).tags]

    # BR-20: each construct at the top level and in a table, followed by each follower; and last
    # in the file at the top level and in a table, with and without a final newline.
    for construct in ("array", "basic", "literal"):
        snippet = corpus.CONSTRUCTS[construct].text
        for where in ("top", "table"):
            for follower in ("watched-key", "header", "trust-block"):
                case = _case("place-%s-%s-then-%s" % (construct, where, follower))
                after = case.text[case.text.index(snippet) + len(snippet):]
                keys = case.reading["keys"]
                if follower == "trust-block":
                    assert after == "\n" + corpus.trust_block(corpus.REPO)
                    assert keys[("projects", corpus.REPO)] == {("trust_level",):
                                                               ("one-line", '"trusted"')}
                elif follower == "header" or where == "table":
                    assert after.endswith("network_access = true\n"), case.name
                    assert keys[SWW][NETWORK] == ("one-line", "true")
                else:
                    assert after == '\nsandbox_mode = "danger-full-access"\n'
                    assert keys[()][WATCHED] == DANGER
                assert SPANS in [form for table in keys.values() for form in table.values()]
            for ending in ("newline", "no-newline"):
                case = _case("place-%s-last-%s-%s" % (construct, where, ending))
                assert case.text.endswith(snippet + ("\n" if ending == "newline" else ""))
                assert [form for table in case.reading["keys"].values()
                        for form in table.values()][-1] == SPANS


def test_each_ending_rule_has_a_pair_that_differs():
    """AC-18: for each ending rule of BR-2 (an escape, one or two quotes before the delimiter, a
    line-ending backslash) and BR-3 (no escape, one or two apostrophes), and for BR-4 after each
    construct, a pair of cases a character or two apart. Their recorded readings differ in
    whether the watched key after the value is read, or in whether the file reads at all. The
    first of each pair reads, and the reader gives both their recorded answer."""
    owed = ["BR-2: a backslash escapes", "BR-2: one quote", "BR-2: two quotes",
            "BR-2: a backslash that ends a line", "BR-3: nothing in a literal string",
            "BR-3: one apostrophe", "BR-3: two apostrophes", "BR-4: after a closing ]",
            'BR-4: after a closing """', "BR-4: after a closing '''"]
    rules = [rule for rule, _first, _second in corpus.PAIRS]
    for prefix in owed:
        assert [rule for rule in rules if rule.startswith(prefix)], prefix

    def watched(case):
        if case.reading is None:
            return "refused"
        return WATCHED in case.reading["keys"][()]

    for rule, first, second in corpus.PAIRS:
        a, b = _case(first), _case(second)
        assert a.reading is not None, rule
        assert (a.reading, a.refusal) != (b.reading, b.refusal), rule
        assert watched(a) != watched(b), rule
        assert 'sandbox_mode = "danger-full-access"' in a.text
        assert 'sandbox_mode = "danger-full-access"' in b.text
        for case in (a, b):
            assert _actual(case) == (case.reading, case.refusal), (rule, case.name)


def test_home_is_a_temporary_directory(tmp_path_factory):
    """BR-23, AC-22: this module runs under conftest's sandbox HOME, a directory under pytest's
    temporary root, so no case here can reach a real config."""
    home = os.path.realpath(os.environ["HOME"])
    base = os.path.realpath(str(tmp_path_factory.getbasetemp()))
    assert home.startswith(base + os.sep), home
    assert os.path.basename(home).startswith("sandbox-home")


def test_outline_agrees_with_scan_on_every_case_scan_reads():
    """ADR-4: the lenient walk shares the strict walk's value follower, and its own line
    classifier is held to the strict one here, on every case the corpus records as read: the
    lines it says begin outside every value are exactly the blank and comment lines, the
    headers, and the first line of each key, and it knows the whole file."""
    checked = 0
    for case in corpus.CASES:
        if case.refusal is not None:
            continue
        text = corpus.as_callers_read(case.text)
        found = tm.scan(text)
        values = list(found.top.values())
        for keys in found.table_keys.values():
            values.extend(keys.values())
        offsets, pos = [], 0
        while pos < len(text):
            offsets.append(pos)
            pos = text.index("\n", pos) + 1
        inside = set()
        for value in values:
            inside.update(offsets[value.line:value.end_line])
        lines = tm.outline(text)
        assert lines.unknown_from is None, case.name
        assert lines.starts == [at for at in offsets if at not in inside], case.name
        checked += bool(inside)
    assert checked >= 20, checked

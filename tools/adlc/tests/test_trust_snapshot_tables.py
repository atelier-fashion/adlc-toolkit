"""REQ-721 BR-15, AC-15: the check after the revoke names real tables only.

``sprint_exec.trust_snapshot`` lists the ``[projects."<path>"]`` tables of the user config
for the ``trust_file_changed`` note, through ``exec_trust.project_tables``. A line inside a
multi-line string or array that spells such a header is the operator's text, not a table,
so it is never named as one; the same line as a real header is. Neither refuses anything.

Every config here is a file under ``tmp_path`` with placeholder paths, under conftest's
sandbox ``HOME``; no user config is read.
"""

import os

import exec_trust as et
import sprint_exec as se

BASE = ('model = "some-model"\n'
        '\n'
        '[projects."/srv/other"]\n'
        'trust_level = "trusted"\n')
HEADER = '[projects."/elsewhere"]\n'

#: The header written inside each of the three constructs, added during a run.
INSIDE = {
    "basic string": '\n[notes]\ntext = """\n' + HEADER + 'trust_level = "trusted"\n"""\n',
    "literal string": "\n[notes]\ntext = '''\n" + HEADER + "'''\n",
    "array": '\n[notes]\nitems = [\n' + HEADER + '  "one",\n]\n',
}


def put(path, text):
    with open(path, "wb") as fh:
        fh.write(text.encode("utf-8"))


def added(before, after):
    """What ``_trust_file_check`` names in its note: the tables there now and not before."""
    return [p for p in after[1] if p not in before[1]]


def test_only_real_headers_are_named(tmp_path):
    config = str(tmp_path / "config.toml")
    put(config, BASE)
    before = se.trust_snapshot(config)
    assert before[1] == ["/srv/other"]
    for kind, text in sorted(INSIDE.items()):
        put(config, BASE + text)
        after = se.trust_snapshot(config)
        assert after[0] != before[0], "%s: the file did change" % kind
        assert added(before, after) == [], kind
        assert et.project_tables(BASE + text) == ["/srv/other"], kind
    # Must name: the same line as a real header.
    put(config, BASE + "\n" + HEADER + 'trust_level = "trusted"\n')
    after = se.trust_snapshot(config)
    assert added(before, after) == ["/elsewhere"]
    assert after[1] == ["/elsewhere", "/srv/other"]


def test_an_engine_block_is_taken_out_and_a_header_after_one_is_named(tmp_path):
    config = str(tmp_path / "config.toml")
    put(config, BASE)
    before = se.trust_snapshot(config)
    # An engine grant's block is taken out before the comparison, as before REQ-721.
    put(config, BASE + et.trust_block("/srv/work/repo"))
    assert se.trust_snapshot(config) == before
    # A real header after the block is still named; one inside a value after it is not.
    put(config, BASE + et.trust_block("/srv/work/repo") + INSIDE["basic string"]
        + "\n" + HEADER)
    assert added(before, se.trust_snapshot(config)) == ["/elsewhere"]


def test_a_file_the_reader_refuses_is_still_read_and_never_refused(tmp_path):
    config = str(tmp_path / "config.toml")
    # A top-level inline table: the strict reader refuses the file; the check reads it.
    text = 'inline = { a = 1 }\n' + BASE + "\n" + HEADER
    put(config, text)
    assert se.trust_snapshot(config)[1] == ["/elsewhere", "/srv/other"]
    # From a value that never closes, nothing is known: no header after it is named.
    text = BASE + '\n[notes]\ntext = """\nnever closed\n' + HEADER
    put(config, text)
    assert se.trust_snapshot(config)[1] == ["/srv/other"]
    assert et.project_tables(text) == ["/srv/other"]


def test_project_tables_reads_the_header_pattern_on_top_level_lines():
    text = ('  [projects."/srv/indented"]   # a comment\n'
            '[projects."/srv/a.b"]\n'
            '[projects."/srv/a".b]\n'
            '# [projects."/srv/commented"]\n'
            'x = "[projects.\\"/srv/in-a-string\\"]"\n'
            '[projects."/srv/indented"]\n')
    assert et.project_tables(text) == ["/srv/a.b", "/srv/indented"]
    assert et.project_tables("") == []
    # No final newline: the last line is still a line.
    assert et.project_tables('[projects."/srv/last"]') == ["/srv/last"]


def test_project_tables_names_every_spelling_the_grant_reads_as_the_table():
    """The grant's lookup takes each of these as the table for the path, so the check after
    the revoke names it too: one reading of a header, not two (LESSON-716)."""
    import toml_merge as tm
    for header in ('[projects."/srv/a"]', "[projects.'/srv/a']", '[ projects . "/srv/a" ]',
                   '\t[projects ."/srv/a"]  # note'):
        assert et.project_tables(header + "\n") == ["/srv/a"], header
        assert tm.scan(header + "\n").headers == [("projects", "/srv/a")], header
    # Not a table for a path: a longer or shorter name, an array of tables, a malformed line.
    for line in ('[projects."/srv/a".b]', "[projects]", '[[projects."/srv/a"]]',
                 '[projects."/srv/a"] x', '[other."/srv/a"]'):
        assert et.project_tables(line + "\n") == [], line


def test_home_is_a_temporary_directory(tmp_path_factory):
    """BR-23, AC-22: this module runs under conftest's sandbox HOME, a directory under pytest's
    temporary root, so no case here can reach a real config."""
    home = os.path.realpath(os.environ["HOME"])
    base = os.path.realpath(str(tmp_path_factory.getbasetemp()))
    assert home.startswith(base + os.sep), home
    assert os.path.basename(home).startswith("sandbox-home")

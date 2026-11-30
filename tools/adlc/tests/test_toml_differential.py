"""The reader held to ``tomllib`` on every corpus case (REQ-721 BR-21, BR-22, AC-19, AC-20).

``tomllib`` is the oracle here and nowhere else. It is never in the engine (BR-19), and a test in
``test_toml_reader_end_to_end.py`` holds that. For each case:

* **(a)** A case the reader reads parses with ``tomllib``. The reader's tables and keys are the
  ones ``tomllib`` yields, compared part by part. Each table and key path the reader reports is
  in ``tomllib``'s result. Each path in ``tomllib``'s result is one of the reader's, is under one
  of its keys (the reader does not look inside an inline table or an array), or leads to one.
  Each one-line value that is a plain string or a boolean equals ``tomllib``'s value.
* **(b)** For every watched key of the shipped Codex block, and for ``trust_level`` under each
  ``projects`` table, the reader reports the key exactly when ``tomllib`` has it. The reader does
  not report an inline table under ``[projects]`` as a key. ``exec_trust`` refuses the grant for
  that spelling, and the test checks that refusal instead.
* **(c)** A case ``tomllib`` rejects is one the reader refuses. The exception is a case the corpus
  marks ``unparsed_value``, whose only fault is inside a value the reader does not interpret:
  ``tomllib`` must reject it and the reader must read it. A case the reader refuses and
  ``tomllib`` accepts is allowed only when its recorded refusal is a BR-6 construct the reader
  refuses on purpose.

Without ``tomllib`` (Python 3.9) these tests are skipped with a reason naming the module.
``ADLC_REQUIRE_TOMLLIB=1`` turns the skip into a failure, as ``ADLC_REQUIRE_PYYAML=1`` does for
the YAML-backed tests, and ``RELEASING.md`` runs this file and the corpus's that way before a
release: they are the files the switch changes. A differential test that only ever skips
proves nothing.
"""

import os
import random
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exec_adapter as ea  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import exec_trust as et  # noqa: E402
import toml_corpus as corpus  # noqa: E402
import toml_merge as tm  # noqa: E402
from conftest import TOOLKIT  # noqa: E402

#: The switch that turns a missing ``tomllib`` from a skip into a failure (BR-22).
SWITCH = "ADLC_REQUIRE_TOMLLIB"

#: The BR-6 constructs the reader refuses even in valid TOML, by the construct its refusal names:
#: a top-level inline table, a top-level dotted key, ``[[array-of-tables]]``, an inline table
#: that spans lines (one holding a multi-line string or array is valid TOML), an escaped key, and
#: the whole-file encodings. A refusal of a file ``tomllib`` accepts that names anything else
#: means the reader misreads valid TOML.
ON_PURPOSE = {"top-level inline table", "dotted key", "[[array-of-tables]]",
              "inline table spanning lines", "escaped key", "BOM", "CRLF line endings"}


def _require_tomllib():
    """``tomllib``, or a skip naming it; a failure naming it and the switch when the switch is
    set."""
    try:
        import tomllib
    except ImportError:
        tomllib = None
    if tomllib is not None:
        return tomllib
    why = ("tomllib is not available on Python %d.%d, so the corpus is not checked against it "
           "(REQ-721 BR-21)" % sys.version_info[:2])
    if os.environ.get(SWITCH) == "1":
        pytest.fail("%s, and %s=1 requires it: run this under an interpreter that has tomllib "
                    "(Python 3.11 or later)" % (why, SWITCH), pytrace=False)
    pytest.skip("%s; set %s=1 under an interpreter that has it to make this a failure"
                % (why, SWITCH))


@pytest.fixture(scope="module")
def watched():
    """Every key the shipped Codex block watches, in the user config or a working copy's."""
    block = ea.load("codex", TOOLKIT).block["bypass_config_keys"]
    keys = sorted({key for keys in block.values() for key in keys})
    assert "sandbox_mode" in keys and "sandbox_workspace_write.writable_roots" in keys
    return keys


def _read(text):
    """``(scan, refusal)`` as the callers read ``text``."""
    try:
        return tm.scan(corpus.as_callers_read(text)), None
    except tm.TomlConstructError as exc:
        return None, exc


def _parse(toml, text):
    try:
        return toml.loads(text)
    except toml.TOMLDecodeError:
        return None


def _paths(doc, prefix=()):
    """Every path in ``tomllib``'s result: each key, and each key inside a table."""
    for name, value in doc.items():
        path = prefix + (name,)
        yield path
        if isinstance(value, dict):
            for inner in _paths(value, path):
                yield inner


def _lookup(doc, path):
    """``(True, value)`` at ``path`` in ``tomllib``'s result, or ``(False, None)``."""
    node = doc
    for part in path:
        if not isinstance(node, dict) or part not in node:
            return False, None
        node = node[part]
    return True, node


_NOTHING = object()


def _plain(raw):
    """What a one-line value spells when it is a basic or literal string with no escape, or a
    boolean; :data:`_NOTHING` for anything else, which is compared for presence only. Written
    here, not taken from the reader, so the reader is not its own oracle."""
    if raw in ("true", "false"):
        return raw == "true"
    if raw.startswith(('"""', "'''")) or len(raw) < 2 or "\\" in raw:
        return _NOTHING
    if raw[0] == raw[-1] and raw[0] in "\"'" and raw[0] not in raw[1:-1]:
        return raw[1:-1]
    return _NOTHING


def _same_tables_and_keys(name, found, doc):
    """BR-21 (a), for one case; the number of values compared."""
    reading = corpus.reading_of(found)
    keys = {table + key: form for table, table_keys in reading["keys"].items()
            for key, form in table_keys.items()}
    tables = set(reading["tables"])
    have = set(_paths(doc))
    missing = sorted(path for path in set(keys) | tables if path not in have)
    assert not missing, "%s: the reader reports %s, which tomllib does not have" % (name, missing)
    known = set(keys) | tables

    def placed(path):
        return (path in known
                or any(path[:len(key)] == key for key in keys)
                or any(len(path) < len(other) and other[:len(path)] == path for other in known))

    stray = sorted(path for path in have if not placed(path))
    assert not stray, "%s: tomllib has %s, which the reader does not report" % (name, stray)
    compared = 0
    for path, (form, raw) in keys.items():
        if form != corpus.ONE_LINE:
            continue
        value = _plain(raw)
        if value is _NOTHING:
            continue
        assert _lookup(doc, path) == (True, value), (name, path, raw)
        compared += 1
    return compared


def _same_watched_keys(name, found, text, doc, watched):
    """BR-21 (b), the watched keys: the reader reports each exactly when tomllib has it. The
    reader reports a key when the bypass scan's lookup finds its value, or finds it written as a
    table (a header naming it or a table under it, or a dotted key through it), which the scan
    makes a hit. ``text`` is the text the reader was given."""
    seen = 0
    for key in watched:
        reader = (esf._toml_lookup(found, key) is not None
                  or esf._toml_table_line(found, key) is not None)
        oracle = _lookup(doc, tuple(key.split(".")))[0]
        assert reader == oracle, "%s: %s is %s to the reader and %s to tomllib" % (
            name, key, reader, oracle)
        seen += reader
    return seen


def _same_trust_levels(name, found, doc):
    """BR-21 (b), ``trust_level`` under each ``projects`` table: the reader reports it, in
    ``[projects."<path>"]`` or as ``"<path>".trust_level`` under ``[projects]``, exactly when
    tomllib has it. Under ``[projects]``, any other key for the path (an inline table, a deeper
    dotted key) is not reported as ``trust_level``, and neither is ``trust_level`` written as a
    table (``[projects."<path>".trust_level]``). Each is the operator's own entry (BR-25), so
    the grant must refuse it."""
    projects = doc.get("projects")
    projects = projects if isinstance(projects, dict) else {}
    under = found.table_keys.get(("projects",), {})
    paths = {path for path, value in projects.items() if isinstance(value, dict)}
    paths |= {table[1] for table in found.headers if len(table) == 2 and table[0] == "projects"}
    paths |= {key[0] for key in under}
    seen = 0
    for path in sorted(paths):
        oracle = isinstance(projects.get(path), dict) and "trust_level" in projects[path]
        reader = (("trust_level",) in found.table_keys.get(("projects", path), {})
                  or (path, "trust_level") in under)
        level = ("projects", path, "trust_level")
        if not reader and ([key for key in under if key[0] == path]
                           or [table for table in found.headers if table[:3] == level]):
            assert et._entry(found, path) not in (None, "trusted"), (name, path)
            seen += 1
            continue
        assert reader == oracle, "%s: trust_level for %s is %s to the reader and %s to tomllib" % (
            name, path, reader, oracle)
        seen += reader
    return seen


@pytest.mark.parametrize("name", list(corpus.BY_NAME))
def test_a_reading_is_what_tomllib_reads(name, watched):
    """BR-21, AC-19, AC-26: each corpus case satisfies (a), (b) and (c) against ``tomllib``,
    with the case's text as written (``tomllib`` needs no final newline) and the reader given it
    as the callers give it. Whether the reader reads is also its recorded answer, so the
    corpus's marks are tied to the reader's behaviour."""
    toml = _require_tomllib()
    case = corpus.BY_NAME[name]
    doc = _parse(toml, case.text)
    found, refusal = _read(case.text)
    assert (found is None) == (case.refusal is not None), name
    if doc is None:
        if case.unparsed_value:
            assert found is not None, "%s: marked unparsed_value, and the reader refuses it" % name
        else:
            assert refusal is not None, (
                "%s: tomllib rejects it and the reader reads it, and the corpus does not mark it "
                "unparsed_value" % name)
        return
    assert not case.unparsed_value, "%s: marked unparsed_value, and tomllib parses it" % name
    if refusal is not None:
        assert refusal.construct in ON_PURPOSE and case.refusal[0] in ON_PURPOSE, (
            "%s: tomllib parses it and the reader refuses it as %r, not a BR-6 construct"
            % (name, refusal.construct))
        return
    _same_tables_and_keys(name, found, doc)
    _same_watched_keys(name, found, corpus.as_callers_read(case.text), doc, watched)
    _same_trust_levels(name, found, doc)


def test_the_differential_sees_every_kind_of_case(watched):
    """BR-21: the corpus gives each arm of the differential something to check. It holds cases
    both read, cases both refuse, cases the reader refuses on purpose though ``tomllib`` parses
    them, and cases ``tomllib`` rejects for a fault inside a value the reader reads. It also
    holds one-line strings and booleans compared by value, watched keys present, and a
    ``trust_level`` under ``projects`` in each spelling."""
    toml = _require_tomllib()
    kinds ={"both read": 0, "both refuse": 0, "refused on purpose": 0, "unparsed value": 0}
    compared = watched_seen = trust_seen = 0
    for case in corpus.CASES:
        doc = _parse(toml, case.text)
        found, _refusal = _read(case.text)
        if doc is None:
            kinds["unparsed value" if case.unparsed_value else "both refuse"] += 1
        elif found is None:
            kinds["refused on purpose"] += 1
        else:
            kinds["both read"] += 1
            compared += _same_tables_and_keys(case.name, found, doc)
            watched_seen += _same_watched_keys(case.name, found, corpus.as_callers_read(case.text),
                                               doc, watched)
            trust_seen += _same_trust_levels(case.name, found, doc)
    assert all(kinds.values()), kinds
    assert kinds["unparsed value"] == sum(case.unparsed_value for case in corpus.CASES)
    # BR-21 (c): a name defined two ways is a fault in the file's structure, not inside a value,
    # so tomllib rejects it, the reader refuses it, and no such case is marked unparsed_value.
    conflicts = [case for case in corpus.CASES
                 if case.name.startswith("conflict-") and case.refusal is not None]
    assert len(conflicts) >= 10
    for case in conflicts:
        assert not case.unparsed_value and _parse(toml, case.text) is None, case.name
        assert _read(case.text)[1].kind == "duplicate", case.name
    assert compared >= 50 and watched_seen >= 50 and trust_seen >= 10, (
        compared, watched_seen, trust_seen)


#: What the seeded structural fuzz builds its configs from: names that collide as headers, as
#: dotted keys and as quoted parts, and values in every form the reader follows or refuses.
_FUZZ_NAMES = ["a", "b", "c", '"a.b"', "a.b", "a.b.c", "b.c", "a.c", '"a"', "c.a", "projects",
               'projects."/p"', 'projects."/p".trust_level', '"/p".trust_level', "sandbox_mode"]
_FUZZ_VALUES = ["1", '"x"', '"trusted"', "{ a = 1 }", "[1]", "[\n 1,\n]", "[ # c\n 1]",
                '"""\n[a]\nb = 1\n"""', "{ b = { c = 1 } }", "''" + "'\n'" + "''"]
_FUZZ_COMMENTS = ["", "", "", " # note", " # a\ttab", " # \x01", " # \u2028"]
#: How many configs the fuzz builds, and its seed: fixed, so a failure names a config that the
#: next run builds again.
_FUZZ_CONFIGS = 4000
_FUZZ_SEED = 721


def _fuzz_config(rng):
    lines = []
    for _ in range(rng.randint(1, 7)):
        if rng.random() < 0.45:
            line = "[%s]" % rng.choice(_FUZZ_NAMES)
        else:
            line = "%s = %s" % (rng.choice(_FUZZ_NAMES), rng.choice(_FUZZ_VALUES))
        lines.append(line + rng.choice(_FUZZ_COMMENTS))
    return "\n".join(lines) + "\n"


def test_a_seeded_structural_fuzz_agrees_with_tomllib():
    """BR-21, ADR-8: the rules for a name defined two ways, for a header's parts and for a
    comment were written by hand, so they are held to ``tomllib`` on configs nobody wrote: a
    few thousand built from a fixed seed. ``tomllib`` rejecting one means the reader refuses it
    (none of these has a fault inside a value); the reader refusing one ``tomllib`` parses is a
    BR-6 construct; where both read, the tables, keys and ``trust_level`` s agree."""
    toml = _require_tomllib()
    rng = random.Random(_FUZZ_SEED)
    kinds = {"both read": 0, "both refuse": 0, "refused on purpose": 0}
    constructs = set()
    for _ in range(_FUZZ_CONFIGS):
        text = _fuzz_config(rng)
        doc = _parse(toml, text)
        found, refusal = _read(text)
        if doc is None:
            assert refusal is not None, "tomllib rejects it and the reader reads it: %r" % text
            kinds["both refuse"] += 1
            constructs.add(refusal.kind if refusal.kind == "duplicate" else refusal.construct)
        elif refusal is not None:
            assert refusal.construct in ON_PURPOSE, (
                "tomllib parses it and the reader refuses it as %r: %r"
                % (refusal.construct, text))
            kinds["refused on purpose"] += 1
        else:
            kinds["both read"] += 1
            _same_tables_and_keys(text, found, doc)
            _same_trust_levels(text, found, doc)
    # The fuzz reached each arm, and each of the hand-written refusals it is here for.
    assert min(kinds.values()) >= 200, kinds
    assert {"duplicate", "control character in a comment"} <= constructs, constructs


def test_the_skip_names_the_module_and_the_switch_fails(monkeypatch):
    """BR-22, AC-20: with ``tomllib`` made to fail to import, the helper the differential tests
    use skips with a reason naming ``tomllib`` and the switch. With ``ADLC_REQUIRE_TOMLLIB=1`` it
    fails instead, naming both. With a module there, it returns it under either setting and
    neither skips nor fails (the must-not-fire case). This needs no ``tomllib``, so it runs on
    every interpreter."""
    monkeypatch.setitem(sys.modules, "tomllib", None)
    monkeypatch.delenv(SWITCH, raising=False)
    with pytest.raises(pytest.skip.Exception) as skipped:
        _require_tomllib()
    assert "tomllib" in skipped.value.msg and SWITCH in skipped.value.msg
    monkeypatch.setenv(SWITCH, "0")
    with pytest.raises(pytest.skip.Exception):
        _require_tomllib()
    monkeypatch.setenv(SWITCH, "1")
    with pytest.raises(pytest.fail.Exception) as failed:
        _require_tomllib()
    assert "tomllib" in failed.value.msg and SWITCH + "=1" in failed.value.msg
    present = types.ModuleType("tomllib")
    monkeypatch.setitem(sys.modules, "tomllib", present)
    assert _require_tomllib() is present
    monkeypatch.delenv(SWITCH)
    assert _require_tomllib() is present


def test_home_is_a_temporary_directory(tmp_path_factory):
    """BR-23, AC-22: this module runs under conftest's sandbox HOME, a directory under pytest's
    temporary root."""
    home = os.path.realpath(os.environ["HOME"])
    base = os.path.realpath(str(tmp_path_factory.getbasetemp()))
    assert home.startswith(base + os.sep), home
    assert os.path.basename(home).startswith("sandbox-home")

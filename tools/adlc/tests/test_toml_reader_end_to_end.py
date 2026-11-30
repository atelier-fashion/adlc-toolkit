"""The corpus through the bypass scan and the trust grant together, under the sandbox HOME
(REQ-721 AC-1, AC-4, AC-16, AC-17), and two static tests (AC-21, AC-22).

Every case here runs on the shipped Codex adapter, whose user config is
``$HOME/.codex/config.toml``. ``HOME`` is conftest's sandbox, so the file written and read is a
temporary one, never the operator's. No credential file is opened. The configs come from
``toml_corpus``: its realistic config, its AC-4 content cases built for the run's real path, and
its refusing and hitting cases.
"""

import ast
import json
import os
import re
import stat
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import adlc_home  # noqa: E402
import credential_redact as cr  # noqa: E402
import exec_adapter as ea  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import exec_trust as et  # noqa: E402
import toml_corpus as corpus  # noqa: E402
import toml_merge as tm  # noqa: E402
from conftest import TOOLKIT  # noqa: E402

M = et.USER_CONFIG_ENTRY
MARKER = "MARKER-721"

#: The action each refusal gives, as REQ-721's System Model words it (ADR-5), by construct.
#: Written here, not read from the reader, so a change to either is seen.
ACTION = {
    "top-level inline table":
        "write that table as a [table] header with each key on a line of its own",
    "dotted key": "write that key under its [table] header",
    "[[array-of-tables]]": "write those entries as one array of inline tables, each on one line, "
                           "under the parent table's key",
    "inline table spanning lines": "put the inline table on one line, or write it as a [table]",
    "multi-line string never closed": "close it",
    "multi-line array never closed": "close it",
    "unclassifiable line":
        "write that line as key = value, a [table] header, a comment or a blank line",
    "control character in a comment":
        "write that line as key = value, a [table] header, a comment or a blank line",
    "key with no value": "start the value on the key's line",
    "duplicate": "keep one",
    "escaped key": "spell the key without an escape",
    "BOM": "save the file as UTF-8 with no BOM and with LF line endings",
    "CRLF line endings": "save the file as UTF-8 with no BOM and with LF line endings",
}
#: The two refusals, each split into the file, the construct with its line, and the action.
BYPASS = re.compile(r"\A(?P<path>.+) cannot be read with certainty: (?P<what>.+), so whether it "
                    r"relaxes approval or sandboxing is unknown \(REQ-662 BR-16\); "
                    r"(?P<reads>[^:]+): (?P<action>.+), then run again\Z", re.S)
TRUST = re.compile(r"\A(?P<path>.+) holds a construct the trust grant will not edit around: "
                   r"(?P<what>.+); (?P<action>.+)\Z", re.S)
#: Advice the reader no longer gives about a value (REQ-721 BR-18).
FALSE_ADVICE = ("put that value on one line", "takes each value on one line")


def _action(construct):
    return ACTION["duplicate" if construct.startswith("duplicate ") else construct]


@pytest.fixture
def run(tmp_path, monkeypatch):
    """The shipped Codex adapter, its user config under the sandbox HOME, a working copy to
    trust under a working-copy root, and the probe marker's path under a sandbox ADLC_HOME."""
    monkeypatch.setenv("ADLC_HOME", str(tmp_path / "adlc-home"))
    codex = ea.load("codex", TOOLKIT)
    environ = {"HOME": os.environ["HOME"]}
    config = et.user_config_path(codex.adapter, environ)
    assert config == os.path.join(os.environ["HOME"], ".codex", "config.toml")
    root = tmp_path / "primary" / ".worktrees"
    wc = root / "REQ-001"
    (wc / ".codex").mkdir(parents=True)
    os.makedirs(os.path.dirname(config))
    return types.SimpleNamespace(
        codex=codex, environ=environ, config=config, root=str(root), wc=str(wc),
        wc_config=str(wc / ".codex" / "config.toml"), path=os.path.realpath(str(wc)),
        marker=et.probe_marker(adlc_home.adlc_home(), codex.name))


def put(path, text):
    with open(path, "wb") as fh:
        fh.write(text.encode("utf-8"))


def read(path):
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8")


def scan_user(run):
    """The bypass scan of the user config alone."""
    return esf.bypass_scan(run.codex, [], run.environ)


def scan_working_copy(run, text):
    """The bypass scan of ``text`` as the working copy's config, the user config absent."""
    if os.path.lexists(run.config):
        os.remove(run.config)
    put(run.wc_config, text)
    try:
        return esf.bypass_scan(run.codex, [run.wc], run.environ)
    finally:
        os.remove(run.wc_config)


def grant(run):
    return et.grant(M, run.config, run.wc, run.root, run.marker)


def _sandboxed():
    """The HOME every test here runs under is conftest's temporary one."""
    home = os.path.realpath(os.environ["HOME"])
    assert os.path.basename(home).startswith("sandbox-home"), home


# ---- AC-1 ------------------------------------------------------------------------------------
def test_the_realistic_config(run):
    """AC-1, BR-10: AC-1's realistic config, with top-level scalars, a top-level multi-line
    array and string, two MCP tables whose args span lines, an env inline table and another
    path's projects table, as the user config under the sandbox HOME. The bypass scan returns no
    hit and no refusal, in the user config and as a working copy's config. The trust pre-flight
    passes. A grant appends exactly the block, the scan of the granted file is still clean, and
    the revoke leaves the file byte-identical, mode included."""
    _sandboxed()
    text = corpus.BY_NAME["ac1-realistic"].text
    put(run.config, text)
    os.chmod(run.config, 0o600)
    assert scan_user(run) == []
    assert et.preflight(M, run.config, run.marker) is None
    g = grant(run)
    assert (g.written, g.pre_existing, g.adopted, g.newline_added, g.created) == (
        True, False, False, False, False)
    assert read(run.config) == text + et.trust_block(run.path)
    assert scan_user(run) == []
    r = et.revoke(g)
    assert (r.status, r.warning) == (et.REVOKED, "")
    assert read(run.config) == text
    assert stat.S_IMODE(os.stat(run.config).st_mode) == 0o600
    assert scan_working_copy(run, text) == []


# ---- AC-4 ------------------------------------------------------------------------------------
def test_content_is_not_structure(run):
    """AC-4, BR-12: inside each construct, at the top level and in a table, sit lines spelling
    ``sandbox_mode = "danger-full-access"``, ``[sandbox_workspace_write]`` with ``writable_roots``,
    ``approval_policy = "never"``, a comment and the whole trust block for the run's own path.
    The bypass scan returns no hit (user config and working copy). The reading holds no such
    table and no such key. ``[projects."<path>"]`` is not a table to the check after the revoke.
    The path is not read as trusted: the grant appends the real block, neither pre-existing nor
    adopted, and the revoke restores every byte."""
    _sandboxed()
    block = et.trust_block(run.path)
    cases = corpus.content_cases(run.path)
    assert len(cases) == 8
    for case in cases:
        assert ('[projects."%s"]' % run.path) in case.text, case.name
        assert all(line in case.text for line in corpus.CONTENT), case.name
        put(run.config, case.text)
        assert scan_user(run) == [], case.name
        found = tm.scan(case.text)
        assert ("sandbox_workspace_write",) not in found.table_keys, case.name
        assert ("projects", run.path) not in found.table_keys, case.name
        assert not {"sandbox_mode", "approval_policy"} & set(found.top), case.name
        assert et._entry(found, run.path) is None, case.name
        assert et.project_tables(case.text) == [], case.name
        g = grant(run)
        assert (g.written, g.pre_existing, g.adopted) == (True, False, False), case.name
        assert read(run.config) == case.text + block, case.name
        r = et.revoke(g)
        assert (r.status, r.warning) == (et.REVOKED, ""), case.name
        assert read(run.config) == case.text, case.name
        assert scan_working_copy(run, case.text) == [], case.name


# ---- AC-16 -----------------------------------------------------------------------------------
def _refusing(*criteria):
    return [case for case in corpus.CASES
            if case.refusal is not None and set(case.tags) & set(criteria)]


def test_both_checks_say_the_same_thing(run):
    """AC-16, BR-16, BR-18: for every refusing case of AC-6, AC-7 and AC-8, the bypass scan's
    message and the trust pre-flight's each hold the file, the construct, its line (or ``in the
    whole file``) and the System Model's action. The two give the same construct and the same
    action, the grant refuses with the pre-flight's words, and the file is unchanged. Beside them
    (the must-not-fire cases): AC-1's realistic config draws no message from either check. No
    refusal and no hit says to put a value on one line or that the reader takes each value on
    one line."""
    _sandboxed()
    cases = _refusing("AC-6", "AC-7", "AC-8")
    assert len(cases) >= 30
    messages = []
    for case in cases:
        construct, line = case.refusal
        what = "%s %s" % (construct, "at line %d" % line if line else "in the whole file")
        put(run.config, case.text)
        with pytest.raises(esf.SurfaceRefused) as scanned:
            scan_user(run)
        with pytest.raises(et.TrustRefused) as checked:
            et.preflight(M, run.config, run.marker)
        with pytest.raises(et.TrustRefused) as granted:
            grant(run)
        assert read(run.config) == case.text, case.name
        bypass, trust = BYPASS.match(str(scanned.value)), TRUST.match(str(checked.value))
        assert bypass and trust, (case.name, str(scanned.value), str(checked.value))
        assert bypass.group("path") == trust.group("path") == run.config, case.name
        assert bypass.group("what") == trust.group("what") == what, case.name
        assert bypass.group("action") == trust.group("action") == _action(construct), case.name
        assert str(granted.value) == str(checked.value), case.name
        messages += [str(scanned.value), str(checked.value)]
    for case in corpus.CASES:
        if "hit" in case.tags:
            put(run.config, case.text)
            hits = scan_user(run)
            assert hits, case.name
            messages += [esf.hit_text(run.codex.adapter, hit) for hit in hits]
    for message in messages:
        for advice in FALSE_ADVICE:
            assert advice not in message, message
    put(run.config, corpus.BY_NAME["ac1-realistic"].text)
    assert scan_user(run) == []
    assert et.preflight(M, run.config, run.marker) is None


# ---- AC-17 -----------------------------------------------------------------------------------
#: An operator's own values holding the marker: a multi-line string at the top, and an MCP
#: server's multi-line args and env inline table after the case (REQ-721 AC-17).
MARK_TOP = 'marker_notes = """\nsee %s\n"""\n' % MARKER
MARK_TABLES = ('\n[mcp_servers.marked]\ncommand = "/opt/tools/bin/server"\n'
               'args = [\n  "--name",\n  "%s",\n]\nenv = { MARKED_NAME = "%s" }\n'
               % (MARKER, MARKER))


def _marked(text):
    """``text`` between the marker's values; a BOM stays first."""
    bom = "﻿" if text.startswith("﻿") else ""
    body = text[len(bom):]
    return bom + MARK_TOP + body + ("" if body.endswith("\n") else "\n") + MARK_TABLES


def test_nothing_is_quoted(run):
    """AC-17, BR-17: a config whose MCP ``env``, multi-line ``args`` and a multi-line string each
    hold a marker, run through every refusing case of the corpus and every case that hits. No
    refusal of either check (its message, path or key), hit text, ``Hit`` field, grant refusal
    or revoke warning holds the marker. Nor does the warning of a revoke that cannot know where a
    string opened above the block ends, when that string holds the marker. A one-line watched
    value is still quoted in its hit (the must-not-fire case)."""
    _sandboxed()
    said = []
    refusing = [case for case in corpus.CASES if case.refusal is not None]
    for case in refusing:
        text = _marked(case.text)
        assert text.count(MARKER) == 3
        put(run.config, text)
        with pytest.raises(esf.SurfaceRefused) as scanned:
            scan_user(run)
        with pytest.raises(et.TrustRefused) as checked:
            et.preflight(M, run.config, run.marker)
        with pytest.raises(et.TrustRefused) as granted:
            grant(run)
        assert read(run.config) == text, case.name
        said += [str(scanned.value), json.dumps([scanned.value.path, scanned.value.key]),
                 str(checked.value), str(granted.value)]
    hitting = set()
    for case in corpus.CASES:
        if case.refusal is not None:
            continue
        text = _marked(case.text)
        put(run.config, text)
        hits = scan_user(run)
        if hits:
            hitting.add(case.name)
        said += [esf.hit_text(run.codex.adapter, hit) for hit in hits]
        said += [json.dumps(hit._asdict()) for hit in hits]
        try:
            g = grant(run)
        except et.TrustRefused as exc:
            said.append(str(exc))
            continue
        r = et.revoke(g)
        said.append(r.warning)
        assert read(run.config) == text, case.name
    assert {case.name for case in corpus.CASES if "hit" in case.tags} <= hitting
    assert len(hitting) >= 50
    # A revoke that cannot know: a string holding the marker opened above the block, never closed.
    text = _marked(corpus.BY_NAME["ac1-realistic"].text)
    put(run.config, text)
    g = grant(run)
    granted = read(run.config)
    at = granted.index("[mcp_servers.docs]")
    put(run.config, granted[:at] + 'note = """%s\n' % MARKER + granted[at:])
    r = et.revoke(g)
    assert r.status == et.EDITED and ('[projects."%s"]' % run.path) in r.warning
    said.append(r.warning)
    for text in said:
        assert MARKER not in text, text
    assert 'sets sandbox_mode = "danger-full-access"' in " ".join(said)


# ---- AC-21 -----------------------------------------------------------------------------------
_TOML_MODULES = ("tomllib", "tomli")


def _toml_imports(path):
    """The lines of ``path`` that import ``tomllib`` or ``tomli``: an ``import`` or ``from``
    statement, or ``__import__`` / ``importlib.import_module`` with the name spelled out."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    lines = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            func = node.func
            called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if called in ("__import__", "import_module"):
                names = [str(node.args[0].value)]
        if any(name.split(".")[0] in _TOML_MODULES for name in names):
            lines.append(node.lineno)
    return lines


def _engine_files():
    """Every ``.py`` file under ``tools/`` outside a ``tests`` directory."""
    out = []
    for top, dirs, files in os.walk(os.path.join(TOOLKIT, "tools")):
        dirs[:] = sorted(d for d in dirs if d != "tests" and d != "__pycache__"
                         and not d.startswith("."))
        out += [os.path.join(top, name) for name in sorted(files) if name.endswith(".py")]
    return out


def test_no_tomllib_in_the_engine():
    """AC-21, BR-19: an ``ast`` walk of every Python file under ``tools/`` outside a ``tests``
    directory finds no import of ``tomllib`` or ``tomli``. The reader's docstring names the
    module, so a text search would be wrong. The walk visits files, the reader among them, and
    fails if it visits none. The same walk over ``test_toml_differential.py`` finds the import
    there, which is allowed and not reported (the must-not-fire case), and it sees each spelling
    of an import."""
    files = _engine_files()
    assert files, "the walk visited no file"
    assert os.path.join(TOOLKIT, "tools", "adlc", "toml_merge.py") in files
    assert not [path for path in files if os.sep + "tests" + os.sep in path]
    offenders = {os.path.relpath(path, TOOLKIT): lines
                 for path, lines in ((path, _toml_imports(path)) for path in files) if lines}
    assert offenders == {}
    differential = os.path.join(HERE, "test_toml_differential.py")
    assert differential not in files and _toml_imports(differential)


def test_the_import_walk_sees_each_spelling(tmp_path):
    """AC-21: the walk reports each way of importing the module, and not a module whose name only
    starts the same, nor a mention in a string or a comment."""
    probe = tmp_path / "probe.py"
    for source, found in (("import tomllib\n", [1]), ("import json, tomli\n", [1]),
                          ("from tomllib import loads\n", [1]), ("x = 1\nimport tomli.x\n", [2]),
                          ('__import__("tomllib")\n', [1]),
                          ('import importlib\nimportlib.import_module("tomli")\n', [2]),
                          ("import tomllibx\n", []), ('"""no tomllib here"""\n# tomllib\n', [])):
        probe.write_text(source)
        assert _toml_imports(str(probe)) == found, source


# ---- AC-22 -----------------------------------------------------------------------------------
#: The files this task adds.
ADDED = ("toml_corpus.py", "test_toml_corpus.py", "test_toml_differential.py",
         "test_toml_reader_end_to_end.py", "test_trust_snapshot_tables.py")
#: The added test modules, each of which asserts its own HOME.
ADDED_TESTS = ADDED[1:]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+" + "@" + r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
REAL_HOME = re.compile("/" + "(?:Users|home)" + "/" + r"[A-Za-z0-9._-]+")


def _findings(text):
    """``(line, what)`` for each line of ``text`` holding an email address, a path under a real
    home directory or a credential shape (``credential_redact``'s chains)."""
    out = []
    for number, line in enumerate(text.split("\n"), 1):
        if EMAIL.search(line):
            out.append((number, "email"))
        if REAL_HOME.search(line):
            out.append((number, "home path"))
        if cr.find(line, cr.ALL_PATTERNS):
            out.append((number, "credential"))
    return out


def test_fixtures_hold_placeholders_only(tmp_path_factory):
    """AC-22, BR-23: no file this task adds, and no config the corpus builds (the AC-4 ones for
    the corpus path included), holds an email address, a path under a real home directory or a
    string in the shape of a credential. The scanner fires on each of those, built here from
    pieces so this file does not match. It stays silent on the placeholders (the must-not-fire
    case). Every test module this task adds asserts that it runs with HOME under a temporary
    directory, which conftest's autouse fixture sets for every test, and so does this one."""
    for name in ADDED:
        with open(os.path.join(HERE, name), encoding="utf-8") as fh:
            assert _findings(fh.read()) == [], name
    for case in corpus.CASES + corpus.content_cases(corpus.REPO):
        assert _findings(case.text) == [], case.name
    shapes = {"email": "someone" + "@" + "example.com",
              "home path": "/" + "home" + "/" + "someone/.codex",
              "credential": "AKIA" + "ABCDEFGHIJKLMNOP"}
    shapes_too = ["/" + "Users" + "/" + "someone", "gh" + "p_" + "a" * 36, "s" + "k-" + "b" * 24,
                  "Bea" + "rer " + "c" * 24]
    for what, shape in shapes.items():
        assert what in [found for _line, found in _findings('x = "%s"' % shape)], shape
    for shape in shapes_too:
        assert _findings(shape), shape
    for placeholder in (corpus.REPO, "/elsewhere", "/opt/tools/bin/server", "PLACEHOLDER", MARKER,
                        corpus.trust_block(corpus.REPO)):
        assert _findings(placeholder) == [], placeholder
    # HOME: conftest moves it for every test, and each added module asserts it.
    with open(os.path.join(HERE, "conftest.py"), encoding="utf-8") as fh:
        source = fh.read()
    [sandbox] = [node for node in ast.parse(source).body
                 if isinstance(node, ast.FunctionDef) and node.name == "_sandbox_home"]
    assert any(isinstance(d, ast.Call) and any(k.arg == "autouse" and k.value.value is True
                                               for k in d.keywords)
               for d in sandbox.decorator_list)
    assert 'setenv("HOME"' in ast.get_source_segment(source, sandbox)
    for name in ADDED_TESTS:
        with open(os.path.join(HERE, name), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        defined = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        assert "test_home_is_a_temporary_directory" in defined, name
    test_home_is_a_temporary_directory(tmp_path_factory)


def test_home_is_a_temporary_directory(tmp_path_factory):
    """BR-23, AC-22: this module runs under conftest's sandbox HOME, a directory under pytest's
    temporary root, so the configs written here are temporary files."""
    home = os.path.realpath(os.environ["HOME"])
    base = os.path.realpath(str(tmp_path_factory.getbasetemp()))
    assert home.startswith(base + os.sep), home
    assert os.path.basename(home).startswith("sandbox-home")

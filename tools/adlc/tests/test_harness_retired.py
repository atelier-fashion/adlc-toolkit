"""REQ-739: the Cursor harness is retired, and `cursor` is refused by name, with a reason.

One ``harness.RETIRED`` entry holds the text (ADR-1). Every CLI verb that takes a harness
name refuses it before it builds a path, reads or writes anything, and prints that text
(ADR-2); ``adlc harness check-name`` lets `/init` check its whole list first (ADR-3). Any
other unknown name keeps the error it had (AC-3), and a consumer's leftover ``.cursor/``
files are neither checked nor touched (BR-9).

Every case runs the real CLI with a throwaway HOME and ADLC_HOME under ``tmp_path`` and a
throwaway git project as its cwd, so "nothing written" is a comparison of both trees.
"""

import hashlib
import json
import os
import subprocess
import sys

import pytest

import checks
import exec_adapter as ea
import harness
import harness_adapter as ha
import harness_probe

HERE = os.path.dirname(os.path.abspath(__file__))
ADLC = os.path.join(os.path.dirname(HERE), "adlc.py")
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
SYSTEM_PATH = "/usr/bin:/bin"
RETIRED_NAME = "cursor"

#: Every CLI surface that refuses a retired harness name, as argv after `adlc`, each with
#: ``{name}`` where the name goes. REQ-739 AC-2 holds them to one text. The probe reads it
#: from ``harness_probe.Deps.retired``, which ``harness.probe_deps()`` fills (ADR-2).
REFUSING_SURFACES = [
    ["harness", "probe", "{name}"],
    ["harness", "probe", "{name}", "--dry-run"],
    ["harness", "probe", "{name}", "--recover"],
    ["harness", "render", "--harness", "{name}"],
    ["harness", "render", "--harness", "{name}", "--scope", "exec"],
    ["harness", "render", "--harness", "{name}", "--scope", "user"],
    ["harness", "render", "--harness", "{name}", "--check"],
    ["harness", "install", "--harness", "{name}"],
    ["harness", "install", "--harness", "{name}", "--exec"],
    ["harness", "doctor", "--harness", "{name}"],
    ["harness", "drift", "--harness", "{name}"],
    ["harness", "drift", "--harness", "{name}", "--opted-in", "--json"],
    ["harness", "check-name", "claude", "{name}"],
]

#: A consumer project's files from the retired adapter's last render (REQ-656), as `/init
#: --harness claude,cursor` left them.
CURSOR_CLI = '{\n  "permissions": {\n    "allow": [\n      "Shell(npm)"\n    ],\n' \
             '    "deny": [\n      "Shell(rm)"\n    ]\n  }\n}\n'
CURSOR_IDE = '{\n  "terminalAllowlist": [\n    "npm"\n  ]\n}\n'


@pytest.fixture
def sandbox(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    proj = tmp_path / "proj"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    return home, proj


def run_cli(args, cwd, home, path=SYSTEM_PATH):
    env = {"HOME": str(home), "ADLC_HOME": str(home / ".claude"), "PATH": path,
           "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, ADLC] + list(args), cwd=str(cwd), env=env,
                          capture_output=True, text=True, timeout=120)


def snapshot(root):
    """Every path under ``root``, directories included, with each file's content hash."""
    out = {}
    for dirpath, dirs, files in os.walk(str(root)):
        for d in dirs:
            out[os.path.relpath(os.path.join(dirpath, d), str(root))] = "dir"
        for fn in files:
            path = os.path.join(dirpath, fn)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, str(root))] = hashlib.sha256(fh.read()).hexdigest()
    return out


def surface(argv, name):
    return [a.format(name=name) for a in argv]


def fake_bins(bindir, *names):
    """Executables that print a version, on a PATH of their own."""
    bindir.mkdir(parents=True, exist_ok=True)
    for name in names:
        exe = bindir / name
        exe.write_text("#!/bin/sh\necho '%s 9.9.9'\n" % name)
        exe.chmod(0o755)
    return str(bindir) + ":" + SYSTEM_PATH


# --------------------------------------------------------------------------- the entry
def test_the_entry_says_why_and_how_to_clean_up():
    """BR-3: no longer supported, the rename, the decision date, this REQ, and the cleanup."""
    message = harness.retired_message(RETIRED_NAME)
    reason, cleanup = message.split("\n")
    for needle in ("Cursor is no longer supported", "Grok Build", "2026-11-30", "2026-12-08",
                   "REQ-739"):
        assert needle in reason, needle
    for needle in (".cursor/cli.json", ".cursor/permissions.json", "delete them by hand"):
        assert needle in cleanup, needle
    entry = harness.RETIRED[RETIRED_NAME]
    assert message == "%s\n%s" % (entry.reason, entry.cleanup)
    assert RETIRED_NAME not in harness.NAMES
    assert harness.retired_message("claude") is None
    assert harness.retired_message("nosuch") is None
    assert harness.retired_message(None) is None


def test_the_text_has_one_copy():
    """BR-3: no surface spells out its own copy; every one reads the entry."""
    entry = harness.RETIRED[RETIRED_NAME]
    hits = []
    for top in ("tools", "partials"):
        for dirpath, dirs, files in os.walk(os.path.join(TOOLKIT, top)):
            dirs[:] = [d for d in dirs if d not in ("tests", "__pycache__")]
            for fn in files:
                if not fn.endswith((".py", ".sh")):
                    continue
                path = os.path.join(dirpath, fn)
                text = open(path, encoding="utf-8", errors="replace").read()
                if "renamed Grok Build" in text or "delete them by hand" in text:
                    hits.append(os.path.relpath(path, TOOLKIT))
    assert hits == ["tools/adlc/harness.py"]
    assert "renamed Grok Build" in entry.reason


def test_the_readme_names_the_entrys_cleanup():
    """The README's "Cursor (retired)" section restates the cleanup for a reader, so it is
    held to the entry: the same files and the same `rm` line, and no claim the entry drops."""
    cleanup = harness.RETIRED[RETIRED_NAME].cleanup
    command = cleanup[cleanup.index("(rm ") + 1:cleanup.index(")")]
    readme = open(os.path.join(TOOLKIT, "README.md"), encoding="utf-8").read()
    section = readme[readme.index("### Cursor (retired)"):]
    section = section[:section.index("\n#", 1)]
    assert "`%s`" % command in section
    for path in (".cursor/cli.json", ".cursor/permissions.json"):
        assert path in section and path in cleanup, path
    assert "Nothing reads them" not in section and "nothing reads them" not in cleanup


# --------------------------------------------------------------------------- AC-2
def test_every_cli_verb_refuses_with_the_one_entry(sandbox):
    """AC-2: each surface exits 2, prints the entry's text and nothing else on stderr, and
    leaves the project and HOME as they were. Every surface prints the same bytes."""
    home, proj = sandbox
    message = harness.retired_message(RETIRED_NAME)
    before = (snapshot(proj), snapshot(home))
    printed = {}
    for argv in REFUSING_SURFACES:
        args = surface(argv, RETIRED_NAME)
        proc = run_cli(args, proj, home)
        assert proc.returncode == 2, (args, proc.stdout, proc.stderr)
        assert message in proc.stderr, args
        assert "unknown harness" not in proc.stderr, args
        assert proc.stdout == "", (args, proc.stdout)
        assert (snapshot(proj), snapshot(home)) == before, "%s wrote something" % args
        printed[" ".join(args)] = proc.stderr
    assert set(printed.values()) == {message + "\n"}, printed


def test_a_bad_adlc_home_does_not_hide_the_retirement(sandbox):
    """A retired name is refused before ADLC_HOME is checked: with ADLC_HOME relative, every
    harness verb still prints the entry's text, and a shipped name gets the home error."""
    home, proj = sandbox
    message = harness.retired_message(RETIRED_NAME)
    env = {"HOME": str(home), "ADLC_HOME": "relative/home", "PATH": SYSTEM_PATH,
           "PYTHONDONTWRITEBYTECODE": "1"}
    before = (snapshot(proj), snapshot(home))
    for argv in REFUSING_SURFACES:
        if argv[1] == "probe":
            continue  # the probe's own entry, not harness_cli's
        args = surface(argv, RETIRED_NAME)
        proc = subprocess.run([sys.executable, ADLC] + args, cwd=str(proj), env=env,
                              capture_output=True, text=True, timeout=120)
        assert (proc.returncode, proc.stderr) == (2, message + "\n"), (args, proc.stderr)
    shipped = subprocess.run([sys.executable, ADLC, "harness", "render", "--harness", "claude"],
                             cwd=str(proj), env=env, capture_output=True, text=True, timeout=120)
    assert shipped.returncode == 2 and "ADLC_HOME must be an absolute path" in shipped.stderr
    # Must not fire: check-name reads nothing under ADLC_HOME, so a shipped name passes.
    check = subprocess.run([sys.executable, ADLC, "harness", "check-name", "claude"],
                           cwd=str(proj), env=env, capture_output=True, text=True, timeout=120)
    assert (check.returncode, check.stderr) == (0, ""), check.stderr
    assert (snapshot(proj), snapshot(home)) == before


def test_agents_render_refuses_it(sandbox):
    """`adlc agents render --harness cursor` goes through the loader's backstop (ADR-2): the
    entry's text after the command's own prefix, exit 2, nothing written."""
    home, proj = sandbox
    message = harness.retired_message(RETIRED_NAME)
    before = (snapshot(proj), snapshot(home))
    for extra in ([], ["--check"]):
        proc = run_cli(["agents", "render", "--harness", RETIRED_NAME] + extra, proj, home)
        assert proc.returncode == 2, (extra, proc.stdout, proc.stderr)
        assert message in proc.stderr and "unknown harness" not in proc.stderr, extra
    assert (snapshot(proj), snapshot(home)) == before


def test_the_loader_refuses_it_too():
    """ADR-2's backstop: a caller that does not come through a verb's entry still gets the
    entry's text, never "unknown harness", and never the SKIP of an unshipped adapter."""
    message = harness.retired_message(RETIRED_NAME)
    with pytest.raises(ha.HarnessRetired) as exc:
        ha.resolve_adapter(RETIRED_NAME, toolkit=TOOLKIT)
    assert str(exc.value) == message
    assert not isinstance(exc.value, ha.AdapterNotShipped)
    assert isinstance(exc.value, ha.AdapterError)
    with pytest.raises(ha.HarnessRetired):
        ha.resolve_adapter(RETIRED_NAME, os.path.join(HERE, "fixtures", "harness", "fake.yml"),
                           toolkit=TOOLKIT)
    with pytest.raises(ea.ExecRefused) as exc:
        ea.load(RETIRED_NAME, TOOLKIT)
    assert str(exc.value) == message


# --------------------------------------------------------------------------- AC-3
@pytest.mark.parametrize("verb, rc", [("render", 2), ("install", 2), ("drift", 2),
                                      ("doctor", 1)])
def test_unknown_name_keeps_its_error(sandbox, verb, rc):
    """AC-3 (must not fire): a name that was never a harness gets the loader's own error,
    as before, and no word of the retirement."""
    home, proj = sandbox
    entry = harness.RETIRED[RETIRED_NAME]
    proc = run_cli(["harness", verb, "--harness", "nosuch"], proj, home)
    assert proc.returncode == rc, (proc.stdout, proc.stderr)
    out = proc.stdout + proc.stderr
    assert "unknown harness 'nosuch'" in out
    assert "a test-only adapter loads only with --adapter-path" in out
    assert entry.reason not in out and entry.cleanup not in out
    assert "Grok Build" not in out


def test_probe_unknown_name_keeps_its_error(sandbox, capsys):
    """AC-3 on the probe (must not fire): a name that was never a harness gets the probe's
    own unknown-harness error, and `--list` and a remaining harness's dry run say nothing
    of the retirement. The text comes in through ``Deps.retired`` (ADR-2): a ``Deps`` built
    without it refuses nothing by name, so the probe holds no copy."""
    home, proj = sandbox
    entry = harness.RETIRED[RETIRED_NAME]
    before = (snapshot(proj), snapshot(home))
    proc = run_cli(["harness", "probe", "nosuch"], proj, home)
    assert proc.returncode == 2, (proc.stdout, proc.stderr)
    assert "unknown harness 'nosuch' (one of: claude, copilot, codex, gemini, antigravity)" \
        in proc.stderr
    listing = run_cli(["harness", "probe", "--list"], proj, home)
    assert listing.returncode == 0 and "transcript-locate" in listing.stdout, listing.stderr
    dry = run_cli(["harness", "probe", "claude", "--dry-run"], proj, home)
    assert dry.returncode == 0 and dry.stdout.startswith("harness: claude"), dry.stderr
    for done in (proc, listing, dry):
        out = done.stdout + done.stderr
        assert entry.reason not in out and entry.cleanup not in out
        assert "Grok Build" not in out
    assert RETIRED_NAME not in listing.stdout
    assert (snapshot(proj), snapshot(home)) == before

    assert harness.probe_deps().retired == {RETIRED_NAME: harness.retired_message(RETIRED_NAME)}
    bare = harness_probe.Deps(version_of=lambda *a, **k: "9.9.9", adlc_home=lambda: str(home),
                              tool_version=lambda: "-", commit_roots=lambda *a: [])
    assert bare.retired == {}
    capsys.readouterr()
    assert harness_probe.main([RETIRED_NAME], bare) == 2
    err = capsys.readouterr().err
    assert "unknown harness %r" % RETIRED_NAME in err and "Grok Build" not in err


# --------------------------------------------------------------------------- ADR-3 / AC-4
def test_check_name(sandbox):
    """`/init`'s preflight: 0 when every name ships an adapter, else the first bad name's
    refusal and 2, and it writes nothing either way."""
    home, proj = sandbox
    message = harness.retired_message(RETIRED_NAME)
    before = (snapshot(proj), snapshot(home))

    ok = run_cli(["harness", "check-name", "claude", "copilot"], proj, home)
    assert (ok.returncode, ok.stdout, ok.stderr) == (0, "", "")

    for names in (["claude", RETIRED_NAME], [RETIRED_NAME, "claude"], [RETIRED_NAME]):
        proc = run_cli(["harness", "check-name"] + names, proj, home)
        assert (proc.returncode, proc.stderr) == (2, message + "\n"), names

    unknown = run_cli(["harness", "check-name", "nosuch"], proj, home)
    assert unknown.returncode == 2
    assert "unknown harness 'nosuch'" in unknown.stderr
    assert "Grok Build" not in unknown.stderr

    # The first bad name decides, so an unknown one before the retired one is reported.
    first = run_cli(["harness", "check-name", "claude", "nosuch", RETIRED_NAME], proj, home)
    assert first.returncode == 2 and "unknown harness 'nosuch'" in first.stderr
    assert "Grok Build" not in first.stderr

    # A detect name with no adapter has nothing to render either.
    gemini = run_cli(["harness", "check-name", "gemini"], proj, home)
    assert gemini.returncode == 2 and "no adapter ships for 'gemini'" in gemini.stderr

    # An argument may be a comma list, as `/init` passes its --harness value whole.
    listed = run_cli(["harness", "check-name", "--", "claude,,copilot"], proj, home)
    assert (listed.returncode, listed.stderr) == (0, "")
    in_list = run_cli(["harness", "check-name", "--", "claude," + RETIRED_NAME], proj, home)
    assert (in_list.returncode, in_list.stderr) == (2, message + "\n")

    assert (snapshot(proj), snapshot(home)) == before


def test_check_name_calls_a_loader_defect_internal(monkeypatch):
    """A loader exception that is not an AdapterError is a toolkit defect, not a bad name:
    still exit 2, so `/init` writes nothing, but the line says so and names its type."""
    import argparse
    import io
    import harness_cli

    def broken(name, adapter_path, toolkit):
        raise KeyError("formats")

    monkeypatch.setattr(ha, "resolve_adapter", broken)
    out, err = io.StringIO(), io.StringIO()
    rc = harness_cli.cmd_check_name(argparse.Namespace(names=["claude"]), out, err)
    assert rc == 2 and out.getvalue() == ""
    line = err.getvalue()
    assert line.startswith("adlc harness check-name: internal error while checking 'claude'")
    assert "not a problem with the name" in line and "KeyError" in line


# --------------------------------------------------------------------------- BR-3 benign
def test_a_shipped_harness_is_not_refused(sandbox):
    """Must not fire: every shipped adapter passes check-name, and a render writes its
    file with no word of the retirement."""
    home, proj = sandbox
    shipped = [os.path.basename(p)[:-4] for p in ha.shipped_adapter_paths(TOOLKIT)]
    assert shipped == ["claude", "copilot", "codex", "antigravity"]
    proc = run_cli(["harness", "check-name"] + shipped, proj, home)
    assert (proc.returncode, proc.stderr) == (0, "")
    render = run_cli(["harness", "render", "--harness", "claude"], proj, home)
    assert render.returncode == 0, render.stderr
    assert (proj / ".claude" / "settings.json").is_file()
    assert "Grok Build" not in render.stdout + render.stderr


# --------------------------------------------------------------------------- BR-9 / AC-9
def test_consumer_cursor_files_are_not_checked(sandbox):
    """A consumer that `/init --harness claude,cursor` set up keeps its `.cursor/` files:
    `/template-drift`'s drift row and the doctor's harness and render-currency rows say
    nothing about them, and nothing touches them."""
    home, proj = sandbox
    # The retired harness's own binaries too: detect no longer looks for them.
    path = fake_bins(home.parent / "bin", "claude", "copilot", "agent", "cursor-agent")
    assert run_cli(["harness", "render", "--harness", "claude"], proj, home).returncode == 0
    (proj / ".cursor").mkdir()
    cli = proj / ".cursor" / "cli.json"
    ide = proj / ".cursor" / "permissions.json"
    cli.write_text(CURSOR_CLI, encoding="utf-8")
    ide.write_text(CURSOR_IDE, encoding="utf-8")
    stat_before = [(p.stat().st_mtime_ns, p.read_bytes()) for p in (cli, ide)]

    drift = run_cli(["harness", "drift", "--harness", "claude", "--opted-in"], proj, home,
                    path)
    assert drift.returncode == 0, drift.stdout
    assert "harness-config claude .claude/settings.json: synced" in drift.stdout
    as_json = run_cli(["harness", "drift", "--harness", "claude", "--opted-in", "--json"],
                      proj, home, path)
    assert as_json.returncode == 0, as_json.stdout
    assert {row["harness"] for row in json.loads(as_json.stdout)} == {"claude"}

    ids = [c.id for c in checks.REGISTRY
           if c.id.startswith(("harness:", "render-currency:"))]
    doctor = run_cli(["doctor", "--checks", ",".join(ids)], proj, home, path)
    assert "[SKIP] harness:claude" not in doctor.stdout, doctor.stdout
    harness_doctor = run_cli(["harness", "doctor"], proj, home, path)
    detect = run_cli(["harness", "detect"], proj, home, path)
    # The sandbox's own path holds this test's name, so it is taken out before the search.
    roots = {str(home.parent), os.path.realpath(str(home.parent))}
    for proc in (drift, as_json, doctor, harness_doctor, detect):
        out = proc.stdout + proc.stderr
        for root in sorted(roots, key=len, reverse=True):
            out = out.replace(root, "<tmp>")
        assert ".cursor" not in out and "cursor" not in out.lower(), out

    assert [(p.stat().st_mtime_ns, p.read_bytes()) for p in (cli, ide)] == stat_before
    assert cli.read_text(encoding="utf-8") == CURSOR_CLI
    assert ide.read_text(encoding="utf-8") == CURSOR_IDE

"""Tests for tools/plugin-dist/build.py, the Claude directory's slim plugin tree."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "tools" / "plugin-dist"))
import build  # noqa: E402


# ----------------------------------------------------------------- exclusions

@pytest.mark.parametrize("rel", [
    ".adlc/specs/REQ-1/requirement.md",
    "tools/adlc/tests/test_x.py",
    "partials/tests/run.sh",
    "workflows/tests/helpers.test.js",
    "tools/adlc/tests/fixtures/a.json",
    "space/build.mjs",
    "tools/lint-skills/check.py",
    "tools/plugin-dist/build.py",
    "CHANGELOG.md",
    "AGENTS.md",
    "install.sh",
    ".claude/settings.json",
    ".claude-plugin/marketplace.json",
    "tools/adlc/forge_mock.py",
    "docs/directory-submission.md",
])
def test_maintainer_paths_are_excluded(rel):
    assert build.excluded(rel)


@pytest.mark.parametrize("rel", [
    ".claude-plugin/plugin.json",
    ".claude-plugin/icon.png",
    "spec/SKILL.md",
    "agents/adversary.md",
    "partials/forge.sh",
    "scripts/session-start.sh",
    "hooks/hooks.json",
    "tools/adlc/sprint_exec.py",
    "workflows/adlc-sprint.workflow.js",
    "templates/instructions/AGENTS.md",
    "README.md",
    "LICENSE",
    "VERSION",
    "ETHOS.md",
])
def test_runtime_paths_are_kept(rel):
    assert not build.excluded(rel)


# ----------------------------------------------------------------- Python

def test_python_comments_and_docstrings_go_and_code_stays():
    src = (
        '#!/usr/bin/env python3\n'
        '"""Module doc."""\n'
        'import os  # trailing\n'
        '# a whole-line comment\n'
        'def f(x):\n'
        '    """Only a docstring."""\n'
        '\n'
        'def g(x):\n'
        '    """Doc, then code."""\n'
        '    s = "# not a comment"\n'
        '    return s + """keep\n'
        'this"""\n'
        'class C:\n'
        '    """Class doc."""\n'
        '    y = 1\n'
    )
    out = build.strip_python(src)
    assert out.startswith("#!/usr/bin/env python3\n")
    assert "Module doc" not in out and "Only a docstring" not in out and "Class doc" not in out
    assert "trailing" not in out and "whole-line" not in out
    assert '"# not a comment"' in out and '"""keep\nthis"""' in out
    tree = ast.parse(out)
    f = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "f")
    assert isinstance(f.body[0], ast.Pass)


def test_python_docstring_sharing_a_line_is_refused():
    with pytest.raises(build.BuildError):
        build.strip_python('def f():\n    """doc"""; return 1\n')


# ----------------------------------------------------------------- JavaScript

def test_js_whole_line_comments_go_and_strings_regex_templates_stay():
    src = (
        "export const meta = { name: 'x' };\n"
        "// a comment line\n"
        "/* a block\n"
        "   over lines */\n"
        "// ==== BEGIN PURE ====\n"
        "const a = 'it // is not a comment';\n"
        "const b = /\\/\\/ not a comment/g; // trailing stays\n"
        "const c = `line\n"
        "// inside a template\n"
        "${ { k: '}' }.k /* expr comment */ } done`;\n"
        "const d = x / 2 / y;\n"
        "// ==== END PURE ====\n"
    )
    out = build.strip_js(src)
    assert "a comment line" not in out and "a block" not in out
    assert "// ==== BEGIN PURE ====" in out and "// ==== END PURE ====" in out
    assert "'it // is not a comment'" in out
    assert "/\\/\\/ not a comment/g; // trailing stays" in out
    assert "// inside a template" in out
    assert "const d = x / 2 / y;" in out


def test_js_unterminated_constructs_are_refused():
    with pytest.raises(build.BuildError):
        build.js_comment_spans("const a = `open\n")
    with pytest.raises(build.BuildError):
        build.js_comment_spans("/* never closed\n")


# ----------------------------------------------------------------- tree checks

def test_check_tree_refuses_an_oversized_text_file(tmp_path):
    (tmp_path / ".claude-plugin").mkdir()
    (tmp_path / ".claude-plugin" / "plugin.json").write_text("{}")
    (tmp_path / "big.md").write_text("x" * (build.FILE_LIMIT + 1))
    with pytest.raises(build.BuildError, match="big.md"):
        build.check_tree(tmp_path)


def test_check_tree_refuses_too_many_files(tmp_path):
    (tmp_path / ".claude-plugin").mkdir()
    (tmp_path / ".claude-plugin" / "plugin.json").write_text("{}")
    for i in range(build.FILE_COUNT_LIMIT):
        (tmp_path / f"f{i}.md").write_text("x")
    with pytest.raises(build.BuildError, match="files, over the limit"):
        build.check_tree(tmp_path)


def test_check_tree_refuses_a_missing_manifest(tmp_path):
    (tmp_path / "a.md").write_text("x")
    with pytest.raises(build.BuildError, match="plugin.json"):
        build.check_tree(tmp_path)


# ----------------------------------------------------------------- dev-only material

SH_WITH_BLOCK = """\
keep_a() {
  echo a
}
# >>> adlc-dev-only
gone() {
  echo mock.forge
}
# <<< adlc-dev-only
keep_b() {
  echo b
}
"""


def test_dev_only_blocks_are_stripped_markers_included():
    kept, blocks, removed = build.strip_dev_only("partials/x.sh", SH_WITH_BLOCK)
    assert blocks == [(4, 8)]
    assert "mock.forge" not in kept and "adlc-dev-only" not in kept
    assert "keep_a() {" in kept and "keep_b() {" in kept
    assert "".join(removed) == "gone() {\n  echo mock.forge\n}\n"


def test_markdown_dev_only_blocks_use_html_comments():
    md = "a\n<!-- >>> adlc-dev-only -->\nsecret test notes\n<!-- <<< adlc-dev-only -->\nb\n"
    kept, blocks, _ = build.strip_dev_only("partials/x.md", md)
    assert kept == "a\nb\n" and blocks == [(2, 4)]
    # The `#` form is a heading in Markdown, so it is not a marker there.
    with pytest.raises(build.BuildError, match="not a marker line"):
        build.strip_dev_only("partials/x.md", "# >>> adlc-dev-only\nx\n# <<< adlc-dev-only\n")


@pytest.mark.parametrize("text, match", [
    ("# >>> adlc-dev-only\nx\n", "never closes"),
    ("x\n# <<< adlc-dev-only\n", "none open"),
    ("# >>> adlc-dev-only\n# >>> adlc-dev-only\nx\n# <<< adlc-dev-only\n", "inside the one"),
    ("# >>> adlc-dev-only: the mock\nx\n# <<< adlc-dev-only\n", "not a marker line"),
    ("x = 1  # adlc-dev-only\n", "not a marker line"),
])
def test_unbalanced_or_misspelt_markers_fail_the_build(text, match):
    with pytest.raises(build.BuildError, match=match):
        build.strip_dev_only("tools/adlc/x.py", text)


def _tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


@pytest.mark.parametrize("rel, text, match", [
    ("README.md", "run tools/adlc/gone_mock.py to test\n", "README.md:1: names tools/adlc/gone_mock.py"),
    ("tools/adlc/a.py", "import gone_mock\n", "loads import gone_mock"),
    ("tools/adlc/a.py", "from gone_mock import X\n", "loads from gone_mock import"),
    ("tools/adlc/a.py", "m = _sibling('gone_mock.py')\n", "loads 'gone_mock.py'"),
    ("tools/adlc/a.py",
     "import importlib.util as u\ns = u.spec_from_file_location('m', HERE + '/gone_mock.py')\n",
     "loads 'gone_mock.py'"),
    ("partials/b.sh", "use() {\n  gone\n}\n", "names gone, defined only in a dev-only block"),
])
def test_closure_fails_on_dangling_reference(tmp_path, rel, text, match):
    """BR-5: a kept file that names, imports or calls what the build removed fails it."""
    root = _tree(tmp_path, {"partials/x.sh": SH_WITH_BLOCK, rel: text})
    with pytest.raises(build.BuildError, match=match):
        build.apply_dev_only(root, ["tools/adlc/gone_mock.py"])


def test_closure_passes_a_kept_stand_in_and_a_docstring_mention(tmp_path):
    """A function the block redefines keeps its kept definition, and prose naming a removed
    file by basename in a docstring is not a load."""
    stand_in = "gone() {\n  return 1\n}\n" + SH_WITH_BLOCK
    root = _tree(tmp_path, {
        "partials/x.sh": stand_in,
        "partials/b.sh": "use() {\n  gone\n}\n",
        "tools/adlc/a.py": '"""The mock (gone_mock.py) is test material."""\nX = 1\n',
    })
    record = build.apply_dev_only(root, ["tools/adlc/gone_mock.py"])
    assert record == {"excluded": ["tools/adlc/gone_mock.py"],
                      "stripped": [{"path": "partials/x.sh", "blocks": [[7, 11]]}]}
    assert "mock.forge" not in (root / "partials" / "x.sh").read_text()


def test_a_python_name_defined_only_in_a_stripped_block_must_not_be_read(tmp_path):
    src = "# >>> adlc-dev-only\nMOCK = 'x'\n# <<< adlc-dev-only\nprint(MOCK)\n"
    root = _tree(tmp_path, {"tools/adlc/a.py": src})
    with pytest.raises(build.BuildError, match="a.py:1: names MOCK"):
        build.apply_dev_only(root, [])
    # Another kept module that imports it fails the build too.
    root = _tree(tmp_path / "two", {"tools/adlc/a.py": src.replace("print(MOCK)\n", ""),
                                    "tools/adlc/b.py": "from a import MOCK\n"})
    with pytest.raises(build.BuildError, match="b.py:1: names MOCK"):
        build.apply_dev_only(root, [])


def _repo(root: Path, files: dict[str, str]) -> Path:
    """A throwaway git repository holding ``files`` in one commit."""
    _tree(root, files)
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t.invalid"]
    subprocess.run(git[:3] + ["init", "-q"], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-qm", "x"], check=True)
    return root


#: The hook's config scaffold as it is on ``main``: the build rewrites its delegation comment.
HOOK_WITH_SCAFFOLD = ("#!/bin/sh\nadlc_ss_scaffold='# ADLC toolkit config.\n"
                      + build.SCAFFOLD_OLD + "delegate:\n  enabled: false'\n")

MINIMAL = {
    ".claude-plugin/plugin.json": '{"name": "adlc"}\n',
    "partials/x.sh": SH_WITH_BLOCK,
    "scripts/session-start.sh": HOOK_WITH_SCAFFOLD,
    "tools/adlc/forge_mock.py": "X = 1\n",
}


@pytest.mark.parametrize("planted, match", [
    ({"README.md": "see tools/adlc/forge_mock.py\n"}, "names tools/adlc/forge_mock.py"),
    ({"partials/y.sh": "# >>> adlc-dev-only\necho x\n"}, "never closes"),
    ({"partials/y.sh": "y() {\n  gone\n}\n"}, "names gone"),
    # REQ-752: a reference to a delegate-only file, by path or by import, fails it too.
    ({"README.md": "see tools/delegate/_common.py\n"}, "names tools/delegate/_common.py"),
    ({"partials/y.sh": '"$DIR"/tools/delegate/adlc-read --paths x\n'},
     "names tools/delegate/adlc-read"),
    ({"tools/delegate/cross_family.py": "import _common\n"}, "loads import _common"),
    ({"tools/delegate/_common.py": "X = 1\n", "tools/adlc/a.py": "from _common import X\n"},
     "loads from _common import"),
])
def test_a_build_fails_on_a_planted_dangling_reference_or_bad_marker(tmp_path, planted, match):
    """What `build.py --check` runs, on a repository holding the planted file."""
    repo = _repo(tmp_path / "repo", {**MINIMAL, **planted})
    with pytest.raises(build.BuildError, match=match):
        build.build(tmp_path / "out", "HEAD", repo)


def test_a_build_of_the_minimal_repository_passes_and_a_stale_dev_only_entry_fails(
        tmp_path, monkeypatch):
    repo = _repo(tmp_path / "repo", MINIMAL)
    summary = build.build(tmp_path / "out", "HEAD", repo)
    assert summary["devOnly"]["excluded"] == ["tools/adlc/forge_mock.py"]
    assert not (tmp_path / "out" / "tools" / "adlc" / "forge_mock.py").exists()
    monkeypatch.setattr(build, "DEV_ONLY_FILES", build.DEV_ONLY_FILES + ("tools/adlc/gone.py",))
    with pytest.raises(build.BuildError, match="does not have: tools/adlc/gone.py"):
        build.build(tmp_path / "out2", "HEAD", repo)


def test_check_tree_refuses_a_stripped_file_that_no_longer_parses(tmp_path):
    root = _tree(tmp_path, {
        ".claude-plugin/plugin.json": "{}",
        "partials/x.sh": "if true; then\n  echo a\n",
        "tools/adlc/a.py": "def f(:\n",
    })
    with pytest.raises(build.BuildError) as err:
        build.check_tree(root, ["partials/x.sh", "tools/adlc/a.py"])
    assert "partials/x.sh: `sh -n` fails" in str(err.value)
    assert "tools/adlc/a.py: does not parse" in str(err.value)
    build.check_tree(root)  # unstripped files are not parsed


# ----------------------------------------------------------------- the real tree

def test_head_builds_within_the_directory_limits(tmp_path):
    summary = build.build(tmp_path / "plugin", "HEAD", REPO_ROOT)
    assert summary["files"] <= build.FILE_COUNT_LIMIT
    out = tmp_path / "plugin"
    assert (out / ".claude-plugin" / "plugin.json").is_file()
    assert not (out / ".adlc").exists()
    assert not any(p.name == "tests" for p in out.rglob("*") if p.is_dir())
    # The startup hook must name no parent directory (the directory refuses it).
    assert ".." not in (out / "scripts" / "session-start.sh").read_text()


def test_real_tree_closure_passes(tmp_path):
    """BR-5, AC-2: the real tree builds without the mock forge, and nothing kept refers to it.
    Main keeps the mock (no test pinning `mock.forge` changes); only the build loses it."""
    summary = build.build(tmp_path / "plugin", "HEAD", REPO_ROOT)
    out = tmp_path / "plugin"
    assert summary["devOnly"]["excluded"] == list(build.DEV_ONLY_FILES)
    assert {e["path"] for e in summary["devOnly"]["stripped"]} >= {
        "partials/forge.sh", "partials/forge.md", "tools/adlc/fence_census.py"}
    for rel in build.DEV_ONLY_FILES:
        assert not (out / rel).exists()
        assert (REPO_ROOT / rel).is_file()
    forge = (out / "partials" / "forge.sh").read_text()
    assert "mock.forge" not in forge and "_adlc_forge_mock_py" not in forge
    assert "mock.forge" in (REPO_ROOT / "partials" / "forge.sh").read_text()
    # The stand-in the build keeps refuses the mock instead of reaching the real forge.
    proc = subprocess.run(
        ["sh", "-c", '. "$1"; ADLC_FORGE_MOCK=1 adlc_forge_pr_view 1 --fields state', "sh",
         str(out / "partials" / "forge.sh")], capture_output=True, text=True)
    assert proc.returncode != 0
    assert "error_class=feature-unsupported" in proc.stdout + proc.stderr


# ----------------------------------------------------------------- delegation (REQ-752)

#: Pinned here, apart from ``build.DELEGATE_ONLY_FILES``, so dropping a name from
#: the build's list fails a test instead of shipping the file (REQ-752 ADR-1).
DELEGATE_ONLY = (
    "adlc-read",
    "adlc-write",
    "_common.py",
    "extract-chat",
    "README.md",
    "install.sh",
    "requirements.txt",
    "claude-md-routing.txt",
    "claude-md-routing.txt.sha256",
    "delegate-launchctl-setenv.sh.in",
    "com.adlc-toolkit.delegate-setenv.plist.in",
)

#: The tools/delegate/ files skills run whether or not delegation is on: telemetry,
#: run outcomes, the cross-family skip record, the arbiter, /innovate's helpers and
#: the machine-config loader tools/adlc imports (REQ-752 ADR-1, BR-3).
SHIPS_CLASS = (
    "skill-flag.sh",
    "emit-telemetry.sh",
    "check-delegation.sh",
    "check-run-outcomes.sh",
    "emit-run-outcome.sh",
    "run_outcome.py",
    "cross_family.py",
    "model_family.py",
    "arbiter.py",
    "spec_attack.py",
    "innovate.py",
    "innovate_gate.py",
    "_machine_config.py",
)


@pytest.fixture(scope="module")
def built_head(tmp_path_factory):
    out = tmp_path_factory.mktemp("delegate") / "plugin"
    build.build(out, "HEAD", REPO_ROOT)
    return out


def test_delegate_only_list_is_the_pinned_one():
    assert tuple(build.DELEGATE_ONLY_FILES) == DELEGATE_ONLY


def test_delegate_only_files_excluded(built_head):
    for name in DELEGATE_ONLY:
        rel = f"tools/delegate/{name}"
        assert build.excluded(rel), rel
        assert not (built_head / rel).exists(), f"{rel} is in the directory build"
    # No endpoint client survives under another name either.
    assert not list(built_head.rglob("_common.py"))
    assert not list(built_head.rglob("adlc-read")) and not list(built_head.rglob("adlc-write"))


def test_ships_class_kept(built_head):
    for name in SHIPS_CLASS:
        rel = f"tools/delegate/{name}"
        assert not build.excluded(rel), rel
        assert (built_head / rel).is_file(), f"{rel} is missing from the directory build"


def test_delegate_files_are_all_classified():
    # A new file in tools/delegate/ must be put in one class or the other: ships
    # (and is held to the scan guard) or delegate-only (and is excluded).
    tracked = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "tools/delegate"],
                             check=True, capture_output=True, text=True).stdout.split()
    top = {p.split("/", 2)[2] for p in tracked if p.count("/") == 2}
    assert not set(DELEGATE_ONLY) & set(SHIPS_CLASS)
    assert top == set(DELEGATE_ONLY) | set(SHIPS_CLASS)


@pytest.mark.parametrize("rel", [
    "README.md",
    "partials/README.md",
    "tools/delegate/README.md.orig",
    "tools/delegate/sub/_common.py",
    "tools/delegate/adlc-reader",
    "xtools/delegate/_common.py",
])
def test_delegate_exclusions_are_anchored(rel):
    assert not build.excluded(rel)


def test_cli_requires_exactly_one_mode():
    script = REPO_ROOT / "tools" / "plugin-dist" / "build.py"
    r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert r.returncode == 2


# ----------------------------------------------------------------- closure over delegate files

ALLOWED = {rel: names for rel, (names, _why) in build.DELEGATE_CLOSURE_ALLOWED.items()}


@pytest.mark.parametrize("rel, text, match", [
    ("tools/delegate/cross_family.py", "import _common\n", "loads import _common"),
    # An allowance covers naming a file, never importing the endpoint client.
    ("tools/adlc/checks.py", "import _common\n", "loads import _common"),
    ("tools/adlc/exec_safety.py", "from _common import parse\n", "loads from _common import"),
    ("tools/delegate/arbiter.py", "p = HERE / '_common.py'\n", "loads '_common.py'"),
    ("partials/b.sh", "tools/delegate/adlc-write --spec x\n", "names tools/delegate/adlc-write"),
    # An allowed file may name only what it is allowed to name.
    ("README.md", "see tools/delegate/README.md\n", "names tools/delegate/README.md"),
])
def test_delegate_closure_fails_on_a_reference(tmp_path, rel, text, match):
    """TASK-457 AC-2: a kept file that imports ``_common`` or names a delegate-only file fails
    the build, allowance or not, unless the allowance names that file."""
    root = _tree(tmp_path, {rel: text})
    with pytest.raises(build.BuildError, match=match):
        build.apply_dev_only(root, [], build.DELEGATE_ONLY_PATHS, ALLOWED)


def test_delegate_closure_passes_an_allowed_reference(tmp_path):
    root = _tree(tmp_path, {
        "README.md": "or run tools/delegate/install.sh directly\n",
        "tools/adlc/checks.py": "F = ('adlc-read', '_common.py')\nP = 'tools/delegate/requirements.txt'\n",
    })
    build.apply_dev_only(root, [], build.DELEGATE_ONLY_PATHS, ALLOWED)


def test_every_allowance_has_a_reason_and_is_used(built_head):
    """No allowance outlives the reference it allows: each allowed file is in the build and
    still names each file it is allowed to name."""
    for rel, (names, why) in build.DELEGATE_CLOSURE_ALLOWED.items():
        assert why.strip(), rel
        text = (built_head / rel).read_text(encoding="utf-8")
        for name in names:
            assert name in build.DELEGATE_ONLY_PATHS, (rel, name)
            assert name in text or name.rsplit("/", 1)[1] in text, (rel, name)


def test_real_tree_delegate_closure_passes(built_head):
    """TASK-457 AC-2, BR-6: the real tree builds with the closure held over the delegate-only
    files, and the build records what it held."""
    texts = {p.relative_to(built_head).as_posix(): p.read_text(encoding="utf-8")
             for p in built_head.rglob("*") if p.is_file() and p.suffix != ".png"}
    assert build.closure_problems(texts, list(build.DELEGATE_ONLY_PATHS), {}, ALLOWED) == []
    # Without the allowances the same tree fails: the check is live on the real tree.
    assert build.closure_problems(texts, list(build.DELEGATE_ONLY_PATHS), {})


def test_a_build_fails_when_a_delegate_only_file_ships(tmp_path, monkeypatch):
    """BR-6: a delegate-only file that escapes EXCLUDE fails the build by name."""
    repo = _repo(tmp_path / "repo", {**MINIMAL, "tools/delegate/adlc-read": "#!/bin/sh\n"})
    entry = build._EXCLUDE_RE[build.EXCLUDE.index(r"^tools/delegate/adlc\-read$")]
    monkeypatch.setattr(build, "_EXCLUDE_RE", [r for r in build._EXCLUDE_RE if r is not entry])
    with pytest.raises(build.BuildError, match="holds delegate-only files: tools/delegate/adlc-read"):
        build.build(tmp_path / "out", "HEAD", repo)


# ----------------------------------------------------------------- the config scaffold (REQ-752)

def test_built_scaffold_has_no_key_instructions(built_head, tmp_path):
    """BR-4, BR-7: the built hook says delegation is not part of this install, tells the user
    nothing about a key, and still writes ``delegate: enabled: false``; adlc doctor reads the
    config it writes as the unedited scaffold."""
    hook = built_head / build.SCAFFOLD_HOOK
    text = hook.read_text(encoding="utf-8")
    assert build.SCAFFOLD_NEW in text and build.SCAFFOLD_OLD not in text
    assert "delegation is not part of this install" in build.SCAFFOLD_NEW
    for gone in ("API key", "api key", "--with-delegation", "provider you choose"):
        assert gone not in build.SCAFFOLD_NEW, gone
    assert "'" not in build.SCAFFOLD_NEW and ".." not in build.SCAFFOLD_NEW
    assert build.SCAFFOLD_NEW + "delegate:\n  enabled: false'\n" in text
    # main keeps its text, byte for byte (test_config_scaffold_parity.py pins it to install.sh).
    assert build.SCAFFOLD_OLD in (REPO_ROOT / build.SCAFFOLD_HOOK).read_text(encoding="utf-8")
    # Run the built hook as hooks.json does, in an empty HOME.
    home = tmp_path / "home"
    home.mkdir()
    proc = subprocess.run(["sh", str(hook)], stdin=subprocess.DEVNULL, capture_output=True,
                          env={"HOME": str(home), "PATH": "/usr/bin:/bin",
                               "CLAUDE_PLUGIN_ROOT": str(built_head)})
    assert proc.returncode == 0, proc.stderr
    config = home / ".claude" / "adlc" / "config.yml"
    written = config.read_text(encoding="utf-8")
    assert written.endswith("\ndelegate:\n  enabled: false\n")
    assert "delegation is not part of this install" in written and "API key" not in written
    sys.path.insert(0, str(REPO_ROOT / "tools" / "adlc"))
    import checks  # noqa: E402
    assert checks._config_scaffold(str(built_head)) == written.encode("utf-8")
    assert checks._is_untouched_scaffold(str(config), str(built_head))


@pytest.mark.parametrize("hook, count", [
    ("#!/bin/sh\nadlc_ss_scaffold='# edited\ndelegate:\n  enabled: false'\n", 0),
    (HOOK_WITH_SCAFFOLD + "# " + build.SCAFFOLD_OLD, 2),
])
def test_a_changed_scaffold_on_main_fails_the_build(tmp_path, hook, count):
    """ADR-3: the transform runs only on exactly one match, so an edit to the scaffold on main
    fails the build instead of shipping the old text."""
    repo = _repo(tmp_path / "repo", {**MINIMAL, "scripts/session-start.sh": hook})
    with pytest.raises(build.BuildError, match=f"occurs {count} times, not once"):
        build.build(tmp_path / "out", "HEAD", repo)


def test_a_missing_hook_fails_the_build(tmp_path):
    files = {k: v for k, v in MINIMAL.items() if k != "scripts/session-start.sh"}
    repo = _repo(tmp_path / "repo", files)
    with pytest.raises(build.BuildError, match="occurs 0 times"):
        build.build(tmp_path / "out", "HEAD", repo)

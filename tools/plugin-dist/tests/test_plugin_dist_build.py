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


def test_cli_requires_exactly_one_mode():
    script = REPO_ROOT / "tools" / "plugin-dist" / "build.py"
    r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert r.returncode == 2

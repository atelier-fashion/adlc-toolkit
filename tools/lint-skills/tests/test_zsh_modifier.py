"""`zsh-modifier` (BUG-315, LESSON-436): an unbraced `$name:` followed by a letter
in a shell fence.

zsh, the shell the Bash tool runs on macOS, reads `$ib:r` as a modifier on the
expansion, not as a literal colon. REQ-719's lane-check and Phase 7 fences spelled
the fetch refspec `"+refs/heads/$ib:refs/remotes/origin/$ib"`, which zsh expanded to
`+refs/heads/mainefs/remotes/origin/main`: the fetch failed, Phase 7 printed
`pr_diff=error` and the lite lane check could only end in `check-error`. sh and bash
read the text literally, so no test under either saw it. The check runs on every
shell fence, `bash` included, and on `partials/*.sh` whole file.
"""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
CHECK_PY = REPO_ROOT / "tools" / "lint-skills" / "check.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

#: The REQ-719 spelling BUG-315 fixed, and the braced spelling that replaced it.
UNBRACED = '"+refs/heads/$ib:refs/remotes/origin/$ib" "+refs/heads/$br:refs/remotes/origin/$br"'
BRACED = '"+refs/heads/${ib}:refs/remotes/origin/${ib}" "+refs/heads/${br}:refs/remotes/origin/${br}"'
#: The three fences BUG-315 braced.
FIXED_FILES = ("partials/lane-check.md", "proceed/phases-lite.md", "proceed/phases-6-8-ship.md")


def _load():
    spec = importlib.util.spec_from_file_location("_lint_check_zsh", CHECK_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = _load()


def _run(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CHECK_PY), "--root", str(root)],
                          capture_output=True, text=True, check=False)


def _zsh_lines(stdout: str) -> list[str]:
    return [ln for ln in stdout.splitlines() if " zsh-modifier:" in ln]


def _line_of(name: str, needle: str) -> int:
    lines = (FIXTURES / name).read_text().splitlines()
    return next(i + 1 for i, ln in enumerate(lines) if needle in ln)


def _stage_skill(tmp_path: Path, fixture: str) -> Path:
    sub = tmp_path / fixture.removesuffix(".md")
    sub.mkdir()
    shutil.copyfile(FIXTURES / fixture, sub / "SKILL.md")
    return tmp_path


def test_unbraced_colon_letter_is_flagged_in_every_shell_fence(tmp_path):
    result = _run(_stage_skill(tmp_path, "zsh-modifier.md"))
    found = _zsh_lines(result.stdout)
    expected = {
        _line_of("zsh-modifier.md", "FLAG-SH"): 1,      # $ib:r
        _line_of("zsh-modifier.md", "FLAG-BASH"): 1,    # $br:t
        _line_of("zsh-modifier.md", "FLAG-SHELL"): 1,   # $host:t
    }
    for lineno, count in expected.items():
        at = [ln for ln in found if f"zsh-modifier/SKILL.md:{lineno}: zsh-modifier:" in ln]
        assert len(at) == count, (lineno, found)
    assert len(found) == sum(expected.values()), found
    assert "spell it '${ib}:r'" in result.stdout
    assert result.returncode != 0


def test_benign_twin_braced_and_quoted_spellings_pass(tmp_path):
    result = _run(_stage_skill(tmp_path, "zsh-modifier-braced.md"))
    assert _zsh_lines(result.stdout) == [], result.stdout
    assert result.returncode == 0, result.stdout + result.stderr


def test_agents_phase_docs_and_partial_scripts_are_walked(tmp_path):
    _stage_skill(tmp_path, "zsh-modifier-braced.md")
    (tmp_path / "agents").mkdir()
    shutil.copyfile(FIXTURES / "zsh-modifier.md", tmp_path / "agents" / "zsh.md")
    (tmp_path / "partials").mkdir()
    shutil.copyfile(FIXTURES / "zsh-modifier.md", tmp_path / "partials" / "zsh-doc.md")
    (tmp_path / "partials" / "zsh-part.sh").write_text(
        "# a comment naming $ib:refs is not run\n"
        'git fetch origin "+refs/heads/$ib:refs/remotes/origin/$ib"\n'
        'git fetch origin "+refs/heads/${ib}:refs/remotes/origin/${ib}"\n')
    found = _zsh_lines(_run(tmp_path).stdout)
    assert sum("agents/zsh.md:" in ln for ln in found) == 3, found
    assert sum("partials/zsh-doc.md:" in ln for ln in found) == 3, found
    assert [ln for ln in found if "partials/zsh-part.sh:" in ln] \
        and all("partials/zsh-part.sh:2:" in ln for ln in found if "zsh-part.sh" in ln), found


def test_bug_315_refspec_is_flagged_unbraced_and_clean_braced():
    """BUG-315: the REQ-719 fetch line is a finding; the braced line is not."""
    bad = check.check_zsh_modifier(f"```sh\ngit -C \"$wt\" fetch origin {UNBRACED}\n```\n", "x.md")
    assert [f.message.split("'")[1] for f in bad] == ["$ib:r", "$br:r"]
    assert check.check_zsh_modifier(f"```sh\ngit -C \"$wt\" fetch origin {BRACED}\n```\n", "x.md") == []


@pytest.mark.parametrize("rel", FIXED_FILES)
def test_bug_315_fixed_fences_fetch_braced(rel):
    text = (REPO_ROOT / rel).read_text()
    assert BRACED in text, rel
    assert UNBRACED not in text, rel
    assert check.check_zsh_modifier(text, rel) == []


@pytest.mark.skipif(shutil.which("zsh") is None, reason="zsh is not installed")
def test_zsh_mangles_the_unbraced_refspec_and_not_the_braced_one():
    """The premise, measured: zsh expands the two spellings differently."""
    script = f"ib=main; br=main; print -r -- {UNBRACED}; print -r -- {BRACED}"
    out = subprocess.run(["zsh", "-f", "-c", script], capture_output=True, text=True,
                         check=True).stdout.splitlines()
    assert out[0] == "+refs/heads/mainefs/remotes/origin/main +refs/heads/mainefs/remotes/origin/main"
    assert out[1] == "+refs/heads/main:refs/remotes/origin/main +refs/heads/main:refs/remotes/origin/main"

"""REQ-739 AC-4: `/init` checks every `--harness` name before it writes anything.

Steps 3 to 7 write `.adlc/` and Step 8 renders one harness at a time, so a check inside
Step 8 would let `--harness claude,cursor` write files before `cursor` is refused. Step 1's
fence runs `adlc harness check-name` on the whole list and stops `/init` on a refusal
(ADR-3); Step 8 then renders.

Each case reads the fences from `init/SKILL.md` exactly as the skill carries them, puts the
list in for each placeholder, and runs Step 1's then (when it passes) Step 8's in a
throwaway git project with HOME and ADLC_HOME under ``tmp_path``. "Nothing written" is a comparison of the project and the
home before and after. A fence is run by whatever shell the harness uses, so every case
runs under each POSIX shell this machine has.
"""

import hashlib
import json
import os
import shlex
import subprocess

import pytest

import harness

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
SKILL = os.path.join(TOOLKIT, "init", "SKILL.md")
GOLDEN = os.path.join(TOOLKIT, "harness", "claude", "rendered", "settings.json")
SYSTEM_PATH = "/usr/bin:/bin"
RETIRED_NAME = "cursor"

#: The shells a fence may meet: macOS and Debian `/bin/sh`, bash, zsh (the Bash tool on a
#: zsh login) and dash, each where this machine has it, and each binary once.
SHELLS = []
for _shell in ("/bin/sh", "/bin/bash", "/bin/zsh", "/bin/dash", "/usr/bin/dash"):
    if os.path.exists(_shell) and os.path.realpath(_shell) not in map(os.path.realpath, SHELLS):
        SHELLS.append(_shell)


def fence(start, end):
    """The first ``bash`` fence between two step headings, dedented as the shell gets it."""
    text = open(SKILL, encoding="utf-8").read()
    section = text[text.index(start):text.index(end)]
    open_at = section.index("```bash\n")
    indent = section[section.rindex("\n", 0, open_at) + 1:open_at]
    body = section[open_at + 8:]
    body = body[:body.index(indent + "```")]
    return "".join(line[len(indent):] if line.startswith(indent) else line
                   for line in body.splitlines(True))


def step1_fence():
    return fence("### Step 1:", "### Step 2:")


def step8_fence():
    """The first ``bash`` fence of Step 8, as the existing Step 8 tests read it."""
    return fence("### Step 8:", "### Step 9:")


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


@pytest.fixture
def project(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    proj = tmp_path / "proj"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    return home, proj


#: A UTF-8 locale, where macOS bash 3.2 matches a `case` glob's `[a-z]` by collation, so
#: it takes `C` as well as `c`; the tests otherwise run in the C locale.
UTF8 = {"LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8"}


def run_fence(body, home, proj, harnesses, shell, extra_env=None):
    """One fence with ``harnesses`` as its one single-quoted literal."""
    body = body.replace("'<harnesses>'", shlex.quote(harnesses))
    env = {"HOME": str(home), "ADLC_HOME": str(home / ".claude"), "PATH": SYSTEM_PATH,
           "CLAUDE_PLUGIN_ROOT": TOOLKIT, "PYTHONDONTWRITEBYTECODE": "1"}
    env.update(extra_env or {})
    return subprocess.run([shell, "-c", body], cwd=str(proj), env=env, capture_output=True,
                          text=True, timeout=120)


def run_step8(home, proj, harnesses, shell, extra_env=None):
    """`/init` as far as the harness layer: Step 1's check, then Step 8 only when it passes.
    A refused check returns Step 1's process, as `/init` stops there."""
    check = run_fence(step1_fence(), home, proj, harnesses, shell, extra_env)
    if check.returncode != 0:
        return check
    render = run_fence(step8_fence(), home, proj, harnesses, shell, extra_env)
    return subprocess.CompletedProcess(render.args, render.returncode,
                                       check.stdout + render.stdout,
                                       check.stderr + render.stderr)


def assert_refused_with_nothing_written(home, proj, harnesses, shell, extra_env=None):
    before = (snapshot(proj), snapshot(home))
    proc = run_step8(home, proj, harnesses, shell, extra_env)
    assert proc.returncode != 0, (proc.stdout, proc.stderr)
    assert (snapshot(proj), snapshot(home)) == before, proc.stdout
    assert "Stopped before writing anything" in proc.stdout
    assert "written" not in proc.stdout
    return proc


# --------------------------------------------------------------------------- AC-4
@pytest.mark.parametrize("shell", SHELLS)
def test_init_fence_writes_nothing(project, shell):
    """AC-4: `claude,cursor` stops before the `claude` render, with the retirement text and
    no file written; the benign path, `claude` alone, then renders the project layer."""
    home, proj = project
    proc = assert_refused_with_nothing_written(home, proj, "claude,cursor", shell)
    assert harness.retired_message(RETIRED_NAME) in proc.stderr
    assert not (proj / ".claude").exists() and not (proj / "AGENTS.md").exists()

    ok = run_step8(home, proj, "claude", shell)
    assert ok.returncode == 0, ok.stderr
    settings = proj / ".claude" / "settings.json"
    assert settings.read_text(encoding="utf-8") == open(GOLDEN, encoding="utf-8").read()
    assert json.loads(settings.read_text(encoding="utf-8"))["hooks"]
    assert (proj / "AGENTS.md").is_file()
    assert "Stopped before writing anything" not in ok.stdout
    assert harness.retired_message(RETIRED_NAME) not in ok.stderr


@pytest.mark.parametrize("shell", SHELLS)
def test_a_retired_name_first_is_refused_too(project, shell):
    home, proj = project
    proc = assert_refused_with_nothing_written(home, proj, "cursor,claude", shell)
    assert harness.retired_message(RETIRED_NAME) in proc.stderr


@pytest.mark.parametrize("shell", SHELLS)
def test_an_unknown_name_keeps_its_own_error(project, shell):
    """AC-3 through `/init`: an unknown name stops the fence the same way, with the
    loader's error, never the retirement text."""
    home, proj = project
    proc = assert_refused_with_nothing_written(home, proj, "claude,nosuch", shell)
    assert "unknown harness 'nosuch'" in proc.stderr
    assert harness.retired_message(RETIRED_NAME) not in proc.stderr


@pytest.mark.parametrize("shell", SHELLS)
def test_a_detected_harness_with_no_adapter_is_refused(project, shell):
    """`gemini` is a name `adlc harness detect` knows, but no adapter ships for it, so the
    skill's list cannot take it either."""
    home, proj = project
    assert "gemini" in harness.NAMES
    proc = assert_refused_with_nothing_written(home, proj, "claude,gemini", shell)
    assert "no adapter ships for 'gemini'" in proc.stderr


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("harnesses", ["claude,,Bad", "claude,Cursor", "claude, codex",
                                       "-x,claude"])
def test_a_malformed_name_is_refused_too(project, shell, harnesses):
    """No shell filter picks the names to check: an entry outside ``a-z`` (or one that looks
    like an option) is checked like any other, and stops `/init` with the loader's error."""
    home, proj = project
    proc = assert_refused_with_nothing_written(home, proj, harnesses, shell)
    assert "unknown harness" in proc.stderr


@pytest.mark.parametrize("shell", SHELLS)
def test_a_utf8_locale_cannot_let_a_name_past_the_check(project, shell):
    """The regression the pass-2 arbiter upheld: under a UTF-8 locale macOS bash 3.2's
    `case` glob takes `Cursor` as ``[a-z]*``, while a ``grep -x '[a-z]...'`` filter dropped
    it from the check, so Step 8 rendered `claude` before failing. The check now sees the
    list whole, in every locale and shell."""
    home, proj = project
    proc = assert_refused_with_nothing_written(home, proj, "claude,Cursor", shell, UTF8)
    assert "unknown harness 'Cursor'" in proc.stderr
    assert not (proj / ".claude").exists() and not (proj / "AGENTS.md").exists()


@pytest.mark.parametrize("shell", SHELLS)
def test_empty_entries_are_skipped(project, shell):
    """Must not fire: empty entries are not names, so `claude,,` checks and renders
    `claude`, and only Step 8's skip line meets the empty ones."""
    home, proj = project
    proc = run_step8(home, proj, "claude,,", shell, UTF8)
    assert proc.returncode == 0, proc.stderr
    assert "Stopped before writing anything" not in proc.stdout
    assert (proj / ".claude" / "settings.json").is_file()


def test_the_check_comes_before_the_first_write():
    """ADR-3, in the text: Step 1's fence runs `check-name` and stops on its refusal, and it
    comes before Step 3, the first step that writes; Step 8 only renders (LESSON-779: the
    check is held against the calls the fences make)."""
    text = open(SKILL, encoding="utf-8").read()
    check = step1_fence()
    at = check.index('adlc.py" harness check-name')
    assert "exit 2" in check[at:] and "harness render" not in check
    assert text.index('adlc.py" harness check-name') < text.index("### Step 3:")
    assert "check-name" not in step8_fence()
    # One call over the list as given: no shell loop or filter chooses what it sees.
    assert check.count('adlc.py" harness check-name') == 1
    assert 'adlc.py" harness check-name -- "$harnesses" ||' in check
    for word in ("while", "case", "grep", "xargs", "tr "):
        assert word not in check, word
    assert 'adlc.py" harness render --harness "$harness"' in step8_fence()
    assert "--harness gemini" not in text


@pytest.mark.parametrize("shell", SHELLS)
def test_the_first_bad_name_decides(project, shell):
    """An unknown name after a retired one is not reached: the first bad name decides."""
    home, proj = project
    proc = assert_refused_with_nothing_written(home, proj, "claude,cursor,nosuch", shell)
    assert harness.retired_message(RETIRED_NAME) in proc.stderr
    assert "unknown harness" not in proc.stderr

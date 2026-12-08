"""REQ-739 AC-4: `/init` Step 8 checks every `--harness` name before it writes anything.

Step 8 renders one harness at a time, so without a check first `--harness claude,cursor`
would write `.claude/settings.json` before `cursor` is refused. The fence runs
`adlc harness check-name` on every name of the list first and stops on a refusal (ADR-3).

Each case reads the fence from `init/SKILL.md` exactly as the skill carries it, puts the
list in for its placeholder, and runs it in a throwaway git project with HOME and
ADLC_HOME under ``tmp_path``. "Nothing written" is a comparison of the project and the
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


def step8_fence():
    """The first ``bash`` fence of Step 8, as the existing Step 8 tests read it."""
    text = open(SKILL, encoding="utf-8").read()
    section = text[text.index("### Step 8:"):text.index("### Step 9:")]
    body = section[section.index("```bash\n") + 8:]
    return body[:body.index("```")]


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


def run_step8(home, proj, harnesses, shell):
    """Step 8's fence with ``harnesses`` as its one single-quoted literal."""
    fence = step8_fence().replace("'<harnesses>'", shlex.quote(harnesses))
    env = {"HOME": str(home), "ADLC_HOME": str(home / ".claude"), "PATH": SYSTEM_PATH,
           "CLAUDE_PLUGIN_ROOT": TOOLKIT, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([shell, "-c", fence], cwd=str(proj), env=env, capture_output=True,
                          text=True, timeout=120)


def assert_refused_with_nothing_written(home, proj, harnesses, shell):
    before = (snapshot(proj), snapshot(home))
    proc = run_step8(home, proj, harnesses, shell)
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
def test_names_the_loop_skips_are_not_checked(project, shell):
    """The check splits and filters the list as the render loop does: an empty entry or
    one with a character outside ``a-z`` is still skipped with its line, never refused."""
    home, proj = project
    proc = run_step8(home, proj, "claude,,Bad", shell)
    assert proc.returncode == 0, proc.stderr
    assert "Skipping 'Bad': not a harness name." in proc.stdout
    assert "Stopped before writing anything" not in proc.stdout
    assert (proj / ".claude" / "settings.json").is_file()


def test_the_check_comes_before_the_first_render():
    """ADR-3, in the text: the fence names `check-name` before `harness render`, and stops
    on its refusal (LESSON-779: the check is held against the calls the fence makes)."""
    fence = step8_fence()
    check = fence.index('adlc.py" harness check-name "$harness"')
    assert check < fence.index('adlc.py" harness render --harness "$harness"')
    assert "|| exit 2" in fence[check:]
    assert "--harness gemini" not in open(SKILL, encoding="utf-8").read()

"""REQ-746 TASK-401: ``task_lint.py tier-check`` — spelling variants of Shared Contracts
values in the lines the branch added.

Each fixture is a real git repository under ``tmp_path`` whose ``origin/main`` is a local
ref (``git update-ref``), so nothing reaches the network (LESSON-782).
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import task_lint as tl  # noqa: E402

TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
ENGINE = os.path.join(TOOLKIT, "tools", "adlc", "task_lint.py")
SPEC_REL = ".adlc/specs/REQ-901-fixture/requirement.md"

ARCH = """# arch

## Shared Contracts

| name | kind | values | producers | consumers |
|------|------|--------|-----------|-----------|
| `severity-scale` | enum | `Critical`, `Major`, `Minor` | TASK-001 | TASK-002 |
| `blocked-token` | token | `blocked-reason` | TASK-001 | TASK-002 |
"""

TASK = """---
id: {tid}
title: "t"
status: draft
parent: REQ-901
created: 2026-12-16
updated: 2026-12-16
dependencies: []
contracts: [severity-scale]
---

## Files to Create/Modify

- `src/{f}` — change
"""


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                          text=True).stdout


def write(root, rel, text):
    path = os.path.join(str(root), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def repo(tmp_path, arch=ARCH):
    root = tmp_path / "repo"
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.invalid")
    git(root, "config", "user.name", "t")
    write(root, SPEC_REL, "---\nid: REQ-901\n---\n")
    if arch is not None:
        write(root, ".adlc/specs/REQ-901-fixture/architecture.md", arch)
    write(root, ".adlc/specs/REQ-901-fixture/tasks/TASK-001-a.md", TASK.format(tid="TASK-001", f="producer.py"))
    write(root, ".adlc/specs/REQ-901-fixture/tasks/TASK-002-b.md", TASK.format(tid="TASK-002", f="consumer.py"))
    write(root, "src/base.py", 'LEVEL = "major"  # on the base: not this branch\'s line\n')
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(root, "checkout", "-q", "-b", "feat/REQ-901-x")
    return root


def commit(root, files):
    for rel, text in files.items():
        write(root, rel, text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "tier")


def run(root, branch="main"):
    proc = subprocess.run([sys.executable, "-E", ENGINE, "tier-check", "--root", str(root),
                           "--spec", os.path.join(str(root), SPEC_REL),
                           "--integration-branch", branch], capture_output=True, text=True)
    return proc.returncode, proc.stdout.splitlines()


def test_case_variant_blocks(tmp_path):
    """AC-5: `"major"` where the contract says `"Major"` fails the tier check."""
    root = repo(tmp_path)
    commit(root, {"src/consumer.py": 'def grade():\n    return "major"\n'})
    rc, out = run(root)
    assert rc == 1, out
    assert out[0] == "tier-check: blocked (1 variants)"
    assert out[1] == 'VARIANT src/consumer.py:2 "major" is a variant of severity-scale value "Major"'
    # Fixing it on a later commit clears it: the scan reads the branch's net added lines.
    commit(root, {"src/consumer.py": 'def grade():\n    return "Major"\n'})
    rc, out = run(root)
    assert rc == 0 and out[0].startswith("tier-check: pass ("), out


def test_separator_and_plural_variants_block(tmp_path):
    root = repo(tmp_path)
    commit(root, {"src/producer.py": "KEY = 'blocked_reason'\nALL = `Majors`\n"})
    rc, out = run(root)
    assert rc == 1, out
    assert 'VARIANT src/producer.py:1 "blocked_reason" is a variant of blocked-token value "blocked-reason"' in out
    assert 'VARIANT src/producer.py:2 "Majors" is a variant of severity-scale value "Major"' in out


def test_exact_value_of_another_contract_passes(tmp_path):
    """AC-7: a literal that is exactly a listed value of any contract never blocks."""
    arch = ARCH + "| `adversary-severity` | enum | `major`, `minor` | TASK-001 | TASK-002 |\n"
    root = repo(tmp_path, arch=arch)
    commit(root, {"src/consumer.py": 'a = "major"\nb = "Major"\nc = "minor"\n'})
    rc, out = run(root)
    assert rc == 0, out
    assert out == ["tier-check: pass (3 literals in 1 files)"]


def test_spec_dir_lines_are_skipped(tmp_path):
    """AC-7: the REQ's own spec files quote the wrong spellings as documentation."""
    root = repo(tmp_path)
    commit(root, {".adlc/specs/REQ-901-fixture/notes.md": 'Never write `major` or "blocked_reason".\n'})
    rc, out = run(root)
    assert rc == 0 and out == ["tier-check: pass (0 literals in 0 files)"], out


def test_near_miss_is_advisory(tmp_path):
    root = repo(tmp_path, arch=ARCH.replace("`blocked-reason`", "`blocked-reason`, `Critical-path`"))
    commit(root, {"src/producer.py": 'x = "blocked-raeson"\n', "src/other.py": 'y = "blocked-raeson"\n'})
    rc, out = run(root)
    assert rc == 0, out
    assert out[1:] == ['ADVISORY src/producer.py:1 "blocked-raeson" is near blocked-token value "blocked-reason"']


def test_no_section_or_none_passes(tmp_path):
    root = repo(tmp_path, arch=None)
    commit(root, {"src/consumer.py": 'x = "major"\n'})
    assert run(root)[0] == 0
    root2 = repo(tmp_path / "none", arch="## Shared Contracts\n\n%s\n" % tl.CONTRACTS_NONE)
    commit(root2, {"src/consumer.py": 'x = "major"\n'})
    assert run(root2)[0] == 0


def test_errors_exit_2(tmp_path):
    root = repo(tmp_path)
    rc, out = run(root, branch="nope")
    assert rc == 2 and out[0].startswith("tier-check: error — git merge-base failed"), out
    root2 = repo(tmp_path / "bad", arch=ARCH + "| `Bad` | colour | x | TASK-001 | TASK-002 |\n")
    rc, out = run(root2)
    assert rc == 2 and "Shared Contracts does not parse" in out[0], out
    proc = subprocess.run([sys.executable, "-E", ENGINE, "tier-check", "--root", str(root)],
                          capture_output=True, text=True)
    assert proc.returncode == 2 and proc.stdout.startswith("tier-check: error — usage:")


def test_helpers():
    assert tl.literals("""a "x" b 'y' `z` "unterminated""") == ["x", "y", "z"]
    assert tl.literals("it's fine") == []
    assert tl.norm("Blocked_Reasons") == tl.norm("blocked-reason") == "blockedreason"
    assert tl.distance("kitten", "sitting") == 3


def test_header_like_added_line_does_not_hide_the_rest(tmp_path):
    """An added line whose text begins `++ ` prints as `+++ …` in the diff. It is content: the
    lines after it in the same file are still scanned (a header misread let a variant pass)."""
    root = repo(tmp_path)
    commit(root, {"src/consumer.py": "x = 1\n++ counter\n-- note\ny = \"major\"\n"})
    rc, out = run(root)
    assert rc == 1, out
    assert 'VARIANT src/consumer.py:4 "major" is a variant of severity-scale value "Major"' in out


def test_only_added_lines_are_read(tmp_path):
    """A removed line, and an unchanged one beside a change, are never scanned."""
    root = repo(tmp_path)
    commit(root, {"src/consumer.py": 'a = "Major"\nb = "minor"\nc = 3\n'})
    commit(root, {"src/consumer.py": 'a = "Major"\nc = 4\n'})
    rc, out = run(root)
    assert rc == 0, out


def test_quoted_and_spaced_paths_are_read(tmp_path):
    """Git C-quotes a path holding a quote or a byte outside ASCII and tabs one holding a
    space; each is scanned under its real path, and a quoted path under the spec directory is
    still skipped."""
    root = repo(tmp_path)
    commit(root, {"src/sp ace.py": 'a = "major"\n', 'src/q"uote.py': 'b = "major"\n',
                  "src/ünï.py": 'c = "major"\n',
                  '.adlc/specs/REQ-901-fixture/n"otes.md': 'Never `major`.\n'})
    rc, out = run(root)
    assert rc == 1, out
    for path in ("src/sp ace.py", 'src/q"uote.py', "src/ünï.py"):
        assert 'VARIANT %s:1 "major" is a variant of severity-scale value "Major"' % path in out, out
    assert not [line for line in out if "n\"otes" in line], out


def test_diff_path():
    assert tl._diff_path("b/src/a.py") == "src/a.py"
    assert tl._diff_path("b/sp ace.py\t") == "sp ace.py"
    assert tl._diff_path('"b/q\\"uote.py"') == 'q"uote.py'
    assert tl._diff_path('"b/\\303\\274n.py"') == "ün.py"
    assert tl._diff_path('"b/t\\tab.py"') == "t\tab.py"
    assert tl._diff_path("/dev/null") is None

"""REQ-746 TASK-400: ``task_lint.py lint`` — the mechanical task checks.

Every fixture is a REQ spec directory under ``tmp_path``. Task frontmatter is written the
way ``/architect`` writes it (the toolkit's own ``templates/task-template.md`` for the
comment lines) and is read back through ``lessons.read_frontmatter``, the pipeline's
reader, so a fixture cannot drift from what the pipeline reads (LESSON-963).
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import lessons  # noqa: E402
import task_lint as tl  # noqa: E402

TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
ENGINE = os.path.join(TOOLKIT, "tools", "adlc", "task_lint.py")
REQ = "REQ-901"

SPEC = """---
id: REQ-901
title: "fixture"
status: approved
---

## Business Rules

- [ ] BR-1: The scale has three grades.
- [ ] BR-2: A grade outside the scale is refused.

## Acceptance Criteria

- [ ] One.
- [ ] Two.
"""

ARCH_CONTRACTS = """# arch

## Shared Contracts

| name | kind | values | producers | consumers |
|------|------|--------|-----------|-----------|
| `severity-scale` | enum | `Critical`, `Major`, `Minor` | TASK-001 | TASK-002 |
"""

ARCH_NONE = "# arch\n\n## Shared Contracts\n\n" + tl.CONTRACTS_NONE + "\n"


def task_text(tid, deps=(), contracts=None, repo=None, files=("src/a.py",), rows=(), extra=""):
    front = [
        "---",
        "id: %s" % tid,
        'title: "task %s"' % tid,
        "status: draft",
        "parent: %s" % REQ,
        "created: 2026-12-16",
        "updated: 2026-12-16",
    ]
    if repo is not None:
        front.append("repo: %s" % repo)
    front.append("dependencies: [%s]" % ", ".join(deps))
    if contracts is not None:
        front.append("contracts: [%s]" % ", ".join(contracts))
    front.append(extra.rstrip("\n")) if extra else None
    front.append("---")
    body = ["", "## Description", "", "x", "", "## Files to Create/Modify", ""]
    body += ["- `%s` — change" % f for f in files]
    body += ["", "## Verification", "", "| rule | kind | artifact | benign_path |",
             "|------|------|----------|-------------|"]
    body += ["| %s | test-case | `t.py::c` | %s |" % (r, b) for r, b in rows]
    return "\n".join(front + body) + "\n"


ALL_ROWS = (("BR-1", "no"), ("BR-2", "yes"), ("AC-1", "no"), ("AC-2", "no"))


def make_req(tmp_path, tasks, arch=ARCH_NONE, spec=SPEC, config=None):
    root = tmp_path / "repo"
    spec_dir = root / ".adlc" / "specs" / ("%s-fixture" % REQ)
    (spec_dir / "tasks").mkdir(parents=True)
    (spec_dir / "requirement.md").write_text(spec, encoding="utf-8")
    if arch is not None:
        (spec_dir / "architecture.md").write_text(arch, encoding="utf-8")
    if config is not None:
        (root / ".adlc" / "config.yml").write_text(config, encoding="utf-8")
    for name, text in tasks.items():
        (spec_dir / "tasks" / name).write_text(text, encoding="utf-8")
        fields, _, _ = lessons.read_frontmatter(text)
        assert fields is not None, name  # the fixture is a block the pipeline's reader finds
    return str(spec_dir / "requirement.md")


def run(spec):
    proc = subprocess.run([sys.executable, "-E", ENGINE, "lint", "--spec", spec],
                          capture_output=True, text=True)
    return proc.returncode, proc.stdout.splitlines()


def clean_set():
    return {
        "TASK-001-a.md": task_text("TASK-001", rows=ALL_ROWS[:2]),
        "TASK-002-b.md": task_text("TASK-002", deps=["TASK-001"], rows=ALL_ROWS[2:]),
    }


def test_clean_set_passes(tmp_path):
    rc, out = run(make_req(tmp_path, clean_set()))
    assert rc == 0, out
    assert out[0] == "task-lint: pass (2 tasks, 0 warnings)"
    assert not [l for l in out if l.startswith(("BLOCKER", "WARNING"))]


def test_ac1_four_defects_named(tmp_path):
    config = "repos:\n  web:\n    primary: true\n  api:\n    path: ../api\n"
    tasks = {
        "TASK-001-a.md": task_text("TASK-001", deps=["TASK-002"], repo="web", rows=(("BR-2", "yes"),)),
        "TASK-002-b.md": task_text("TASK-002", deps=["TASK-001", "TASK-099"], repo="api",
                                   rows=(("AC-1", "no"), ("AC-2", "no"))),
        "TASK-003-c.md": task_text("TASK-003"),  # no repo: in cross-repo mode
    }
    rc, out = run(make_req(tmp_path, tasks, config=config))
    assert rc == 1, out
    assert out[0].startswith("task-lint: blocked (")
    text = "\n".join(out)
    assert re.search(r"^BLOCKER TASK-001 cycle: dependency cycle TASK-001 -> TASK-002 -> TASK-001$", text, re.M)
    assert "BLOCKER TASK-002 dependencies: dependency TASK-099 names no task of REQ-901" in text
    assert "BLOCKER TASK-003 repo: no `repo:` in cross-repo mode" in text
    assert "WARNING BR-1 coverage: no task's `## Verification` block cites BR-1" in text
    # Blockers come before warnings, so a reader of the first lines sees what stops it.
    kinds = [l.split()[0] for l in out[1:] if l.startswith(("BLOCKER", "WARNING"))]
    assert kinds == sorted(kinds)


def test_unparseable_lines_block(tmp_path):
    block_list = task_text("TASK-001", rows=ALL_ROWS).replace(
        "dependencies: []", "dependencies:\n  - TASK-002")
    repeated = task_text("TASK-002", rows=ALL_ROWS, extra="status: complete")
    garbage = task_text("TASK-003", rows=ALL_ROWS, extra="this is not a key")
    tasks = {"TASK-001-a.md": block_list, "TASK-002-b.md": repeated, "TASK-003-c.md": garbage}
    rc, out = run(make_req(tmp_path, tasks))
    assert rc == 1, out
    text = "\n".join(out)
    assert re.search(r"^BLOCKER TASK-001-a\.md:8 frontmatter: dependencies must be an inline list", text, re.M)
    assert re.search(r"^BLOCKER TASK-001-a\.md:9 frontmatter: a block-style list item", text, re.M)
    assert re.search(r"^BLOCKER TASK-002-b\.md:\d+ frontmatter: key status repeated \(first at line 4\)", text, re.M)
    assert re.search(r"^BLOCKER TASK-003-c\.md:\d+ frontmatter: not a `key: value` line: this is not a key", text, re.M)


def test_template_comment_lines_do_not_block(tmp_path):
    """The toolkit template's own frontmatter comments (`# repo: …` and the indented
    continuation comments) are YAML comments, never an unparseable line."""
    with open(os.path.join(TOOLKIT, "templates", "task-template.md"), encoding="utf-8") as fh:
        template = fh.read()
    _, block, _ = lessons.read_frontmatter(template)
    comments = [l for l in block[1:-1] if l.strip().startswith("#")]
    assert comments, "the template has frontmatter comment lines to carry over"
    tasks = {"TASK-001-a.md": task_text("TASK-001", rows=ALL_ROWS, extra="\n".join(comments))}
    rc, out = run(make_req(tmp_path, tasks))
    assert rc == 0, out


def test_legacy_set_warns_only(tmp_path):
    rc, out = run(make_req(tmp_path, clean_set(), arch="# arch\n\nNo contracts here.\n"))
    assert rc == 0, out
    assert "WARNING architecture.md contracts: no `## Shared Contracts` section" in out
    rc, out = run(make_req(tmp_path / "noarch", clean_set(), arch=None))
    assert rc == 0, out
    assert "WARNING architecture.md contracts: no `## Shared Contracts` section (no architecture.md)" in out


def test_unknown_contract_blocks(tmp_path):
    tasks = clean_set()
    tasks["TASK-002-b.md"] = task_text("TASK-002", deps=["TASK-001"], contracts=["grade-scale"],
                                       rows=ALL_ROWS[2:])
    rc, out = run(make_req(tmp_path, tasks))
    assert rc == 1
    assert "BLOCKER TASK-002 contracts: contract grade-scale is not in ## Shared Contracts" in out
    # With no section at all, a cited contract still blocks (BR-6).
    rc, out = run(make_req(tmp_path / "legacy", tasks, arch=None))
    assert rc == 1
    assert "BLOCKER TASK-002 contracts: contract grade-scale is not in ## Shared Contracts" in out


def test_absent_contracts_list_is_none(tmp_path):
    """No `contracts:` key means the task uses none: no blocker, no warning."""
    rc, out = run(make_req(tmp_path, clean_set()))
    assert rc == 0 and not [l for l in out if "contracts" in l], out


def test_shared_severity_scale_cited(tmp_path):
    tasks = {
        "TASK-001-a.md": task_text("TASK-001", contracts=["severity-scale"], rows=ALL_ROWS[:2]),
        "TASK-002-b.md": task_text("TASK-002", deps=["TASK-001"], contracts=["severity-scale"],
                                   rows=ALL_ROWS[2:]),
    }
    spec = make_req(tmp_path, tasks, arch=ARCH_CONTRACTS)
    rc, out = run(spec)
    assert rc == 0 and out[0] == "task-lint: pass (2 tasks, 0 warnings)", out
    _, contracts, problems = tl.parse_contracts(ARCH_CONTRACTS)
    assert not problems and contracts["severity-scale"].values == ["Critical", "Major", "Minor"]
    # A producer that does not cite the contract is named, as a warning.
    tasks["TASK-001-a.md"] = task_text("TASK-001", rows=ALL_ROWS[:2])
    rc, out = run(make_req(tmp_path / "uncited", tasks, arch=ARCH_CONTRACTS))
    assert rc == 0
    assert any(l.startswith("WARNING TASK-001 contracts: lists no `severity-scale`") for l in out), out


def test_malformed_contract_rows_block(tmp_path):
    arch = ARCH_CONTRACTS + "| `Bad Name` | colour | none | TASK-001 | TASK-002 |\n" \
        + "| `severity-scale` | enum | `A` | TASK-001 | TASK-002 |\n"
    rc, out = run(make_req(tmp_path, clean_set(), arch=arch))
    assert rc == 1
    text = "\n".join(out)
    assert "is not lowercase letters" in text and "kind 'colour'" in text and "no value in backticks" in text
    assert "contract severity-scale is listed twice" in text
    # A mention inside a code fence is not the section (LESSON-404).
    fenced = "# arch\n\n```\n## Shared Contracts\n| x |\n```\n"
    assert tl.parse_contracts(fenced) == (False, {}, [])


def test_fixed_mechanical_defects_pass(tmp_path):
    """AC-6: a set whose only defects are ones the lint covers exits 0 once they are fixed."""
    broken = {
        "TASK-001-a.md": task_text("TASK-001", deps=["TASK-404"], rows=ALL_ROWS[:2]),
        "TASK-002-b.md": task_text("TASK-002", deps=["TASK-001"], files=(), rows=ALL_ROWS[2:]),
    }
    rc, out = run(make_req(tmp_path, broken))
    assert rc == 1 and sum(l.startswith("BLOCKER") for l in out) == 2, out
    rc, out = run(make_req(tmp_path / "fixed", clean_set()))
    assert rc == 0 and not [l for l in out if l.startswith(("BLOCKER", "WARNING"))], out


def test_advisory_checks(tmp_path):
    spec = SPEC
    tasks = {
        "TASK-001-a.md": task_text("TASK-001", rows=(("BR-1", "no"), ("BR-2", "no"), ("AC-1", "no"), ("AC-2", "no"))),
        "TASK-002-b.md": task_text("TASK-002"),
        "TASK-003-c.md": task_text("TASK-003"),
        "TASK-004-d.md": task_text("TASK-004"),
        "TASK-005-e.md": task_text("TASK-005", deps=["TASK-001", "TASK-002", "TASK-003", "TASK-004"]),
    }
    arch = ARCH_NONE + "\n## Files\n\n- `src/a.py`\n- `src/missing.py`\n"
    rc, out = run(make_req(tmp_path, tasks, arch=arch, spec=spec))
    assert rc == 0, out
    assert "WARNING BR-2 benign-path: describes detection, refusal or a halt, and no row for it has `benign_path: yes`" in out
    assert "WARNING TASK-005 dependencies: 4 dependencies, more than 3" in out
    assert "WARNING architecture.md files: src/missing.py is in `## Files` but no task lists it" in out
    assert not any("BR-1 benign-path" in l for l in out)


def test_error_and_legacy_exits(tmp_path):
    """AC-8: an unreadable task directory exits 2, never 0; an unparseable line exits 1
    naming file and line; a legacy set warns and exits 0."""
    spec = make_req(tmp_path, clean_set())
    tasks_dir = os.path.join(os.path.dirname(spec), "tasks")
    os.rename(tasks_dir, tasks_dir + ".gone")
    rc, out = run(spec)
    assert rc == 2 and out == ["task-lint: error — no tasks directory at %s" % tasks_dir]
    rc, out = run(str(tmp_path / "nowhere" / "requirement.md"))
    assert rc == 2 and out[0].startswith("task-lint: error — no spec at")
    proc = subprocess.run([sys.executable, "-E", ENGINE, "lint"], capture_output=True, text=True)
    assert proc.returncode == 2 and proc.stdout.startswith("task-lint: error — usage:")
    bad = clean_set()
    bad["TASK-001-a.md"] = bad["TASK-001-a.md"].replace("status: draft", "status draft")
    rc, out = run(make_req(tmp_path / "bad", bad))
    assert rc == 1 and "BLOCKER TASK-001-a.md:4 frontmatter: not a `key: value` line: status draft" in out
    rc, out = run(make_req(tmp_path / "legacy", clean_set(), arch=None))
    assert rc == 0


def test_identity_checks_block(tmp_path):
    tasks = clean_set()
    tasks["TASK-002-b.md"] = tasks["TASK-002-b.md"].replace("id: TASK-002", "id: TASK-007").replace(
        "parent: REQ-901", "parent: REQ-900").replace('title: "task TASK-002"\n', "")
    rc, out = run(make_req(tmp_path, tasks))
    assert rc == 1
    assert "BLOCKER TASK-002-b.md frontmatter: missing title" in out
    assert "BLOCKER TASK-002-b.md frontmatter: id 'TASK-007' is not the file's TASK-002" in out
    assert "BLOCKER TASK-002 frontmatter: parent 'REQ-900' is not REQ-901" in out


def test_this_req_lints_clean():
    """The REQ that built the lint passes it: its tasks cite its own Shared Contracts."""
    spec = os.path.join(TOOLKIT, ".adlc", "specs", "REQ-746-architect-preflight-and-shared-contracts",
                        "requirement.md")
    rc, out = run(spec)
    assert rc == 0 and not [l for l in out if l.startswith("BLOCKER")], out


def test_adlc_dispatch_is_the_same_engine(tmp_path):
    """BR-3: `adlc task-lint` is the engine itself, not a second implementation."""
    spec = make_req(tmp_path, clean_set())
    direct = subprocess.run([sys.executable, "-E", ENGINE, "lint", "--spec", spec],
                            capture_output=True, text=True)
    via = subprocess.run([sys.executable, "-E", os.path.join(TOOLKIT, "tools", "adlc", "adlc.py"),
                          "task-lint", "lint", "--spec", spec], capture_output=True, text=True)
    assert (via.returncode, via.stdout) == (direct.returncode, direct.stdout) == (0, direct.stdout)
    helptext = subprocess.run([sys.executable, "-E", os.path.join(TOOLKIT, "tools", "adlc", "adlc.py"),
                               "--help"], capture_output=True, text=True).stdout
    assert "task-lint" in helptext

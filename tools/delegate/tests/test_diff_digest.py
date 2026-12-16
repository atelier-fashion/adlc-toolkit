"""Tests for diff_digest.py — the Phase-5 diff digest and its slices (REQ-744)."""
import json
import os
import subprocess
import sys

import pytest

import diff_digest
import verify_panel

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(os.path.dirname(HERE), "diff_digest.py")


def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    """A checkout whose `main` holds a base tree; the caller commits a change on top."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.invalid")
    _git(root, "config", "user.name", "t")
    _write(root, "docs/guide.md", "# Guide\n\nHello.\n")
    _write(root, "tools/pkg/core.py", "def core():\n    return 1\n")
    _write(root, "tools/pkg/tests/test_core.py", "def test_core():\n    assert True\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "checkout", "-q", "-b", "feat")
    return root


def _commit(root, files):
    for rel, text in files.items():
        _write(root, rel, text)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "change")


def _build(root, tasks_dir=None):
    return diff_digest.build([{"id": "app", "worktree": str(root), "base": "main"}], tasks_dir)


# --- build / validate (BR-1, AC-1) ---------------------------------------------------
def test_build_lists_every_changed_file_with_component_and_hunks(repo):
    _commit(repo, {"docs/guide.md": "# Guide\n\nHello again.\n",
                   "tools/pkg/core.py": "def core():\n    return 2\n",
                   "top.txt": "new\n"})
    digest = _build(repo)
    by_path = {f["path"]: f for f in digest["files"]}
    assert set(by_path) == {"docs/guide.md", "tools/pkg/core.py", "top.txt"}
    assert by_path["tools/pkg/core.py"]["component"] == "tools/pkg"
    assert by_path["docs/guide.md"]["component"] == "docs"
    assert by_path["top.txt"]["component"] == "(root)"
    assert by_path["top.txt"]["status"] == "A"
    assert "+    return 2" in by_path["tools/pkg/core.py"]["hunks"][0]["text"]
    assert digest["surfacesSkipped"] == "not-run"


def test_validate_fails_when_a_file_is_missing(repo):
    _commit(repo, {"docs/guide.md": "changed\n", "tools/pkg/core.py": "x = 1\n"})
    digest = _build(repo)
    assert diff_digest.validate(digest) == []
    digest["files"] = [f for f in digest["files"] if f["path"] != "docs/guide.md"]
    problems = diff_digest.validate(digest)
    assert problems == ["app: docs/guide.md is changed but missing from the digest"]


def test_validate_cli_exits_one_naming_the_missing_file(repo, tmp_path, capsys):
    _commit(repo, {"docs/guide.md": "changed\n", "tools/pkg/core.py": "x = 1\n"})
    out = tmp_path / "d.json"
    assert diff_digest.main(["build", "--repo", "app", str(repo), "main", "--out", str(out)]) == 0
    digest = json.loads(out.read_text())
    digest["files"] = digest["files"][1:]
    out.write_text(json.dumps(digest))
    assert diff_digest.main(["validate", "--digest", str(out)]) == 1
    assert "missing from the digest" in capsys.readouterr().err


def test_build_writes_inside_the_git_dir_by_default(repo):
    _commit(repo, {"docs/guide.md": "changed\n"})
    proc = subprocess.run([sys.executable, "-E", MODULE, "build", "--repo", "app", str(repo), "main"],
                          capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    assert os.path.isfile(repo / ".git" / "adlc" / "diff-digest.json")
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"],
                            capture_output=True, text=True, check=True).stdout
    assert status == ""  # never a file the change could commit


def test_build_refuses_a_directory_that_is_not_a_checkout(tmp_path):
    (tmp_path / "plain").mkdir()
    with pytest.raises(diff_digest.DigestError, match="not a git checkout"):
        diff_digest.build([{"id": "app", "worktree": str(tmp_path / "plain"), "base": "main"}])


def test_a_bad_repo_id_is_a_usage_error(repo):
    assert diff_digest.main(["build", "--repo", "a b", str(repo), "main"]) == 2


def test_coverage_map_reads_the_tasks_verification_blocks(repo, tmp_path):
    _commit(repo, {"tools/pkg/core.py": "x = 2\n", "docs/guide.md": "changed\n"})
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    (tasks / "TASK-001-x.md").write_text(
        "---\nid: TASK-001\n---\n\n## Files to Create/Modify\n\n- `tools/pkg/core.py` — x\n"
        "- `not/changed.py` — y\n\n## Verification\n\n| rule | kind | artifact | benign_path |\n"
        "|------|------|----------|-------------|\n| BR-2 | test-case | `t` | no |\n| AC-1 | test-case | `t` | no |\n"
        "\n## Technical Notes\n", encoding="utf-8")
    digest = _build(repo, str(tasks))
    assert digest["coverageMap"] == {"AC-1": ["tools/pkg/core.py"], "BR-2": ["tools/pkg/core.py"]}


# --- surfaces (BR-1, AC-9) --------------------------------------------------------------
def test_surfaces_keep_only_names_found_in_a_changed_line(repo):
    _commit(repo, {"tools/pkg/core.py": "def core():\n    return 1\n\ndef new_api(x):\n    return x\n"})
    digest = _build(repo)
    kept, dropped = diff_digest.apply_surfaces(digest, {"surfaces": [
        {"path": "tools/pkg/core.py", "name": "new_api"},
        {"path": "tools/pkg/core.py", "name": "invented_name"},
        {"path": "not/in/digest.py", "name": "new_api"},
        {"path": "tools/pkg/core.py", "name": "x\ny"},
    ]})
    assert (kept, dropped) == (1, 3)
    entry = digest["files"][0]
    assert entry["surfaces"] == ["new_api"]
    assert "surfacesSkipped" not in digest


def test_skipped_surfaces_keep_every_file(repo):
    """The benign path: no explorer reply still gives a complete digest (AC-9)."""
    _commit(repo, {"tools/pkg/core.py": "x = 2\n", "docs/guide.md": "changed\n"})
    digest = _build(repo)
    diff_digest.skip_surfaces(digest, "subagent-mode")
    assert digest["surfacesSkipped"] == "subagent-mode"
    assert {f["path"] for f in digest["files"]} == {"tools/pkg/core.py", "docs/guide.md"}
    assert all(f["surfaces"] == [] for f in digest["files"])
    assert diff_digest.validate(digest) == []


def test_a_reply_that_does_not_parse_is_invalid_output_not_a_failure(repo, tmp_path):
    _commit(repo, {"tools/pkg/core.py": "x = 2\n"})
    out = tmp_path / "d.json"
    assert diff_digest.main(["build", "--repo", "app", str(repo), "main", "--out", str(out)]) == 0
    reply = tmp_path / "reply.json"
    reply.write_text("not json")
    assert diff_digest.main(["surfaces", "--digest", str(out), "--input", str(reply)]) == 0
    assert json.loads(out.read_text())["surfacesSkipped"] == "invalid-output"


def test_an_unknown_skip_reason_is_a_usage_error(repo, tmp_path):
    _commit(repo, {"tools/pkg/core.py": "x = 2\n"})
    out = tmp_path / "d.json"
    diff_digest.main(["build", "--repo", "app", str(repo), "main", "--out", str(out)])
    assert diff_digest.main(["surfaces", "--digest", str(out), "--skipped", "because"]) == 2


# --- slices (BR-11, AC-8) -------------------------------------------------------------
def test_security_slice_takes_subprocess_file(repo):
    _commit(repo, {"tools/pkg/core.py": "import subprocess\nsubprocess.run(['ls'])\n",
                   "docs/guide.md": "# Guide\n\nA friendly paragraph.\n"})
    piece = diff_digest.slices(_build(repo))["security-auditor"]
    assert piece["paths"] == ["tools/pkg/core.py"]
    assert not piece.get("fallback")


def test_security_slice_takes_a_shell_fence_in_markdown(repo):
    _commit(repo, {"docs/guide.md": "# Guide\n\n```sh\nls\n```\n", "docs/other.md": "plain words\n"})
    assert diff_digest.slices(_build(repo))["security-auditor"]["paths"] == ["docs/guide.md"]


def test_docs_only_security_slice_falls_back(repo):
    """Must not fire: plain prose matches no security rule, so the slice falls back to every file."""
    _commit(repo, {"docs/guide.md": "# Guide\n\nA friendly paragraph.\n", "docs/more.md": "More words.\n"})
    piece = diff_digest.slices(_build(repo))["security-auditor"]
    assert piece["fallback"] is True
    assert sorted(piece["paths"]) == ["docs/guide.md", "docs/more.md"]
    assert piece["rationale"].startswith("fallback:")


def test_test_auditor_slice_pairs_source_with_its_test(repo):
    _commit(repo, {"tools/pkg/core.py": "def core():\n    return 3\n", "docs/guide.md": "words\n"})
    paths = diff_digest.slices(_build(repo))["test-auditor"]["paths"]
    assert paths == ["tools/pkg/core.py", "tools/pkg/tests/test_core.py"]


def test_architecture_slice_takes_a_cli_flag_and_a_schema_file(repo):
    _commit(repo, {"tools/pkg/core.py": "p.add_argument('--new-flag')\n",
                   "tools/pkg/config.json": "{}\n",
                   "docs/guide.md": "words only\n"})
    paths = diff_digest.slices(_build(repo))["architecture-reviewer"]["paths"]
    assert sorted(paths) == ["tools/pkg/config.json", "tools/pkg/core.py"]


def test_architecture_slice_reads_a_key_line_in_yaml_but_not_markdown_front_matter(repo):
    """Must not fire on markdown: `status: draft` in a doc is front matter, not a contract."""
    _commit(repo, {"docs/guide.md": "---\nstatus: draft\n---\nwords\n", "tools/pkg/conf.txt": "timeout: 5\n"})
    paths = diff_digest.slices(_build(repo))["architecture-reviewer"]["paths"]
    assert paths == ["tools/pkg/conf.txt"]


def test_quality_slice_is_every_file_and_reflector_follows_the_coverage_map(repo, tmp_path):
    _commit(repo, {"tools/pkg/core.py": "x = 4\n", "docs/guide.md": "words\n"})
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    (tasks / "TASK-001-x.md").write_text(
        "## Files to Create/Modify\n\n- `docs/guide.md` — x\n\n## Verification\n\n"
        "| rule | kind | artifact | benign_path |\n|---|---|---|---|\n| BR-1 | structural-check | `x` | no |\n",
        encoding="utf-8")
    digest = _build(repo, str(tasks))
    pieces = diff_digest.slices(digest)
    assert sorted(pieces["quality-reviewer"]["paths"]) == ["docs/guide.md", "tools/pkg/core.py"]
    # The reflector and correctness-reviewer get every hunk, never a slice (BR-3).
    assert "correctness-reviewer" not in pieces and "reflector" not in pieces
    assert digest["coverageMap"] == {"BR-1": ["docs/guide.md"]}  # still in the reflector's block


def test_render_reflector_holds_every_hunk_and_the_coverage_map(repo, tmp_path):
    """REQ-740 pilot: the reflector's second look at correctness reads the whole diff."""
    _commit(repo, {"tools/pkg/core.py": "import subprocess\n", "docs/guide.md": "Friendly words.\n"})
    text = diff_digest.render(_build(repo), "reflector")
    assert "full-diff mandate" in text and "second look at correctness" in text
    assert "+import subprocess" in text and "+Friendly words." in text
    assert "### Your slice" not in text


# --- render (BR-2, BR-3, AC-2) -----------------------------------------------------------
def test_render_correctness_holds_every_hunk(repo):
    _commit(repo, {"tools/pkg/core.py": "import subprocess\n", "docs/guide.md": "Friendly words.\n"})
    text = diff_digest.render(_build(repo), "correctness-reviewer")
    assert "full-diff mandate" in text
    assert "+import subprocess" in text and "+Friendly words." in text


def test_render_a_sliced_member_holds_its_slice_and_says_it_is_a_starting_set(repo):
    _commit(repo, {"tools/pkg/core.py": "import subprocess\n", "docs/guide.md": "Friendly words.\n"})
    text = diff_digest.render(_build(repo), "security-auditor")
    assert "## Diff digest (REQ-744)" in text
    assert "### Your slice (security-auditor)" in text
    assert "never a limit" in text
    assert "+import subprocess" in text
    assert "+Friendly words." not in text  # outside the slice's hunks
    assert "`docs/guide.md`" in text  # but still listed in the digest summary


def test_render_fences_hunks_that_hold_backticks(repo):
    _commit(repo, {"docs/guide.md": "```sh\nls\n```\n"})
    text = diff_digest.render(_build(repo), "correctness-reviewer")
    assert "````diff" in text


def test_every_panel_member_renders(repo):
    _commit(repo, {"tools/pkg/core.py": "x = 5\n"})
    digest = _build(repo)
    for agent in diff_digest.PANEL_AGENTS:
        assert "## Diff digest (REQ-744)" in diff_digest.render(digest, agent)
    with pytest.raises(diff_digest.UsageError):
        diff_digest.render(digest, "arbiter")


# --- panel (BR-8, AC-5, AC-9) -------------------------------------------------------------
def _agents_dir(tmp_path):
    d = tmp_path / "agents"
    d.mkdir()
    for agent in diff_digest.PANEL_AGENTS:
        model = "sonnet" if agent in ("reflector", "quality-reviewer") else "opus"
        (d / f"{agent}.md").write_text(f"---\nname: {agent}\nmodel: {model}\n---\nbody\n")
    return str(d)


def test_panel_entries_validate_and_carry_slices_and_models(repo, tmp_path):
    _commit(repo, {"tools/pkg/core.py": "import subprocess\n", "docs/guide.md": "Friendly words.\n"})
    entries = diff_digest.panel_entries(_agents_dir(tmp_path), digest=_build(repo))
    assert verify_panel.validate_entries(entries) == []
    by_agent = {e["agent"]: e for e in entries}
    assert set(by_agent) == set(diff_digest.PANEL_AGENTS)
    assert sorted(by_agent["correctness-reviewer"]["slicePaths"]) == ["docs/guide.md", "tools/pkg/core.py"]
    assert by_agent["security-auditor"]["slicePaths"] == ["tools/pkg/core.py"]
    assert sorted(by_agent["reflector"]["slicePaths"]) == ["docs/guide.md", "tools/pkg/core.py"]
    assert by_agent["reflector"]["model"] == "sonnet"
    assert all("digest" not in e for e in entries)


def test_failed_build_is_recorded_on_every_entry(repo, tmp_path):
    _commit(repo, {"tools/pkg/core.py": "x = 6\n", "docs/guide.md": "words\n"})
    state = tmp_path / "pipeline-state.json"
    state.write_text(json.dumps({"req": "REQ-1", "verify": {"findings": [], "loops": 0}}))
    rc = diff_digest.main(["panel", "--failed", "git diff failed", "--repo", "app", str(repo), "main",
                           "--agents-dir", _agents_dir(tmp_path), "--state", str(state)])
    assert rc == 0
    data = json.loads(state.read_text())
    panel = data["verify"]["panel"]
    assert len(panel) == 6
    assert all(e["digest"] == "failed" and e["digestReason"] == "git diff failed" for e in panel)
    assert all(sorted(e["slicePaths"]) == ["docs/guide.md", "tools/pkg/core.py"] for e in panel)
    assert data["verify"]["findings"] == []  # the rest of verify is kept


def test_panel_from_a_digest_records_through_verify_panel(repo, tmp_path):
    _commit(repo, {"tools/pkg/core.py": "x = 7\n"})
    out = tmp_path / "d.json"
    diff_digest.main(["build", "--repo", "app", str(repo), "main", "--out", str(out)])
    state = tmp_path / "pipeline-state.json"
    state.write_text(json.dumps({"req": "REQ-1"}))
    assert diff_digest.main(["panel", "--digest", str(out), "--agents-dir", _agents_dir(tmp_path),
                             "--state", str(state)]) == 0
    assert verify_panel.main(["check", "--state", str(state)]) == 0


def test_model_is_read_from_the_real_agents(repo):
    _commit(repo, {"tools/pkg/core.py": "x = 8\n"})
    agents = os.path.normpath(os.path.join(HERE, "..", "..", "..", "agents"))
    entries = diff_digest.panel_entries(agents, digest=_build(repo))
    assert {e["model"] for e in entries} <= {"opus", "sonnet", "haiku", "inherit"}


# --- Phase-5 review fixes ---------------------------------------------------------------
def test_a_changed_test_that_is_also_a_paired_test_is_listed_once(repo):
    _commit(repo, {"tools/pkg/core.py": "x = 9\n", "tools/pkg/tests/test_core.py": "def test_core():\n    assert 1\n"})
    paths = diff_digest.slices(_build(repo))["test-auditor"]["paths"]
    assert paths.count("tools/pkg/tests/test_core.py") == 1
    assert len(paths) == len(set(paths))


def test_a_base_that_starts_with_a_dash_is_refused(repo, tmp_path):
    _commit(repo, {"docs/guide.md": "changed\n"})
    out = tmp_path / "x"
    assert diff_digest.main(["build", "--repo", "app", str(repo), f"--output={out}", "--out", str(tmp_path / "d.json")]) == 2
    assert not out.exists()  # git never ran with the base as an option
    # must not fire: an ordinary remote-tracking base is a revision
    assert diff_digest.main(["build", "--repo", "app", str(repo), "main", "--out", str(tmp_path / "d.json")]) == 0


def _second_repo(tmp_path):
    root = tmp_path / "api"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.invalid")
    _git(root, "config", "user.name", "t")
    _write(root, "src/handler.py", "def handle():\n    return 0\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "checkout", "-q", "-b", "feat")
    _commit(root, {"src/handler.py": "import subprocess\n"})
    return root


def test_a_digest_over_two_repos_keys_every_path_by_repo(repo, tmp_path):
    _commit(repo, {"docs/guide.md": "words\n"})
    api = _second_repo(tmp_path)
    repos = [{"id": "web", "worktree": str(repo), "base": "main"},
             {"id": "api", "worktree": str(api), "base": "main"}]
    digest = diff_digest.build(repos)
    assert {(f["repo"], f["path"]) for f in digest["files"]} == {("web", "docs/guide.md"), ("api", "src/handler.py")}
    pieces = diff_digest.slices(digest)
    assert pieces["security-auditor"]["paths"] == ["api:src/handler.py"]
    assert sorted(pieces["quality-reviewer"]["paths"]) == ["api:src/handler.py", "web:docs/guide.md"]
    text = diff_digest.render(digest, "correctness-reviewer")
    assert "`api:src/handler.py`" in text and "`web:docs/guide.md`" in text
    assert verify_panel.validate_entries(diff_digest.panel_entries(_agents_dir(tmp_path), digest=digest)) == []


def test_validate_names_the_repo_whose_file_is_missing(repo, tmp_path):
    _commit(repo, {"docs/guide.md": "words\n"})
    api = _second_repo(tmp_path)
    digest = diff_digest.build([{"id": "web", "worktree": str(repo), "base": "main"},
                                {"id": "api", "worktree": str(api), "base": "main"}])
    digest["files"] = [f for f in digest["files"] if f["repo"] != "api"]
    assert diff_digest.validate(digest) == ["api: src/handler.py is changed but missing from the digest"]

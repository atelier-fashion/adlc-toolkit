"""REQ-747 TASK-420: the rolling base check engine, ``tools/adlc/base_check.py``.

Each fixture is a real bare ``origin`` with a ``main`` branch and a clone whose
``feat`` branch was cut from it, so the fetch, the trial merge (the toolkit's own
``partials/trial-merge.sh``) and the merge are real git. Base work "lands" by a
commit pushed to ``origin/main`` from a second clone.
"""

import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import base_check as bc  # noqa: E402

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


@pytest.fixture(autouse=True)
def git_env(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args], check=True,
                          capture_output=True, text=True).stdout


def write(root, rel, text):
    path = os.path.join(str(root), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def commit(root, msg="change", date=None):
    git(root, "add", "-A")
    args = ["commit", "-q", "-m", msg]
    if date:
        args += ["--date", date]
    env = dict(os.environ, **({"GIT_COMMITTER_DATE": date} if date else {}))
    subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args], check=True,
                   capture_output=True, text=True, env=env)


@pytest.fixture
def world(tmp_path):
    """``(wt, other, state)``: the REQ worktree on ``feat``, a second clone of origin, the state."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    git(tmp_path, "clone", "-q", str(origin), str(seed))
    write(seed, "shared.txt", "one\ntwo\nthree\n")
    write(seed, "req.txt", "req\n")
    write(seed, "other.txt", "other\n")
    commit(seed, "base", date="2026-01-01T00:00:00Z")
    git(seed, "push", "-q", "origin", "HEAD:main")
    wt = tmp_path / "wt"
    git(tmp_path, "clone", "-q", str(origin), str(wt))
    git(wt, "checkout", "-q", "-b", "feat", "origin/main")
    write(wt, "req.txt", "req changed by the REQ\n")
    commit(wt, "the REQ's change")
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"req": "REQ-747"}))
    return wt, seed, state


def land(other, rel, text, date=None):
    git(other, "pull", "-q", "--rebase", "origin", "main")
    write(other, rel, text)
    commit(other, f"base change to {rel}", date=date)
    git(other, "push", "-q", "origin", "HEAD:main")


def check(wt, state, *extra, phase=4, tier=0):
    return bc.main(["check", "--root", str(wt), "--integration-branch", "main", "--state", str(state),
                    "--phase", str(phase), "--tier", str(tier), *extra])


def checks(state):
    return json.loads(state.read_text()).get("baseChecks", [])


def merging(wt):
    return subprocess.run(["git", "-C", str(wt), "rev-parse", "-q", "--verify", "MERGE_HEAD"],
                          capture_output=True).returncode == 0


def test_check_fetches_then_trial_merges(world, capsys):
    wt, other, state = world
    land(other, "other.txt", "other moved\n")
    assert check(wt, state) == 0
    # The fetch ran: the check saw the commit that landed after the clone.
    head = git(other, "rev-parse", "HEAD").strip()
    assert checks(state)[-1]["baseSha"] == head
    assert checks(state)[-1]["fetched"] is True


def test_overlap_merges_base(world, capsys):
    wt, other, state = world
    land(other, "shared.txt", "one\ntwo\nthree\nfour\n")
    write(wt, "shared.txt", "zero\none\ntwo\nthree\n")
    commit(wt, "the REQ touches shared.txt too")
    assert check(wt, state, tier=0) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("base-check: merged-base")
    assert "OVERLAP shared.txt" in out
    e = checks(state)[-1]
    assert e["action"] == "merged-base" and e["overlapPaths"] == ["shared.txt"] and e["tier"] == 0
    assert git(wt, "rev-parse", "HEAD^2").strip() == git(other, "rev-parse", "HEAD").strip()
    assert (wt / "shared.txt").read_text() == "zero\none\ntwo\nthree\nfour\n"


def test_no_overlap_records_none(world, capsys):
    wt, other, state = world
    before = git(wt, "rev-parse", "HEAD").strip()
    land(other, "other.txt", "other moved\n")
    assert check(wt, state, phase=5) == 0
    assert capsys.readouterr().out.startswith("base-check: none")
    e = checks(state)[-1]
    assert e["action"] == "none" and e["phase"] == 5 and e["overlapPaths"] == []
    assert git(wt, "rev-parse", "HEAD").strip() == before


def _conflict(world):
    wt, other, state = world
    land(other, "req.txt", "req changed on the base\n")
    return wt, other, state


def test_conflict_resolved_records_both(world, capsys):
    wt, other, state = _conflict(world)
    assert check(wt, state, phase=5) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("base-check: conflict") and "CONFLICT req.txt" in out
    assert merging(wt) and checks(state) == []  # no entry until the outcome (ADR-3)
    write(wt, "req.txt", "req changed by the REQ and on the base\n")
    git(wt, "add", "req.txt")
    git(wt, "commit", "-q", "--no-edit")
    rc = bc.main(["resolved", "--root", str(wt), "--integration-branch", "main", "--state", str(state),
                  "--phase", "5", "--file", "req.txt", "--resolved-by", "runner", "--strategy", "manual"])
    assert rc == 0
    s = json.loads(state.read_text())
    assert s["baseChecks"][-1]["action"] == "merged-base" and s["baseChecks"][-1]["conflicts"] == 1
    cr = s["conflictsResolved"][-1]
    assert cr["phase"] == 5 and cr["files"] == ["req.txt"] and cr["verified"] is True
    assert cr["resolvedBy"] == "runner" and cr["strategy"] == "manual" and cr["verifiedHow"]


def test_resolved_refuses_markers(world, capsys):
    wt, other, state = _conflict(world)
    assert check(wt, state) == 1
    git(wt, "add", "req.txt")  # commits the file with git's markers in it
    git(wt, "commit", "-q", "--no-edit")
    rc = bc.main(["resolved", "--root", str(wt), "--integration-branch", "main", "--state", str(state),
                  "--phase", "4", "--file", "req.txt", "--resolved-by", "runner", "--strategy", "manual"])
    assert rc == 1
    assert "conflict marker" in capsys.readouterr().out
    assert "conflictsResolved" not in json.loads(state.read_text()) and checks(state) == []


def test_resolved_refuses_a_head_that_is_no_merge_of_the_base(world, capsys):
    wt, other, state = _conflict(world)
    assert check(wt, state) == 1
    bc.main(["abort", "--root", str(wt), "--integration-branch", "main", "--state", str(state),
             "--phase", "4", "--file", "req.txt"])
    write(wt, "req.txt", "an ordinary commit, no merge\n")
    commit(wt, "not a merge")
    rc = bc.main(["resolved", "--root", str(wt), "--integration-branch", "main", "--state", str(state),
                  "--phase", "4", "--file", "req.txt", "--resolved-by", "runner", "--strategy", "manual"])
    assert rc == 1 and "is not a merge of origin/main" in capsys.readouterr().out
    assert "conflictsResolved" not in json.loads(state.read_text())


def test_resolved_accepts_a_base_that_moved_on_after_the_check(world, capsys):
    wt, other, state = _conflict(world)
    assert check(wt, state) == 1
    merged = git(wt, "rev-parse", "MERGE_HEAD").strip()
    write(wt, "req.txt", "req changed by the REQ and on the base\n")
    git(wt, "add", "req.txt")
    git(wt, "commit", "-q", "--no-edit")
    land(other, "other.txt", "landed after the check\n")
    git(wt, "fetch", "-q", "origin")  # something else fetched: origin/main moved on
    rc = bc.main(["resolved", "--root", str(wt), "--integration-branch", "main", "--state", str(state),
                  "--phase", "4", "--file", "req.txt", "--resolved-by", "runner", "--strategy", "manual"])
    assert rc == 0
    assert checks(state)[-1]["baseSha"] == merged


def test_resolved_refuses_merge_in_progress(world, capsys):
    wt, other, state = _conflict(world)
    assert check(wt, state) == 1
    rc = bc.main(["resolved", "--root", str(wt), "--integration-branch", "main", "--state", str(state),
                  "--phase", "4", "--file", "req.txt", "--resolved-by", "runner", "--strategy", "manual"])
    assert rc == 1 and "still in progress" in capsys.readouterr().out


def test_abort_records_blocked(world, capsys):
    wt, other, state = _conflict(world)
    assert check(wt, state) == 1
    rc = bc.main(["abort", "--root", str(wt), "--integration-branch", "main", "--state", str(state),
                  "--phase", "4", "--tier", "1", "--file", "req.txt"])
    assert rc == 0 and not merging(wt)
    e = checks(state)[-1]
    assert e["action"] == "blocked" and e["reason"] == "unresolved" and e["tier"] == 1


def test_in_flight_conflict_blocks(world, capsys):
    wt, other, state = _conflict(world)
    assert check(wt, state, "--ahead-path", "req.txt") == 4
    assert "in-flight" in capsys.readouterr().out
    e = checks(state)[-1]
    assert e["action"] == "blocked" and e["reason"] == "in-flight" and e["overlapPaths"] == ["req.txt"]
    assert not merging(wt)
    assert git(wt, "status", "--porcelain") == ""


def test_conflict_off_footprint_is_merged_work(world, capsys):
    wt, other, state = _conflict(world)
    # An in-flight REQ ahead owns a different path: the conflict is with merged work (BR-3).
    assert check(wt, state, "--ahead-path", "other.txt") == 1
    assert merging(wt)


def test_phase7_conflict_blocks(world, capsys):
    wt, other, state = _conflict(world)
    assert check(wt, state, phase=7) == 4
    assert "phase-7-conflict" in capsys.readouterr().out
    assert checks(state)[-1]["reason"] == "phase-7-conflict"
    assert not merging(wt) and git(wt, "status", "--porcelain") == ""


def test_phase7_unattended_bounded_only(world, capsys):
    wt, other, state = _conflict(world)
    assert check(wt, state, "--unattended", phase=7) == 1
    git(wt, "add", "req.txt")
    write(wt, "req.txt", "req changed by the REQ\nreq changed on the base\n")
    git(wt, "add", "req.txt")
    git(wt, "commit", "-q", "--no-edit")
    base = ["resolved", "--root", str(wt), "--integration-branch", "main", "--state", str(state),
            "--phase", "7", "--file", "req.txt", "--resolved-by", "runner"]
    assert bc.main(base + ["--strategy", "manual"]) == 1
    assert "bounded keep-both" in capsys.readouterr().out
    assert bc.main(base + ["--strategy", "both-sides-append"]) == 0


def test_context_values(world, capsys):
    wt, other, state = world
    land(other, "req.txt", "req changed on the base\n")
    before = git(wt, "rev-parse", "refs/remotes/origin/main").strip()
    # exec-sandboxed: no fetch (the base did not move here), so no conflict is seen.
    assert check(wt, state, "--context", "exec-sandboxed", "--ahead-path", "", phase=7) == 0
    e = checks(state)[-1]
    assert e["fetched"] is False and e["baseSha"] == before
    # unattended: a Phase-7 conflict is left to the bounded rule, not blocked.
    assert check(wt, state, "--context", "unattended", phase=7) == 1
    assert bc.main(["check", "--root", str(wt), "--integration-branch", "main", "--state", str(state),
                    "--phase", "5", "--tier", "", "--context", "bogus"]) == 2


def test_ahead_path_globs(world, capsys):
    wt, other, state = _conflict(world)
    assert check(wt, state, "--ahead-path", "req.*") == 4


def test_phase7_clean_overlap_merges(world, capsys):
    wt, other, state = world
    land(other, "shared.txt", "one\ntwo\nthree\nfour\n")
    write(wt, "shared.txt", "zero\none\ntwo\nthree\n")
    commit(wt, "the REQ touches shared.txt too")
    assert check(wt, state, phase=7) == 0
    assert checks(state)[-1]["action"] == "merged-base"


def test_setup_errors_never_conflict(world, capsys):
    wt, other, state = world
    write(wt, "dirty.txt", "uncommitted\n")
    assert check(wt, state) == 3
    assert capsys.readouterr().out.startswith("base-check: setup-error")
    assert checks(state)[-1]["action"] == "setup-error"
    os.remove(wt / "dirty.txt")
    git(wt, "remote", "set-url", "origin", str(wt.parent / "gone.git"))
    assert check(wt, state) == 3
    assert "fetch of origin/main failed" in checks(state)[-1]["reason"]


def test_no_fetch_records_fetched_false(world, capsys):
    wt, other, state = world
    land(other, "other.txt", "other moved\n")
    before = git(wt, "rev-parse", "refs/remotes/origin/main").strip()
    assert check(wt, state, "--no-fetch") == 0
    e = checks(state)[-1]
    assert e["fetched"] is False and e["baseSha"] == before  # the ref as it stood


def test_entry_shape_written_by_engine(world, capsys):
    wt, other, state = world
    assert check(wt, state, tier=2) == 0
    e = checks(state)[-1]
    assert set(e) == {"at", "phase", "tier", "baseSha", "rc", "overlapPaths", "action", "fetched"}
    assert e["rc"] == 0 and e["action"] == "none"
    # The rest of the state survives the write.
    assert json.loads(state.read_text())["req"] == "REQ-747"


def test_usage_errors(world, capsys, tmp_path):
    wt, other, state = world
    assert check(wt, tmp_path / "missing.json") == 2
    assert bc.main(["check", "--root", str(wt), "--integration-branch", "main; rm -rf /",
                    "--state", str(state), "--phase", "4"]) == 2
    assert bc.main(["check", "--root", str(wt), "--integration-branch", "main",
                    "--state", str(state), "--phase", "6"]) == 2
    assert bc.main(["nope"]) == 2


def test_footprint_lists_and_never_fails(world, capsys, tmp_path):
    wt, other, state = world
    spec = tmp_path / "requirement.md"
    spec.write_text("---\nid: REQ-1\ncreated: 2026-06-01\n---\n\nChanges `req.txt` and `nope/missing.py`.\n")
    land(other, "req.txt", "landed after the spec\n", date="2026-07-01T00:00:00Z")
    git(wt, "fetch", "-q", "origin")
    args = ["footprint", "--root", str(wt), "--integration-branch", "main", "--spec", str(spec)]
    assert bc.main(args) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("base footprint: 1 base commit(s) since 2026-06-01")
    assert out[1].startswith("BASE-MOVED ") and "req.txt" in out[1]
    # Task files win over the spec's tokens: a task naming other.txt only sees no hit.
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    (tasks / "TASK-1-x.md").write_text("## Files to Create/Modify\n\n- `other.txt` — edit\n\n## Notes\n- `req.txt`\n")
    assert bc.main(args + ["--tasks-dir", str(tasks)]) == 0
    assert capsys.readouterr().out.startswith("base footprint: no base commit since 2026-06-01")
    # Never fails: a missing spec, a bad branch name.
    assert bc.main(["footprint", "--root", str(wt), "--integration-branch", "main",
                    "--spec", str(tmp_path / "none.md")]) == 0
    assert bc.main(["footprint", "--root", str(wt), "--integration-branch", "..",
                    "--spec", str(spec)]) == 0
    assert "skipped" in capsys.readouterr().out

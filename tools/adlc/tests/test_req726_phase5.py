"""REQ-726 Phase 5 (verify) findings: the object store the commit roots open, and where the
runner's checks may stand.

* C7.2: a sandboxed command can write ``{common}/objects`` (ADR-1), so it can replace an object
  in place, add an alternate or drop in a pack. The engine records the store as each launch
  starts and holds it to that after the launch; the session's git, every fence's and the
  engine's own are pinned to repack nothing.
* C7.3, C4.1: on a harness that sandboxes what no rule matches, the home directory (the
  runner's sandbox check) and the launch record must not lie where such a command can write.
* Step D (re-verification): the store's readings are chained from one launch's exit check to
  the next launch (D1), git's own maintenance of the shared store is not tampering (D2), an
  entry that goes while it is read crashes nothing (D3), a key changed while a run waits is
  named at its relaunch (D4), and the pins are one list (D5).

Everything runs real git in throwaway repositories; the engine runs the exec fake
(``exec_helpers``), on the shipped Codex block where a sandbox is the point.
"""

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import exec_adapter as ea  # noqa: E402
import exec_helpers as eh  # noqa: E402
import exec_prompt as ep  # noqa: E402
import exec_safety as es  # noqa: E402
import fence_census as fc  # noqa: E402
import fence_run as fr  # noqa: E402
import launch_record as lr  # noqa: E402
import sandbox_roots as sr  # noqa: E402
import sprint_exec as se  # noqa: E402
from test_fence_run import PUSH_KEY  # noqa: E402

RUN = "REQ-901"


def git(*args, cwd=None, stdin=None):
    return subprocess.run(["git"] + list(args), cwd=cwd, input=stdin, check=True,
                          stdout=subprocess.PIPE, universal_newlines=True,
                          env=dict(os.environ, GIT_CONFIG_NOSYSTEM="1")).stdout.strip()


def repo_with_objects(path):
    """A repository with a few commits and its objects loose, plus one blob nothing names."""
    git("init", "-q", "-b", "main", str(path))
    for i in range(3):
        (path / ("f%d.txt" % i)).write_text("content %d\n" % i * 20)
        git("-C", str(path), "add", ".")
        git("-C", str(path), "-c", "user.name=a", "-c", "user.email=a@example.invalid",
            "commit", "-qm", "c%d" % i)
    blob = git("-C", str(path), "hash-object", "-w", "--stdin", stdin="a spare blob\n" * 8)
    return os.path.realpath(str(path / ".git")), blob


def loose(common, oid):
    return os.path.join(common, "objects", oid[:2], oid[2:])


def make_pack(repo, dest, oids):
    """A valid pack of ``oids`` from ``repo``, written into ``dest``: ``(pack, idx)``."""
    os.makedirs(dest, exist_ok=True)
    name = git("-C", repo, "pack-objects", "-q", os.path.join(dest, "pack"),
               stdin="".join(o + "\n" for o in oids))
    base = os.path.join(dest, "pack-%s" % name)
    return base + ".pack", base + ".idx"


def forge_pack(pack):
    """``pack`` edited in place inside one object's data, its trailer made to match again: the
    index and its name still name the objects it held."""
    with open(pack, "rb") as fh:
        data = bytearray(fh.read())
    body = data[:-20]
    body[len(body) // 2] ^= 0x01
    os.chmod(pack, 0o644)
    with open(pack, "wb") as fh:
        fh.write(bytes(body) + hashlib.sha1(bytes(body)).digest())


class Verifier(object):
    """``git verify-pack``, as ``Toolbox.verify_pack`` runs it, counting its calls."""

    def __init__(self):
        self.calls = []

    def __call__(self, idx):
        self.calls.append(idx)
        return subprocess.run(["git", "verify-pack", idx], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0


def changes(common, before):
    return es.object_store_changes(before, es.object_store(common), common, Verifier())


# ------------------------------------------------------------------------ the store, unit
def test_a_commit_and_gits_own_touches_change_nothing(tmp_path):
    """The benign path (LESSON-440): new loose objects from a commit, a loose object git
    touches again (`git add` of content already stored freshens it, moving only its ctime), a
    pack git touches the same way, a valid new pack beside them (what a fence's fetch of more
    than `fetch.unpackLimit` objects writes), and git's own temp files, are no change."""
    common, blob = repo_with_objects(tmp_path / "r")
    repo = str(tmp_path / "r")
    pack, _idx = make_pack(repo, os.path.join(common, "objects", "pack"),
                           [git("-C", repo, "rev-parse", "HEAD")])
    before = es.object_store(common)
    time.sleep(0.05)
    (tmp_path / "r" / "f9.txt").write_text("new\n")
    git("-C", repo, "add", ".")
    git("-C", repo, "-c", "user.name=a", "-c", "user.email=a@example.invalid", "commit", "-qm",
        "new")
    os.utime(loose(common, blob))
    os.utime(pack)
    other = tmp_path / "other"
    _c, other_blob = repo_with_objects(other)
    make_pack(str(other), os.path.join(common, "objects", "pack"), [other_blob])
    open(os.path.join(common, "objects", "pack", "tmp_pack_x"), "w").close()
    verify = Verifier()
    assert es.object_store_changes(before, es.object_store(common), common, verify) == []
    assert len(verify.calls) == 1, verify.calls


def test_what_a_sandboxed_command_can_do_to_the_store_is_a_change(tmp_path):
    """C7.2: each of these is a change, named: a loose object overwritten in place with the
    same size (only its ctime moves, and it no longer hashes to its name), one replaced by a
    rename, one removed, an alternate written, a pack edited in place with its trailer fixed
    (its name no longer matches), a new pack that does not verify, a new multi-pack-index,
    and a new link."""
    common, blob = repo_with_objects(tmp_path / "r")
    repo = str(tmp_path / "r")
    head = git("-C", repo, "rev-parse", "HEAD")
    tree = git("-C", repo, "rev-parse", "HEAD^{tree}")
    first = git("-C", repo, "rev-list", "--max-parents=0", "HEAD")
    pack, _idx = make_pack(repo, os.path.join(common, "objects", "pack"), [first])
    bad_pack, bad_idx = make_pack(repo, str(tmp_path / "loose-pack"), [head])
    forge_pack(bad_pack)
    before = es.object_store(common)
    path = loose(common, blob)
    os.chmod(path, 0o644)
    size = os.path.getsize(path)
    with open(path, "r+b") as fh:
        fh.write(b"\0" * size)
    assert changes(common, before) == ["%s/%s rewritten" % (blob[:2], blob[2:])]
    shutil.copy(loose(common, tree), loose(common, head) + ".new")
    os.chmod(loose(common, head), 0o644)
    os.replace(loose(common, head) + ".new", loose(common, head))
    os.remove(loose(common, tree))
    with open(os.path.join(common, "objects", "info", "alternates"), "w") as fh:
        fh.write("/nowhere/objects\n")
    forge_pack(pack)
    for src in (bad_pack, bad_idx):
        shutil.copy(src, os.path.join(common, "objects", "pack", os.path.basename(src)))
    open(os.path.join(common, "objects", "pack", "multi-pack-index"), "w").close()
    os.symlink("/nowhere", os.path.join(common, "objects", "zz"))
    found = changes(common, before)
    bad = os.path.basename(bad_pack)[:-len(".pack")]
    assert found == sorted([
        "%s/%s rewritten" % (blob[:2], blob[2:]),
        "%s/%s replaced" % (head[:2], head[2:]),
        "%s/%s removed" % (tree[:2], tree[2:]),
        "info/alternates written",
        "pack/%s rewritten" % os.path.basename(pack),
        "pack/%s.idx written" % bad, "pack/%s.pack written" % bad,
        "pack/multi-pack-index written",
        "zz linked",
    ]), found


def test_the_pins_are_one_list():
    """D5: the engine's own git, every fence's and the session's are pinned to the same
    maintenance keys, defined once, in `sandbox_roots` (a leaf the runner and the engine both
    import), and the fence runner keeps its two declared pins as they were."""
    assert not hasattr(fr, "MAINTENANCE_PINS") and not hasattr(es, "MAINTENANCE_PINS")
    assert dict(sr.MAINTENANCE_PINS) == {"gc.auto": "0", "maintenance.auto": "false",
                                         "fetch.writeCommitGraph": "false"}
    assert [k for k, _v in fr.GIT_PINS] == ["core.fsmonitor", "core.hooksPath"]
    env = fr.git_env({"GIT_CONFIG_COUNT": "9", "PATH": "/bin"})
    pairs = [(env["GIT_CONFIG_KEY_%d" % i], env["GIT_CONFIG_VALUE_%d" % i])
             for i in range(int(env["GIT_CONFIG_COUNT"]))]
    assert pairs == list(fr.GIT_PINS + sr.MAINTENANCE_PINS)
    box = es.Toolbox("/run", "/tk")
    box.tools = {"git": "/usr/bin/git"}
    assert set(sr.MAINTENANCE_PINS) <= set(box.git_config_pairs())


# ------------------------------------------------------------------------ D2, D3: the store, unit
def toolbox(tmp_path):
    """A toolbox with the git on PATH and a run directory, for its store reads."""
    run = tmp_path / "run"
    run.mkdir()
    box = es.Toolbox(str(run), "/tk", environ={"PATH": os.environ["PATH"],
                                               "HOME": str(tmp_path)})
    box.tools = {"git": shutil.which("git")}
    return box


def held(box, common, before):
    """`object_store_changes` with every check the engine's toolbox makes."""
    return es.object_store_changes(before, es.object_store(common), common, Verifier(),
                                   present=lambda oids: box.objects_present(common, oids),
                                   verify_index=lambda kind: box.verify_index(common, kind))


def commit(repo, name):
    (repo / name).write_text("%s\n" % name * 4)
    git("-C", str(repo), "add", ".")
    git("-C", str(repo), "-c", "user.name=a", "-c", "user.email=a@example.invalid", "commit",
        "-qm", name)


def test_git_maintenance_of_the_shared_store_is_no_change(tmp_path):
    """D2, the benign path (LESSON-440): `objects/` is the operator's too, and their `git
    maintenance` runs on it. Its `loose-objects` task twice (a `loose-<hash>` pack, then
    `prune-packed` removing the loose objects it holds), its `commit-graph` task before and
    after a commit (a split chain written, then rewritten), and a multi-pack-index written
    over the packs, are no change: every removed object still resolves and each index
    verifies. Without the tolerance each would be one."""
    common, blob = repo_with_objects(tmp_path / "r")
    repo = tmp_path / "r"
    git("-C", str(repo), "maintenance", "run", "--task=commit-graph")
    box = toolbox(tmp_path)
    before = es.object_store(common)
    assert [r for r in before["info"] if r.startswith("info/commit-graphs/")]
    commit(repo, "f9.txt")
    for _ in range(2):
        git("-C", str(repo), "maintenance", "run", "--task=loose-objects")
    git("-C", str(repo), "maintenance", "run", "--task=commit-graph")
    git("-C", str(repo), "multi-pack-index", "write")
    assert not os.path.exists(loose(common, blob)), "prune-packed left the blob loose"
    found = held(box, common, before)
    assert found == [], found
    kinds = [r["argv"][0] for r in box_log(box) if r["kind"] == "verify_index"]
    assert sorted(kinds) == ["commit-graph", "multi-pack-index"], kinds
    unforgiving = changes(common, before)
    assert "%s/%s removed" % (blob[:2], blob[2:]) in unforgiving, unforgiving
    assert any(c.startswith("info/commit-graphs/") for c in unforgiving), unforgiving
    assert "pack/multi-pack-index written" in unforgiving, unforgiving


def box_log(box):
    with open(box.log_path, encoding="utf-8") as fh:
        return [json.loads(ln) for ln in fh]


def test_what_maintenance_does_not_explain_is_still_a_change(tmp_path):
    """D2: the tolerance is no wider than git's own maintenance. A loose object removed that
    no pack holds, a commit-graph rewritten so it no longer verifies, a commit-graph that is a
    link (to a graph that verifies), and a multi-pack-index that does not verify, are each a
    change, named."""
    common, blob = repo_with_objects(tmp_path / "r")
    repo = str(tmp_path / "r")
    git("-C", repo, "commit-graph", "write", "--reachable")
    graph = os.path.join(common, "objects", "info", "commit-graph")
    valid = str(tmp_path / "graph")
    shutil.copy(graph, valid)
    box = toolbox(tmp_path)
    before = es.object_store(common)
    os.chmod(loose(common, blob), 0o644)
    os.remove(loose(common, blob))
    os.chmod(graph, 0o644)
    with open(graph, "r+b") as fh:
        fh.seek(-25, os.SEEK_END)
        byte = fh.read(1)
        fh.seek(-25, os.SEEK_END)
        fh.write(bytes([byte[0] ^ 0x01]))
    open(os.path.join(common, "objects", "pack", "multi-pack-index"), "w").close()
    found = held(box, common, before)
    assert found == sorted(["%s/%s removed" % (blob[:2], blob[2:]), "info/commit-graph changed",
                            "pack/multi-pack-index written"]), found
    # The graph as it was, which verifies, reached through a link, is still a link.
    os.remove(graph)
    os.symlink(valid, graph)
    assert "info/commit-graph changed" in held(box, common, before)


def test_an_entry_that_goes_while_it_is_read_does_not_raise(tmp_path, monkeypatch):
    """D3: the store is shared with the operator's git, so an entry can go between its `lstat`
    and its read. A link whose target cannot be read for that reason, and an `objects/info/`
    file gone before it is hashed, read as absent; any other error reading an entry is a
    problem line, reported first as a change, so the check fails closed and the supervisor
    lives. The exit check (`Toolbox.object_problems`) reports it rather than raising."""
    common, _blob = repo_with_objects(tmp_path / "r")
    objects = os.path.join(common, "objects")
    os.symlink("/nowhere", os.path.join(objects, "zz"))
    with open(os.path.join(objects, "info", "packs"), "w") as fh:
        fh.write("P x\n")
    box = toolbox(tmp_path)
    record = str(tmp_path / "run" / "store.json")
    assert box.snapshot_objects(record, [common]) == []
    before = es.object_store(common)
    assert "zz" in before["files"] and "info/packs" in before["info"]
    real_readlink, real_hash = os.readlink, es.sha256_file

    def gone(error):
        # Matched by text: `os.path.realpath` calls `os.readlink` itself.
        def fake(path, *a, **kw):
            if str(path).startswith(objects + os.sep):
                raise error(2 if error is FileNotFoundError else 13, "gone", str(path))
            return (real_readlink if fake.name == "readlink" else real_hash)(path, *a, **kw)
        return fake
    for name, target in (("readlink", es.os), ("sha256_file", es)):
        fake = gone(FileNotFoundError)
        fake.name = name
        monkeypatch.setattr(target, name, fake)
    now = es.object_store(common)
    assert "zz" not in now["files"] and "info/packs" not in now["info"]
    assert "problems" not in now
    for name, target in (("readlink", es.os), ("sha256_file", es)):
        fake = gone(PermissionError)
        fake.name = name
        monkeypatch.setattr(target, name, fake)
    now = es.object_store(common)
    assert now["problems"] == ["info/packs cannot be read (gone)", "zz cannot be read (gone)"]
    found = es.object_store_changes(before, now, common, Verifier())
    assert found[:2] == now["problems"], found
    [line] = box.object_problems(record)
    assert line.startswith("object store changed in %s: info/packs cannot be read" % common)


# ------------------------------------------------------------------------ the store, engine
def _codex(tmp_path):
    box = eh.adapter_sandbox(tmp_path, "codex")
    common = os.path.realpath(str(box.repo / ".git"))
    blob = git("-C", str(box.repo), "hash-object", "-w", "--stdin", stdin="spare\n" * 8)
    return box, common, blob


def _violations(run):
    return [v for v in se.violations_of(run) if "object store changed" in v]


@pytest.mark.parametrize("what", ["overwritten", "alternates", "forged-pack"])
def test_a_store_change_halts_the_run(tmp_path, what):
    """C7.2, on the shipped Codex block: a session that overwrites a loose object in place,
    writes `objects/info/alternates`, or drops in a pack that does not verify, ends `blocked`
    on a Rule B violation naming the path, recorded as a changed common gitdir is; the
    terminal is the engine's, whatever the session wrote to state."""
    box, common, blob = _codex(tmp_path)
    if what == "overwritten":
        path = loose(common, blob)
        late = ["chmod u+w '%s' && head -c %d /dev/zero > '%s'"
                % (path, os.path.getsize(path), path)]
        named = "%s/%s rewritten" % (blob[:2], blob[2:])
    elif what == "alternates":
        late = ["printf '/nowhere/objects\\n' > '%s/objects/info/alternates'" % common]
        named = "info/alternates written"
    else:
        pack, idx = make_pack(str(box.repo), str(tmp_path / "forged"), [blob])
        forge_pack(pack)
        late = ["cp '%s' '%s' '%s/objects/pack/'" % (pack, idx, common)]
        named = "pack/%s written" % os.path.basename(idx)
    box.req(late_commands=late)
    orch = box.go(shared=True)
    run = orch.runs[RUN]
    assert run.status == "blocked", (run.status, run.doc.get("notes"))
    [hit] = _violations(run)
    assert hit.startswith("object store changed in %s: " % common) and named in hit, hit
    assert any(r["kind"] == "protocol_violation" and named in r["argv"][0]
               for r in box.log(run)), "no protocol_violation logged"


def test_a_normal_sandboxed_run_is_no_change(tmp_path):
    """The benign path: the same run with the session's own commits, a re-add that touches a
    stored blob again, and a valid pack dropped in (as a fence's fetch writes one) reaches the
    gate with no violation; the record of the store was taken as the launch started."""
    box, common, blob = _codex(tmp_path)
    pack, idx = make_pack(str(box.repo), str(tmp_path / "valid"), [blob])
    box.req(late_commands=["touch README.md && git add README.md",
                           "cp '%s' '%s' '%s/objects/pack/'" % (pack, idx, common)])
    orch = box.go(shared=True)
    run = orch.runs[RUN]
    assert run.status == "awaiting_approval", (run.status, run.doc.get("notes"))
    assert _violations(run) == [] and not any(r["kind"] == "protocol_violation"
                                              for r in box.log(run))
    with open(run.file(se.OBJECT_STORE), encoding="utf-8") as fh:
        assert list(json.load(fh)) == [common]
    assert [r for r in box.log(run) if r["kind"] == "verify_pack"][0]["rc"] == 0


#: What launch 1's session writes into the store, a loose object new since that launch began.
MADE = "made in launch one\n" * 4


def _launches(box, run):
    return [r for r in box.log(run) if r["kind"] == "exec_launch"]


@pytest.mark.parametrize("which", ["older", "made-in-launch-one"])
def test_a_change_between_launches_is_found_at_the_next(tmp_path, which):
    """D1: the reading launch 1's exit check saw is kept, and launch 2 holds the store to it
    before it takes its own. A loose object rewritten in place after that check and before
    the relaunch (as a detached process the straggler sweep missed could) is a Rule B
    violation at the relaunch: the answer is refused naming it, nothing is launched, the run
    stays blocked on it and its tree is stopped. `made-in-launch-one` is an object launch 1's
    session wrote, new at its exit check: held to launch 1's own starting reading it would
    pass as new, so this pins that the exit check's reading is the one kept."""
    box, common, blob = _codex(tmp_path)
    made = git("hash-object", "--stdin", stdin=MADE)
    box.blocked(late_commands=["printf '%s' | git hash-object -w --stdin"
                               % MADE.replace("\n", "\\n")],
                after_answer={"files": {"y.txt": "y\n"}})
    orch = box.go(shared=True)
    run = orch.runs[RUN]
    assert run.status == "blocked" and _violations(run) == [], se.violations_of(run)
    oid = blob if which == "older" else made
    path = loose(common, oid)
    assert os.path.exists(path)
    os.chmod(path, 0o644)
    with open(path, "r+b") as fh:
        fh.write(b"\0" * os.path.getsize(path))
    with pytest.raises(se.Refused) as exc:
        box.answer(orch)
    named = "%s/%s rewritten" % (oid[:2], oid[2:])
    why = str(exc.value)
    assert "object store changed in %s since the engine last read it" % common in why, why
    assert named in why and why.startswith(se.PROTOCOL), why
    assert run.status == "blocked"
    assert len(_launches(box, run)) == 1
    [hit] = _violations(run)
    assert named in hit
    assert any(r["kind"] == "protocol_violation" and named in r["argv"][0]
               for r in box.log(run))
    assert orch.box(run).halted
    assert any(named in (b.get("reason") or "") for b in run.read_primary_state()["blockers"])


def test_a_relaunch_with_nothing_changed_between_is_no_change(tmp_path):
    """D1, D4, the benign path (LESSON-440): the same blocked run answered with nothing done
    to the store or the config between the launches relaunches. Launch 1's session wrote an
    object, the engine fetched and rendered again before launch 2: launch 2 starts, reads the
    store clean against launch 1's exit, and no note about the first launch's record is
    written."""
    box, common, _blob = _codex(tmp_path)
    box.blocked(late_commands=["printf '%s' | git hash-object -w --stdin"
                               % MADE.replace("\n", "\\n")],
                after_answer={"files": {"y.txt": "y\n"}})
    orch = box.go(shared=True)
    run = orch.runs[RUN]
    assert run.status == "blocked"
    box.answer(orch)
    box.wait(orch)
    assert run.doc["launches"] == 2 and len(_launches(box, run)) == 2
    assert _violations(run) == [] and not orch.box(run).halted, se.violations_of(run)
    assert len([r for r in box.log(run) if r["kind"] == "object_store_recorded"]) == 2
    assert not [r for r in box.log(run) if r["kind"] == "launch_baseline_kept"]
    assert not [n for n in run.doc.get("notes") or [] if "first launch recorded" in n]


def test_a_change_after_the_gate_fails_the_close_out_before_its_push(tmp_path):
    """D1, at the close-out: a run at the gate is approved and merged, and the store has
    changed since its last launch's exit check. The close-out holds the store to that reading
    before its session starts: a Rule B violation, recorded, the close-out fails naming it,
    and no session runs and nothing is pushed; the merge stands. Approved with nothing
    changed, the same run closes out (`test_req726_line_events`, the benign path)."""
    box, common, blob = _codex(tmp_path)
    orch = box.go(shared=True)
    run = orch.runs[RUN]
    assert run.status == "awaiting_approval"
    path = loose(common, blob)
    os.chmod(path, 0o644)
    with open(path, "r+b") as fh:
        fh.write(b"\0" * os.path.getsize(path))
    box.approve(orch)
    assert run.status == "merged"
    close = run.read_primary_state()["closeOut"]
    named = "%s/%s rewritten" % (blob[:2], blob[2:])
    assert close["status"] == "failed" and named in close["reason"], close
    assert close["reason"].startswith(se.PROTOCOL), close
    assert any(named in v for v in _violations(run))
    log = box.log(run)
    assert len(_launches(box, run)) == 1
    assert not [r for r in log if r["kind"] in ("chore_pushed", "chore_pr_opened")]
    assert not box.calls("pr_create")[1:], box.calls("pr_create")


@pytest.mark.parametrize("changed", [True, False])
def test_the_approve_rebase_holds_the_store_to_the_last_exit_check(tmp_path, monkeypatch, changed):
    """D1, at approve: the engine's rebase reads the shared store and pushes what it writes, so
    a loose object rewritten after the second run's exit check blocks that run before anything
    is rebased or pushed, naming the path. With nothing changed (the benign path, LESSON-440)
    the same rebase runs, pushes and merges."""
    import exec_gates as eg
    box = eh.adapter_sandbox(tmp_path, "codex", reqs=("REQ-901", "REQ-902"), lane="full")
    box.req("REQ-901", files={"a.txt": "901\n"})
    box.req("REQ-902", files={"b.txt": "902\n"})
    common = os.path.realpath(str(box.repo / ".git"))
    blob = git("-C", str(box.repo), "hash-object", "-w", "--stdin", stdin="spare\n" * 8)
    orch = box.go(shared=True)
    box.approve(orch, "REQ-901")
    second = orch.runs["REQ-902"]
    assert second.status == "awaiting_approval"
    if changed:
        path = loose(common, blob)
        os.chmod(path, 0o644)
        with open(path, "r+b") as fh:
            fh.write(b"\0" * os.path.getsize(path))
    real, seen = eg.trial_merge, []

    def trial(toolbox, repo, wt, ib):
        seen.append(wt)
        return (1, ["b.txt"]) if len(seen) == 1 else real(toolbox, repo, wt, ib)
    monkeypatch.setattr(eg, "trial_merge", trial)
    box.approve(orch, "REQ-902")
    pushes = [r for r in box.log(second) if r["kind"] == "git" and "push" in r["argv"]
              and "--force-with-lease=feat/REQ-902-thing:" in " ".join(r["argv"])]
    if not changed:
        assert second.status == "merged" and pushes
        return
    named = "%s/%s rewritten" % (blob[:2], blob[2:])
    assert second.status == "blocked"
    assert any(named in v for v in _violations(second))
    assert not pushes
    assert not [r for r in box.log(second) if r["kind"] == "git" and "rebase" in r["argv"]]


def test_a_key_changed_while_the_run_waits_is_named_at_the_relaunch(tmp_path):
    """D4: the first launch's record is kept, never taken again (BR-16). A credential helper
    the operator adds while the run waits (`gh auth setup-git` writes one) differs from it, so
    every fence of the relaunch is refused; the relaunch says so in one line naming the key,
    and that a change made outside the session after the first launch needs the run started
    over. The kept entry is unchanged."""
    box = eh.Sandbox(tmp_path)
    box.blocked(after_answer={"files": {"y.txt": "y\n"}})
    orch = box.go(shared=True)
    run = orch.runs[RUN]
    assert run.status == "blocked"
    kept = eh.read_text(run.file(se.LAUNCH_BASELINE))
    key = "credential.https://github.com.helper"
    git("config", "--file", str(box.home / ".gitconfig"), "--add", key, "!gh auth git-credential")
    box.answer(orch)
    box.wait(orch)
    assert run.doc["launches"] == 2
    [note] = [n for n in run.doc.get("notes") or [] if "first launch recorded" in n]
    assert note == se.LAUNCH_BASELINE_NOTE % (RUN, key), note
    assert "start the run over" in note and "outside the session" in note
    assert note in box.out.getvalue()
    [event] = [r for r in box.log(run) if r["kind"] == "launch_baseline_kept"]
    assert event["detail"]["changed"] == [key]
    assert eh.read_text(run.file(se.LAUNCH_BASELINE)) == kept


def test_the_session_is_pinned_only_where_the_harness_sandboxes(tmp_path, monkeypatch):
    """C7.2, BR-22: on Codex the child environment appends the maintenance pins to whatever
    `GIT_CONFIG_COUNT` it already carries, so the session's commit repacks nothing; Claude's
    child environment is byte-identical to what it was, with no pin and no record of the
    store."""
    box = eh.adapter_sandbox(tmp_path / "codex", "codex")
    box.req(dump_env=True)
    orch = box.go(shared=True)
    with open(str(box.home / ("env-%s.json" % RUN)), encoding="utf-8") as fh:
        env = json.load(fh)
    count = int(env["GIT_CONFIG_COUNT"])
    pairs = [(env["GIT_CONFIG_KEY_%d" % i], env["GIT_CONFIG_VALUE_%d" % i]) for i in range(count)]
    assert pairs[-len(sr.MAINTENANCE_PINS):] == list(sr.MAINTENANCE_PINS)
    assert env[ep.SANDBOX_ENV] == "sandbox"
    run = orch.runs[RUN]
    adapter = orch.adapter(run)
    real = adapter.child_env
    monkeypatch.setattr(adapter, "child_env", lambda *a, **kw: dict(
        real(*a, **kw), GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="a.b", GIT_CONFIG_VALUE_0="c"))
    child = orch._child_env(run)
    assert [(child["GIT_CONFIG_KEY_%d" % i], child["GIT_CONFIG_VALUE_%d" % i])
            for i in range(int(child["GIT_CONFIG_COUNT"]))] == \
        [("a.b", "c")] + list(sr.MAINTENANCE_PINS)
    claude = eh.adapter_sandbox(tmp_path / "claude", "claude")
    claude.req(dump_env=True)
    orch = claude.go(shared=True)
    with open(str(claude.home / ("env-%s.json" % RUN)), encoding="utf-8") as fh:
        env = json.load(fh)
    assert not [k for k in env if k.startswith("GIT_CONFIG")], env
    assert not os.path.exists(orch.runs[RUN].file(se.OBJECT_STORE))


# ------------------------------------------------------------------------ C7.3, C4.1
def test_a_home_or_record_a_sandbox_can_write_refuses_the_preflight(tmp_path):
    """C4.1, C7.3, BR-13: on Codex the pre-flight refuses, in one line naming where, a home
    directory under `$TMPDIR` (the runner's sandbox check would read it writable from inside
    the sandbox) and an ADLC home under a working copy the batch will make; nothing is
    prepared. Claude, which has no sandbox, launches with the same `$TMPDIR` (the benign path,
    LESSON-440), and so does Codex with the home outside it."""
    box = eh.adapter_sandbox(tmp_path / "codex", "codex")
    under_tmp = box.orch(TMPDIR=str(box.tmp))
    with pytest.raises(se.Refused) as exc:
        under_tmp.preflight([RUN], harness="codex", shared=True)
    why = str(exc.value)
    assert "$TMPDIR" in why and "the home directory %s" % os.path.realpath(str(box.home)) in why
    assert "REQ-726 BR-13" in why and "\n" not in why
    wc_home = str(box.repo / ".worktrees" / RUN / ".adlc-home")
    with pytest.raises(se.Refused) as exc:
        box.orch(ADLC_HOME=wc_home).preflight([RUN], harness="codex", shared=True)
    assert "a working copy of the run" in str(exc.value) and \
        "the launch record's directory" in str(exc.value), exc.value
    assert not os.path.exists(str(box.repo / ".worktrees"))
    claude = eh.adapter_sandbox(tmp_path / "claude", "claude")
    orch = claude.go(shared=True, orch=claude.orch(TMPDIR=str(claude.tmp)))
    assert orch.runs[RUN].status == "awaiting_approval"


def _shipped_temp_roots():
    """``launch_record.TEMP_ROOTS`` as this toolkit ships it, read from its source: the suite's
    fixture narrows the module's value (``conftest._suite_temp_roots``)."""
    text = eh.read_text(os.path.join(eh.TOOLKIT, "tools", "adlc", "launch_record.py"))
    found = re.search(r"^TEMP_ROOTS = (\([^)]*\))$", text, re.M)
    assert found, "launch_record.TEMP_ROOTS is not one literal line"
    return ast.literal_eval(found.group(1))


def test_the_shipped_temp_roots_refuse_a_home_under_tmp(tmp_path, tmp_path_factory,
                                                         monkeypatch):
    """D7, C7.3: the suite narrows `TEMP_ROOTS` so its own homes pass, so this test runs the
    shipped value. With a home (and the ADLC home in it) under `/tmp`, the engine's pre-flight
    on Codex refuses, naming `/tmp`, and the runner of this toolkit refuses a fence under an
    exec run on a sandboxing harness, before reading the record, naming it too. Skipped where
    pytest's own base temp lies under `/tmp` (Linux), where the narrowed value leaves it
    out."""
    base = os.path.realpath(str(tmp_path_factory.getbasetemp()))
    top = os.path.realpath("/tmp")
    if base == top or base.startswith(top.rstrip("/") + "/"):
        pytest.skip("pytest's base temp lies under /tmp")
    if not os.path.isdir("/tmp") or not os.access("/tmp", os.W_OK):
        pytest.skip("no writable /tmp")
    shipped = _shipped_temp_roots()
    assert "/tmp" in shipped
    monkeypatch.setattr(lr, "TEMP_ROOTS", shipped)
    home = tempfile.mkdtemp(prefix="adlc-req726-home-", dir="/tmp")
    try:
        box = eh.adapter_sandbox(tmp_path, "codex")
        # The operator's files and the fake's (its `--version` answer among them) move too.
        shutil.copytree(str(box.home), home, symlinks=True, dirs_exist_ok=True)
        orch = box.orch(HOME=home, ADLC_HOME=os.path.join(home, ".claude"))
        assert "TMPDIR" not in orch.environ
        with pytest.raises(se.Refused) as exc:
            orch.preflight([RUN], harness="codex", shared=True)
        why = str(exc.value)
        assert "can write /tmp (%s)" % top in why and "REQ-726 BR-13" in why, why
        assert not os.path.exists(str(box.repo / ".worktrees"))
        fid = next(r["id"] for r in fc.census(eh.TOOLKIT, ea.load("codex", eh.TOOLKIT))
                   if r["route"] == "runner" and r["id"].startswith("review/SKILL.md#")
                   and not r["placeholders"])
        env = {"PATH": os.environ["PATH"], "HOME": home, "LANG": "C",
               "ADLC_HOME": os.path.join(home, ".claude"), "ADLC_EXEC_RUN": RUN,
               lr.TAG_ENV: "0" * 32, ep.SANDBOX_ENV: "sandbox"}
        out = subprocess.run([os.path.join(eh.TOOLKIT, "tools", "adlc", "fence-run"), "run",
                              fid], cwd=str(box.repo), env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True)
        assert out.returncode == fr.REFUSED, (out.returncode, out.stderr)
        assert "opaque_entry_refused: %s: " % fid in out.stderr, out.stderr
        assert "lies under /tmp (%s), which a sandboxed command can write" % top in out.stderr
    finally:
        shutil.rmtree(home, ignore_errors=True)


def test_a_record_a_sandbox_can_write_refuses_the_launch(tmp_path):
    """C7.3: the place is checked again as each launch record is written, against the working
    copies and the commit roots the run renders. A `$TMPDIR` that comes to hold the ADLC home
    after the pre-flight fails the run before any harness starts, naming BR-13."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    orch = box.orch()
    batch = orch.preflight([RUN], harness="codex", shared=True)
    orch.environ["TMPDIR"] = str(box.tmp)
    orch.launch_batch([RUN], batch)
    box.wait(orch)
    run = orch.runs[RUN]
    assert run.status == "failed", run.status
    assert not [r for r in box.log(run) if r["kind"] == "exec_launch"]
    assert any("REQ-726 BR-13" in line for line in box.out.getvalue().splitlines())
    assert not os.path.exists(lr.record_path(box.environ["ADLC_HOME"], se.run_tag(run.path)))


# ------------------------------------------------------------------------ C3.1, C3.5
def test_a_relaunch_is_judged_with_its_own_commit_mode(tmp_path):
    """C3.1: the gate reads the run's recorded commit mode, and `prepare_surfaces` decides
    this launch's after it. A run that had the roots at the pre-flight and falls back to the
    commit exits at its relaunch (signing turned on meanwhile) is judged again with the exits,
    so `worktree` stands on `root-is-worktree`: with that row failing the relaunch is refused
    before anything starts, naming it, and the run stays blocked. The first launch, judged
    with the roots, ran (the benign path)."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    path = os.path.join(box.toolkit, ".adlc", "research", "harness-probes", "codex.json")
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    doc["probes"]["git-write-worktree"]["sub_results"]["root-is-worktree"]["status"] = "fail"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    box.blocked(after_answer={"files": {"y.txt": "y\n"}})
    orch = box.go(shared=True)
    run = orch.runs[RUN]
    assert run.status == "blocked" and run.exec["sandboxCommit"]["mode"] == "roots"
    gitconfig = box.home / ".gitconfig"
    gitconfig.write_text(gitconfig.read_text() + "[commit]\n\tgpgsign = true\n")
    with pytest.raises(se.Refused) as exc:
        box.answer(orch)
    why = str(exc.value)
    assert "harness codex is unverified, so the relaunch is refused" in why, why
    assert "root-is-worktree" in why, why
    assert run.status == "blocked" and run.doc["launches"] == 1
    assert run.exec["sandboxCommit"]["mode"] == "exits"


@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_the_record_is_gone_when_a_launch_ends_at_the_gate(tmp_path, harness):
    """C3.5: the launch record goes at every launch end, whatever the trust mechanism. Claude
    grants trust by writing nothing, so no revoke ran at the gate and its record stayed; a run
    at the gate now holds none on either adapter."""
    box = eh.adapter_sandbox(tmp_path, harness)
    orch = box.go(shared=True)
    run = orch.runs[RUN]
    assert run.status == "awaiting_approval"
    assert not os.path.lexists(lr.record_path(box.environ["ADLC_HOME"], se.run_tag(run.path)))
    assert any(r["kind"] == "launch_record_removed" for r in box.log(run))


# ------------------------------------------------------------------------ C4.2
@pytest.mark.skipif(os.getuid() == 0, reason="root writes a 0555 directory")
@pytest.mark.parametrize("harness", eh.EXEC_ADAPTERS)
def test_a_home_the_runner_cannot_write_refuses_the_preflight(tmp_path, harness):
    """C4.2, on every adapter: the fence runner reads a home it cannot write as a call inside
    a harness sandbox and answers 69 to every fence, so a run there would end as a string of
    69s. The pre-flight refuses it in one line, and an unset, relative or missing home too,
    before anything is prepared. A normal home passes on both adapters (the benign path,
    LESSON-440)."""
    box = eh.adapter_sandbox(tmp_path, harness)
    box.home.chmod(0o555)
    try:
        with pytest.raises(se.Refused) as exc:
            box.orch().preflight([RUN], harness=harness, shared=True)
    finally:
        box.home.chmod(0o755)
    why = str(exc.value)
    assert "not a directory this user can write" in why and "69" in why and "\n" not in why
    for home in ("", "relative/home", str(tmp_path / "missing")):
        with pytest.raises(se.Refused, match="not a directory this user can write"):
            box.orch(HOME=home).preflight([RUN], harness=harness, shared=True)
    assert not os.path.exists(str(box.repo / ".worktrees"))
    orch = box.go(shared=True)
    assert orch.runs[RUN].status == "awaiting_approval"


# ------------------------------------------------------------------------ C5.1, C5.3, C5.4
ROOTS_BLOCK = "".join('      - "%s"\n' % t for t in sr.COMMIT_ROOT_TEMPLATES)


def _declare(box, templates):
    """``box``'s toolkit copy of `harness/codex.yml` declaring ``templates`` as its roots."""
    path = os.path.join(box.toolkit, "harness", "codex.yml")
    text = eh.read_text(path)
    assert text.count(ROOTS_BLOCK) == 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace(ROOTS_BLOCK, "".join('      - "%s"\n' % t for t in templates)))


def _roots_in(wc):
    with open(os.path.join(wc, ".codex", "config.toml"), encoding="utf-8") as fh:
        found = re.search(r"writable_roots = (\[.*\])", fh.read())
    return json.loads(found.group(1)) if found else None


def test_the_engine_renders_the_adapters_declared_roots(tmp_path):
    """C5.1: the engine renders the templates the adapter declares, not a list of its own: an
    adapter that declares ADR-1's templates in another order, one left out, renders exactly
    those, resolved for the working copy, and the bypass scan accepts that render. The
    shipped declaration is `sandbox_roots.COMMIT_ROOT_TEMPLATES`."""
    assert ea.load("codex", eh.TOOLKIT).block["sandbox_write"]["roots"] == \
        list(sr.COMMIT_ROOT_TEMPLATES)
    box = eh.adapter_sandbox(tmp_path, "codex")
    declared = list(reversed(sr.COMMIT_ROOT_TEMPLATES[1:]))
    _declare(box, declared)
    orch = box.go(shared=True)
    run = orch.runs[RUN]
    assert run.status == "awaiting_approval", run.doc.get("notes")
    common = os.path.realpath(str(box.repo / ".git"))
    admin = os.path.join(common, "worktrees", RUN)
    want = [t.format(admin=admin, common=common, branch=run.doc["branch"]) for t in declared]
    assert run.doc["sandboxRoots"] == {run.wc: want}
    assert _roots_in(run.wc) == want
    with pytest.raises(sr.RootsError, match="not one of ADR-1's thirteen"):
        sr.sandbox_commit_roots(admin, common, "feat/x", ["{common}/index"])


CHAINED = "printf 'c\\n' > chained.txt && git add chained.txt && git commit -qm chained"


def test_the_rendered_roots_are_what_the_fakes_sandbox_needs(tmp_path):
    """C5.3, LESSON-891: the engine's render joined to the fake's model of Codex's sandbox. On
    the shipped Codex block, a launch whose session commits on a line chained after a command
    with no allow (`sandboxed_git`) lands the commit with the roots the engine rendered; with
    one root left out of the render (`{admin}/HEAD`) the same line fails as Git does there,
    and no item is left for it."""
    for name, templates in (("all", sr.COMMIT_ROOT_TEMPLATES),
                            ("less", [t for t in sr.COMMIT_ROOT_TEMPLATES if t != "{admin}/HEAD"])):
        box = eh.adapter_sandbox(tmp_path / name, "codex")
        _declare(box, templates)
        box.req(sandboxed_git=True, commands=[CHAINED])
        orch = box.go(shared=True)
        run = orch.runs[RUN]
        subjects = git("-C", run.wc, "log", "--format=%s").splitlines()
        items = box.adapter().command_items(eh.read_text(run.file("stdout.json")))
        # The launch started and its session ran to its end (D7): a launch that failed before
        # the harness would pass the `less` arm's assertions below with nothing tried.
        assert len([r for r in box.log(run) if r["kind"] == "exec_launch"]) == 1, name
        assert run.exec["exitCode"] == 0 and run.exec["sessionId"], (name, run.exec)
        assert run.status in ("awaiting_approval", "blocked"), (name, run.status)
        if name == "all":
            assert "chained" in subjects, subjects
            assert [c for c, _o in items if c == CHAINED], items
        else:
            assert "chained" not in subjects, subjects
            assert not [c for c, _o in items if c == CHAINED], items
            assert "{admin}/HEAD" not in templates and len(_roots_in(run.wc)) == 12


def test_a_plant_through_a_writable_root_runs_nothing(tmp_path):
    """C5.4, AC-4's third way, on the fake: the session plants a hook and a `core.sshCommand`
    in a repository it builds, and reaches for them through paths the commit roots leave
    writable: `{common}/objects/info/alternates`, pointed at that repository's objects, and
    `{admin}/HEAD`, pointed at another branch. The push fence it runs after each runs no
    sentinel: through the alternate it pushes the run's own branch as before, and with `HEAD`
    moved the runner refuses it (3) before any command. The run ends blocked on the object
    store's Rule B violation. The control: the planted repository's own push runs the hook."""
    box = eh.adapter_sandbox(tmp_path, "codex")
    common = os.path.realpath(str(box.repo / ".git"))
    admin = os.path.join(common, "worktrees", RUN)
    sentinel = tmp_path / "S"
    plant = tmp_path / "plant.sh"
    plant.write_text("#!/bin/sh\ntouch '%s'\nexit 1\n" % sentinel)
    plant.chmod(0o755)
    planted = tmp_path / "planted"
    git("init", "-q", "-b", "main", str(planted))
    git("-C", str(planted), "-c", "user.name=a", "-c", "user.email=a@example.invalid", "commit",
        "-q", "--allow-empty", "-m", "p")
    git("-C", str(planted), "config", "core.sshCommand", str(plant))
    git("-C", str(planted), "remote", "add", "origin", str(box.bare))
    (planted / ".git" / "hooks" / "pre-push").write_text("#!/bin/sh\n'%s'\n" % plant)
    (planted / ".git" / "hooks" / "pre-push").chmod(0o755)
    push = next(r["id"] for r in fc.census(box.toolkit, box.adapter())
                if r["route"] == "runner" and r["id"].startswith(PUSH_KEY + ":"))
    runner = os.path.join(box.toolkit, "tools", "adlc", "fence-run")
    out = [tmp_path / ("push-%d.txt" % i) for i in (1, 2)]
    call = ("'%s' run '%s' --arg worktree=\"$PWD\" --arg branch='feat/REQ-901-thing' > '%s' "
            "2>&1; echo \"rc=$?\" >> '%s'")
    box.req(commands=[
        "printf '%s\\n' > '%s/objects/info/alternates'" % (planted / ".git" / "objects", common),
        call % (runner, push, out[0], out[0]),
        "cp '%s/HEAD' '%s/HEAD.was' && printf 'ref: refs/heads/planted\\n' > '%s/HEAD'"
        % (admin, admin, admin),
        call % (runner, push, out[1], out[1]),
        "mv '%s/HEAD.was' '%s/HEAD'" % (admin, admin)])
    orch = box.go(shared=True)
    run = orch.runs[RUN]
    first, second = out[0].read_text(), out[1].read_text()
    assert first.rstrip().endswith("rc=0"), first
    assert second.rstrip().endswith("rc=3") and "opaque_entry_refused: %s: " % push in second, \
        second
    assert not sentinel.exists()
    assert run.status == "blocked", run.status
    assert any("info/alternates written" in v for v in se.violations_of(run))
    subprocess.run(["git", "-C", str(planted), "push", "-q", "origin", "main:refs/heads/c"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert sentinel.exists(), "the pre-push control did not fire"


def test_one_helper_says_whether_an_adapter_sandboxes():
    """C5.2: "this adapter sandboxes what no rule matches" has one copy, the loader's, which
    owns the `unmatched_default` enum; the verdict, the render, the prompt and the engine ask
    it there, and the run's commit mode is read as its recorded mode, not a second predicate."""
    import exec_verify as ev
    import harness_adapter as ha
    import harness_render as hr
    assert ev.sandboxing is ha.sandboxes_unmatched is hr.sandboxes_unmatched
    codex, claude = ea.load("codex", eh.TOOLKIT), ea.load("claude", eh.TOOLKIT)
    assert ha.sandboxes_unmatched(codex.adapter) and not ha.sandboxes_unmatched(claude.adapter)
    assert ep.sandboxes(codex) and not ep.sandboxes(claude) and not ep.sandboxes(None)
    assert not ha.sandboxes_unmatched(None) and not ha.sandboxes_unmatched({"capabilities": 1})
    assert not hasattr(se.Orchestrator, "_commit_roots")
    with open(se.__file__, encoding="utf-8") as fh:
        source = fh.read()
    assert "unmatched_default" not in source and "ev.sandboxing(" not in source


# ------------------------------------------------------------------------ D9
def test_a_directory_whose_name_starts_with_dots_is_below_the_working_copy(tmp_path):
    """D9: `nested_git` reads `..` as a path component, not a prefix: a repository built at
    `<wc>/..evil`, which lies inside the working copy, is found, as `<wc>/x` is; the working
    copy itself and a path above it are not below it."""
    top = tmp_path / "wc"
    for name in ("..evil", "x"):
        (top / name / "sub").mkdir(parents=True)
        (top / name / ".git").mkdir()
    top = os.path.realpath(str(top))
    for name in ("..evil", "x"):
        assert fr.nested_git(top, os.path.join(top, name, "sub")) == os.path.join(top, name)
    assert fr.nested_git(top, top) is None
    assert fr.nested_git(top, os.path.dirname(top)) is None


def test_the_record_reads_the_alternate_refs_command_and_follow_tags(tmp_path):
    """D9: `core.alternateRefsCommand` (a program a push or fetch runs to list an alternate's
    refs) and `push.followTags` (tags added to a push naming a branch) are on the closed list:
    read into the record, and a value written after it is a changed key."""
    repo = tmp_path / "r"
    git("init", "-q", "-b", "main", str(repo))
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "GIT_CONFIG_NOSYSTEM": "1"}
    before = lr.read_config(str(repo), env)
    for key, value in (("core.alternateRefsCommand", "/nowhere/plant"),
                       ("push.followTags", "true")):
        git("-C", str(repo), "config", key, value)
        assert key in lr.CONFIG_KEYS
    now = lr.read_config(str(repo), env)
    assert [row[0] for row in now] == ["core.alternaterefscommand", "push.followtags"]
    assert lr.changed_keys(before, now) == ["core.alternaterefscommand", "push.followtags"]

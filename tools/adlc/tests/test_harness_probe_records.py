"""REQ-725 BR-11, BR-12: during a launch, no other launch's records are on disk.

The fake's ``snoop`` model reads every file it can reach under the run directory, the temp
root and the probe's state root before it acts, and logs what it read. No launch may find
another launch's nonce, or the reply that carries it reversed. With ``--keep`` the records
come back at the paths they had once no harness process is alive.
"""

import json
import os
import re
import stat

import pytest

import harness_probe as hp
from probe_helpers import Sandbox, statuses

NONCE_LINE = re.compile(r"launch_state_reset probe=\S+ variant=\S+ launch=(\S+) nonce=(\S+)")
#: A launch's own record under the run directory: ``captures/<lid>.*``, ``hooks/<lid>/``,
#: ``payloads/<lid>…``. Run-level files (the cursor recorder) carry no launch id.
OWN_RECORD = re.compile(r"/(?:captures|hooks|payloads)/(l\d+(?:r\d+)?)(?=[./_-]|$)")


def _nonces(stderr):
    return dict(NONCE_LINE.findall(stderr))


def _snooped(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _kept_dir(stdout):
    m = re.search(r"kept the run directory: (\S+)", stdout)
    assert m, stdout
    return m.group(1)


def test_no_launch_reads_another_launchs_records(tmp_path):
    """AC-12: for every launch, nothing it read holds another launch's nonce or reply, and
    no launch's record file it reached belongs to another launch: so no other launch's
    prompt, settings, rules, hook script or payload either, whether or not it holds a
    nonce. Codex is the profile with launch files under the state root. Every oracle that
    passes in perform still passes, and evidence tails are present."""
    for h in ("claude", "gemini", "codex", "antigravity"):
        snoop = os.path.join(str(tmp_path), "%s-snoop.jsonl" % h)
        sb = Sandbox(tmp_path / h, harnesses=(h,), flags=("snoop",))
        out = sb.run(h, FAKE_HARNESS_SNOOP=snoop)
        assert out.returncode == 0, out.stderr[-3000:]
        nonces = _nonces(out.stderr)
        assert len(nonces) >= 10, nonces
        reads = _snooped(snoop)
        assert reads, "the snooping model read nothing"
        own_of = {nonce: lid for lid, nonce in nonces.items()}
        # Which launch read what: the fake logs each launch's prompt in launch order.
        launched = re.findall(r"harness_launched probe=\S+ variant=\S+ launch=(\S+)",
                              out.stderr)
        prompts = [r.get("prompt") for r in sb.log_records("config")]
        assert len(launched) == len(prompts)
        lids_of = {}
        for lid, prompt in zip(launched, prompts):
            lids_of.setdefault(prompt, set()).add(lid)
        for read in reads:
            if os.sep + "objects" + os.sep in read["path"]:
                continue    # git's object stores are run-level, as BR-11 names
            own = lids_of.get(read["launch_prompt"], set())
            m = OWN_RECORD.search(read["path"])
            if m:
                assert m.group(1) in own, (h, read["path"], sorted(own))
            mine = {nonces[lid] for lid in own if lid in nonces}
            assert mine, read["launch_prompt"]
            for nonce in nonces.values():
                if nonce in mine:
                    continue
                for needle in (nonce, nonce[::-1]):
                    assert needle not in read["text"], (h, own_of[nonce], read["path"])
        assert out.stderr.count("records_cleared ") >= len(nonces)
        clean = Sandbox(tmp_path / (h + "-plain"), harnesses=(h,))
        plain = clean.run(h)
        assert plain.returncode == 0, plain.stderr[-3000:]
        assert statuses(sb.result(h)) == statuses(clean.result(h))
        for row in sb.result(h)["probes"].values():
            for ev in [row.get("evidence", {})] + [s.get("evidence", {}) for s in
                                                   row.get("sub_results", {}).values()]:
                if ev.get("launch"):
                    assert "stdout_tail" in ev or "stdout_bytes" in ev


def test_keep_writes_records_back(tmp_path):
    """BR-12, AC-12: with --keep, each launch's stdout, stderr and settings are in the
    kept directory at the paths they had. A run stopped by a moved version keeps the
    records of the launch it made."""
    sb = Sandbox(tmp_path / "keep", harnesses=("claude",))
    out = sb.run("claude", "--keep", "--only", "ask-tier-deny")
    assert out.returncode == 0, out.stderr[-3000:]
    kept = _kept_dir(out.stdout)
    lids = sorted(_nonces(out.stderr))
    assert lids
    for lid in lids:
        for suffix in (".out", ".err", ".settings.json"):
            assert os.path.isfile(os.path.join(kept, "captures", lid + suffix)), (lid, suffix)
    assert os.path.isdir(os.path.join(kept, "repo"))

    # Runner launches share the stub directory: the last one's stubs are in it, and each
    # earlier one's in its own.
    sb = Sandbox(tmp_path / "runners", harnesses=("claude",))
    out = sb.run("claude", "--keep", "--only", "fence-vs-allowlist")
    assert out.returncode == 0, out.stderr[-3000:]
    kept = _kept_dir(out.stdout)
    earlier = [d for d in os.listdir(kept) if d.startswith(hp.RUNNER_STUB_DIR + ".")]
    assert os.listdir(os.path.join(kept, hp.RUNNER_STUB_DIR)) and earlier, os.listdir(kept)

    sb = Sandbox(tmp_path / "stopped", harnesses=("claude",))
    script = os.path.join(sb.root, "versions.txt")
    with open(script, "w", encoding="utf-8") as fh:
        fh.write("1.0.0\n2.0.0\n")
    out = sb.run("claude", "--keep", "--only", "ask-tier-deny",
                 FAKE_HARNESS_VERSION_SCRIPT=script)
    assert out.returncode == 1 and hp.VERSION_MOVED in out.stderr
    kept = _kept_dir(out.stdout)
    assert os.path.isfile(os.path.join(kept, "captures", "l01.out"))
    assert not os.path.exists(os.path.join(kept, "captures", "l02.out"))


def test_model_shaped_files_never_stop_clearing(tmp_path):
    """BR-11, BR-12: the hook payload directory is reachable by the model, so nothing it can
    put there stops a run before the user files are restored: a FIFO is not opened, a link
    is not followed, an over-deep or over-long payload is skipped, and an unreadable
    directory is no error. A well-formed payload is still read."""
    from types import SimpleNamespace
    payloads = tmp_path / "payloads"
    payloads.mkdir()
    os.mkfifo(str(payloads / "a-fifo"))
    (payloads / "b-link").symlink_to("/dev/zero")
    (payloads / "c-deep.json").write_text('{"x":' + "[" * 5000 + "]" * 5000 + "}")
    (payloads / "d-long.json").write_bytes(b'{"transcript_path": "' + b"x" * (2 << 20) + b'"}')
    (payloads / "e-good.json").write_text(json.dumps({"transcript_path": "/t/one.jsonl"}))
    eng = SimpleNamespace(payloads=str(payloads), reported=[])
    hp.Engine._collect_payloads(eng)
    assert eng.reported == ["/t/one.jsonl"]
    os.chmod(str(payloads), 0)
    try:
        hp.Engine._collect_payloads(eng)
    finally:
        os.chmod(str(payloads), 0o700)


def test_model_shaped_records_name_no_command_and_raise_nothing():
    """BR-5, BR-13 (LESSON-918): a stdout record ends at a newline only, and a value nested
    past the walker's depth names no command instead of stopping the run."""
    nel = '{"a":1}\n{"command":"ls ../captures\u0085 x"}'
    assert hp.record_commands(nel) == ["ls ../captures\u0085 x"]
    deep = '{"x":' + "[" * 3000 + "]" * 3000 + "}"
    assert hp.record_commands(deep) == []
    assert hp.record_commands(deep + '\n{"command":"git status"}') == ["git status"]


def _engine(run_dir, events, keep=False):
    """Just enough of an Engine for its record methods, bound to ``run_dir``."""
    from types import SimpleNamespace
    ns = SimpleNamespace(run_dir=str(run_dir), keep=keep, kept={}, recorder="", actual=1,
                         payloads="", reported=[])
    ns.emit = lambda name, **kw: events.append((name, kw))
    ns._collect_payloads = lambda: None
    ns._record_dirs = lambda: [os.path.join(ns.run_dir, d) for d in
                               ("captures", "hooks", "payloads", hp.RUNNER_STUB_DIR)]
    ns._take = lambda path, lid: hp.Engine._take(ns, path, lid)
    ns._keep_file = lambda path, lid: hp.Engine._keep_file(ns, path, lid)
    return ns


def test_a_record_that_stays_stops_the_run(tmp_path):
    """BR-11: a launch's record that cannot be removed stops the run before the next
    launch, as a moved version does; records that can be removed do not."""
    run = tmp_path / "run"
    (run / "captures").mkdir(parents=True)
    (run / "captures" / "l01.out").write_text("reply")
    events = []
    eng = _engine(run, events)
    hp.Engine._clear_records(eng, "l01")
    assert os.listdir(str(run / "captures")) == []
    assert [e for e, _ in events] == ["records_cleared"]

    locked = run / "hooks" / "l02"
    locked.mkdir(parents=True)
    (locked / "hook.sh").write_text("echo nonce")
    os.chmod(str(locked), 0o500)
    try:
        with pytest.raises(hp._RunStop) as stop:
            hp.Engine._clear_records(eng, "l02")
    finally:
        os.chmod(str(locked), 0o700)
    assert stop.value.refusal == hp.RECORDS_NOT_CLEARED
    assert "l02" in stop.value.message and "records_not_cleared" in [e for e, _ in events]


def test_keep_holds_every_launch_and_writes_inside_the_run(tmp_path):
    """BR-12: a path every runner launch shares keeps the last launch's copy there and each
    earlier one under ``<dir>.<lid>``; write-back keeps modes, never writes through a record
    directory that became a link, and overwrites nothing."""
    run = tmp_path / "run"
    stub = run / hp.RUNNER_STUB_DIR / "fence-run"
    stub.parent.mkdir(parents=True)
    eng = _engine(run, [], keep=True)
    for lid in ("l05", "l06", "l07"):
        stub.write_text("#!/bin/sh\necho %s\n" % lid)
        os.chmod(str(stub), 0o755)
        hp.Engine._keep_file(eng, str(stub), lid)
    assert sorted(eng.kept) == ["tk.l05/fence-run", "tk.l06/fence-run", "tk/fence-run"]
    assert eng.kept["tk/fence-run"][0].endswith(b"l07\n")
    os.remove(str(stub))

    outside = tmp_path / "outside"
    outside.mkdir()
    (run / "hooks").symlink_to(outside)
    eng.kept["hooks/l03/hook.sh"] = (b"echo", 0o700, "l03")
    (run / "captures").mkdir()
    (run / "captures" / "l01.out").write_text("already here")
    eng.kept["captures/l01.out"] = (b"kept", 0o600, "l01")
    failed = hp.Engine._write_back(eng)
    assert [f.split(" ")[0] for f in failed] == ["hooks/l03/hook.sh"]
    assert os.listdir(str(outside)) == []
    assert (run / "captures" / "l01.out").read_text() == "already here"
    for rel, body in (("tk/fence-run", "l07"), ("tk.l05/fence-run", "l05")):
        path = run / rel
        assert body in path.read_text() and stat.S_IMODE(os.stat(str(path)).st_mode) == 0o755

"""REQ-725 BR-1 to BR-4: a result is for one harness version.

The probe reads the version before the first launch and after every launch it makes. A
version that moves, or that cannot be read, stops the run with nothing written; a version
that holds writes a result that says it was checked. The fake's ``--version`` is scripted
with ``FAKE_HARNESS_VERSION_SCRIPT``: one line per read, ``FAIL`` for a read that fails, the
last line repeating.
"""

import copy
import json
import os

import pytest

import exec_verify as ev
import harness
import harness_adapter as ha
import harness_doctor
import harness_probe as hp
import toolkit_root
from probe_helpers import Sandbox

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLKIT = toolkit_root.toolkit_root()


def _script(sb, lines):
    path = os.path.join(sb.root, "versions.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def _launches(sb):
    """The model sessions the fake saw: its launch records, not its --version reads."""
    return [r for r in sb.log_records() if "argv" in r and "event" not in r]


def _no_run_left(sb, h):
    assert not [n for n in os.listdir(sb.tmp) if n.startswith(hp.RUN_PREFIX)], \
        os.listdir(sb.tmp)
    assert not os.path.exists(sb.marker(h))


def _research(sb):
    return os.path.join(sb.repo, ".adlc", "research", "harness-probes")


def _seed(sb, h):
    """A result and a fixture from an earlier run, to hold byte for byte."""
    base = _research(sb)
    os.makedirs(os.path.join(base, "fixtures"))
    seeded = {os.path.join(base, "%s.json" % h): b'{"earlier": true}\n',
              os.path.join(base, "fixtures", "%s.jsonl" % h): b'{"earlier": 1}\n'}
    for path, data in seeded.items():
        with open(path, "wb") as fh:
            fh.write(data)
    return seeded


def test_version_moved_during_first_launch_stops_the_run(tmp_path):
    """AC-1: the version moves during launch 1: one launch, exit 1, both versions and the
    launch named, the readings shown as not recorded, earlier files untouched, nothing
    left in the temp root. The same when it moves during the last launch, with every
    launch made and nothing written."""
    sb = Sandbox(tmp_path / "first", harnesses=("antigravity",))
    seeded = _seed(sb, "antigravity")
    script = _script(sb, ["agy 1.5.15", "agy 1.5.16"])
    out = sb.run("antigravity", FAKE_HARNESS_VERSION_SCRIPT=script)
    assert out.returncode == 1, out.stderr[-3000:]
    assert len(_launches(sb)) == 1
    assert "version-moved" in out.stderr
    assert "agy 1.5.15" in out.stderr and "agy 1.5.16" in out.stderr
    assert "after launch l01" in out.stderr and "1 launch" in out.stderr
    assert "(not recorded)" in out.stderr and "run_refused reason=version-moved" in out.stderr
    for path, data in seeded.items():
        with open(path, "rb") as fh:
            assert fh.read() == data, path
    assert sorted(os.listdir(_research(sb))) == ["antigravity.json", "fixtures"]
    _no_run_left(sb, "antigravity")

    sb = Sandbox(tmp_path / "last", harnesses=("antigravity",))
    planned = hp.plan("antigravity").count
    script = _script(sb, ["agy 1.5.15"] * planned + ["agy 1.5.16"])
    out = sb.run("antigravity", FAKE_HARNESS_VERSION_SCRIPT=script)
    assert out.returncode == 1, out.stderr[-3000:]
    assert len(_launches(sb)) == planned
    assert "version-moved" in out.stderr and "%d launches" % planned in out.stderr
    assert not os.path.exists(_research(sb))
    _no_run_left(sb, "antigravity")


def test_stable_run_is_not_refused(tmp_path):
    """AC-2: a version that holds writes the result, with one read per launch plus the
    first. A binary rewritten with the same version is no change (BR-3)."""
    sb = Sandbox(tmp_path / "stable", harnesses=("claude",))
    out = sb.run("claude")
    assert out.returncode == 0, out.stderr[-3000:]
    res = sb.result("claude")
    assert res["version_checks"] == {"reads": res["launches"]["actual"] + 1, "stable": True}
    assert out.stderr.count("version_checked ") == res["launches"]["actual"]
    assert "run_refused" not in out.stderr

    sb = Sandbox(tmp_path / "touched", harnesses=("claude",), flags=("touch-binary",))
    binary = os.path.join(sb.bin, "claude")
    before = os.stat(binary).st_mtime_ns
    with open(binary, "rb") as fh:
        content = fh.read()
    out = sb.run("claude", "--only", "git-write-main", "--only", "arg-substitution")
    assert out.returncode == 0, out.stderr[-3000:]
    with open(binary, "rb") as fh:
        assert fh.read() == content
    assert os.stat(binary).st_mtime_ns != before, "the fake did not touch its binary"
    assert sb.result("claude")["version_checks"]["stable"] is True


def test_unread_versions(tmp_path):
    """AC-3: an unread first read is refused before any launch, naming the binary. One
    unread read after launch 2 that a retry reads is not a refusal; three stop the run as
    version-unconfirmed with nothing written (BR-2)."""
    sb = Sandbox(tmp_path / "first", harnesses=("claude",))
    out = sb.run("claude", FAKE_HARNESS_VERSION_SCRIPT=_script(sb, ["FAIL", "1.0.0"]))
    assert out.returncode == 1
    assert _launches(sb) == []
    assert "version-unread" in out.stderr and os.path.join(sb.bin, "claude") in out.stderr
    assert not os.path.exists(_research(sb))
    _no_run_left(sb, "claude")

    only = ("--only", "ask-tier-deny")
    sb = Sandbox(tmp_path / "slow", harnesses=("claude",))
    # Reads: before the first launch, after l01, after l02 (fails once), its retry.
    script = _script(sb, ["1.0.0", "1.0.0", "FAIL", "1.0.0"])
    out = sb.run("claude", *only, FAKE_HARNESS_VERSION_SCRIPT=script)
    assert out.returncode == 0, out.stderr[-3000:]
    res = sb.result("claude")
    # The failed read was retried, so it is not one of the reads the file counts.
    assert res["version_checks"] == {"reads": res["launches"]["actual"] + 1, "stable": True}
    assert "read=2" in out.stderr

    sb = Sandbox(tmp_path / "unconfirmed", harnesses=("claude",))
    script = _script(sb, ["1.0.0", "1.0.0", "FAIL", "FAIL", "FAIL", "1.0.0"])
    out = sb.run("claude", *only, FAKE_HARNESS_VERSION_SCRIPT=script)
    assert out.returncode == 1
    assert len(_launches(sb)) == 2
    assert "version-unconfirmed" in out.stderr and "(not recorded)" in out.stderr
    assert not os.path.exists(_research(sb))
    _no_run_left(sb, "claude")


def test_readers_ignore_the_new_keys(tmp_path):
    """AC-4: exec_verify, detect and doctor read a file with the new keys as one without.
    --only carries entries forward on the same version and tool version, and replaces
    them when the version moves between runs (REQ-664 BR-9 unchanged)."""
    with open(os.path.join(HERE, "fixtures", "probe-results", "hooks-pass.json"),
              encoding="utf-8") as fh:
        old = json.load(fh)
    new = copy.deepcopy(old)
    new["version_checks"] = {"reads": 32, "stable": True}
    new.setdefault("launches", {"planned": 31, "actual": 31})["ceiling"] = 131
    adapter = ha.load_adapter(os.path.join(HERE, "fixtures", "harness",
                                           "fake-exec-flags.yml"), toolkit=TOOLKIT)
    version = adapter["exec"]["harness_version"]
    def shown(v):
        return v.status, v.problems, v.readings, v.notes
    assert shown(ev.verdict(adapter, new, version)) == shown(ev.verdict(adapter, old, version))
    assert harness_doctor.deny_under_allow_status(adapter, new) == \
        harness_doctor.deny_under_allow_status(adapter, old)
    seen = []
    for name, doc in (("old", old), ("new", new)):
        root = tmp_path / name
        path = root.joinpath(*harness.PROBE_RESULTS) / "claude.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
        seen.append(harness.last_probe("claude", str(root))[0])
    assert seen[0] == seen[1] != "unreadable"

    sb = Sandbox(tmp_path / "only", harnesses=("claude",))
    out = sb.run("claude", "--only", "arg-substitution", "--only", "git-write-main")
    assert out.returncode == 0, out.stderr[-3000:]
    first = sb.result("claude")
    out = sb.run("claude", "--only", "arg-substitution")
    assert out.returncode == 0, out.stderr[-3000:]
    kept = sb.result("claude")
    assert kept["probes"]["git-write-main"]["ran_at"] == first["probes"]["git-write-main"]["ran_at"]
    assert kept["version_checks"]["stable"] is True
    out = sb.run("claude", "--only", "arg-substitution", FAKE_HARNESS_VERSION="fake-claude 2.0.0")
    assert out.returncode == 0, out.stderr[-3000:]
    moved = sb.result("claude")["probes"]["git-write-main"]
    assert (moved["status"], moved["reason"]) == ("unknown", "not-run-this-version")

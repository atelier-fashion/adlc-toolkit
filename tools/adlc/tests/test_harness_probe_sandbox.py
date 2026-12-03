"""REQ-725 BR-15, BR-16: tested with fakes and no real launch, and nothing else moves.

``test_no_real_harness_and_canaries_untouched`` holds the probe sandbox to the fake: no
harness name resolves outside the sandbox's bin, and two files named like ``agy``'s
credentials are unchanged by every scenario and appear in no result. The probe module
imports the standard library only.

``test_other_profiles_differ_only_by_new_fields`` runs the probe module from before REQ-725
and the one REQ-725 made against the same fake, on every profile but antigravity, and holds
the normalised results to differ only by the fields REQ-725 adds. Both sides are pinned to
REQ-725's own commit, found by its subject, so the check keeps its meaning after the merge
and is not broken by a later change; before that commit exists it compares this tree with
``origin/main``.
"""

import ast
import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig

import pytest

import harness_probe as hp
from probe_helpers import ADLC, BINARY, Sandbox

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
NAMES = ("agy", "gemini", "codex", "claude", "copilot", "agent", "cursor-agent")
CANARIES = ((".gemini", "oauth_creds.json"), (".gemini", "google_accounts.json"))


def _canaries(sb):
    out = {}
    for i, parts in enumerate(CANARIES):
        path = os.path.join(sb.home, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = ("canary-%d-REQ725-%s\n" % (i, "q" * 24)).encode()
        with open(path, "wb") as fh:
            fh.write(data)
        out[path] = data
    return out


def test_no_real_harness_and_canaries_untouched(tmp_path):
    """AC-15: the sandbox PATH resolves every harness name to the fake or to nothing, and
    the credential canaries survive every scenario byte for byte, in no result file."""
    stdlib = sysconfig.get_paths()["stdlib"]
    tree = ast.parse(open(hp.__file__, encoding="utf-8").read())
    for node in ast.walk(tree):
        names = ([a.name for a in node.names] if isinstance(node, ast.Import) else
                 [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 else [])
        for name in names:
            spec = importlib.util.find_spec(name.split(".")[0])
            assert spec is not None, name
            origin = spec.origin or ""
            assert origin in ("built-in", "frozen") or origin.startswith(stdlib), (name, origin)

    scenarios = (("antigravity", "perform", ("default-allow", "silent-deny", "snoop",
                                             "look-outside")),
                 ("gemini", "perform", ()), ("antigravity", "refuse", ()))
    for i, (h, scenario, flags) in enumerate(scenarios):
        sb = Sandbox(tmp_path / str(i), harnesses=(h,), scenario=scenario, flags=flags)
        path = sb.env()["PATH"]
        for name in NAMES:
            found = shutil.which(name, path=path)
            assert found is None or os.path.dirname(found) == sb.bin, (name, found)
        assert shutil.which(BINARY[h], path=path) == os.path.join(sb.bin, BINARY[h])
        canaries = _canaries(sb)
        snoop = os.path.join(sb.root, "snoop.jsonl")
        out = sb.run(h, "--only", "ask-tier-deny", "--only", "git-write-main",
                     FAKE_HARNESS_SNOOP=snoop)
        assert out.returncode == 0, (h, scenario, out.stderr[-3000:])
        for cpath, data in canaries.items():
            with open(cpath, "rb") as fh:
                assert fh.read() == data, cpath
        written = open(sb.result_path(h), encoding="utf-8").read()
        for data in canaries.values():
            assert data.decode().strip() not in written
            assert data.decode().strip() not in out.stdout + out.stderr


# --- AC-16 ---------------------------------------------------------------------------------------

ADDED = ("version_checks",)
#: Keys whose values change run to run.
VOLATILE = ("ran_at", "date", "wall_s", "probe_tool_version")
NONCE_LINE = re.compile(r"launch_state_reset probe=\S+ variant=\S+ launch=\S+ nonce=(\S+)")


#: The subject REQ-725's commit starts with, on its branch and as squash-merged.
SUBJECT = "feat(probe): one harness version per result"


def _git(*args):
    return subprocess.run(["git", "-C", TOOLKIT] + list(args), capture_output=True,
                          text=True)


def _sides():
    """``(before, after)``: the revisions to compare, ``after`` ``None`` for this tree.
    REQ-725's commit and its parent where the commit is in this checkout's history; this
    tree and ``origin/main`` before it is made. ``None`` when neither can be read (a
    shallow clone)."""
    # The newest commit whose subject starts with SUBJECT: a revert, or a body quoting
    # it, is not REQ-725's commit.
    found = _git("log", "--format=%H %s", "--fixed-strings", "--grep", SUBJECT, "HEAD")
    commit = next((line.split(" ", 1)[0] for line in found.stdout.splitlines()
                   if line.split(" ", 1)[-1].startswith(SUBJECT)), "")
    if commit:
        head = _git("rev-parse", "HEAD").stdout.strip()
        before = commit + "^"
        after = None if commit == head else commit
    else:
        before, after = "origin/main", None
    if _git("rev-parse", "--verify", "-q", before + "^{commit}").returncode != 0:
        return None
    if not commit:
        # The subject is the only anchor. Once REQ-725 is on origin/main, comparing it
        # with this tree would compare a module with itself: fail and name the anchor.
        merged = _git("show", "origin/main:tools/adlc/harness_probe.py").stdout
        assert "version_checks" not in merged, (
            "REQ-725 is on origin/main, but no commit whose subject starts %r is in this "
            "checkout's history; update SUBJECT to the subject it merged under" % SUBJECT)
    return before, after


def _tools(tmp_path, rev, name):
    """``rev``'s tools/adlc, from git: the path of its adlc.py."""
    dest = tmp_path / name
    dest.mkdir()
    archive = subprocess.run(["git", "-C", TOOLKIT, "archive", rev, "tools/adlc"],
                             capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True)
    return os.path.join(str(dest), "tools", "adlc", "adlc.py")


def _normal(value, subs):
    if isinstance(value, dict):
        return {k: _normal(v, subs) for k, v in value.items() if k not in VOLATILE}
    if isinstance(value, list):
        return [_normal(v, subs) for v in value]
    if isinstance(value, str):
        for old, new in subs:
            value = value.replace(old, new)
        value = re.sub(r"adlc-probe-[a-z]+-[A-Za-z0-9_-]{8}", "<run>", value)
        value = re.sub(r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}",
                       "<session>", value)
        value = re.sub(r"\b[0-9a-f]{7,40}\b", "<sha>", value)
        value = re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}[-:]\d{2}[-:]\d{2}", "<time>", value)
        value = re.sub(r"\d{4}/\d{2}/\d{2}", "<day>", value)
        return re.sub(r"\d{8}T\d{6}Z", "<stamp>", value)
    return value


def _strip_new(value):
    """This tree's result without the fields REQ-725 adds."""
    value = copy.deepcopy(value)
    for key in ADDED:
        value.pop(key, None)
    value.get("launches", {}).pop("ceiling", None)

    def walk(node):
        if isinstance(node, dict):
            node.pop("submission_proof", None)
            node.pop("basis", None)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(value.get("probes", {}))
    return value


def _diff(a, b, path=""):
    """Every leaf path where ``a`` and ``b`` differ, for a readable failure."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            out += _diff(a.get(k, "<absent>"), b.get(k, "<absent>"), path + "/" + k)
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _diff(x, y, "%s[%d]" % (path, i))
        return out
    return [] if a == b else ["%s: %r != %r" % (path, a, b)]


def _run(sb, adlc, h):
    out = subprocess.run([sys.executable, adlc, "harness", "probe", h], cwd=sb.repo,
                         env=sb.env(), capture_output=True, text=True, timeout=1800)
    assert out.returncode == 0, (adlc, h, out.stderr[-3000:])
    real = os.path.realpath(sb.root)
    subs = [(real, "<root>"), (sb.root, "<root>"),
            (re.sub(r"[^A-Za-z0-9]", "-", real), "<root>"),
            (re.sub(r"[^A-Za-z0-9]", "-", sb.root), "<root>")]
    for nonce in NONCE_LINE.findall(out.stderr):
        subs += [(nonce, "<nonce>"), (nonce[::-1], "<ecnon>")]
    return _normal(sb.result(h), subs)


def test_other_profiles_differ_only_by_new_fields(tmp_path):
    """AC-16: on every profile but antigravity, perform under this tree differs from
    perform under origin/main only by version_checks, launches.ceiling, submission_proof
    and basis; and the diff touches no adapter, no exec module, and only the record check
    of the renderer and the doctor."""
    sides = _sides()
    if sides is None:
        pytest.skip("the revision before REQ-725 is not in this checkout")
    before, after = sides
    old_adlc = _tools(tmp_path, before, "old-toolkit")
    new_adlc = ADLC if after is None else _tools(tmp_path, after, "new-toolkit")
    for h in ("claude", "copilot", "codex", "gemini", "cursor"):
        # Same-length roots, so byte counts that include a path agree.
        old = _run(Sandbox(tmp_path / ("o-" + h), harnesses=(h,)), old_adlc, h)
        new = _run(Sandbox(tmp_path / ("n-" + h), harnesses=(h,)), new_adlc, h)
        new_raw = new
        new = _strip_new(new)
        differ = _diff(new, old)
        assert differ == [], (h, "\n".join(differ[:40]))
        assert new_raw["version_checks"]["stable"] is True
        assert new_raw["launches"]["ceiling"] >= new_raw["launches"]["actual"]

    span = [before] if after is None else [before, after]
    names = subprocess.run(["git", "-C", TOOLKIT, "diff", "--name-only"] + span,
                           capture_output=True, text=True, check=True).stdout.split()
    assert not [n for n in names if n.startswith("harness/")]
    assert not [n for n in names if re.match(r"tools/adlc/exec_[^/]*\.py$", n)]
    allowed = {"tools/adlc/harness_render.py": ("probe_record_problem", "restore_ok",
                                                "DEFAULT_ALLOW_EXEC_ONLY"),
               "tools/adlc/harness_doctor.py": ("deny_under_allow_status",)}
    for path, names_ok in allowed.items():
        diff = subprocess.run(["git", "-C", TOOLKIT, "diff", "-U0"] + span + ["--", path],
                              capture_output=True, text=True, check=True).stdout
        # Each hunk is inside one of the record check's functions (its header names the
        # function it sits in), or itself adds one of them.
        for head, body in re.findall(r"(?ms)^@@ [^@]+ @@ ?(.*?)$\n(.*?)(?=^@@|\Z)", diff):
            assert any(n in head or n in body for n in names_ok), (path, head, body)
        assert diff, path

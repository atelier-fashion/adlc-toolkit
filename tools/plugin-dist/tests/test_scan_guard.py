"""Tests for the scan guard in tools/plugin-dist/build.py (REQ-751 ADR-3, BR-9).

`scan_guard.json` lists every text the Claude directory's scan matched and REQ-751 cleared.
The build fails when a kept file holds one again.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "tools" / "plugin-dist"))
import build  # noqa: E402

ENTRIES = build.load_scan_guard()

#: The old text each regex entry matched, by pattern: a literal entry is its own old text.
REGEX_OLD_TEXT = {
    r"^\$repos_prs$": "done <<PRS_EOF\n$repos_prs\nPRS_EOF\n",
}
#: The commit REQ-751 branched from, where every recorded text was located (findings.md).
LOCATED_AT = "f01b68c1"


def _old_text(entry: dict) -> str:
    return entry["pattern"] if entry["kind"] == "literal" else REGEX_OLD_TEXT[entry["pattern"]]


def _tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


def _id(entry: dict) -> str:
    return f"{entry['finding']}-{entry['path_glob']}"


def test_the_guard_file_is_maintainer_only_and_every_glob_names_a_file():
    assert build.excluded("tools/plugin-dist/scan_guard.json")
    for entry in ENTRIES:
        assert not any(c in entry["path_glob"] for c in "*?"), entry
        assert (REPO_ROOT / entry["path_glob"]).is_file(), entry
        assert not build.excluded(entry["path_glob"]), entry


@pytest.mark.parametrize("entry", ENTRIES, ids=_id)
def test_each_pattern_catches_old_text(tmp_path, entry):
    """BR-9: the old text, planted in the file it was found in, fails the build, naming the
    finding, the file and the line; the same file without it passes."""
    rel = entry["path_glob"]
    root = _tree(tmp_path, {rel: "first line\nsecond line\n" + _old_text(entry) + "\nlast\n"})
    with pytest.raises(build.BuildError) as err:
        build.apply_scan_guard(root, ENTRIES)
    line = 3 if entry["pattern"] != r"^\$repos_prs$" else 4
    assert f"{entry['finding']} {rel}:{line}:" in str(err.value)
    _tree(tmp_path, {rel: "first line\nsecond line\nlast\n"})
    assert build.apply_scan_guard(root, ENTRIES) == len(ENTRIES)


@pytest.mark.parametrize("entry", ENTRIES, ids=_id)
def test_each_pattern_was_located_and_is_gone_from_main_or_the_build(tmp_path, entry):
    """The pattern matched the file where findings.md located it, and matches the file on main
    no longer, except where the build strips it (the mock forge host in forge.sh)."""
    rel = entry["path_glob"]
    old = subprocess.run(["git", "-C", str(REPO_ROOT), "show", f"{LOCATED_AT}:{rel}"],
                         capture_output=True, text=True)
    if old.returncode != 0:
        pytest.skip(f"{LOCATED_AT} is not in this clone")
    assert build.scan_guard_problems(_tree(tmp_path / "old", {rel: old.stdout}), [entry])
    new = (REPO_ROOT / rel).read_text(encoding="utf-8")
    found = build.scan_guard_problems(_tree(tmp_path / "new", {rel: new}), [entry])
    if entry["pattern"] == "mock.forge":
        assert found, "main keeps the mock; only the build strips it"
        kept, _blocks, _removed = build.strip_dev_only(rel, new)
        assert entry["pattern"] not in kept
    else:
        assert found == []


def test_real_tree_passes(tmp_path):
    """BR-9, AC-3: the real tree builds, every guard entry checked."""
    summary = build.build(tmp_path / "plugin", "HEAD", REPO_ROOT)
    assert summary["scanGuard"] == len(ENTRIES)
    assert build.scan_guard_problems(tmp_path / "plugin", ENTRIES) == []


def _best_of(fn, runs: int = 5) -> float:
    best = float("inf")
    for _ in range(runs):
        start = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - start)
    return best


@pytest.mark.parametrize("entry", [e for e in ENTRIES if e["kind"] == "regex"], ids=_id)
def test_regex_time_grows_linearly_with_line_length(entry):
    """LESSON-908, BUG-295: a guard regex runs over every kept file. Timed on near-misses at
    two line lengths, ten times longer must cost well under the hundredfold of a quadratic
    match (best of five runs; under 50 ms is noise, not a trend)."""
    rx = re.compile(entry["pattern"], re.M)
    near = _old_text(entry).replace("\n", " ")
    short, long_ = near * 2_000, near * 20_000
    t_short = _best_of(lambda: rx.search(short))
    t_long = _best_of(lambda: rx.search(long_))
    assert t_long < 0.05 or t_long < 30 * t_short, (t_short, t_long)


@pytest.mark.parametrize("change, match", [
    (lambda e: e.update(extra="x"), "exactly the keys"),
    (lambda e: e.pop("reason"), "exactly the keys"),
    (lambda e: e.update(kind="glob"), "kind 'glob'"),
    (lambda e: e.update(finding="F-1"), "is not F<number>"),
    (lambda e: e.update(pattern=""), "non-empty string"),
    (lambda e: e.update(path_glob="../etc/passwd"), "not a relative glob"),
    (lambda e: e.update(path_glob="/etc/passwd"), "not a relative glob"),
    (lambda e: e.update(path_glob="a b.md"), "not a relative glob"),
    (lambda e: e.update(kind="regex", pattern="a.*b"), "no upper bound"),
    (lambda e: e.update(kind="regex", pattern="(a+)+$"), "no upper bound"),
    (lambda e: e.update(kind="regex", pattern="a{2,}"), "no upper bound"),
    (lambda e: e.update(kind="regex", pattern="[^]a[]+"), "no upper bound"),
    (lambda e: e.update(kind="regex", pattern="[]a]*"), "no upper bound"),
    (lambda e: e.update(kind="regex", pattern="a(b"), "does not compile"),
])
def test_a_malformed_guard_file_is_refused(tmp_path, change, match):
    entry = {"finding": "F1", "path_glob": "README.md", "kind": "literal", "pattern": "x",
             "reason": "r"}
    change(entry)
    path = tmp_path / "scan_guard.json"
    path.write_text(json.dumps([entry]))
    with pytest.raises(build.BuildError, match=match):
        build.load_scan_guard(path)


def test_a_duplicate_key_or_an_unreadable_file_is_refused(tmp_path):
    path = tmp_path / "scan_guard.json"
    path.write_text('[{"finding": "F1", "finding": "F2", "path_glob": "a", "kind": "literal",'
                    ' "pattern": "x", "reason": "r"}]')
    with pytest.raises(build.BuildError, match="appears twice"):
        build.load_scan_guard(path)
    for text in ("[]", "{}", "not json"):
        path.write_text(text)
        with pytest.raises(build.BuildError):
            build.load_scan_guard(path)
    with pytest.raises(build.BuildError, match="cannot be read"):
        build.load_scan_guard(tmp_path / "missing.json")


def test_bounded_regex_shapes_are_admitted():
    for pattern in (r"^\$repos_prs$", r"a{1,3}b", r"[*+]x", r"\*\+", r"colou?r", r"[^]*+]x",
                    r"[]*]"):
        assert build._unbounded_repeat(pattern) is None, pattern

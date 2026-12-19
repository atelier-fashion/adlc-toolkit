"""REQ-751 TASK-450: the findings record names a place for every finding (BR-2, BR-4, BR-6)."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
FINDINGS = REPO_ROOT / ".adlc" / "specs" / "REQ-751-directory-scan-findings" / "findings.md"
F4_FILES = {
    "README.md", "partials/forge.sh", "partials/lesson-check.md", "tools/adlc/checks.py",
    "tools/adlc/exec_safety.py", "tools/adlc/forge_mock.py",
}
CLASSES = {"never-sends", "sends-to-user-configured-host", "sends-elsewhere"}
SAFE_PATH = re.compile(r"^[A-Za-z0-9_./-]+$")


def _section(name: str) -> str:
    text = FINDINGS.read_text()
    start = text.index(name)
    rest = text[start + len(name):]
    end = rest.find("\n## ")
    return rest if end < 0 else rest[:end]


def _rows(section: str) -> list[list[str]]:
    rows = []
    for line in section.splitlines():
        if not line.startswith("| ") or line.startswith("|---"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        if cells[0] in ("finding", "file"):
            continue
        rows.append(cells)
    return rows


def _safe(path: str) -> bool:
    return ".." not in path and bool(SAFE_PATH.match(path))


def test_every_finding_located():
    rows = _rows(_section("## Located matches"))
    found = {r[0] for r in rows}
    assert {"F1", "F2", "F3", "F5"} <= found
    for finding, path, line, *_ in rows:
        assert _safe(path), path
        assert (REPO_ROOT / path).is_file(), path
        n = int(line)
        assert 1 <= n <= len((REPO_ROOT / path).read_text().splitlines()), (path, n)


def test_every_f4_file_classified():
    rows = _rows(_section("## F4 — credential look-alikes, classified (BR-4)"))
    by_file = {r[0]: r for r in rows}
    assert F4_FILES <= set(by_file)
    for path in F4_FILES:
        row = by_file[path]
        assert _safe(path) and (REPO_ROOT / path).is_file(), path
        assert row[1] in CLASSES, row
        assert re.search(r"[0-9]", row[2]), row


def test_record_names_no_parent_paths():
    assert ".." not in "".join(r[1] for r in _rows(_section("## Located matches")))

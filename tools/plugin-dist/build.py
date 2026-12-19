#!/usr/bin/env python3
"""Build the slim plugin tree the Claude directory installs.

The repository is the plugin, but it also carries the toolkit's own ADLC state
(``.adlc/``), its test suites, maintainer tools and release notes: 1,900 files,
several over the directory's per-file limit. The directory validates and installs
only the tree it is pointed at, so a release publishes a second, slim tree on the
``plugin`` branch (``publish.sh``), and the directory listing tracks that branch.

This script builds that tree from one git ref:

1. ``git archive <ref>`` into ``--out`` (tracked files only, as committed);
2. remove every path ``EXCLUDE`` matches (maintainer-only content and the
   delegate-only files) and every ``DEV_ONLY_FILES`` entry (test material);
3. write the directory build's delegation comment into the hook's config
   scaffold (``apply_scaffold``);
4. strip each block marked dev-only on ``main`` (``strip_dev_only``), then prove
   nothing kept refers to anything removed (``closure_problems``);
5. shrink each text file over ``FILE_LIMIT`` by removing comments (and, for
   Python, docstrings), then prove the code is unchanged (see ``strip_python``
   and ``strip_js``);
6. fail on any text the directory's scan matched before (``scan_guard``, the
   patterns in ``scan_guard.json``), and on a delegate key name in a file that
   also names a remote host (``key_host_problems``);
7. check the directory's limits (``check_tree``) and fail on any breach.

The source on ``main`` is never changed: comments stay where people read them,
and the dev-only material stays where the test suites run it.

Usage::

    python3 tools/plugin-dist/build.py --out /tmp/adlc-plugin [--ref HEAD]
    python3 tools/plugin-dist/build.py --check [--ref HEAD]   # build to a temp dir, report, delete

Stdlib only.
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tokenize
from pathlib import Path

#: The directory reads a file in full only up to this size, and refuses a version
#: whose files it could not read in full.
FILE_LIMIT = 256 * 1024
#: The directory screens only the first this-many files of a plugin.
FILE_COUNT_LIMIT = 512
#: The listing icon may be at most this size.
ICON_LIMIT = 2 * 1024 * 1024
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}

#: The files of ``tools/delegate/`` that exist only for delegation (REQ-752 ADR-1):
#: the endpoint client (``_common.py``) and the CLIs that import it, its installer,
#: its docs and its key plumbing. The directory build carries no delegation, so it
#: leaves these out by name. The folder itself ships: its other files record
#: telemetry and run outcomes for every skill, delegation or not (BR-3).
DELEGATE_ONLY_FILES = (
    "adlc-read",
    "adlc-write",
    "_common.py",
    "extract-chat",
    "README.md",
    "install.sh",
    "requirements.txt",
    "claude-md-routing.txt",
    "claude-md-routing.txt.sha256",
    "delegate-launchctl-setenv.sh.in",
    "com.adlc-toolkit.delegate-setenv.plist.in",
)
DELEGATE_ONLY_PATHS = tuple(f"tools/delegate/{name}" for name in DELEGATE_ONLY_FILES)

#: Kept files that may still name a delegate-only file, each with the names it may use and
#: why (REQ-752 TASK-457 AC-2). Every other kept file is held to the exclusion closure for
#: them, as for ``DEV_ONLY_FILES``. An allowance covers naming a file and loading it by a
#: path string that the code checks for first; it never covers an ``import _common``.
DELEGATE_CLOSURE_ALLOWED: dict[str, tuple[tuple[str, ...], str]] = {
    "README.md": (("tools/delegate/install.sh",),
                  "the symlink route's manual install, which a directory user does not follow"),
    "partials/lesson-check.md": (("tools/delegate/_common.py",),
                                 "prose listing the copies of the redaction chain on main"),
    "tools/adlc/README.md": (("tools/delegate/requirements.txt", "tools/delegate/install.sh"),
                             "documents the symlink route's delegate venv and harness install"),
    "tools/adlc/adlc_home.py": (("tools/delegate/install.sh",),
                                "docstring listing the symlink route's files that read ADLC_HOME"),
    "tools/adlc/agents_render.py": (("tools/delegate/_common.py",),
                                    "docstring naming the config parser this module mirrors"),
    "tools/adlc/checks.py": (("tools/delegate/requirements.txt", "tools/delegate/_common.py"),
                             "adlc doctor reads an absent file as delegation not installed "
                             "(REQ-752 ADR-2)"),
    "tools/adlc/exec_safety.py": (("tools/delegate/adlc-read", "tools/delegate/_common.py"),
                                  "the install manifest skips a delegate entry it cannot find "
                                  "(REQ-752 ADR-2)"),
    "tools/adlc/fence_census.py": (("tools/delegate/adlc-read", "tools/delegate/_common.py"),
                                   "an absent $ADLC_READ_BIN entry point reaches nothing "
                                   "(OPTIONAL_EXECUTABLES, REQ-752 TASK-458)"),
    "tools/adlc/forge_config.py": (("tools/delegate/_common.py",),
                                   "comment naming the byte-identical copy on main"),
    "tools/adlc/migrate_home.py": (("tools/delegate/install.sh", "tools/delegate/requirements.txt"),
                                   "ADLC_HOME migration rebuilds the symlink route's delegate venv"),
    "tools/delegate/_machine_config.py": (("tools/delegate/README.md",),
                                          "comment naming the schema doc a test holds it to"),
}

#: The machine-config scaffold's delegation comment in the SessionStart hook on ``main``,
#: and what the directory build writes in its place (REQ-752 ADR-3, BR-4, BR-7). The text on
#: ``main`` is pinned to install.sh's byte for byte, so the change is made here, at build
#: time, and only when the old text occurs exactly once. ``delegate:`` and
#: ``  enabled: false`` below it are left as they are. The new text holds the
#: ``delegation-absent-line`` token and no single quote (it sits in a single-quoted word).
SCAFFOLD_HOOK = "scripts/session-start.sh"
SCAFFOLD_OLD = (
    "# Delegation is OFF by default (REQ-515 BR-11). To enable, set enabled: true and\n"
    "# provide an API key per the provider you choose; then run:\n"
    "#   ./install.sh --with-delegation\n"
)
SCAFFOLD_NEW = (
    "# Claude directory build: delegation is not part of this install, and setting\n"
    "# enabled: true below changes nothing. Delegation is a feature of the symlink\n"
    "# install; see the README of the adlc-toolkit repository.\n"
)

#: The names of the variables that hold a delegate's API key, and the machine-config key that
#: names one (REQ-752 BR-6, ADR-4). A kept file may name one, as the gate and the redaction
#: code do to recognize it, but not in a file that also names a remote host: the directory's
#: credential rule pairs a host and a credential in one file.
DELEGATE_KEY_NAMES = ("ADLC_DELEGATE_API_KEY_ENV", "MOONSHOT_API_KEY", "KIMI_API_KEY",
                      "api_key_env")
#: A URL with a host that is not the loopback interface, wherever it starts (no word
#: boundary, so ``x_https://host`` counts too). Every repeat is bounded (LESSON-908).
_REMOTE_HOST = re.compile(
    r"[A-Za-z][A-Za-z0-9+.-]{0,15}://"
    r"(?!(?:localhost|127\.[0-9.]{1,11}|\[::1\])(?![A-Za-z0-9.-]))"
    r"[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){0,10}")

#: Paths left out of the plugin tree, as regular expressions over the
#: repository-relative POSIX path. Each is maintainer-only: nothing a skill,
#: agent, partial, hook or tool runs at a user's site reads it.
EXCLUDE = [
    r"^\.adlc/",                 # the toolkit's own requirements, bugs and lessons
    r"^\.github/",
    r"^\.claude/",               # this checkout's Claude Code settings
    r"^space/",                  # the Hugging Face Space
    r"^tools/lint-skills/",      # the repository's own linter
    r"^tools/launch/",
    r"^tools/dataset/",
    r"^tools/plugin-dist/",      # this builder
    # one anchored entry per delegate-only file, not the folder (REQ-752 ADR-1)
    *(rf"^tools/delegate/{re.escape(name)}$" for name in DELEGATE_ONLY_FILES),
    r"(^|/)tests/",              # every test suite and its fixtures
    r"(^|/)fixtures/",
    r"^CHANGELOG\.md$",
    r"^RELEASING\.md$",
    r"^AGENTS\.md$",             # this repository's agent instructions
    r"^install\.sh$",            # the symlink route; plugin users never run it
    r"^\.gitignore$",
    r"^\.claude-plugin/marketplace\.json$",  # the tree is the plugin, not a marketplace
    r"^docs/directory-submission\.md$",     # appeal notes quote what the scan matched
]
_EXCLUDE_RE = [re.compile(p) for p in EXCLUDE]

#: Whole files that nothing a user runs needs, kept on ``main`` for the test suites and left
#: out of the build (REQ-751 ADR-2 remedy 3). Unlike ``EXCLUDE``, every kept file is held to
#: never naming one (``closure_problems``, BR-5): a reference to one of these is a build that
#: cannot work, not a link to a maintainer page.
DEV_ONLY_FILES = (
    "tools/adlc/forge_mock.py",  # the stateful offline forge behind ADLC_FORGE_MOCK=1
)

#: The ``dev-only-markers`` contract: the lines from an opening marker to its closing marker,
#: both included, are stripped from the build. Each marker is a whole line (indentation
#: allowed). Markdown writes the marker text inside an HTML comment, which renders as nothing;
#: every other file writes it as a ``#`` comment. Blocks do not nest, and a kept line that
#: names the marker word in any other shape fails the build, so a misspelt marker can never
#: ship the block it meant to strip.
DEV_ONLY_WORD = "adlc-dev-only"
DEV_ONLY_OPEN = "# >>> adlc-dev-only"
DEV_ONLY_CLOSE = "# <<< adlc-dev-only"
DEV_ONLY_MD_OPEN = "<!-- >>> adlc-dev-only -->"
DEV_ONLY_MD_CLOSE = "<!-- <<< adlc-dev-only -->"


class BuildError(Exception):
    """A build that must not be published."""


def excluded(rel: str) -> bool:
    return rel in DEV_ONLY_FILES or any(r.search(rel) for r in _EXCLUDE_RE)


# --------------------------------------------------------------------------- Python


def _docstring_nodes(tree: ast.AST) -> list[ast.Expr]:
    """Every docstring statement of a module, class or function."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                found.append(body[0])
    return found


def _without_docstrings(tree: ast.AST) -> ast.AST:
    """The AST with docstrings removed, as ``strip_python`` should leave it."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                rest = body[1:]
                node.body = rest if rest or isinstance(node, ast.Module) else [ast.Pass()]
    return tree


def strip_python(src: str) -> str:
    """Remove comments and docstrings, and prove the code is unchanged.

    Proof: the stripped source parses to the same AST as the original with its
    docstrings deleted (``ast.dump`` without positions). A shebang and an encoding
    line are kept.
    """
    lines = src.splitlines(keepends=True)
    drop: set[int] = set()          # 0-based line numbers to delete
    cut: dict[int, int] = {}        # 0-based line -> column the line ends at
    replace: dict[int, str] = {}    # 0-based line -> replacement text

    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type != tokenize.COMMENT:
            continue
        row, col = tok.start[0] - 1, tok.start[1]
        if row <= 1 and (tok.string.startswith("#!") or re.match(r"#.*coding[:=]", tok.string)):
            continue
        if lines[row][:col].strip():
            cut[row] = col
        else:
            drop.add(row)

    tree = ast.parse(src)
    for doc in _docstring_nodes(tree):
        first, last = doc.lineno - 1, doc.end_lineno - 1
        before = lines[first][:doc.col_offset]
        after = lines[last][doc.end_col_offset:]
        if before.strip() or after.strip().rstrip(";").strip():
            raise BuildError(f"docstring at line {doc.lineno} shares a line with other code")
        parent_body_len = None
        for node in ast.walk(tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body and node.body[0] is doc:
                parent_body_len = len(node.body)
        if parent_body_len == 1:
            replace[first] = before + "pass\n"
            drop.update(range(first + 1, last + 1))
        else:
            drop.update(range(first, last + 1))

    out = []
    for i, line in enumerate(lines):
        if i in replace:
            out.append(replace[i])
        elif i in drop:
            continue
        elif i in cut:
            out.append(line[:cut[i]].rstrip() + "\n")
        else:
            out.append(line)
    result = "".join(out)

    want = ast.dump(_without_docstrings(ast.parse(src)))
    got = ast.dump(ast.parse(result))
    if want != got:
        raise BuildError("stripping changed the Python code")
    return result


# --------------------------------------------------------------------------- JavaScript

_REGEX_AFTER_WORDS = {
    "return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void",
    "throw", "yield", "await", "instanceof",
}
_REGEX_AFTER_PUNCT = set("(,=:[!&|?{};+-*%<>~^")


def js_comment_spans(src: str) -> list[tuple[int, int]]:
    """``(start, end)`` offsets of every comment in ``src``.

    A small scanner that knows strings, template literals (with nested ``${}``),
    regular expression literals and comments. A ``/`` starts a regular expression
    after an operator, an opening bracket, a keyword such as ``return``, or at the
    start of the file; anywhere else it divides.
    """
    spans = []
    i, n = 0, len(src)
    prev = ""            # last significant token: a punctuation char or a word
    stack: list[int] = []  # brace depth at each open template ${ … }
    depth = 0

    def word_before(j: int) -> str:
        k = j
        while k > 0 and (src[k - 1].isalnum() or src[k - 1] in "_$"):
            k -= 1
        return src[k:j]

    def scan_template(j: int) -> int:
        # j is just past an opening backtick or a closing } of ${ }; returns the
        # index after the closing backtick, or the index after ${ (pushing state).
        while j < n:
            c = src[j]
            if c == "\\":
                j += 2
                continue
            if c == "`":
                return -(j + 1)          # template ended
            if c == "$" and j + 1 < n and src[j + 1] == "{":
                return j + 2             # entering an expression
            j += 1
        raise BuildError("unterminated template literal")

    while i < n:
        c = src[i]
        if c in " \t\r\n":
            i += 1
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            j = src.find("\n", i)
            j = n if j == -1 else j
            spans.append((i, j))
            i = j
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            if j == -1:
                raise BuildError("unterminated block comment")
            spans.append((i, j + 2))
            i = j + 2
            continue
        if c in "'\"":
            j = i + 1
            while j < n and src[j] != c:
                if src[j] == "\\":
                    j += 1
                elif src[j] == "\n":
                    raise BuildError(f"unterminated string at offset {i}")
                j += 1
            i = j + 1
            prev = "str"
            continue
        if c == "`":
            r = scan_template(i + 1)
            if r < 0:
                i = -r
                prev = "str"
            else:
                stack.append(depth)
                depth += 1
                i = r
                prev = "{"
            continue
        if c == "/":
            is_regex = (prev == "" or prev in _REGEX_AFTER_PUNCT or prev in _REGEX_AFTER_WORDS)
            if is_regex:
                j = i + 1
                in_class = False
                while j < n:
                    d = src[j]
                    if d == "\\":
                        j += 2
                        continue
                    if d == "\n":
                        raise BuildError(f"unterminated regular expression at offset {i}")
                    if in_class:
                        if d == "]":
                            in_class = False
                    elif d == "[":
                        in_class = True
                    elif d == "/":
                        break
                    j += 1
                j += 1
                while j < n and (src[j].isalnum() or src[j] == "_"):
                    j += 1   # flags
                i = j
                prev = "re"
                continue
            i += 1
            prev = "/"
            continue
        if c == "{":
            depth += 1
            prev = "{"
            i += 1
            continue
        if c == "}":
            depth -= 1
            if stack and depth == stack[-1]:
                stack.pop()
                r = scan_template(i + 1)
                if r < 0:
                    i = -r
                    prev = "str"
                else:
                    stack.append(depth)
                    depth += 1
                    i = r
                    prev = "{"
                continue
            prev = "}"
            i += 1
            continue
        if c.isalnum() or c in "_$":
            j = i
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            prev = src[i:j]
            i = j
            continue
        prev = c
        i += 1
    if stack:
        raise BuildError("unterminated template expression")
    return spans


def _js_code_only(src: str) -> str:
    """The source with every comment removed and whitespace runs collapsed."""
    parts, last = [], 0
    for a, b in js_comment_spans(src):
        parts.append(src[last:a])
        parts.append(" ")
        last = b
    parts.append(src[last:])
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def strip_js(src: str, keep=re.compile(r"^\s*// ==== (BEGIN|END) PURE ====\s*$")) -> str:
    """Remove every comment that has a line to itself, and prove the code is unchanged.

    A comment after code on the same line is kept. Lines ``keep`` matches (the
    engine's PURE sentinels) are kept. Proof: the code with all comments removed
    and whitespace collapsed is identical before and after.
    """
    spans = js_comment_spans(src)
    line_starts = [0] + [m.end() for m in re.finditer("\n", src)]

    def line_of(off: int) -> int:
        lo, hi = 0, len(line_starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if line_starts[mid] <= off:
                lo = mid
            else:
                hi = mid - 1
        return lo

    lines = src.splitlines(keepends=True)
    covered = [False] * len(lines)   # line holds nothing but comment text
    for a, b in spans:
        la, lb = line_of(a), line_of(max(a, b - 1))
        head = src[line_starts[la]:a]
        tail_end = line_starts[lb + 1] if lb + 1 < len(line_starts) else len(src)
        tail = src[b:tail_end]
        if head.strip() == "" and tail.strip() == "":
            for k in range(la, lb + 1):
                covered[k] = True
    # A line can hold two comments with code between them; only drop lines whose
    # every non-space character lies inside some comment.
    in_comment = bytearray(len(src))
    for a, b in spans:
        in_comment[a:b] = b"\x01" * (b - a)
    out = []
    for k, line in enumerate(lines):
        if covered[k] and not keep.match(line):
            start = line_starts[k]
            if all(in_comment[start + j] or ch.isspace() for j, ch in enumerate(line)):
                continue
        out.append(line)
    result = "".join(out)
    if _js_code_only(src) != _js_code_only(result):
        raise BuildError("stripping changed the JavaScript code")
    return result


# --------------------------------------------------------------------------- tree


def shrink(path: Path) -> None:
    src = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        new = strip_python(src)
    elif path.suffix in (".js", ".mjs"):
        new = strip_js(src)
    else:
        raise BuildError(f"{path}: over {FILE_LIMIT} bytes and not a file this build can shrink")
    if len(new.encode("utf-8")) > FILE_LIMIT:
        raise BuildError(f"{path}: still {len(new.encode())} bytes after removing comments")
    path.write_text(new, encoding="utf-8")


# --------------------------------------------------------------------------- dev-only material


def strip_dev_only(rel: str, text: str) -> tuple[str, list[tuple[int, int]], list[str]]:
    """Remove every dev-only block from one file's text.

    Returns ``(kept text, blocks, removed lines)``: each block is its first and last line
    number (1-based, markers included). Raises ``BuildError`` on a block that opens inside
    another, a close with none open, a block left open, or a line naming the marker word that
    is not a marker of this file's kind.
    """
    md = rel.endswith(".md")
    want_open, want_close = ((DEV_ONLY_MD_OPEN, DEV_ONLY_MD_CLOSE) if md
                             else (DEV_ONLY_OPEN, DEV_ONLY_CLOSE))
    kept: list[str] = []
    removed: list[str] = []
    blocks: list[tuple[int, int]] = []
    start = None
    for n, line in enumerate(text.splitlines(keepends=True), 1):
        if DEV_ONLY_WORD not in line:
            (kept if start is None else removed).append(line)
            continue
        mark = line.strip()
        if mark == want_open:
            if start is not None:
                raise BuildError(f"{rel}:{n}: a dev-only block opens inside the one opened "
                                 f"at line {start}")
            start = n
        elif mark == want_close:
            if start is None:
                raise BuildError(f"{rel}:{n}: a dev-only block closes with none open")
            blocks.append((start, n))
            start = None
        else:
            raise BuildError(f"{rel}:{n}: names {DEV_ONLY_WORD} but is not a marker line "
                             f"({want_open!r} or {want_close!r}, alone on the line)")
    if start is not None:
        raise BuildError(f"{rel}:{start}: a dev-only block opens and never closes")
    return "".join(kept), blocks, removed


_SH_DEF = re.compile(r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(\)", re.M)
_PY_DEF = re.compile(r"^(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)|^([A-Za-z_][A-Za-z0-9_]*)\s*=",
                     re.M)


def _python_loads(tree: ast.AST, stems: set[str], basenames: set[str]) -> list[tuple[int, str]]:
    """``(line, what)`` for each import of a module in ``stems``, and each string literal
    (docstrings aside) naming a file in ``basenames``: ``_sibling("x.py")``,
    ``spec_from_file_location(..., ".../x.py")`` and every other load by path."""
    docstrings = {id(node.value) for node in _docstring_nodes(tree)}
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            hits += [(node.lineno, f"import {a.name}") for a in node.names
                     if a.name.split(".")[0] in stems]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if node.module.split(".")[0] in stems:
                hits.append((node.lineno, f"from {node.module} import"))
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and id(node) not in docstrings):
            hits += [(node.lineno, repr(b)) for b in sorted(basenames)
                     if re.search(r"(^|[/\\])" + re.escape(b) + r"$", node.value)]
    return hits


def closure_problems(texts: dict[str, str], removed: list[str],
                     stripped: dict[str, list[str]],
                     allowed: dict[str, tuple[str, ...]] | None = None) -> list[str]:
    """What a kept file still refers to among the things the build removed (BR-5).

    ``texts`` is every kept text file after stripping, by path; ``removed`` the files left
    out; ``stripped`` the removed lines of each stripped file; ``allowed`` the removed files
    each kept file may still name (``DELEGATE_CLOSURE_ALLOWED``). A kept file may not name a
    removed file by its repository-relative path, a kept Python file may not import one, nor
    load one by name unless allowed to name it, and a function or top-level name defined only
    in a stripped block may not be named where it could still be read: a shell function in
    any kept file but Python, a Python name in any kept Python file.
    """
    allowed = allowed or {}
    problems = []
    for rel, text in sorted(texts.items()):
        mine = [g for g in removed if g not in allowed.get(rel, ())]
        for n, line in enumerate(text.splitlines(), 1):
            for gone in mine:
                if gone in line:
                    problems.append(f"{rel}:{n}: names {gone}, which the build leaves out")
    py_gone = [g for g in removed if g.endswith(".py")]
    stems = {os.path.basename(g)[:-3] for g in py_gone}
    if py_gone:
        for rel, text in sorted(texts.items()):
            if not rel.endswith(".py"):
                continue
            basenames = {os.path.basename(g) for g in py_gone
                         if g not in allowed.get(rel, ())}
            try:
                tree = ast.parse(text)
            except SyntaxError as exc:
                problems.append(f"{rel}:{exc.lineno}: does not parse: {exc.msg}")
                continue
            for n, what in _python_loads(tree, stems, basenames):
                problems.append(f"{rel}:{n}: loads {what}, which the build leaves out")
    # Names defined only inside a stripped block: a shell function (any kept shell file or
    # skill fence may call it) or a Python top-level name (any kept module may import it).
    sh_defined = set()
    for rel, text in texts.items():
        if rel.endswith(".sh"):
            sh_defined.update(_SH_DEF.findall(text))
    for rel, lines in sorted(stripped.items()):
        block = "".join(lines)
        if rel.endswith(".sh"):
            gone_names = set(_SH_DEF.findall(block)) - sh_defined
            scope = {r: t for r, t in texts.items() if not r.endswith(".py")}
        elif rel.endswith(".py"):
            still = {a or b for a, b in _PY_DEF.findall(texts.get(rel, ""))}
            gone_names = {a or b for a, b in _PY_DEF.findall(block)} - still
            scope = {r: t for r, t in texts.items() if r.endswith(".py")}
        else:
            continue
        for name in sorted(gone_names):
            word = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])")
            for other, text in sorted(scope.items()):
                for n, line in enumerate(text.splitlines(), 1):
                    if word.search(line):
                        problems.append(f"{other}:{n}: names {name}, defined only in a "
                                        f"dev-only block of {rel}")
    return problems


def apply_dev_only(root: Path, removed: list[str], also_removed: tuple[str, ...] = (),
                   allowed: dict[str, tuple[str, ...]] | None = None) -> dict:
    """Strip the dev-only blocks of every kept text file under ``root`` and prove the closure.

    ``removed`` is the dev-only files the build left out, ``also_removed`` the other files
    held to the same closure (the delegate-only files), and ``allowed`` the removed files each
    kept file may still name. Returns the record the build summary carries; raises
    ``BuildError`` on a bad marker or a dangling reference.
    """
    texts: dict[str, str] = {}
    stripped_lines: dict[str, list[str]] = {}
    record = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink() or p.suffix.lower() in IMAGE_SUFFIXES:
            continue
        rel = p.relative_to(root).as_posix()
        try:
            text = p.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        if DEV_ONLY_WORD in text:
            text, blocks, lines = strip_dev_only(rel, text)
            if blocks:
                p.write_text(text, encoding="utf-8")
                stripped_lines[rel] = lines
                record.append({"path": rel, "blocks": [list(b) for b in blocks]})
        texts[rel] = text
    problems = closure_problems(texts, list(removed) + list(also_removed), stripped_lines,
                                allowed)
    if problems:
        raise BuildError("the plugin tree refers to what the build left out:\n  "
                         + "\n  ".join(problems))
    return {"excluded": list(removed), "stripped": record}


def apply_scaffold(root: Path) -> None:
    """Write the directory build's delegation comment into the hook's config scaffold
    (REQ-752 ADR-3). Fails unless the text on ``main`` occurs exactly once, so an edit to the
    scaffold there fails the build instead of shipping the old text."""
    hook = root / SCAFFOLD_HOOK
    text = hook.read_text(encoding="utf-8") if hook.is_file() else ""
    count = text.count(SCAFFOLD_OLD)
    if count != 1:
        raise BuildError(f"{SCAFFOLD_HOOK}: the config scaffold's delegation comment occurs "
                         f"{count} times, not once; update SCAFFOLD_OLD in build.py")
    hook.write_text(text.replace(SCAFFOLD_OLD, SCAFFOLD_NEW), encoding="utf-8")


# --------------------------------------------------------------------------- scan guard

#: The patterns the directory's scan matched in past builds (REQ-751 ADR-3, BR-9). The file
#: sits beside this builder, which the build excludes, so the patterns never ship.
SCAN_GUARD = Path(__file__).resolve().with_name("scan_guard.json")
SCAN_GUARD_KEYS = ("finding", "path_glob", "kind", "pattern", "reason")
SCAN_GUARD_KINDS = ("literal", "regex")
_FINDING = re.compile(r"F[0-9]{1,2}\Z")
_GLOB_CHARS = re.compile(r"[A-Za-z0-9._/*?-]{1,200}\Z")


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    keys = [k for k, _ in pairs]
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    if dupes:
        raise BuildError(f"scan guard: a key appears twice in one entry: {', '.join(dupes)}")
    return dict(pairs)


def _unbounded_repeat(pattern: str) -> str | None:
    """The first repeat with no upper bound in ``pattern`` (``*``, ``+`` or ``{n,}``) outside
    a character class, or None. A guard regex runs over every line of every kept file, so it
    may repeat only a bounded number of times (LESSON-908)."""
    i, in_class = 0, False
    while i < len(pattern):
        c = pattern[i]
        if c == "\\":
            i += 2
            continue
        if in_class:
            in_class = c != "]"
        elif c == "[":
            # As re reads a class: a `^` right after `[`, then a `]` right after that, are
            # members, not the class's end.
            in_class = True
            if pattern[i + 1:i + 2] == "^":
                i += 1
            if pattern[i + 1:i + 2] == "]":
                i += 1
        elif c in "*+":
            return c
        elif c == "{":
            m = re.match(r"\{[0-9]*,\}", pattern[i:])
            if m:
                return m.group(0)
        i += 1
    return None


def load_scan_guard(path: Path = SCAN_GUARD) -> list[dict]:
    """The guard's entries, validated: a closed key set, a known kind, a finding id, a glob
    of a closed charset that names no parent, and a regex with bounded repeats that compiles.
    Anything else refuses the build; a guard that cannot be read guards nothing."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys)
    except (OSError, ValueError) as exc:
        raise BuildError(f"scan guard: {path.name} cannot be read: {exc}") from None
    if not isinstance(doc, list) or not doc:
        raise BuildError(f"scan guard: {path.name} must be a non-empty list of entries")
    entries = []
    for n, entry in enumerate(doc, 1):
        where = f"scan guard: entry {n}"
        if not isinstance(entry, dict) or tuple(sorted(entry)) != tuple(sorted(SCAN_GUARD_KEYS)):
            got = sorted(entry) if isinstance(entry, dict) else type(entry).__name__
            raise BuildError(f"{where} must have exactly the keys {', '.join(SCAN_GUARD_KEYS)}; "
                             f"it has {got}")
        if not all(isinstance(entry[k], str) and entry[k] for k in SCAN_GUARD_KEYS):
            raise BuildError(f"{where}: every value must be a non-empty string")
        if not _FINDING.match(entry["finding"]):
            raise BuildError(f"{where}: finding {entry['finding']!r} is not F<number>")
        if entry["kind"] not in SCAN_GUARD_KINDS:
            raise BuildError(f"{where}: kind {entry['kind']!r} is not one of "
                             f"{', '.join(SCAN_GUARD_KINDS)}")
        glob = entry["path_glob"]
        # LESSON-008: refuse a parent step first, then hold the rest to a closed charset.
        if ".." in glob.split("/") or glob.startswith("/") or not _GLOB_CHARS.match(glob):
            raise BuildError(f"{where}: path_glob {glob!r} is not a relative glob of "
                             "letters, digits, . _ / * ? -")
        if entry["kind"] == "regex":
            bad = _unbounded_repeat(entry["pattern"])
            if bad:
                raise BuildError(f"{where}: regex repeat {bad!r} has no upper bound")
            try:
                re.compile(entry["pattern"], re.M)
            except re.error as exc:
                raise BuildError(f"{where}: regex does not compile: {exc}") from None
        entries.append(dict(entry))
    return entries


def scan_guard_problems(root: Path, entries: list[dict]) -> list[str]:
    """Each place a kept text file under ``root`` holds a guarded pattern, as
    ``<finding> <file>:<line>: ...``. A literal is a substring test; a regex is searched
    with ``re.M``, so ``^`` and ``$`` anchor at lines."""
    compiled = [(e, re.compile(e["pattern"], re.M) if e["kind"] == "regex" else None)
                for e in entries]
    problems = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink() or p.suffix.lower() in IMAGE_SUFFIXES:
            continue
        rel = p.relative_to(root).as_posix()
        mine = [(e, rx) for e, rx in compiled if fnmatch.fnmatchcase(rel, e["path_glob"])]
        if not mine:
            continue
        try:
            text = p.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        for e, rx in mine:
            if rx is None:
                at = text.find(e["pattern"])
            else:
                m = rx.search(text)
                at = m.start() if m else -1
            if at >= 0:
                line = text.count("\n", 0, at) + 1
                problems.append(f"{e['finding']} {rel}:{line}: {e['pattern']!r} came back "
                                f"({e['reason']})")
    return problems


def key_host_problems(root: Path) -> list[str]:
    """Each kept text file under ``root`` that names a delegate key name and a remote host
    (REQ-752 BR-6, ADR-4), as ``F4 <file>:<line>: ...`` at the key name's first line."""
    problems = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink() or p.suffix.lower() in IMAGE_SUFFIXES:
            continue
        try:
            text = p.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        keys = [(text.find(k), k) for k in DELEGATE_KEY_NAMES if k in text]
        if not keys:
            continue
        host = _REMOTE_HOST.search(text)
        if host:
            at, key = min(keys)
            line = text.count("\n", 0, at) + 1
            problems.append(f"F4 {p.relative_to(root).as_posix()}:{line}: names the delegate "
                            f"key {key!r} and the remote host {host.group(0)!r} in one file")
    return problems


def apply_scan_guard(root: Path, entries: list[dict]) -> int:
    """Fail the build when a kept file matches a guarded pattern, or pairs a delegate key name
    with a remote host; the number of guard entries checked."""
    problems = scan_guard_problems(root, entries) + key_host_problems(root)
    if problems:
        raise BuildError("the plugin tree holds text the directory's scan matched before:\n  "
                         + "\n  ".join(problems))
    return len(entries)


def _syntax_problem(path: Path) -> str | None:
    """Why a stripped file no longer parses, or None: Python by ``ast``, a shell script by
    ``sh -n`` (``bash -n`` under a bash shebang), JSON by ``json``."""
    text = path.read_text(encoding="utf-8")
    first = text.split("\n", 1)[0]
    if path.suffix == ".py":
        try:
            ast.parse(text)
        except SyntaxError as exc:
            return f"does not parse after stripping: line {exc.lineno}: {exc.msg}"
        return None
    if path.suffix == ".json":
        try:
            json.loads(text)
        except ValueError as exc:
            return f"is not JSON after stripping: {exc}"
        return None
    shebang = first.startswith("#!")
    if path.suffix == ".sh" or (shebang and re.search(r"\b(ba)?sh\b", first)):
        shell = "bash" if shebang and "bash" in first else "sh"
        proc = subprocess.run([shell, "-n", str(path)], capture_output=True, text=True)
        if proc.returncode != 0:
            return f"`{shell} -n` fails after stripping: {proc.stderr.strip()[:200]}"
    return None


def check_tree(root: Path, stripped: tuple[str, ...] | list[str] = ()) -> dict:
    """The directory's limits, as far as a build can check them. Raises on a breach.

    Each path in ``stripped`` (a file that lost a dev-only block) must also still parse."""
    files = [p for p in root.rglob("*") if p.is_file() or p.is_symlink()]
    problems = []
    for rel in stripped:
        why = _syntax_problem(root / rel)
        if why:
            problems.append(f"{rel}: {why}")
    if len(files) > FILE_COUNT_LIMIT:
        problems.append(f"{len(files)} files, over the limit of {FILE_COUNT_LIMIT}")
    for p in files:
        rel = p.relative_to(root).as_posix()
        if p.is_symlink():
            problems.append(f"{rel}: a symlink")
            continue
        size = p.stat().st_size
        if p.suffix.lower() in IMAGE_SUFFIXES:
            if size > ICON_LIMIT:
                problems.append(f"{rel}: image of {size} bytes, over {ICON_LIMIT}")
        elif size > FILE_LIMIT:
            problems.append(f"{rel}: {size} bytes, over {FILE_LIMIT}")
        if p.name in (".DS_Store", "Thumbs.db", "desktop.ini") or "__MACOSX" in rel:
            problems.append(f"{rel}: operating-system clutter")
    manifest = root / ".claude-plugin" / "plugin.json"
    if not manifest.is_file():
        problems.append(".claude-plugin/plugin.json is missing")
    if problems:
        raise BuildError("the plugin tree breaks the directory's limits:\n  " + "\n  ".join(problems))
    return {"files": len(files), "bytes": sum(p.stat().st_size for p in files)}


def build(out: Path, ref: str, repo: Path) -> dict:
    if out.exists() and any(out.iterdir()):
        raise BuildError(f"{out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", ref],
                             check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        names = {m.name for m in tar.getmembers() if m.isfile()}
        stale = [rel for rel in DEV_ONLY_FILES if rel not in names]
        if stale:
            raise BuildError("DEV_ONLY_FILES names what the ref does not have: " + ", ".join(stale))
        members = [m for m in tar.getmembers()
                   if (m.isfile() or m.isdir()) and not excluded(m.name.rstrip("/") + ("/" if m.isdir() else ""))]
        for m in members:
            if m.isfile():
                target = out / m.name
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(m) as fh:
                    target.write_bytes(fh.read())
                if m.mode & 0o111:
                    target.chmod(0o755)
    apply_scaffold(out)
    allowed = {rel: names for rel, (names, _why) in DELEGATE_CLOSURE_ALLOWED.items()}
    dev_only = apply_dev_only(out, list(DEV_ONLY_FILES), DELEGATE_ONLY_PATHS, allowed)
    shipped = [rel for rel in DELEGATE_ONLY_PATHS if (out / rel).exists()]
    if shipped:
        raise BuildError("the plugin tree holds delegate-only files: " + ", ".join(shipped))
    shrunk = []
    for p in sorted(out.rglob("*")):
        if p.is_file() and p.suffix.lower() not in IMAGE_SUFFIXES and p.stat().st_size > FILE_LIMIT:
            before = p.stat().st_size
            shrink(p)
            shrunk.append({"path": p.relative_to(out).as_posix(), "before": before, "after": p.stat().st_size})
    guarded = apply_scan_guard(out, load_scan_guard())
    summary = check_tree(out, [entry["path"] for entry in dev_only["stripped"]])
    commit = subprocess.run(["git", "-C", str(repo), "rev-parse", ref],
                            check=True, capture_output=True, text=True).stdout.strip()
    summary.update({"ref": ref, "commit": commit, "devOnly": dev_only, "shrunk": shrunk,
                    "scanGuard": guarded,
                    "delegateOnly": {"excluded": list(DELEGATE_ONLY_PATHS),
                                     "allowed": sorted(DELEGATE_CLOSURE_ALLOWED)}})
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the slim plugin tree for the Claude directory.")
    ap.add_argument("--ref", default="HEAD", help="git ref to build (default HEAD)")
    ap.add_argument("--out", type=Path, help="empty or missing directory to write the tree to")
    ap.add_argument("--check", action="store_true", help="build to a temporary directory, report, delete")
    args = ap.parse_args(argv)
    repo = Path(__file__).resolve().parents[2]
    if bool(args.out) == bool(args.check):
        ap.error("give exactly one of --out and --check")
    try:
        if args.check:
            with tempfile.TemporaryDirectory(prefix="adlc-plugin-") as tmp:
                summary = build(Path(tmp) / "plugin", args.ref, repo)
        else:
            summary = build(args.out, args.ref, repo)
    except (BuildError, subprocess.CalledProcessError) as exc:
        print(f"plugin-dist: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

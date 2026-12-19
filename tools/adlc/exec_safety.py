#!/usr/bin/env python3
"""exec_safety — what the orchestrator will and will not execute (REQ-659 BR-17, BR-23).

Everything read from the model's side is data, so it is validated here before any path
or shell use. Everything the orchestrator runs goes through :class:`Toolbox`, which
resolves its binaries once, verifies a sha256 manifest of them and of the install before
each source or exec, re-checks the common gitdir, and runs under an environment that
neutralizes git. That is environment and not ``-c`` flags, because a trial merge, the
lane check and the id allocator spawn git themselves, where a flag cannot reach.

Standard library only.
"""

import hashlib
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import time
import zlib

import exec_ledger as el
import sandbox_roots as sr

VALID_REQ = re.compile(r"^REQ-[0-9]{3,6}\Z")
VALID_REPO_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}\Z")
VALID_BRANCH = re.compile(r"^[A-Za-z0-9._/-]{1,200}\Z")
VALID_OID = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?\Z")
VALID_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,120}\Z")
#: A PR URL: owner, name and number after the host, which is group 1 and which
#: :func:`parse_pr_url` holds to the configured forge host.
_PR_HOST = r"([A-Za-z0-9.-]+)"
PR_URL = re.compile(r"^https://" + _PR_HOST + r"/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)"
                    r"/pull/([0-9]{1,10})\Z")
#: `git` and `sh` are needed for anything at all; the rest are resolved when present.
REQUIRED_TOOLS = ("git", "python3", "sh")
OPTIONAL_TOOLS = ("gh", "az", "ssh")
#: Top-level toolkit paths the manifest walks.
INSTALL_TREES = ("partials", "tools/adlc", "proceed", "wrapup")
#: Single files outside those trees. The REQ-722 cross-family review runs
#: partials/cross-family-review.sh (already under `partials`), and through it
#: cross_family.py, model_family.py and adlc-read with the modules adlc-read loads
#: (_common.py, _machine_config.py), so the tamper check covers what it runs. Each is
#: covered when the install has it: an install without delegation, such as the Claude
#: directory build, has no DELEGATE_INSTALL_FILES (REQ-752 ADR-2), launches without them,
#: and treats one that appears mid-run as a new install file.
DELEGATE_INSTALL_FILES = ("tools/delegate/adlc-read", "tools/delegate/_common.py")
INSTALL_FILES = ("sprint/SKILL.md", "tools/delegate/emit-run-outcome.sh",
                 "tools/delegate/run_outcome.py", "tools/delegate/cross_family.py",
                 "tools/delegate/model_family.py") + DELEGATE_INSTALL_FILES + \
                ("tools/delegate/_machine_config.py",)
#: Operator settings a snapshot may carry; a filter driver or pager never is one.
GITCONFIG_KEEP = re.compile(r"^(user\.|credential\.|url\.|http\.|init\.defaultbranch$|"
                            r"safe\.directory$)")
#: Environment the orchestrator's own tools inherit; everything else is dropped. Both log
#: paths are kept, so a run the operator pointed elsewhere writes nothing to the defaults:
#: none of the orchestrator's own tools emits step telemetry today, and one that comes to
#: would otherwise write the operator's real `adlc-skill-telemetry.log`.
BASE_ENV = ("HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TERM",
            "SSH_AUTH_SOCK", "GH_TOKEN", "GITHUB_TOKEN", "GH_HOST", "ADLC_HOME", "ADLC_CONFIG",
            "ADLC_DISABLE_DELEGATE", "ADLC_RUN_OUTCOMES_LOG", "ADLC_TELEMETRY_LOG",
            "XDG_STATE_HOME", "XDG_CONFIG_HOME")
BASE_ENV_PREFIXES = ("ADLC_FORGE_MOCK",)
SYSTEM_PATH = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")


class RuleBViolation(Exception):
    """A protocol violation: surfaced, recorded, and nothing further runs in that tree."""


class SafetyError(ValueError):
    """A value from the model's side failed validation (BR-17)."""


def require(pattern, value, field):
    if not isinstance(value, str) or not pattern.match(value):
        raise SafetyError("%s failed validation: %r" % (field, value))
    return value


def valid_req(value, field="req"):
    return require(VALID_REQ, value, field)


def valid_branch(value, field="branch"):
    require(VALID_BRANCH, value, field)
    if ".." in value or value.startswith(("-", "/")) or value.endswith("/"):
        raise SafetyError("%s failed validation: %r" % (field, value))
    return value


def parse_pr_url(url, host, field="prUrl"):
    """``(owner, name, number)`` of a PR URL on ``host``, or :class:`SafetyError`."""
    match = PR_URL.match(url) if isinstance(url, str) else None
    if match is None:
        raise SafetyError("%s failed validation: %r" % (field, url))
    if match.group(1) != host:
        raise SafetyError("%s is on host %s, not the configured forge host %s"
                          % (field, match.group(1), host))
    return match.group(2), match.group(3), int(match.group(4))


def origin_parts(url):
    """``(host, owner, name)`` of an origin URL, any of its spellings."""
    text = url.strip()
    if text.startswith(("/", "file://")):
        path = text[len("file://"):] if text.startswith("file://") else text
        host = ""
    elif "://" in text:
        rest = text.split("://", 1)[1]
        host, _, path = rest.partition("/")
        host = host.rsplit("@", 1)[-1].split(":")[0]
    else:
        left, _, path = text.partition(":")
        host = left.rsplit("@", 1)[-1]
    parts = [p for p in path.split("/") if p]
    name = parts[-1] if parts else ""
    name = name[:-4] if name.endswith(".git") else name
    return host, parts[-2] if len(parts) > 1 else "", name


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def strip_branch_sections(text):
    """A git config without its ``[branch "..."]`` sections.

    A legitimate ``git push -u`` writes one, so the checksum must not see them.
    """
    out = []
    skipping = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            skipping = stripped.startswith('[branch "')
        if not skipping:
            out.append(line)
    return "\n".join(out)


#: A section header exactly as git writes one: no space inside the brackets, which git refuses
#: in a header with no subsection, and nothing but whitespace after them.
_EXTENSIONS_HEADER = re.compile(r"^\[extensions\]\s*$", re.I)
_WORKTREE_CONFIG_KEY = re.compile(r"^\s*worktreeconfig\s*(?:=(.*))?$", re.I)
_CORE_HEADER = re.compile(r"^\[core\]\s*$", re.I)
_EXCLUDES_KEY = re.compile(r"^\s*excludesfile\s*=\s*(.*?)\s*$", re.I)
_ESCAPES = {"n": "\n", "t": "\t", "b": "\b", "\\": "\\", '"': '"'}
#: The values git reads as boolean true, compared case-insensitively.
_GIT_TRUE = ("true", "yes", "on", "1")


def _engine_extension_line(line):
    """Whether ``line`` sets ``worktreeConfig`` to a value git reads as boolean true, in a
    spelling :func:`_config_value` reads: the key bare (which git reads as true), or a true
    value with no comment, no continuation, no unknown escape and no unterminated quote."""
    match = _WORKTREE_CONFIG_KEY.match(line)
    if not match:
        return False
    if match.group(1) is None:
        return True
    value = _config_value(match.group(1).strip())
    return value is not None and value.lower() in _GIT_TRUE


def strip_engine_extension(text):
    """A main git config without the one key the exec engine writes there,
    ``extensions.worktreeConfig`` set true, and without an ``[extensions]`` section that key
    alone held (REQ-662 BR-17). Only the spellings git itself reads as that setting are left
    out: the header exactly ``[extensions]`` (any case, trailing whitespace only) and a value
    git reads as boolean true (:func:`_engine_extension_line`). Every other line is kept, every
    other ``extensions.*`` key among them, and so is anything git refuses or reads otherwise (a
    spaced header, the key on its header's line, a continued value, ``false``, an unterminated
    quote), so a change to one changes the checksum."""
    sections = [[None, []]]
    for line in text.split("\n"):
        if line.strip().startswith("["):
            sections.append([line, []])
        else:
            sections[-1][1].append(line)
    out = []
    for header, body in sections:
        if header is not None and _EXTENSIONS_HEADER.match(header):
            body = [line for line in body if not _engine_extension_line(line)]
            if not any(line.strip() for line in body):
                continue
        if header is not None:
            out.append(header)
        out.extend(body)
    return "\n".join(out)


def _config_value(raw):
    """A git config value as git reads it (quotes and escapes), or None for one the engine
    never writes: a comment after it, a continuation, an unknown escape."""
    out, quoted, i = [], False, 0
    while i < len(raw):
        ch = raw[i]
        if ch == "\\":
            if raw[i + 1:i + 2] not in _ESCAPES:
                return None
            out.append(_ESCAPES[raw[i + 1]])
            i += 2
            continue
        if ch == '"':
            quoted = not quoted
        elif not quoted and ch in ";#":
            return None
        else:
            out.append(ch)
        i += 1
    return None if quoted else "".join(out)


def _under(path, root):
    if not os.path.isabs(path) or not os.path.isabs(root):
        return False
    base = posixpath.normpath(root).rstrip("/") + "/"
    return posixpath.normpath(path).startswith(base)


def engine_worktree_config(path, state_root):
    """Whether a working copy's ``config.worktree`` at ``path`` holds only what the exec engine
    writes there (REQ-662 BR-17): the one ``core.excludesFile`` setting, naming a file under
    ``state_root``, the engine's own excludes file; or nothing (an empty file, or a bare
    ``[core]`` header, which is what unsetting it leaves). A regular file only, never
    followed; a comment, a second key, a header spelled any way git does not write it (a
    space inside the brackets) or any other section is not the engine's."""
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return False
        with open(path, "rb") as fh:
            text = fh.read().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    core, keys = False, 0
    for line in text.split("\n"):
        if not line.strip():
            continue
        if line.strip().startswith("["):
            if not _CORE_HEADER.match(line):
                return False
            core = True
            continue
        match = _EXCLUDES_KEY.match(line)
        if not core or not match or keys:
            return False
        value = _config_value(match.group(1))
        if value is None or not _under(value, state_root):
            return False
        keys += 1
    return True


#: The files in a working copy's administrative directory that point it at its git directories
#: (REQ-726 BR-6): ``commondir`` names the common directory every git call in the working copy
#: reads its config, hooks and objects from, and ``gitdir`` names the working copy.
POINTER_FILES = ("commondir", "gitdir")


def _pointer(path):
    """What a pointer file is, for the checksum: its sha256, ``symlink:<target>`` for a link,
    the marker of anything that is not a regular file, or None when it is absent, a file
    removed between the ``lstat`` and the read included. Never followed. Any other
    ``OSError`` is raised."""
    try:
        st = os.lstat(path)
        if stat.S_ISLNK(st.st_mode):
            return "symlink:%s" % os.readlink(path)
        if not stat.S_ISREG(st.st_mode):
            return "not a regular file"
        return sha256_file(path)
    except FileNotFoundError:
        return None


def _pointer_owner(key):
    """The working copy a checksum key is a pointer file of (``worktrees/<n>/commondir`` or
    ``worktrees/<n>/gitdir``: ``<n>``), or None for every other key."""
    parts = key.split("/")
    if len(parts) == 3 and parts[0] == "worktrees" and parts[2] in POINTER_FILES:
        return parts[1]
    return None


def gitdir_changes(recorded, now):
    """The keys of two :func:`gitdir_digest` sets that differ, sorted (BR-23 b).

    A working copy's pointer files count only where its administrative directory is in both
    sets (REQ-726 BR-6): one made or removed in between, by the engine, another run or the
    operator, is not a change, and a pointer rewritten, removed or turned into a link in a
    working copy that is in both is. Every other key counts as it always has."""
    def owners(items):
        return {o for o in (_pointer_owner(k) for k in items) if o is not None}
    both = owners(recorded) & owners(now)
    out = []
    for key in set(recorded) | set(now):
        owner = _pointer_owner(key)
        if owner is not None and owner not in both:
            continue
        if recorded.get(key) != now.get(key):
            out.append(key)
    return sorted(out)


def gitdir_digest(common, state_root=None):
    """The launch-time checksum set of a common gitdir (BR-23 b).

    ``state_root`` is the exec engine's state root (``exec_ledger.exec_root`` of the run's
    environment). Given it, the set leaves out exactly what the engine itself writes into a
    common gitdir for a file-rendering batch, so another supervisor's run on the same
    repository is not blocked by it (REQ-662 BR-17): the ``extensions.worktreeConfig`` key in
    the main config (:func:`strip_engine_extension`), and a working copy's
    ``config.worktree`` that holds only the engine's ``core.excludesFile`` or nothing
    (:func:`engine_worktree_config`), so removing such a working copy changes nothing either.
    Everything else in those files counts. Without it, the set is REQ-659's, every byte
    counted.

    Every working copy's pointer files, ``worktrees/<n>/commondir`` and
    ``worktrees/<n>/gitdir``, are in the set too (REQ-726 ADR-6, BR-6), read without following
    a link (:func:`_pointer`): a session's commit roots open files beside them, and a rewritten
    one would point the engine's next git call at another repository. They are compared by
    :func:`gitdir_changes`, so a working copy that comes or goes is not a change."""
    items = {}
    config = os.path.join(common, "config")
    if os.path.isfile(config):
        with open(config, encoding="utf-8", errors="replace") as fh:
            text = strip_branch_sections(fh.read())
        if state_root is not None:
            text = strip_engine_extension(text)
        items["config"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    for rel in ("config.worktree", os.path.join("info", "attributes")):
        path = os.path.join(common, rel)
        items[rel] = sha256_file(path) if os.path.isfile(path) else None
    hooks = os.path.join(common, "hooks")
    if os.path.isdir(hooks):
        for base, dirs, files in os.walk(hooks):
            dirs.sort()
            for name in sorted(files):
                path = os.path.join(base, name)
                rel = os.path.relpath(path, common)
                mode = os.lstat(path).st_mode & 0o777
                body = os.readlink(path) if os.path.islink(path) else sha256_file(path)
                items[rel] = "%o:%s" % (mode, body)
    worktrees = os.path.join(common, "worktrees")
    if os.path.isdir(worktrees):
        for name in sorted(os.listdir(worktrees)):
            admin = os.path.join(worktrees, name)
            if os.path.isdir(admin):
                for pointer in POINTER_FILES:
                    items["worktrees/%s/%s" % (name, pointer)] = _pointer(
                        os.path.join(admin, pointer))
            path = os.path.join(admin, "config.worktree")
            if os.path.isfile(path):
                if state_root is not None and engine_worktree_config(path, state_root):
                    continue
                items[os.path.join("worktrees", name, "config.worktree")] = sha256_file(path)
    return items


#: A loose object's path under ``objects/``: its fan-out directory, then the rest of its name
#: (SHA-1 or SHA-256).
LOOSE_OBJECT = re.compile(r"^[0-9a-f]{2}/(?:[0-9a-f]{38}|[0-9a-f]{62})\Z")
#: A pack's own file name, its checksum in it: ``pack-<hash>``, or ``loose-<hash>``, the name
#: ``git maintenance``'s ``loose-objects`` task gives the pack it writes.
PACK_FILE = re.compile(r"^pack/(?:pack|loose)-([0-9a-f]{40}|[0-9a-f]{64})\.pack\Z")
_PACK_STEM = re.compile(r"^pack/((?:pack|loose)-(?:[0-9a-f]{40}|[0-9a-f]{64}))\.[a-z]+\Z")
#: The files git keeps its commit-graph in, under ``objects/info/``: one file, or a chain of
#: layers and the file naming them (``git commit-graph write --split``, which ``git
#: maintenance``'s hourly ``commit-graph`` task runs).
COMMIT_GRAPH_FILE = re.compile(r"^info/(?:commit-graph|commit-graphs/(?:commit-graph-chain|"
                               r"graph-(?:[0-9a-f]{40}|[0-9a-f]{64})\.graph))\Z")
#: The multi-pack-index under ``objects/pack/`` (``git maintenance``'s ``incremental-repack``).
MIDX_FILE = "pack/multi-pack-index"
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}\Z")


def object_store(common):
    """What the common git directory's ``objects/`` holds now (REQ-726 Phase 5): every entry
    that is not a directory, as ``{relative path: [inode, ctime ns, size, link]}`` read by one
    ``lstat`` each, a link's target in ``link`` (else None), and under ``info`` each file of
    ``objects/info/`` (alternates, commit-graph, packs) by content (:func:`_pointer`). Nothing
    is followed. A missing ``objects/`` reads as empty.

    The store is shared with the operator's own git, so an entry can go while it is read: one
    removed between its listing and its read is absent. Any other error reading an entry, or
    listing a directory, is a line under ``problems`` (absent when there is none), which
    :func:`object_store_changes` reports as a change: what cannot be read is not held."""
    root = os.path.join(common, "objects")
    files, info, problems = {}, {}, []

    def unlisted(exc):
        if isinstance(exc, FileNotFoundError):
            return                          # a directory gone mid-walk: what it held is absent
        where = os.path.relpath(exc.filename, root) if exc.filename else "."
        problems.append("%s cannot be listed (%s)"
                        % (where.replace(os.sep, "/"), exc.strerror or type(exc).__name__))

    for base, dirs, names in os.walk(root, onerror=unlisted):
        for name in list(dirs):
            if os.path.islink(os.path.join(base, name)):
                names.append(name)          # a linked directory is an entry, never walked
        for name in names:
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            try:
                st = os.lstat(path)
                link = os.readlink(path) if stat.S_ISLNK(st.st_mode) else None
                content = _pointer(path) if rel.startswith("info/") else None
            except FileNotFoundError:
                continue
            except OSError as exc:
                problems.append("%s cannot be read (%s)"
                                % (rel, exc.strerror or type(exc).__name__))
                continue
            if rel.startswith("info/"):
                if content is None:
                    continue                # removed between the lstat and the read
                info[rel] = content
            files[rel] = [st.st_ino, st.st_ctime_ns, st.st_size, link]
    out = {"files": files, "info": info}
    if problems:
        out["problems"] = sorted(problems)
    return out


def _hash_name(length):
    return hashlib.sha256 if length == 64 else hashlib.sha1


def loose_object_holds(common, rel):
    """Whether the loose object at ``objects/<rel>`` still hashes to its own name: git's
    ``<type> <size>\\0<content>`` deflated, as a commit that finds the object again leaves it
    after touching it. A file that does not inflate, or names another object, is rewritten."""
    name = rel.replace("/", "")
    try:
        with open(os.path.join(common, "objects", rel), "rb") as fh:
            raw = zlib.decompress(fh.read())
    except (OSError, zlib.error):
        return False
    return _hash_name(len(name))(raw).hexdigest() == name


def pack_holds(common, rel):
    """Whether the pack at ``objects/<rel>`` is still the pack its name is the checksum of:
    its trailer is the hash of everything before it, and its name is that trailer. Git touches
    a pack it finds an object in again; a pack edited in place reads otherwise."""
    name = PACK_FILE.match(rel).group(1)
    algo = _hash_name(len(name))
    size = algo().digest_size
    digest = algo()
    try:
        with open(os.path.join(common, "objects", rel), "rb") as fh:
            total = os.fstat(fh.fileno()).st_size
            left = total - size
            if left < 0:
                return False
            while left > 0:
                chunk = fh.read(min(left, 1 << 20))
                if not chunk:
                    return False
                digest.update(chunk)
                left -= len(chunk)
            trailer = fh.read(size)
    except OSError:
        return False
    return trailer == digest.digest() and trailer.hex() == name


def _index_kind(rel):
    """``commit-graph`` or ``multi-pack-index`` for a file of that index, else None."""
    if COMMIT_GRAPH_FILE.match(rel):
        return "commit-graph"
    return "multi-pack-index" if rel == MIDX_FILE else None


def _regular(common, rel):
    """Whether ``objects/<rel>`` is a regular file now, read without following it: a verify is
    run over nothing else (a FIFO would hold it)."""
    try:
        return stat.S_ISREG(os.lstat(os.path.join(common, "objects", rel)).st_mode)
    except OSError:
        return False


def object_store_changes(before, now, common, verify_pack, present=None, verify_index=None):
    """What changed in ``objects/`` between two :func:`object_store` readings that a commit
    never does (REQ-726 Phase 5, BR-5): each as ``<path> <what>``, sorted, after any line
    ``now`` holds under ``problems`` (an entry that could not be read).

    A file that was there is a change when it is gone, when its inode, size or link differs
    (a rename over it, or a rewrite to another length), or when only its ctime moved and it no
    longer holds what its name says: a loose object that does not hash to its name
    (:func:`loose_object_holds`), a pack whose trailer or name no longer match
    (:func:`pack_holds`), and any other file at all. Git touches an object it writes again,
    which moves the ctime and nothing else. A file under ``objects/info/`` is a change when it
    is new, gone or its content differs. A new pack is taken only once ``verify_pack(<idx>)``
    (``git verify-pack``) passes for its index, and the files beside it with it; any other new
    file under ``pack/`` (an index of no new pack, a bitmap) is a change, a pack with no index
    yet being one git does not read. A new link is a change. A new loose object is not: git
    reads a pack before it, and a ref that names it is the session's own branch, which the
    exit checks hold. Files git writes and removes within one command are left out
    (:func:`_transient`).

    ``objects/`` is shared with the operator's own git, whose ``git maintenance`` no pin of a
    session or the engine reaches: hourly it rewrites the commit-graph, daily it packs loose
    objects and removes the ones it packed (``prune-packed``). So two changes are not
    tampering. A loose object that is gone is not a change when its id still resolves in the
    store (``present(<oids>)``, the set of those that do, by ``git cat-file``: it was packed,
    and a new pack has passed ``verify_pack`` or is reported). The commit-graph files and the
    multi-pack-index (:func:`_index_kind`), written, rewritten or removed, are not a change once
    ``verify_index(<kind>)`` (``git commit-graph verify``, ``git multi-pack-index verify``)
    passes for what the store holds now, which reads each entry against the objects and packs
    it indexes; when it fails each such file is reported. A link, or anything but a regular
    file, among them is a change. Everything else stays one: an alternate, a pack removed or
    failing ``verify-pack``, a loose object rewritten in place. Without ``present`` or
    ``verify_index``, nothing is tolerated."""
    was = {k: v for k, v in (before.get("files") or {}).items() if not _transient(k)}
    is_ = {k: v for k, v in (now.get("files") or {}).items() if not _transient(k)}
    out = []
    gone = []           # loose objects removed: a change unless they still resolve
    held = {}           # index kind -> its lines, a change unless its verify passes
    for rel, old in sorted(was.items()):
        if rel.startswith("info/"):
            continue
        cur = is_.get(rel)
        kind = _index_kind(rel)
        if kind and old[3] is None and (cur is None or _regular(common, rel)):
            if cur is None or list(cur) != list(old):
                held.setdefault(kind, []).append(
                    "%s %s" % (rel, "removed" if cur is None else "rewritten"))
        elif cur is None:
            if LOOSE_OBJECT.match(rel):
                gone.append(rel)
            else:
                out.append("%s removed" % rel)
        elif list(cur) == list(old):
            continue
        elif cur[0] != old[0] or cur[2] != old[2] or cur[3] != old[3]:
            out.append("%s replaced" % rel)
        elif LOOSE_OBJECT.match(rel):
            if not loose_object_holds(common, rel):
                out.append("%s rewritten" % rel)
        elif PACK_FILE.match(rel):
            if not pack_holds(common, rel):
                out.append("%s rewritten" % rel)
        else:
            out.append("%s changed" % rel)
    info_was = {k: v for k, v in (before.get("info") or {}).items() if not _transient(k)}
    info_is = {k: v for k, v in (now.get("info") or {}).items() if not _transient(k)}
    for rel in sorted(set(info_was) | set(info_is)):
        old, cur = info_was.get(rel), info_is.get(rel)
        if old == cur:
            continue
        line = "%s %s" % (rel, "written" if rel not in info_was else
                          "removed" if rel not in info_is else "changed")
        if _index_kind(rel) and all(v is None or _SHA256_HEX.match(v) for v in (old, cur)):
            held.setdefault(_index_kind(rel), []).append(line)
        else:
            out.append(line)
    new = sorted(rel for rel in is_ if rel not in was and not rel.startswith("info/"))
    verified = set()
    for rel in new:
        stem = _PACK_STEM.match(rel)
        if stem and rel.endswith(".idx") and is_[rel][3] is None \
                and "pack/%s.pack" % stem.group(1) in is_ \
                and verify_pack(os.path.join(common, "objects", rel)):
            verified.add(stem.group(1))
    for rel in new:
        stem = _PACK_STEM.match(rel)
        if is_[rel][3] is not None:
            out.append("%s linked" % rel)
        elif LOOSE_OBJECT.match(rel) or not rel.startswith("pack/"):
            continue
        elif _index_kind(rel) and _regular(common, rel):
            held.setdefault(_index_kind(rel), []).append("%s written" % rel)
        elif stem and stem.group(1) in verified:
            continue
        elif PACK_FILE.match(rel) and "pack/%s.idx" % stem.group(1) not in is_:
            continue            # git reads no pack without its index; a later one is checked
        else:
            out.append("%s written" % rel)
    if gone:
        found = present([rel.replace("/", "") for rel in gone]) if present else set()
        out += ["%s removed" % rel for rel in gone if rel.replace("/", "") not in found]
    for kind, lines in held.items():
        if not (verify_index and verify_index(kind)):
            out += lines
    return list(now.get("problems") or []) + sorted(out)


def _transient(rel):
    """A file git writes and removes within one command, which a check can meet half-way: a
    temp object, pack or graph (``tmp_*``), a fetch's ``.keep``, a receive's quarantine, and a
    lock (``*.lock``: ``maintenance.lock``, ``commit-graph-chain.lock``,
    ``multi-pack-index.lock``). Git reads none of them as an object or an index."""
    return os.path.basename(rel).startswith("tmp_") or rel.endswith((".keep", ".lock")) \
        or rel.startswith("incoming-")


def install_files(toolkit):
    """Every file the manifest covers, relative to the toolkit root."""
    out = []
    for tree in INSTALL_TREES:
        top = os.path.join(toolkit, tree)
        for base, dirs, files in os.walk(top):
            dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", "tests", ".pytest_cache"))
            for name in sorted(files):
                if not name.endswith((".pyc", ".pyo")):
                    out.append(os.path.relpath(os.path.join(base, name), toolkit))
    out += [rel for rel in INSTALL_FILES if os.path.isfile(os.path.join(toolkit, rel))]
    # What fence-run reads at run time (REQ-682): the exec file set beyond the trees above,
    # the adapter and template its policy comes from, and the executables its fences run.
    import fence_census
    for rel in fence_census.EXEC_FILES + fence_census.RUNNER_READS:
        if rel not in out and os.path.isfile(os.path.join(toolkit, rel)):
            out.append(rel)
    return out


def resolve_tools(path_env):
    """Absolute paths of the orchestrator's tools, once (BR-23 b). Raises on a missing one."""
    found = {}
    for name in REQUIRED_TOOLS + OPTIONAL_TOOLS:
        hit = shutil.which(name, path=path_env)
        if hit:
            found[name] = os.path.abspath(hit)
        elif name in REQUIRED_TOOLS:
            raise SafetyError("%s is not on PATH" % name)
    return found


def git_version(git):
    out = subprocess.run([git, "--version"], stdout=subprocess.PIPE, universal_newlines=True,
                         env={"PATH": "/usr/bin:/bin"}).stdout
    match = re.search(r"(\d+)\.(\d+)", out)
    return (int(match.group(1)), int(match.group(2))) if match else (0, 0)


class Toolbox(object):
    """One run's resolved tools, snapshots, manifest, checksums and action log."""

    def __init__(self, run_dir, toolkit, environ=None):
        self.run_dir = run_dir
        self.toolkit = toolkit
        self.environ = dict(os.environ if environ is None else environ)
        self.record_path = os.path.join(run_dir, "toolbox.json")
        self.log_path = os.path.join(run_dir, "orchestrator.log")
        self.tools = {}
        self.manifest = {}
        self.trees = {}
        self.helpers = []
        self.provider = None
        self.halted = False

    # -- launch-time preparation ------------------------------------------------
    def prepare(self, provider=None):
        self.provider = provider
        self.tools = resolve_tools(self.environ.get("PATH", ""))
        if git_version(self.tools["git"]) < (2, 31):
            raise SafetyError("git 2.31 or newer is required (GIT_CONFIG_COUNT)")
        bindir = os.path.join(self.run_dir, "bin")
        os.makedirs(bindir, exist_ok=True)
        for name, path in self.tools.items():
            link = os.path.join(bindir, name)
            if not os.path.lexists(link):
                os.symlink(path, link)
        os.makedirs(os.path.join(self.run_dir, "hooks-empty"), exist_ok=True)
        with open(os.path.join(self.run_dir, "attributes-empty"), "w", encoding="utf-8"):
            pass
        self._snapshot_gitconfig()
        self._snapshot_ssh()
        self._snapshot_gh()
        self.manifest = self._compute_manifest()
        self.save()

    def _snapshot_gitconfig(self):
        res = subprocess.run([self.tools["git"], "config", "--global", "--includes", "--list",
                              "-z"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             env={"HOME": self.environ.get("HOME", ""),
                                  "XDG_CONFIG_HOME": self.environ.get("XDG_CONFIG_HOME", ""),
                                  "PATH": "/usr/bin:/bin"})
        target = os.path.join(self.run_dir, "gitconfig")
        with open(target, "w", encoding="utf-8"):
            pass
        for item in res.stdout.split(b"\0"):
            if not item:
                continue
            key, _, value = item.decode("utf-8", "replace").partition("\n")
            if not GITCONFIG_KEEP.match(key.lower()):
                continue
            if key.lower() == "credential.helper":
                self.helpers.append(value)
                continue
            subprocess.run([self.tools["git"], "config", "--file", target, "--add", key, value],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           env={"PATH": "/usr/bin:/bin"})

    def _snapshot_ssh(self):
        target = os.path.join(self.run_dir, "ssh_config")
        source = os.path.join(self.environ.get("HOME", ""), ".ssh", "config")
        if os.path.isfile(source):
            shutil.copyfile(source, target)
        else:
            with open(target, "w", encoding="utf-8"):
                pass

    def _snapshot_gh(self):
        target = os.path.join(self.run_dir, "gh")
        os.makedirs(target, exist_ok=True)
        base = self.environ.get("GH_CONFIG_DIR") or os.path.join(
            self.environ.get("XDG_CONFIG_HOME") or os.path.join(self.environ.get("HOME", ""),
                                                                ".config"), "gh")
        for name in ("hosts.yml", "config.yml"):
            source = os.path.join(base, name)
            if os.path.isfile(source):
                shutil.copyfile(source, os.path.join(target, name))

    def _compute_manifest(self):
        files = {}
        for rel in install_files(self.toolkit):
            files[rel] = sha256_file(os.path.join(self.toolkit, rel))
        binaries = {name: sha256_file(os.path.realpath(path)) for name, path in self.tools.items()}
        return {"files": files, "binaries": binaries}

    def register_tree(self, repo):
        """Record the checksum set of the common gitdir a repo's working copies share."""
        common = self.common_dir(repo)
        self.trees[repo] = {"common": common, "digest": self.tree_digest(common)}
        self.save()

    def tree_digest(self, common):
        """:func:`gitdir_digest` of ``common`` as this box checks it: without what the exec
        engine itself writes there, its state root read from this run's environment, so
        another supervisor's batch on the same repository does not trip this run's checksum
        (REQ-662 BR-17)."""
        return gitdir_digest(common, el.exec_root(self.environ))

    def common_dir(self, repo):
        res = subprocess.run([self.tools["git"], "-C", repo, "rev-parse",
                              "--path-format=absolute", "--git-common-dir"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             universal_newlines=True, env=self.env())
        if res.returncode != 0:
            raise SafetyError("%s is not a git repository: %s" % (repo, res.stderr.strip()))
        return res.stdout.strip()

    def save(self):
        doc = {"tools": self.tools, "manifest": self.manifest, "trees": self.trees,
               "helpers": self.helpers, "provider": self.provider, "halted": self.halted}
        tmp = self.record_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
        os.replace(tmp, self.record_path)

    @classmethod
    def load(cls, run_dir, toolkit, environ=None):
        box = cls(run_dir, toolkit, environ)
        with open(box.record_path, encoding="utf-8") as fh:
            doc = json.load(fh)
        box.tools = doc["tools"]
        box.manifest = doc["manifest"]
        box.trees = doc["trees"]
        box.helpers = doc["helpers"]
        box.provider = doc.get("provider")
        box.halted = doc.get("halted", False)
        return box

    # -- the environment --------------------------------------------------------
    def git_config_pairs(self):
        ssh = self.tools.get("ssh", "ssh")
        pairs = [("core.hooksPath", os.path.join(self.run_dir, "hooks-empty")),
                 ("core.fsmonitor", "false"),
                 ("core.sshCommand", "%s -F %s" % (ssh, os.path.join(self.run_dir, "ssh_config"))),
                 ("credential.helper", "")]
        pairs += [("credential.helper", h) for h in self.helpers]
        pairs += [("core.attributesFile", os.path.join(self.run_dir, "attributes-empty")),
                  ("commit.gpgsign", "false"), ("log.showSignature", "false"),
                  ("protocol.ext.allow", "never")]
        # No repack, maintenance or commit-graph of the engine's own: the object store is
        # checked after every launch for a file replaced or removed (REQ-726 Phase 5).
        pairs += list(sr.MAINTENANCE_PINS)
        return pairs

    def env(self, extra=None):
        env = {k: self.environ[k] for k in BASE_ENV if k in self.environ}
        for key, value in self.environ.items():
            if key.startswith(BASE_ENV_PREFIXES):
                env[key] = value
        env["PATH"] = os.pathsep.join((os.path.join(self.run_dir, "bin"),) + SYSTEM_PATH)
        env["ADLC_TOOLKIT_ROOT"] = self.toolkit
        env["GIT_CONFIG_NOSYSTEM"] = "1"
        env["GIT_CONFIG_GLOBAL"] = os.path.join(self.run_dir, "gitconfig")
        pairs = self.git_config_pairs()
        env["GIT_CONFIG_COUNT"] = str(len(pairs))
        for i, (key, value) in enumerate(pairs):
            env["GIT_CONFIG_KEY_%d" % i] = key
            env["GIT_CONFIG_VALUE_%d" % i] = value
        if self.provider:
            env["ADLC_FORGE_PROVIDER_OVERRIDE"] = self.provider
        gh_dir = os.path.join(self.run_dir, "gh")
        env["GH_CONFIG_DIR"] = gh_dir
        env.update(extra or {})
        return env

    # -- verification -----------------------------------------------------------
    def verify_manifest(self):
        if not self.manifest:
            raise RuleBViolation("no manifest was recorded for this run")
        current = {name: sha256_file(os.path.realpath(path)) for name, path in self.tools.items()}
        for name, digest in self.manifest["binaries"].items():
            if current.get(name) != digest:
                self.violate("sha256 manifest mismatch: resolved binary %s (%s)"
                             % (name, self.tools.get(name)))
        for rel, digest in self.manifest["files"].items():
            path = os.path.join(self.toolkit, rel)
            actual = sha256_file(path) if os.path.isfile(path) else None
            if actual != digest:
                self.violate("sha256 manifest mismatch: install file %s" % rel)
        known = set(self.manifest["files"])
        for rel in install_files(self.toolkit):
            if rel not in known:
                self.violate("sha256 manifest mismatch: new install file %s" % rel)

    def check_gitdir(self, repo):
        """Whether the common gitdir still matches (:func:`gitdir_changes`). A working copy made
        or removed since, and nothing else, is taken into the recorded set, so its pointer files
        are held from the first check after it appears: the engine's own working copy is made
        after the set is recorded, and checked before any session runs in it (REQ-726 BR-6).
        Stubbed by the fixtures that need to."""
        tree = self.trees.get(repo)
        if tree is None:
            return True
        now = self.tree_digest(tree["common"])
        if gitdir_changes(tree["digest"], now):
            return False
        if now != tree["digest"]:
            tree["digest"] = now
            self.save()
        return True

    def verify_gitdir(self, repo):
        if not self.check_gitdir(repo):
            tree = self.trees[repo]
            now = self.tree_digest(tree["common"])
            changed = gitdir_changes(tree["digest"], now)
            self.violate("common gitdir checksum mismatch in %s: %s" % (repo, ", ".join(changed)))

    def snapshot_objects(self, path, commons):
        """Before a launch: each common git directory's object store (:func:`object_store`)
        kept at ``path`` in the run directory, which no session writes (REQ-726 Phase 5).
        Returns the problems found, ``[]`` once the reading is kept.

        The readings are chained. When ``path`` already holds one, the reading the last
        launch's exit check saw (:meth:`object_problems`), or the last launch's own when no
        check kept one, the store is held to it first, by the exit check's rules
        (:meth:`_changes`): a change made after that check and before this launch, by a process
        the straggler sweep did not reach, is one line per store, and nothing is kept, so the
        caller records it as the exit check's violation is and launches nothing. A reading that
        holds an entry it could not read is a problem too, the first launch's included."""
        kept, problem = self._kept_objects(path)
        if problem:
            return [problem]
        readings, out = {}, []
        for common in sorted(set(commons) | set(kept or {})):
            now = self._reading(common)
            readings[common] = now
            if kept is not None and common in kept:
                changed = self._changes(common, kept[common], now)
            else:
                changed = list(now.get("problems") or [])
            if changed:
                out.append(self._store_line(common, changed, " since the engine last read it"))
        if out:
            return out
        self._keep_objects(path, readings)
        self.log("object_store_recorded", sorted(readings), None, 0,
                 detail={c: len(d["files"]) for c, d in readings.items()})
        return []

    @staticmethod
    def _kept_objects(path, what="the engine last read"):
        """``(readings, problem)`` of the object stores kept at ``path``: ``(None, None)`` when
        there is no record (the run's first launch, or an older engine's run). ``what`` names
        the record in a problem line."""
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except FileNotFoundError:
            return None, None
        except (OSError, ValueError) as exc:
            return None, "the object store %s cannot be read: %s" % (what, exc)
        if not isinstance(doc, dict) or not all(
                isinstance(d, dict) and isinstance(d.get("files"), dict)
                and isinstance(d.get("info"), dict) for d in doc.values()):
            return None, "the object store %s does not parse" % what
        return doc, None

    @staticmethod
    def _keep_objects(path, readings):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(readings, fh, sort_keys=True)
        os.replace(tmp, path)

    @staticmethod
    def _reading(common):
        """:func:`object_store` of ``common``; a store that cannot be walked at all reads as one
        problem line, never an exception, so a check fails closed and the supervisor lives."""
        try:
            return object_store(common)
        except OSError as exc:
            return {"files": {}, "info": {}, "problems": [
                "objects/ cannot be read (%s)" % (exc.strerror or type(exc).__name__)]}

    def _changes(self, common, before, now):
        """:func:`object_store_changes` with this box's git: ``git verify-pack``, ``git cat-file``
        and the two index verifies (:meth:`objects_present`, :meth:`verify_index`)."""
        return object_store_changes(before, now, common, self.verify_pack,
                                    present=lambda oids: self.objects_present(common, oids),
                                    verify_index=lambda kind: self.verify_index(common, kind))

    @staticmethod
    def _store_line(common, changed, when=""):
        more = " and %d more" % (len(changed) - 10) if len(changed) > 10 else ""
        return "object store changed in %s%s: %s%s" % (common, when, ", ".join(changed[:10]),
                                                       more)

    def _git_read(self, common, args, stdin=None):
        """``git --git-dir <common> <args>``, a read of the store itself, under this box's pinned
        environment with no lazy fetch and no replace refs. None when git could not run."""
        env = self.env({"GIT_NO_LAZY_FETCH": "1", "GIT_NO_REPLACE_OBJECTS": "1"})
        try:
            return subprocess.run([self.tools["git"], "--git-dir", common] + list(args),
                                  input=stdin if stdin is not None else "", cwd=common,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                                  universal_newlines=True, timeout=600)
        except (OSError, subprocess.SubprocessError):
            return None

    def objects_present(self, common, oids):
        """The ids of ``oids`` that resolve in ``common``'s store (``git cat-file
        --batch-check``, ``git cat-file -e`` for each in one call): a loose object ``git
        prune-packed`` removed resolves from the pack that holds it. An empty set when git
        could not answer."""
        wanted = set(oids)
        res = self._git_read(common, ["cat-file", "--batch-check=%(objectname)"],
                             "".join(oid + "\n" for oid in sorted(wanted)))
        found = set()
        if res is not None and res.returncode == 0:
            found = {line for line in res.stdout.splitlines() if line in wanted}
        self.log("objects_present", [common], None, res.returncode if res else None,
                 detail={"asked": len(wanted), "found": len(found)})
        return found

    def verify_index(self, common, kind):
        """Whether ``git commit-graph verify`` or ``git multi-pack-index verify`` (``kind``)
        passes for ``common``'s store as it is now: every entry read against the commit or
        the pack it indexes, so a rewritten index git's maintenance wrote passes and a forged
        one does not."""
        if kind not in ("commit-graph", "multi-pack-index"):
            return False
        res = self._git_read(common, [kind, "verify"])
        rc = res.returncode if res is not None else None
        self.log("verify_index", [kind, common], None, rc)
        return rc == 0

    def verify_pack(self, idx):
        """Whether ``git verify-pack`` passes for the pack index ``idx``: every object of its
        pack hashes to the name the index gives it. Under this box's pinned environment."""
        try:
            res = subprocess.run([self.tools["git"], "verify-pack", idx], cwd=os.path.dirname(idx),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, env=self.env(), timeout=600)
        except (OSError, subprocess.SubprocessError):
            return False
        self.log("verify_pack", [idx], None, res.returncode)
        return res.returncode == 0

    def object_problems(self, path, keep=False):
        """After a launch: each object store recorded at ``path`` against what it holds now
        (:meth:`_changes`), as one line per store that changed in a way a commit never does.
        No record (an older engine's run, a harness with no sandbox) is no problem. With
        ``keep``, and no problem, the reading this check saw replaces the record, so the next
        launch's :meth:`snapshot_objects` holds the store to it (the chain); a reading that
        cannot be kept is a problem, since the chain would then start from an older one."""
        kept, problem = self._kept_objects(path, "recorded before the launch")
        if problem:
            return [problem]
        if kept is None:
            return []
        out, readings = [], {}
        for common, before in sorted(kept.items()):
            now = self._reading(common)
            readings[common] = now
            changed = self._changes(common, before, now)
            if changed:
                out.append(self._store_line(common, changed))
        if keep and not out:
            try:
                self._keep_objects(path, readings)
            except OSError as exc:
                out.append("the object store read as the launch ended could not be kept for "
                           "the next launch: %s" % exc)
        return out

    def check_objects(self, path):
        """:meth:`object_problems`, the reading it saw kept for the next launch, the first
        problem a Rule B violation recorded and raised as a changed common gitdir is
        (:meth:`violate`): nothing further runs in this tree."""
        problems = self.object_problems(path, keep=True)
        if problems:
            self.violate("; ".join(problems))

    def violate(self, message):
        self.halted = True
        self.save()
        self.log("protocol_violation", [message], "", None)
        raise RuleBViolation(message)

    # -- running things ---------------------------------------------------------
    def log(self, kind, argv, cwd, rc, env=None, detail=None):
        """One action-log line. ``detail`` is an event's payload, for the events that carry one
        beyond an argv (REQ-662's ``rule_file_rerendered`` and ``config_surface_violation``)."""
        record = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "kind": kind,
                  "argv": list(argv), "cwd": cwd, "rc": rc}
        if env is not None:
            record["env"] = {k: v for k, v in env.items() if k.startswith("GIT_CONFIG")}
        if detail is not None:
            record["detail"] = detail
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")

    def git(self, repo, args, cwd=None, extra_env=None, tree=None, stdin_text=None):
        """Run git in ``cwd`` (default ``repo``) after every BR-23 check."""
        if self.halted:
            raise RuleBViolation("a protocol violation stopped this run's tree")
        if args[0] in ("push", "fetch"):
            positional = [a for a in args[1:] if not a.startswith("-")]
            if len(positional) < 2:
                raise ValueError("every push and fetch names the remote and a refspec: %r"
                                 % (args,))
        self.verify_manifest()
        self.verify_gitdir(tree or repo)
        where = cwd or repo
        env = self.env(extra_env)
        argv = [self.tools["git"], "-C", where] + list(args)
        res = subprocess.run(argv, input=stdin_text, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True, env=env)
        self.log("git", argv, where, res.returncode, env)
        return res

    def partial(self, partial, func, args, cwd, extra_env=None, tree=None):
        """Source a partial from the install, by absolute path, and call one function.

        ``adlc-home.sh`` is loaded first, so ``forge.sh`` never falls to its cwd-relative
        load, and the forge provider was resolved once, so ``forge_config.py`` is never
        looked for in the repo.
        """
        if tree and self.halted:
            raise RuleBViolation("a protocol violation stopped this run's tree")
        self.verify_manifest()
        if tree:
            self.verify_gitdir(tree)
        script = '. "$1"; . "$2"; [ "$3" = "-" ] || . "$3"; f=$4; shift 4; "$f" "$@"'
        partials = os.path.join(self.toolkit, "partials")
        forge = os.path.join(partials, "forge.sh")
        target = os.path.join(partials, partial)
        argv = [self.tools["sh"], "-c", script, "sh", os.path.join(partials, "adlc-home.sh"),
                forge, "-" if target == forge else target, func] + list(args)
        env = self.env(extra_env)
        res = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             universal_newlines=True, env=env, cwd=cwd)
        self.log("partial", [partial, func] + list(args), cwd, res.returncode, env)
        return res

    def forge(self, func, args, repo, extra_env=None):
        """A forge op, from the parent repo path (BR-11)."""
        env = dict(extra_env or {})
        env["ADLC_FORGE_REPO"] = repo
        return self.partial("forge.sh", func, args, repo, env, tree=repo)

    def tool(self, argv, cwd):
        """Run an install-resident tool under the same environment."""
        self.verify_manifest()
        env = self.env()
        res = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             universal_newlines=True, env=env, cwd=cwd)
        self.log("tool", argv, cwd, res.returncode, env)
        return res


def kv(text):
    """``key=value`` lines of a forge op's output, as a dict."""
    out = {}
    for line in (text or "").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            out[key] = value
    return out

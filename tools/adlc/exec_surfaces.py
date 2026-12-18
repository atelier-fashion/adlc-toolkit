#!/usr/bin/env python3
"""exec_surfaces — every file the exec engine writes for a run, outside its run directory
(REQ-662 ADR-4: BR-4, BR-15, BR-16).

Two places:

* **A working copy.** Each ``exec.config_surfaces`` entry is a path the harness reads once the
  folder is trusted. The engine renders each one whole or makes it absent: the adapter's own
  rule file (``exec.rule_file``) with the run's text, a project-rendered surface inside one
  (the working-copy config) with its project render, and nothing else. A directory surface
  is compared with a manifest of sha256 per file, and a stray file in it is deleted. The
  project's own allowlist file inside a surface is absent, because the exec rule file is the
  whole policy, and under ``context_delivery: prompt`` so is the harness's hook file.
* **A user policy folder.** ``exec.user_policy_file`` is the toolkit's own deny-tier file
  beside the operator's rules. It is written whole and atomically, under a lock, and the
  folder is checked against a manifest the engine recorded when it wrote the file.

Three checks use one manifest. Before a launch and before a resume a working-copy mismatch is
repaired by the render and reported (``rule_file_rerendered``), and a policy-folder mismatch
refuses the run. Once the harness exits, the one check after it ran, any mismatch is a
``config_surface_violation``. The expected manifest is the orchestrator's, kept in the run
directory: nothing a harness can write decides a check here (LESSON-718), and the engine runs
nothing it reads.

Every write ``lstat``s every component: a symlink, a hardlink or a non-regular file is
refused, and the resolved path must be under the root it was written for. The write itself
then walks with directory descriptors, each component opened ``O_NOFOLLOW`` relative to the
one above it, so a component swapped for a link after the check is refused, not followed.
Nothing here follows a link or opens anything but a regular file. Paths are compared by
:func:`fold`, as a case- and normalization-insensitive filesystem resolves them.

``bypass_config_keys`` are read from the user config and the working-copy config before a
launch and before a resume. TOML is read with ``toml_merge.scan``, the reader the renderer
uses (LESSON-716), and a file that cannot be read with certainty refuses the run. A watched key
whose value spans lines is a hit that names its lines, never its text (REQ-721 BR-8, BR-17).
On a harness that sandboxes what no rule matches, the working-copy config also names the
commit roots the engine resolved for that working copy (REQ-726 ADR-1), and the scan accepts
exactly those there and nothing in the user config. Each ``bypass_config_dirs`` directory, a
user folder whose files the harness loads in every repository, must hold no file matching its
patterns: one that does refuses the run naming the file, and a folder that cannot be listed
refuses too. Each ``bypass_config_files`` path, a user file the harness rewrites or reads in a
way no key names, refuses the run by its presence alone, naming it: a link there counts, a
dangling one included, and nothing in it is read (REQ-662 ADR-32). Path-keyed saved approvals
(REQ-662 ADR-18) are compared case-folded only where the filesystem compares names without case
(:func:`covers`).

What the render writes or removes in a working copy is hidden from git for the run, best
effort (BR-17): a tracked path is marked ``skip-worktree`` and restored from the blob oid
recorded at launch, an untracked one is listed in an engine-owned excludes file that the
working copy's own ``core.excludesFile`` names. The control is the halt-time PR-diff gate,
which is ``exec_gates``'; the trust entry in the user config (BR-5) is not done here either.

No harness name is compared here: every path and key comes from the adapter. Standard library
only.
"""

import contextlib
import fnmatch
import hashlib
import json
import os
import posixpath
import re
import secrets
import stat
import subprocess
import unicodedata
from collections import OrderedDict, namedtuple

import exec_ledger as el
import exec_trust as et
import harness_adapter as ha
import harness_render as hr
import toml_merge

#: What a path reads as when it is not one regular file: the manifest's value in place of a
#: checksum. ``None`` is absent.
SYMLINK = "symlink"
HARDLINK = "hardlink"
DIRECTORY = "directory"
SPECIAL = "special file"
#: How long a writer waits for the policy file's lock before it refuses.
LOCK_TIMEOUT_S = 30.0
#: A file the engine writes into a working copy or a policy folder.
FILE_MODE = 0o644
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
#: BUG-304: the folder at the root of each working copy where an exec session keeps its
#: scratch files, such as a PR body it passes with ``--arg-file``. Its own ``.gitignore``
#: ignores everything in it, itself included, so a scratch file never makes the tree dirty and
#: no session has to delete one: Claude's tier admits no ``rm`` at all. Cleanup's ``git
#: worktree remove --force`` takes the folder with the working copy.
SCRATCH_DIR = ".adlc-scratch"
SCRATCH_IGNORE = ("# Written by the ADLC exec engine (BUG-304): git ignores this folder, this "
                  "file included.\n*\n")

#: One path that is not what the manifest says: ``expected`` is a sha256 or None (absent),
#: ``found`` a sha256, None or one of the markers above.
Change = namedtuple("Change", "path expected found")
#: One ``bypass_config_keys`` key a config file sets to a value the toolkit's render does not.
#: ``value`` is its one-line text and ``lines`` None; for a value that spans lines or meets a
#: ``"""`` or ``'''`` delimiter, ``value`` is None and ``lines`` the lines it is on, so no
#: text from inside it is kept (REQ-721 ADR-6, BR-17).
Hit = namedtuple("Hit", "path key value lines", defaults=(None,))
#: One file found in a ``bypass_config_dirs`` directory: the directory, the entry's path below
#: it (``/`` between components) and the pattern it matched. Names the file, never its text.
DirHit = namedtuple("DirHit", "path entry pattern")
#: One ``bypass_config_files`` path that is present (REQ-662 ADR-32): its absolute path. Its
#: presence alone refuses the run; nothing in it is read, so it names the file and nothing else.
FileHit = namedtuple("FileHit", "path")
#: One config surface: its path, and whether it is a directory.
Surface = namedtuple("Surface", "rel directory")


class SurfaceRefused(Exception):
    """A write, a scan or a check refused: the message names the path, nothing was changed."""

    def __init__(self, message, path=None, key=None):
        super().__init__(message)
        self.path = path
        self.key = key


# ---- paths -----------------------------------------------------------------------------------
def _parts(rel):
    """``rel`` as path components: relative, with no empty, ``.`` or ``..`` segment."""
    text = str(rel).rstrip("/")
    if not text or text.startswith("/") or "\\" in text:
        raise SurfaceRefused("%r is not a relative path the engine writes" % (rel,), rel)
    parts = text.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise SurfaceRefused("%r holds an empty, `.` or `..` segment, so it could resolve "
                             "outside its root" % (rel,), rel)
    return parts


def fold(path):
    """``path`` as a case-insensitive filesystem compares it (LESSON-718): in one Unicode
    normal form (NFD, since macOS resolves an NFC and an NFD spelling to one file),
    case-folded, NFD again (folding can compose), and with ``posixpath.normpath``'s segments,
    so ``a//b`` and ``a/./b`` are ``a/b``. A relative repository path and an absolute one fold
    alike, and nothing is resolved on disk. The one fold the manifest, the hiding and the
    PR-diff gate (``exec_gates``) compare with."""
    text = unicodedata.normalize("NFD", unicodedata.normalize("NFD", str(path)).casefold())
    return posixpath.normpath(text) if text else text


def within(root, path):
    """Whether ``path`` resolves under ``root``, both resolved and compared case-folded."""
    base = fold(os.path.realpath(root))
    target = fold(os.path.realpath(path))
    return target.startswith(base.rstrip(os.sep) + os.sep)


def _inside(rel, surface):
    a, b = fold(rel), fold(surface)
    return a == b or a.startswith(b + "/")


def user_path(path, environ):
    """A ``$HOME/`` or ``$ADLC_HOME/`` path of the adapter, expanded with the run's own
    environment: the one the harness is handed, not this process's."""
    for name in ("$HOME", "$ADLC_HOME"):
        if path == name or path.startswith(name + "/"):
            base = (environ or {}).get(name[1:])
            if not base and name == "$ADLC_HOME":
                import adlc_home
                base = adlc_home.adlc_home()
            if not base or not os.path.isabs(base):
                raise SurfaceRefused("%s is not an absolute path in the run's environment, so "
                                     "%s cannot be placed" % (name, path), path)
            return base.rstrip("/") + path[len(name):]
    raise SurfaceRefused("%r is not under $HOME/ or $ADLC_HOME/" % (path,), path)


def is_user_path(path):
    return str(path).startswith(("$HOME/", "$ADLC_HOME/"))


# ---- what is at a path, read without following anything ---------------------------------------
def _sha_open(path, st):
    """The sha256 of the regular file at ``path``, opened without following a link and checked
    to be the file ``st`` describes; :data:`SPECIAL` when it was swapped in between."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | os.O_NONBLOCK)
    except OSError:
        return SPECIAL
    try:
        now = os.fstat(fd)
        if not stat.S_ISREG(now.st_mode) or (now.st_dev, now.st_ino) != (st.st_dev, st.st_ino):
            return SPECIAL
        digest = hashlib.sha256()
        while True:
            chunk = os.read(fd, 1 << 16)
            if not chunk:
                break
            digest.update(chunk)
        return digest.hexdigest()
    finally:
        os.close(fd)


def found(root, rel):
    """What ``rel`` under ``root`` is now: its sha256, None when absent, or a marker naming
    what it is instead. No link is followed and only a regular file with one link is read."""
    path = root
    parts = _parts(rel)
    for i, part in enumerate(parts):
        path = os.path.join(path, part)
        try:
            st = os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            return None
        last = i == len(parts) - 1
        if stat.S_ISLNK(st.st_mode):
            return SYMLINK if last else "%s at %s" % (SYMLINK, "/".join(parts[:i + 1]))
        if not last:
            if not stat.S_ISDIR(st.st_mode):
                return "%s at %s" % (SPECIAL, "/".join(parts[:i + 1]))
            continue
        if stat.S_ISDIR(st.st_mode):
            return DIRECTORY
        if not stat.S_ISREG(st.st_mode):
            return SPECIAL
        if st.st_nlink > 1:
            return HARDLINK
        return _sha_open(path, st)
    return None


def sha256_text(text):
    data = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    return hashlib.sha256(data).hexdigest()


def _entries(root, rel):
    """``(rel, found)`` for every entry under the directory ``rel`` that is not itself a real
    directory, walked with ``lstat`` and never through a link. A ``rel`` that is not a real
    directory is itself the one entry."""
    top = os.path.join(root, *_parts(rel))
    try:
        st = os.lstat(top)
    except (FileNotFoundError, NotADirectoryError):
        return []
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        return [(rel.rstrip("/"), found(root, rel))]
    out = []
    pending = [rel.rstrip("/")]
    while pending:
        current = pending.pop()
        with os.scandir(os.path.join(root, *_parts(current))) as it:
            names = sorted(entry.name for entry in it)
        for name in names:
            child = current + "/" + name
            full = os.path.join(root, *_parts(child))
            try:
                cst = os.lstat(full)
            except FileNotFoundError:
                continue
            if stat.S_ISDIR(cst.st_mode) and not stat.S_ISLNK(cst.st_mode):
                pending.append(child)
            else:
                out.append((child, found(root, child)))
    return sorted(out)


# ---- the guarded write -----------------------------------------------------------------------
def _refuse(root, parts, i, why):
    shown = "/".join(parts[:i + 1])
    raise SurfaceRefused("%s in %s %s, so the engine neither writes nor reads through it "
                         "(REQ-662 BR-15)" % (shown, root, why), shown)


def check(root, rel, kind="file"):
    """``lstat`` every component of ``rel`` under ``root``. A symlink anywhere is refused; a
    component above the last must be a real directory; the last, when present, must be one
    regular file with one link (``kind`` ``file``) or a real directory (``dir``). The resolved
    path must be under ``root``. A missing component ends the walk: it is created by the
    write."""
    parts = _parts(rel)
    path = root
    for i, part in enumerate(parts):
        path = os.path.join(path, part)
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            break
        last = i == len(parts) - 1
        if stat.S_ISLNK(st.st_mode):
            _refuse(root, parts, i, "is a symlink")
        if not last or kind == "dir":
            if not stat.S_ISDIR(st.st_mode):
                _refuse(root, parts, i, "is not a directory but a %s"
                        % ("file" if stat.S_ISREG(st.st_mode) else "FIFO, socket or device"))
            continue
        problem = _file_problem(st)
        if problem:
            _refuse(root, parts, i, problem)
    if not within(root, os.path.join(root, *parts)):
        raise SurfaceRefused("%s resolves outside %s, so the engine neither writes nor reads "
                             "it (REQ-662 BR-15)" % (rel, root), rel)


def _file_problem(st):
    """Why the entry ``st`` (an ``lstat``) is not one regular file with one link, or None."""
    if stat.S_ISLNK(st.st_mode):
        return "is a symlink"
    if stat.S_ISDIR(st.st_mode):
        return "is a directory, not a file"
    if not stat.S_ISREG(st.st_mode):
        return "is not a regular file but a FIFO, socket or device"
    if st.st_nlink > 1:
        return "is a hardlink (%d links)" % st.st_nlink
    return None


# ---- the descriptor walk (REQ-662 review fix 3) ------------------------------------------------
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
#: A component below the root: a real directory, never through a link, never blocking.
_DIR_FLAGS = os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW | os.O_NONBLOCK
#: The root itself, which may be the operator's link (a policy folder in their dotfiles).
_ROOT_FLAGS = os.O_RDONLY | _O_DIRECTORY | os.O_NONBLOCK
#: The calls the walk makes relative to a directory descriptor.
_DIR_FD_CALLS = ("open", "mkdir", "rename", "unlink", "rmdir", "stat")


def _dir_fd_missing():
    """What this platform's ``os`` lacks for a descriptor walk; read once, at import."""
    missing = [name for name in _DIR_FD_CALLS if getattr(os, name) not in os.supports_dir_fd]
    if os.stat not in os.supports_follow_symlinks:
        missing.append("stat(follow_symlinks=False)")
    if os.listdir not in os.supports_fd:
        missing.append("listdir(fd)")
    if not (_O_NOFOLLOW and _O_DIRECTORY):
        missing.append("O_NOFOLLOW and O_DIRECTORY")
    return missing


_DIR_FD_MISSING = _dir_fd_missing()


def _need_dir_fd():
    """Refuse, loudly, on a platform whose ``os`` cannot walk by directory descriptor: the
    path form would follow a component swapped for a link after the check."""
    if _DIR_FD_MISSING:
        raise SurfaceRefused("this platform's os module has no descriptor-relative %s, so the "
                             "engine cannot write a working copy or a policy folder without "
                             "following a link swapped in after its check; refusing (REQ-662 "
                             "BR-15)" % ", ".join(_DIR_FD_MISSING))


def _why(exc):
    return os.strerror(exc.errno) if getattr(exc, "errno", None) else exc.__class__.__name__


def _step(parent, part, create):
    """One component of a descriptor walk: ``part`` in the directory ``parent``, opened as a
    real directory and never through a link (``O_NOFOLLOW``), made first (mode 0755,
    relative to ``parent``) when ``create`` and it is missing. Returns its descriptor, or None
    when it is missing and ``create`` is false. A link, a file, a FIFO or anything else there
    raises :class:`OSError`, which the walk turns into a refusal naming the component."""
    if create:
        try:
            os.mkdir(part, 0o755, dir_fd=parent)
        except FileExistsError:
            pass
    try:
        fd = os.open(part, _DIR_FLAGS, dir_fd=parent)
    except FileNotFoundError:
        if create:
            raise
        return None
    if not stat.S_ISDIR(os.fstat(fd).st_mode):
        os.close(fd)
        raise NotADirectoryError(part)
    return fd


def _walk(root, parts, create):
    """A descriptor for the directory ``parts`` names under ``root``: the root opened (it may
    be a link), then each component by :func:`_step`, relative to the descriptor above it, so
    nothing below the root is reached by path. None when a component is missing and
    ``create`` is false. A component that is a link or not a real directory refuses, naming
    it. The caller closes the descriptor."""
    _need_dir_fd()
    try:
        fd = os.open(root, _ROOT_FLAGS)
    except OSError as exc:
        if isinstance(exc, FileNotFoundError) and not create:
            return None
        raise SurfaceRefused("%s cannot be opened as a directory (%s), so nothing is written "
                             "under it (REQ-662 BR-15)" % (root, _why(exc)), root)
    try:
        for i, part in enumerate(parts):
            try:
                nxt = _step(fd, part, create)
            except OSError as exc:
                _refuse(root, parts, i, "is a symlink or not a real directory (%s)" % _why(exc))
            if nxt is None:
                return None
            os.close(fd)
            fd = nxt
        out, fd = fd, None
        return out
    finally:
        if fd is not None:
            os.close(fd)


def _same(a, b):
    return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


def guarded_write(root, rel, text, mode=FILE_MODE):
    """Write ``text`` to ``rel`` under ``root`` whole and atomically, with ``mode``.

    Every component is checked first (:func:`check`). The write then walks from the root by
    directory descriptor (:func:`_walk`), making each missing directory relative to the one
    above it, so a component swapped for a link after the check refuses instead of being
    followed. A temp file is made in the last directory (``O_EXCL | O_NOFOLLOW``), written,
    given ``mode`` on its own descriptor, and renamed over the target relative to that
    directory; the target, when present, must be one regular file with one link, and after
    the rename the name must hold the file written, with one link. Returns the sha256 of
    what was written."""
    data = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    parts = _parts(rel)
    last = len(parts) - 1
    check(root, rel, "file")
    parent = _walk(root, parts[:-1], create=True)
    try:
        tmp = ".adlc-exec-%s" % secrets.token_hex(8)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW, 0o600,
                     dir_fd=parent)
        try:
            written = os.fstat(fd)
            try:
                view = memoryview(data)
                while view:
                    view = view[os.write(fd, view):]
                os.fchmod(fd, mode)
                try:
                    there = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
                except FileNotFoundError:
                    there = None
                problem = there is not None and _file_problem(there)
                if problem:
                    _refuse(root, parts, last, problem)
                os.rename(tmp, parts[-1], src_dir_fd=parent, dst_dir_fd=parent)
            except BaseException:
                try:
                    if _same(os.stat(tmp, dir_fd=parent, follow_symlinks=False), written):
                        os.unlink(tmp, dir_fd=parent)
                except OSError:
                    pass
                raise
            now = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
            if not _same(now, written) or os.fstat(fd).st_nlink != 1:
                _refuse(root, parts, last, "changed as it was written")
        finally:
            os.close(fd)
    finally:
        os.close(parent)
    check(root, rel, "file")
    return sha256_text(data)


def _remove_at(parent, name, st):
    """Delete ``name`` in the directory ``parent``, ``st`` its ``lstat``: a real directory
    with everything under it, each walked by descriptor (``O_NOFOLLOW``, and it must still be
    the directory ``st`` describes), anything else unlinked, never followed or opened."""
    if not stat.S_ISDIR(st.st_mode):
        os.unlink(name, dir_fd=parent)
        return
    fd = os.open(name, _DIR_FLAGS, dir_fd=parent)
    try:
        if not _same(os.fstat(fd), st):
            raise SurfaceRefused("%s changed while it was removed, so nothing under it is "
                                 "(REQ-662 BR-15)" % name, name)
        for child in sorted(os.listdir(fd)):
            _remove_at(fd, child, os.stat(child, dir_fd=fd, follow_symlinks=False))
    finally:
        os.close(fd)
    os.rmdir(name, dir_fd=parent)


def guarded_remove(root, rel):
    """Make ``rel`` under ``root`` absent: a link, a FIFO or a file is unlinked (never
    followed or opened), a real directory deleted with what is under it. A component above it
    that is a link or not a directory is refused, at the check and again as the removal walks
    to it by descriptor (:func:`_walk`). Returns whether anything was there."""
    parts = _parts(rel)
    if len(parts) > 1:
        check(root, "/".join(parts[:-1]), "dir")
    parent = _walk(root, parts[:-1], create=False)
    if parent is None:
        return False
    try:
        try:
            st = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
        except (FileNotFoundError, NotADirectoryError):
            return False
        _remove_at(parent, parts[-1], st)
    finally:
        os.close(parent)
    return True


# ---- the working copy's render and its manifest ----------------------------------------------
def _data(adapter):
    """The loaded adapter dict, from an ``ExecAdapter`` or the dict itself."""
    return adapter.adapter if hasattr(adapter, "adapter") else adapter


def surfaces(block, rendered=()):
    """The adapter's ``config_surfaces``: a :class:`Surface` each. A surface is a directory
    when it is declared with a trailing ``/`` or a rendered file lies under it, never because
    of what is on disk."""
    out = []
    for item in block.get("config_surfaces") or []:
        rel = str(item).rstrip("/")
        directory = str(item).endswith("/") or any(
            _inside(r, rel) and fold(r) != fold(rel) for r in rendered)
        out.append(Surface(rel, directory))
    return out


def roots_key(adapter):
    """``(table, key)`` of the working-copy config where the harness reads its writable roots:
    the adapter's ``paths.config.user_owned`` (REQ-655), the one key in its config that names
    writable roots, or None when it declares none."""
    owned = ((_data(adapter).get("paths") or {}).get("config") or {}).get("user_owned") or {}
    table, key = owned.get("table"), owned.get("key")
    return (table, key) if table and key else None


def roots_text(adapter, roots):
    """The table that names ``roots`` as the harness's writable roots, as the working-copy
    config holds it (REQ-726 ADR-1): its header, then the key with the paths on one line, in
    the spelling the bypass scan compares (:func:`_owned_values`). Every root is an absolute
    path with no quote, backslash or control character (``sandbox_roots`` checks that before
    a root is made); one that is not refuses here too."""
    spot = roots_key(adapter)
    if spot is None:
        raise SurfaceRefused("harness %s declares no paths.config.user_owned key for writable "
                             "roots, so the commit roots have nowhere to go"
                             % _data(adapter).get("name"))
    for root in roots:
        if not isinstance(root, str) or not os.path.isabs(root) or \
                re.search(r'["\\\x00-\x1f\x7f]', root):
            raise SurfaceRefused("writable root %r is not an absolute path the config can hold "
                                 "as written" % (root,))
    return "[%s]\n%s = %s\n" % (spot[0], spot[1], json.dumps(list(roots)))


def working_copy_render(adapter, files, toolkit, roots=None):
    """What the engine writes into a working copy for one run, as an ordered map of path to
    text (rendered whole) or None (absent). ``files`` is the run's
    ``harness_render.ExecFiles`` (or None when both tiers are flags), rendered with the run's
    own branch.

    The rule file holds ``files.rule_file``. Every project-rendered file inside a config
    surface is rendered as the project render renders it, so the exec render of the
    working-copy config equals the project render (AC-22); the project's allowlist file is
    absent, because the exec rule file is the whole policy, and under ``context_delivery:
    prompt`` so is the hook file (BR-15). An adapter with no config surface and no rule file
    gets nothing, and no render is run for it.

    ``roots`` are this working copy's commit roots (REQ-726 ADR-1), resolved by the engine for
    it, or None. Given them, the working-copy config is the project render followed by the
    table that names them (:func:`roots_text`); a render with no working-copy config to hold
    them refuses."""
    data = _data(adapter)
    block = data.get("exec") or {}
    declared = [str(s).rstrip("/") for s in block.get("config_surfaces") or []]
    config_rel = ((data.get("paths") or {}).get("config") or {}).get("project")
    out = OrderedDict()
    if declared:
        wanted = [s for s in ha.SURFACES if s != "agents"]
        try:
            plans, _printed = hr.plan_surfaces(data, "project", os.sep, toolkit, wanted)
        except hr.RenderError as exc:
            raise SurfaceRefused("harness %s: the project render of a config surface failed: "
                                 "%s" % (data.get("name"), exc))
        for plan in plans:
            if not any(_inside(plan.rel, s) for s in declared):
                continue
            if "permissions" in plan.surfaces:
                out[plan.rel] = None
            elif "hooks" in plan.surfaces and block.get("context_delivery") == "prompt":
                out[plan.rel] = None
            else:
                out[plan.rel] = plan.content
    rule = block.get("rule_file")
    if rule and files is not None and getattr(files, "rule_file", None) is not None:
        out.pop(rule, None)
        out[rule] = files.rule_file
    if roots:
        if not config_rel or out.get(config_rel) is None:
            raise SurfaceRefused("harness %s renders no working-copy config, so the commit "
                                 "roots have nowhere to go" % data.get("name"))
        text = out[config_rel]
        out[config_rel] = text + ("\n" if text else "") + roots_text(data, roots)
    return out


def manifest_of(render, block):
    """The manifest a working copy must match after ``render``: ``files`` (path to sha256),
    ``absent`` (paths that must not exist) and ``directories`` (directory surfaces, where any
    other file is a stray). A file surface the render does not name is absent."""
    files = OrderedDict((rel, sha256_text(text)) for rel, text in render.items()
                        if text is not None)
    absent = [rel for rel, text in render.items() if text is None]
    directories = []
    for surface in surfaces(block, list(files)):
        if surface.directory:
            directories.append(surface.rel)
        elif not any(fold(surface.rel) == fold(r) for r in list(files) + absent):
            absent.append(surface.rel)
    return {"files": dict(files), "absent": sorted(set(absent)),
            "directories": sorted(set(directories))}


def _expected(root, rel, files):
    """Whether a walked ``rel`` is a manifest file: spelled the same, or a case variant that is
    the same directory entry, as a case-insensitive filesystem would have it."""
    if rel in files:
        return True
    for want in files:
        if fold(want) == fold(rel):
            try:
                return os.path.samestat(os.lstat(os.path.join(root, *_parts(want))),
                                        os.lstat(os.path.join(root, *_parts(rel))))
            except OSError:
                return False
    return False


def render(root, plan, block):
    """Bring the working copy at ``root`` to ``plan`` (:func:`working_copy_render`): every
    file written whole, every absent path removed, every stray in a directory surface deleted.
    Every component is checked before anything is changed, so a refusal changes nothing.

    Returns ``(manifest, changes)``: ``changes`` is a :class:`Change` per path the render
    wrote or removed, ``found`` what was there before. ``found == expected`` is a checksum
    that matched: the file was already the render."""
    manifest = manifest_of(plan, block)
    for rel in manifest["files"]:
        check(root, rel, "file")
    for rel in manifest["directories"]:
        check(root, rel, "dir")
    for rel in manifest["absent"]:
        parts = _parts(rel)
        if len(parts) > 1:
            check(root, "/".join(parts[:-1]), "dir")
    changes = []
    for rel, text in plan.items():
        if text is None:
            continue
        before = found(root, rel)
        written = guarded_write(root, rel, text)
        changes.append(Change(rel, written, before))
    for rel in manifest["absent"]:
        before = found(root, rel)
        if guarded_remove(root, rel):
            changes.append(Change(rel, None, before))
    for directory in manifest["directories"]:
        for rel, what in _entries(root, directory):
            if not _expected(root, rel, manifest["files"]):
                guarded_remove(root, rel)
                changes.append(Change(rel, None, what))
    return manifest, changes


def make_scratch(root):
    """Make the working copy's scratch folder (:data:`SCRATCH_DIR`) and write its ignore file
    whole, through :func:`guarded_write`, so a symlink, a file in the folder's place or a
    hardlinked ignore file refuses (:class:`SurfaceRefused`) instead of being followed. Run
    before every launch, relaunch and close-out: the session may have edited the file."""
    guarded_write(root, SCRATCH_DIR + "/.gitignore", SCRATCH_IGNORE)


def verify(root, manifest):
    """Every :class:`Change` between the working copy at ``root`` and ``manifest``, read and
    never written: a file that differs, an absent path that exists, a stray in a directory
    surface. Empty when the working copy is what the engine rendered."""
    out = []
    for rel, sha in sorted(manifest.get("files", {}).items()):
        now = found(root, rel)
        if now != sha:
            out.append(Change(rel, sha, now))
    for rel in manifest.get("absent", []):
        now = found(root, rel)
        if now is not None:
            out.append(Change(rel, None, now))
    shown = {fold(c.path) for c in out}
    for directory in manifest.get("directories", []):
        for rel, what in _entries(root, directory):
            if fold(rel) not in shown and not _expected(root, rel, manifest.get("files", {})):
                out.append(Change(rel, None, what))
    return out


def rendered_paths(manifest):
    """``(paths, prefixes)`` of a working-copy manifest: every path the engine renders or makes
    absent for a run, file surfaces included, and the directory surfaces, each a prefix. What
    the halt-time PR-diff gate and the hiding of exec-rendered paths cover (BR-17)."""
    paths = set(manifest.get("files", {})) | set(manifest.get("absent", []))
    return sorted(paths), sorted(set(manifest.get("directories", [])))


def reload_effective(block):
    """Whether a rule file edited mid-run can take effect before the next re-render (BR-15):
    ``live`` says so, ``startup`` says not, and ``unknown`` is read as ``live``."""
    return block.get("rules_reload") != "startup"


def change_text(change):
    """One :class:`Change` as a person reads it."""
    def shown(value):
        if value is None:
            return "absent"
        return "sha256 %s" % value[:12] if _SHA_RE.match(value) else value
    return "%s: expected %s, found %s" % (change.path, shown(change.expected),
                                          shown(change.found))


def violation_text(change, block, where):
    """A ``config_surface_violation`` as the blocked run, or the failed close-out, and the run
    log state it (BR-15)."""
    reach = ("rules_reload is %s, so the edit may have taken effect mid-run"
             % block.get("rules_reload", "unknown") if reload_effective(block) else
             "rules_reload is startup, so the edit could not take effect before the next "
             "re-render")
    return "config_surface_violation at %s: %s changed since the engine rendered it; %s" % (
        where, change_text(change), reach)


# ---- hiding what the render wrote from git, and restoring it (BR-17) -------------------------
#: The setting a working copy's own ``core.excludesFile`` needs, and the git that first has it.
WORKTREE_CONFIG = "extensions.worktreeConfig"
WORKTREE_CONFIG_GIT = (2, 20)
#: The index modes a hidden path is written back as: a file and an executable file.
_RESTORABLE = {"100644": FILE_MODE, "100755": 0o755}
#: One stage-0 index entry: its ``ls-files -t`` tag (``S`` is skip-worktree), mode and oid.
Entry = namedtuple("Entry", "tag mode oid")


def renders_files(block):
    """Whether an adapter writes into a working copy for a run (a rule file or a config
    surface). Only such an adapter hides anything from git or needs
    ``extensions.worktreeConfig``; a flags-only one is unchanged (BR-1)."""
    return bool(block.get("config_surfaces") or block.get("rule_file"))


def _git(box, repo, args, what, cwd=None, ok=(0,)):
    """``box.git``, which runs with hooks and fsmonitor disabled; any other exit status
    refuses, naming ``what``."""
    res = box.git(repo, args, cwd=cwd)
    if res.returncode not in ok:
        raise SurfaceRefused("%s failed in %s: %s" % (what, cwd or repo, res.stderr.strip()))
    return res


def worktree_config(box, repo):
    """``repo`` reading config per working copy, which hiding an untracked render needs:
    ``present`` when its git config already sets ``extensions.worktreeConfig``, ``enabled``
    when this call has set it in the repository's own config, where it stays set.

    Refused, naming the setting, when the git predates it, when the config sets it false, and
    when the config sets ``core.worktree`` or a true ``core.bare``: with the extension on,
    every linked working copy reads those, and git's worktree documentation moves them to the
    main working tree's ``config.worktree`` first, a change the engine does not make."""
    match = re.search(r"(\d+)\.(\d+)", box.git(repo, ["version"]).stdout)
    version = (int(match.group(1)), int(match.group(2))) if match else (0, 0)
    if version < WORKTREE_CONFIG_GIT:
        raise SurfaceRefused("%s needs git %d.%d or newer, and this git is %d.%d" % (
            (WORKTREE_CONFIG,) + WORKTREE_CONFIG_GIT + version), WORKTREE_CONFIG)

    def local(key, kind=None):
        args = ["config", "--local"] + (["--type=" + kind] if kind else []) + ["--get", key]
        res = _git(box, repo, args, "reading %s" % key, ok=(0, 1))
        return res.stdout.strip() if res.returncode == 0 else None

    have = local(WORKTREE_CONFIG, "bool")
    if have == "true":
        return "present"
    if have == "false":
        raise SurfaceRefused("%s is false in %s's git config, and the engine hides what it "
                             "renders in a working copy through `git config --worktree`, which "
                             "needs it true" % (WORKTREE_CONFIG, repo), WORKTREE_CONFIG)
    moved = [key for key, value in (("core.worktree", local("core.worktree")),
                                    ("core.bare", local("core.bare", "bool")))
             if value and value != "false"]
    if moved:
        raise SurfaceRefused("enabling %s in %s is refused: its git config sets %s, which every "
                             "linked working copy would then read, and git's worktree "
                             "documentation moves it to config.worktree first"
                             % (WORKTREE_CONFIG, repo, " and ".join(moved)), WORKTREE_CONFIG)
    res = box.git(repo, ["config", "--local", WORKTREE_CONFIG, "true"])
    if res.returncode != 0 or local(WORKTREE_CONFIG, "bool") != "true":
        raise SurfaceRefused("enabling %s in %s was refused: %s" % (
            WORKTREE_CONFIG, repo, res.stderr.strip() or "it does not read back true"),
            WORKTREE_CONFIG)
    return "enabled"


def _index(box, repo, wc, paths):
    """``{path: Entry}`` for each stage-0 index entry of ``wc`` at or under one of ``paths``,
    matched case-folded (``:(icase,literal)``), as a case-insensitive filesystem resolves
    them. The keys are the index's own spelling."""
    if not paths:
        return {}
    specs = [":(icase,literal)%s" % str(p).rstrip("/") for p in paths]
    res = _git(box, repo, ["ls-files", "-z", "-s", "-t", "--"] + specs, "listing the index",
               cwd=wc)
    out = {}
    for item in res.stdout.split("\0"):
        head, _, rel = item.partition("\t")
        fields = head.split(" ")
        if rel and len(fields) == 4 and fields[3] == "0":
            out[rel] = Entry(fields[0], fields[1], fields[2])
    return out


def inherited_excludes(box, repo, environ):
    """The text of the excludes file a working copy of ``repo`` reads without the engine's
    setting, which that setting replaces: the repository's ``core.excludesFile``, else the
    operator's global one, else git's default (``$XDG_CONFIG_HOME/git/ignore``,
    ``~/.config/git/ignore``). Read as patterns, never run; one that cannot be read is empty."""
    environ = environ or {}
    res = box.git(repo, ["config", "--local", "--path", "--get", "core.excludesFile"])
    path = res.stdout.strip() if res.returncode == 0 else ""
    env = {"HOME": environ.get("HOME", ""), "XDG_CONFIG_HOME": environ.get("XDG_CONFIG_HOME", ""),
           "PATH": "/usr/bin:/bin"}
    if not path:
        res = subprocess.run([box.tools["git"], "config", "--global", "--path", "--get",
                              "core.excludesFile"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True, env=env,
                             cwd=box.run_dir)
        path = res.stdout.strip() if res.returncode == 0 else ""
    if not path and (env["XDG_CONFIG_HOME"] or env["HOME"]):
        path = os.path.join(env["XDG_CONFIG_HOME"] or os.path.join(env["HOME"], ".config"),
                            "git", "ignore")
    if not os.path.isabs(path):
        return ""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _ignore_line(rel):
    """``rel`` as one gitignore pattern matching that path alone, from the working-copy root."""
    return "/" + "".join("\\" + c if c in "\\*?[ " else c for c in rel)


def hide(box, repo, wc, manifest, record, excludes, environ=None, gitdir_write=None,
         checkpoint=None):
    """Keep what :func:`render` wrote or removed in ``wc``, a working copy of ``repo``, out of
    git's view for the run. ``record`` is the run record's entry for ``wc`` (``{}`` the first
    time), updated in place and returned:

    * ``launchBlobs``: each tracked path the render covers (``manifest``'s files and absent
      paths, and anything under a directory surface), with the index mode and blob oid it had
      when first hidden. Recorded once: a path first tracked at a later launch or resume is
      recorded as None, so a commit the model made is never taken for the launch state.
    * ``skipWorktree``: each of those paths, marked ``skip-worktree``.
    * ``untracked``: each rendered file git does not track, listed in ``excludes``, an
      engine-owned file outside the working copy that this working copy's ``core.excludesFile``
      names (``git config --worktree``; the shared ``info/exclude`` is never written), after
      the excludes file that setting replaces (:func:`inherited_excludes`).

    ``gitdir_write(write)`` runs ``write``, the one call here that changes a file the common
    gitdir checksum covers (REQ-659 BR-23 b). ``checkpoint(record)`` is called once
    ``record`` holds ``launchBlobs``, ``skipWorktree``, ``untracked`` and ``excludesFile``,
    and before each git write (the skip-worktree marks, the working copy's
    ``core.excludesFile``), so the caller can save the run record first: a supervisor that
    dies after a write leaves a record that names it, and :func:`restore` undoes what it
    names and finds done. By default it does nothing. This is best effort: ``git add
    --sparse`` and ``git update-index --no-skip-worktree`` defeat it, a declared residual
    (BR-19), and the halt-time PR-diff gate is the control."""
    gitdir_write = gitdir_write or (lambda write: write())
    checkpoint = checkpoint or (lambda record: None)
    paths, prefixes = rendered_paths(manifest)
    for rel in paths + prefixes:
        _parts(rel)
        if "\n" in rel or "\r" in rel:
            raise SurfaceRefused("%r holds a line break, so no excludes line can name it"
                                 % (rel,), rel)
    index = _index(box, repo, wc, paths + prefixes)
    first = "launchBlobs" not in record
    blobs = record.setdefault("launchBlobs", {})
    for rel, entry in sorted(index.items()):
        if rel not in blobs:
            blobs[rel] = {"mode": entry.mode, "oid": entry.oid} if first else None
    mark = sorted(rel for rel, entry in index.items() if entry.tag != "S")
    record["skipWorktree"] = sorted(set(record.get("skipWorktree") or []) | set(index))
    tracked = {fold(rel) for rel in index}
    record["untracked"] = sorted(r for r in manifest.get("files", {}) if fold(r) not in tracked)
    if record["untracked"]:
        record["excludesFile"] = excludes
    if mark:
        checkpoint(record)
        _git(box, repo, ["update-index", "--skip-worktree", "--"] + mark,
             "marking skip-worktree", cwd=wc)
    if record["untracked"]:
        text = ("# Written by the ADLC exec engine for one run (REQ-662 BR-17): the excludes "
                "file this setting replaces, then the paths the engine renders untracked.\n"
                + inherited_excludes(box, repo, environ).rstrip("\n") + "\n"
                + "".join(_ignore_line(rel) + "\n" for rel in record["untracked"]))
        el.atomic_write(excludes, text.encode("utf-8"))
        res = _git(box, repo, ["config", "--worktree", "--get", "core.excludesFile"],
                   "reading core.excludesFile", cwd=wc, ok=(0, 1))
        if res.returncode != 0 or res.stdout.strip() != excludes:
            checkpoint(record)
            gitdir_write(lambda: _git(
                box, repo, ["config", "--worktree", "core.excludesFile", excludes],
                "`git config --worktree core.excludesFile` (%s)" % WORKTREE_CONFIG, cwd=wc))
    return record


def index_blobs(box, repo, wc, manifest):
    """Each tracked path the render covers in ``wc`` (``manifest``'s files and absent paths, and
    anything under a directory surface), with the index mode and blob oid it has now: what
    :func:`hide` records as ``launchBlobs`` the first time, and what an engine rebase records
    again once the working copy is on the rebased tree, so a restore writes the rebased
    content back, never the pre-rebase blob over it (BR-17)."""
    paths, prefixes = rendered_paths(manifest)
    return {rel: {"mode": entry.mode, "oid": entry.oid}
            for rel, entry in sorted(_index(box, repo, wc, paths + prefixes).items())}


def _write_blob(box, repo, wc, rel, entry, staging):
    """The blob ``entry`` names, written to ``rel`` under ``wc`` byte for byte: read with
    ``git unpack-file`` in ``staging``, outside the working copy, then written by
    :func:`guarded_write` with its index mode, set on the descriptor written, never by path."""
    if entry["mode"] not in _RESTORABLE:
        raise SurfaceRefused("its launch entry has mode %s, which the engine does not write"
                             % entry["mode"], rel)
    os.makedirs(staging, exist_ok=True)
    res = _git(box, repo, ["--git-dir=" + box.common_dir(repo), "unpack-file", entry["oid"]],
               "reading blob %s" % entry["oid"], cwd=staging)
    tmp = os.path.join(staging, os.path.basename(res.stdout.strip()))
    try:
        with open(tmp, "rb") as fh:
            data = fh.read()
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)
    guarded_write(wc, rel, data, _RESTORABLE[entry["mode"]])


def restore(box, repo, wc, record, staging, gitdir_write=None):
    """Undo :func:`hide` in ``wc``, before the final push and at cleanup: each path tracked at
    launch written back from the blob oid recorded then (never from HEAD, which may have
    moved), each untracked render removed unless the branch now tracks it, each skip-worktree
    mark the engine set cleared, and ``core.excludesFile`` unset where it is still the
    engine's. Idempotent; a working copy that is gone is left alone.

    Returns ``{"restored", "removed", "unmarked", "problems"}``. A path that cannot be
    restored is a problem, never a stop, because cleanup goes on."""
    gitdir_write = gitdir_write or (lambda write: write())
    out = {"restored": [], "removed": [], "unmarked": [], "problems": []}
    if not os.path.isdir(wc):
        return out
    excludes = record.get("excludesFile")
    if excludes:
        res = box.git(repo, ["config", "--worktree", "--get", "core.excludesFile"], cwd=wc)
        if res.returncode == 0 and res.stdout.strip() == excludes:
            res = gitdir_write(lambda: box.git(
                repo, ["config", "--worktree", "--unset", "core.excludesFile"], cwd=wc))
            if res.returncode != 0:
                out["problems"].append("core.excludesFile: %s" % res.stderr.strip())
    blobs = record.get("launchBlobs") or {}
    marked = record.get("skipWorktree") or []
    index = _index(box, repo, wc, sorted(set(marked) | set(blobs) |
                                         set(record.get("untracked") or [])))
    unmark = [rel for rel in marked if rel in index and index[rel].tag == "S"]
    if unmark:
        res = box.git(repo, ["update-index", "--no-skip-worktree", "--"] + unmark, cwd=wc)
        if res.returncode != 0:
            out["problems"].append("skip-worktree: %s" % res.stderr.strip())
        else:
            out["unmarked"] = unmark
    if out["unmarked"] == unmark:
        record["skipWorktree"] = []
    for rel in sorted(blobs):
        if blobs[rel] is None:
            continue
        try:
            _write_blob(box, repo, wc, rel, blobs[rel], staging)
            out["restored"].append(rel)
        except (SurfaceRefused, OSError) as exc:
            out["problems"].append("%s: %s" % (rel, exc))
    tracked = {fold(rel) for rel in index}
    for rel in record.get("untracked") or []:
        if fold(rel) in tracked:
            continue
        try:
            if guarded_remove(wc, rel):
                out["removed"].append(rel)
        except (SurfaceRefused, OSError) as exc:
            out["problems"].append("%s: %s" % (rel, exc))
    return out


# ---- bypass_config_keys (BR-16) --------------------------------------------------------------
def _owned_values(data, rel, roots=None):
    """The values the toolkit's own render of the config at ``rel`` sets: the adapter's
    ``paths.config.values`` when ``rel`` is that surface's project or user path. A key set to
    one of these does not relax anything: the toolkit's render writes it.

    ``roots`` are the commit roots the engine rendered into this working copy's config
    (REQ-726 ADR-1, BR-7), or None. Given them, the working-copy config's writable-roots key
    (:func:`roots_key`) is owned too, with exactly that list: a root more, a root less or
    another order is a hit, and so is the key in the user config, which is never given roots."""
    spec = (data.get("paths") or {}).get("config") or {}
    if rel in (spec.get("project"), spec.get("user")):
        owned = dict(spec.get("values") or {})
        spot = roots_key(data)
        if roots and spot and rel == spec.get("project"):
            owned["%s.%s" % spot] = list(roots)
        return owned
    return {}


def _read_config(path, user):
    """The text of the config at ``path``, or None when it is absent. A working-copy config is
    read only as one regular file with one link, opened ``O_NOFOLLOW``; a user config may be
    the operator's link, and must resolve to a regular file. Either is opened ``O_NONBLOCK``
    and checked, on the descriptor, to be the file the check saw, as :func:`_sha_open` does:
    one swapped in between is refused, never read, and a FIFO never blocks the read."""
    try:
        st = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    flags = os.O_RDONLY | os.O_NONBLOCK
    if user:
        try:
            st = os.stat(path)
        except OSError:
            raise SurfaceRefused("%s is a link to nothing" % path, path)
    elif stat.S_ISLNK(st.st_mode) or st.st_nlink > 1:
        raise SurfaceRefused("%s is a %s, which the engine does not read as a config"
                             % (path, "symlink" if stat.S_ISLNK(st.st_mode) else "hardlink"),
                             path)
    else:
        flags |= _O_NOFOLLOW
    if not stat.S_ISREG(st.st_mode):
        raise SurfaceRefused("%s is not a regular file, so it cannot be read as a config"
                             % path, path)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise SurfaceRefused("%s is a symlink or changed while it was read (%s), so it is not "
                             "read as a config" % (path, _why(exc)), path)
    try:
        now = os.fstat(fd)
        if not stat.S_ISREG(now.st_mode) or not _same(now, st) or \
                (not user and now.st_nlink > 1):
            raise SurfaceRefused("%s changed while it was read, so it is not read as a config"
                                 % path, path)
        chunks = []
        while True:
            chunk = os.read(fd, 1 << 16)
            if not chunk:
                break
            chunks.append(chunk)
    except OSError as exc:
        raise SurfaceRefused("%s cannot be read: %s" % (path, exc.__class__.__name__), path)
    finally:
        os.close(fd)
    try:
        return b"".join(chunks).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SurfaceRefused("%s cannot be read: %s" % (path, exc.__class__.__name__), path)


def _toml_lookup(scan, key):
    """The ``toml_merge.Value`` of the watched ``key`` in a ``toml_merge.Scan``, or None.

    The adapter writes ``key`` as bare names joined with dots, so its parts are the pieces
    between its dots. An undotted key is read at the top level; a dotted one is a table and a
    key in it, compared part by part (REQ-721 BR-25), so ``["sandbox_workspace_write.x"]``
    (one quoted part that holds a dot) is neither the watched table nor a table under it."""
    parts = tuple(key.split("."))
    if len(parts) == 1:
        return scan.top.get(key)
    for i in range(1, len(parts)):
        value = scan.table_keys.get(parts[:i], {}).get(parts[i:])
        if value is not None:
            return value
    return None


def _toml_table_line(scan, key):
    """The line where the watched ``key`` is written as a table and not as a value, or None:
    a header that names it or a table under it (``[sandbox_mode]``,
    ``[sandbox_workspace_write.writable_roots]``), or a dotted key that goes through it
    (``writable_roots.x = 1`` under ``[sandbox_workspace_write]``). A parser yields the key
    for each of these, so the scan must see it too (REQ-721 BR-21 (b)); it is set to
    something the toolkit's render does not set, whatever is under it. The reader answers
    which names a file defines (``Scan.line_of``); this only spells the watched key for it."""
    return scan.line_of(tuple(key.split(".")))


#: What an operator can do about a JSON config the scan refuses: the advice of the one
#: ``json-comments`` reader every JSON config is read with (REQ-662 ADR-18), which a strict
#: JSON file reads through unchanged.
JSON_ADVICE = et.JSON_COMMENTS_ADVICE
#: What the TOML reader reads (REQ-721 ADR-5); a refusal adds the reader's action for the
#: construct it met.
_TOML_READER = ("the engine reads this file with a strict reader, which takes each value as a "
                "plain `key = value` at the top level or under its [table] header and follows "
                "a multi-line array or string to its end")


def unreadable_text(path, what, advice):
    """The refusal of a config the bypass scan cannot read with certainty (BR-16), for every
    reader: ``what`` names the construct (and its line), ``advice`` what the operator can do."""
    return ("%s cannot be read with certainty: %s, so whether it relaxes approval or "
            "sandboxing is unknown (REQ-662 BR-16); %s, then run again" % (path, what, advice))


def _toml_advice(exc):
    """The advice for the ``toml_merge.TomlConstructError`` ``exc``: what the reader reads, and
    the action the reader gives for the construct (REQ-721 BR-16), so the trust check and this
    scan cannot advise two ways (``TomlConstructError.advice``)."""
    return "%s: %s" % (_TOML_READER, exc.advice())


def _toml_hits(path, text, keys, owned):
    """The :class:`Hit` s of ``keys`` in a TOML config. The file is scanned with no owned
    keys: an undotted key is read at the top level, and a dotted one in the table its name
    names, so a key inside any other table (a ``[profiles.<name>]`` table nobody selects,
    ``--profile`` being forbidden) is that table's, and no hit. A file with no final newline
    reads as if it had one, as ``exec_trust`` reads it.

    ``toml_merge.scan`` follows a multi-line array or string to its end, so no line inside one
    is a key. A watched key whose value has no one-line text (it spans lines or meets a
    ``\"\"\"`` or ``'''`` delimiter) is a hit that names its lines and never its text, and it
    never equals the toolkit's own value (REQ-721 BR-8, BR-9, BR-17). A watched key written
    as a table is a hit on the line that makes it one (:func:`_toml_table_line`). What the
    reader cannot classify (a top-level inline table or dotted key, ``[[array-of-tables]]``,
    an inline table that spans lines, a value never closed) refuses, naming the construct,
    its line or the whole file, and the reader's action for it (BR-16)."""
    if text and not text.endswith("\n"):
        text += "\n"
    try:
        scan = toml_merge.scan(text)
    except toml_merge.TomlConstructError as exc:
        what = "%s %s" % (exc.construct, exc.where())
        raise SurfaceRefused(unreadable_text(path, what, _toml_advice(exc)), path)
    hits = []
    for key in keys:
        value = _toml_lookup(scan, key)
        if value is None:
            line = _toml_table_line(scan, key)
            if line is not None:
                hits.append(Hit(path, key, None, "line %d" % line))
            continue
        if value.raw is None:
            hits.append(Hit(path, key, None, value.where()))
            continue
        if key in owned:
            want = owned[key]
            same = (toml_merge.plain_string(value.raw) == want) if isinstance(want, str) else \
                value.raw == json.dumps(want)
            if same:
                continue
        hits.append(Hit(path, key, value.raw))
    return hits


def _json_hits(path, text, keys, owned, checked=()):
    """The :class:`Hit` s of ``keys`` in a JSON config, read with ``exec_trust``'s one
    ``json-comments`` reader (REQ-662 ADR-18): whole-line ``//`` comments dropped, then strict
    JSON with each key once, so a file holding no such line reads as it always did. A file
    that does not read refuses, naming it, with the reader's advice (trailing commas, block
    comments). ``keys`` are dotted keys, or one path-keyed map (:func:`_path_map_hits`)
    checked against the paths ``checked``."""
    try:
        doc = et.read_json_comments(text)
    except et.JsonCommentsError as exc:
        if str(exc) == et.NOT_AN_OBJECT:
            raise SurfaceRefused("%s is not a JSON object, so it cannot be scanned (REQ-662 "
                                 "BR-16)" % path, path)
        raise SurfaceRefused(unreadable_text(path, str(exc), JSON_ADVICE), path)
    if keys and isinstance(keys[0], dict):
        return _path_map_hits(path, doc, keys[0], checked)
    hits = []
    for key in keys:
        node, present = doc, True
        for part in key.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                present = False
                break
        if present and not (key in owned and node == owned[key]):
            hits.append(Hit(path, key, json.dumps(node)))
    return hits


#: The longest text of a path-keyed entry's value a :class:`Hit` keeps.
_MAP_VALUE_MAX = 200
#: A path-keyed entry's value that saves nothing: absent, null, or an empty list, object or
#: string. Anything else under a covering location, under any key, is read as an approval.
_MAP_EMPTY = ([], {}, "")


def case_insensitive(path):
    """Whether the filesystem holding ``path`` compares names without case: the deepest
    component of its real path that exists and holds a cased letter, spelled with its case
    swapped, is the same file. True where the probe cannot tell (no such component, or a probe
    that errs), since folding case can only find more."""
    parts = os.path.realpath(str(path)).split("/")
    for i in range(len(parts) - 1, 0, -1):
        swapped = parts[i].swapcase()
        if swapped == parts[i]:
            continue
        try:
            here = os.lstat("/".join(parts[:i + 1]))
        except OSError:
            continue
        try:
            there = os.lstat("/".join(parts[:i] + [swapped]))
        except FileNotFoundError:
            return False
        except OSError:
            return True
        return _same(here, there)
    return True


def _path_key(path, fold_case):
    """``path`` as :func:`covers` compares it: one Unicode normal form (NFD), case-folded only
    when ``fold_case``, and ``posixpath.normpath``'s segments."""
    text = unicodedata.normalize("NFD", str(path))
    if fold_case:
        text = unicodedata.normalize("NFD", text.casefold())
    return posixpath.normpath(text) if text else text


def covers(location, target, how):
    """Whether an entry a path-keyed map holds for ``location`` applies at ``target``
    (REQ-662 ADR-18): both resolved (``realpath``) and compared in one Unicode normal form,
    case-folded where the filesystem holding ``target`` compares names without case
    (:func:`case_insensitive`, which reads unsure as yes), ``exact`` when they are one path and
    ``ancestor`` also when ``location`` is a directory above ``target``. A key is never split
    on dots."""
    fold_case = case_insensitive(target)
    loc = _path_key(os.path.realpath(location), fold_case)
    tgt = _path_key(os.path.realpath(target), fold_case)
    if loc == tgt:
        return True
    return how == "ancestor" and tgt.startswith(loc.rstrip("/") + "/")


def _path_map_hits(path, doc, spec, checked):
    """REQ-662 ADR-18: a :class:`Hit` for each key with a value that is not empty
    (:data:`_MAP_EMPTY`) in each entry of the path-keyed map ``spec["map"]`` in the JSON config
    ``doc`` whose path covers one of ``checked`` (:func:`covers`, under ``spec["covers"]``): an
    approval saved outside the argv for a working copy or a main repository root.
    ``spec["entry"]`` is the key the harness is known to save approvals under, and is listed
    first; any other key with a value is read as one too, since what it saves is unknown (fail
    closed). The hit's key names the map, the location and the key. A map, a location or an
    entry the scan cannot read with certainty refuses, naming the file and the location, as a
    file that does not parse does."""
    node, name = doc, spec["map"]
    for part in name.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    if node is None:
        return []
    if not isinstance(node, dict):
        raise SurfaceRefused(unreadable_text(path, "%s is not an object keyed by path" % name,
                                             JSON_ADVICE), path)
    hits = []
    for location, value in node.items():
        where = "%s[%s]" % (name, json.dumps(location))
        if not location.startswith("/"):
            raise SurfaceRefused(unreadable_text(
                path, "%s is not keyed by an absolute path" % where,
                "the engine compares each location with the working copies as an absolute "
                "path: remove that location's entry"), path)
        if not isinstance(value, dict):
            raise SurfaceRefused(unreadable_text(path, "%s is not an object" % where,
                                                 JSON_ADVICE), path)
        if not any(covers(location, target, spec["covers"]) for target in checked):
            continue
        for key in sorted(value, key=lambda k: (k != spec["entry"], k)):
            found = value[key]
            if found is None or found in _MAP_EMPTY:
                continue
            text = json.dumps(found)
            if len(text) > _MAP_VALUE_MAX:
                text = text[:_MAP_VALUE_MAX - 1] + "…"
            hits.append(Hit(path, "%s.%s" % (where, key), text))
    return hits


#: The most :class:`DirHit` s one ``bypass_config_dirs`` directory yields: enough to name what
#: to move, bounded for a directory holding a package tree.
DIR_HITS_MAX = 20
#: How deep below a ``bypass_config_dirs`` directory, and over how many entries, the walk goes
#: (:func:`dir_hits`): a folder deeper than this below it, or a walk past this many entries,
#: refuses rather than read part.
DIR_WALK_DEPTH = 4
DIR_WALK_ENTRIES = 5000


def _dir_too_big(path, what):
    return SurfaceRefused("%s holds %s, past what the scan reads, so whether it holds a file "
                          "the harness loads in every repository is unknown (REQ-662 BR-16): "
                          "move it aside, then run again" % (path, what), path)


def _dir_problem(path, exc):
    return SurfaceRefused("%s cannot be listed (%s), so whether it holds a file the harness "
                          "loads in every repository is unknown (REQ-662 BR-16): make it "
                          "readable or move it aside, then run again"
                          % (path, exc.__class__.__name__), path)


def dir_hits(path, patterns, depth=DIR_WALK_DEPTH):
    """The :class:`DirHit` s of the ``bypass_config_dirs`` directory ``path``: each entry at
    any depth below it whose path relative to it (``/`` between components) matches one of
    ``patterns`` (``fnmatch``, case-folded on both sides, so ``*`` crosses components), at most
    :data:`DIR_HITS_MAX`, each folder's names in sorted order. ``path`` may be the operator's
    link, and is followed. Below it no link is followed: a link whose name matches is a hit
    wherever it points, and a link to a folder that is not a hit refuses, since the harness
    would load what it holds. The walk lists folders down to :data:`DIR_WALK_DEPTH` below
    ``path`` and reads at most :data:`DIR_WALK_ENTRIES` entries; a folder deeper than that, or
    more entries, refuses rather than read part. ``path`` absent is clean, and so is an empty
    directory; ``path`` not a directory, or any folder below it that cannot be listed, refuses
    (:class:`SurfaceRefused`): what the harness loads from it is unknown.

    ``depth`` below :data:`DIR_WALK_DEPTH` is the reach a ``bypass_config_dirs`` map declares
    (``{match, depth}``, REQ-662 ADR-28): the harness loads nothing deeper, so a folder deeper
    than ``depth`` is not listed, and a link there that matches no pattern is neither followed
    nor refused, whatever it points at. At ``0`` only ``path``'s own entries are read, so a
    state folder that grows beside the file (``projects/``) is never walked. The list form
    passes no ``depth`` and keeps the walk above exactly, as does a declared ``depth`` at the
    walk's own limit."""
    bounded = depth < DIR_WALK_DEPTH
    depth = min(depth, DIR_WALK_DEPTH)
    try:
        st = os.stat(path)
    except FileNotFoundError:
        if os.path.lexists(path):
            raise SurfaceRefused("%s is a link to nothing, so what the harness loads from it "
                                 "is unknown (REQ-662 BR-16)" % path, path)
        return []
    except OSError as exc:
        raise _dir_problem(path, exc)
    if not stat.S_ISDIR(st.st_mode):
        raise SurfaceRefused("%s is not a directory, so what the harness loads from it is "
                             "unknown (REQ-662 BR-16): move it aside, then run again"
                             % path, path)
    folded = [(p, p.casefold()) for p in patterns]
    hits, seen, stack, read = [], set(), [(path, "", 0)], 0
    while stack:
        folder, rel, level = stack.pop()
        try:
            here = os.stat(folder)
            if (here.st_dev, here.st_ino) in seen:
                continue
            seen.add((here.st_dev, here.st_ino))
            with os.scandir(folder) as found:
                entries = sorted(found, key=lambda e: e.name)
        except OSError as exc:
            raise _dir_problem(folder, exc)
        read += len(entries)
        if read > DIR_WALK_ENTRIES:
            raise _dir_too_big(path, "more than %d entries" % DIR_WALK_ENTRIES)
        below = []
        for entry in entries:
            name = rel + entry.name
            match = next((p for p, f in folded if fnmatch.fnmatchcase(name.casefold(), f)),
                         None)
            if match is not None:
                hits.append(DirHit(path, name, match))
                if len(hits) >= DIR_HITS_MAX:
                    return hits
            # A folder here would be read past the declared reach: the harness loads nothing
            # from it, so it is neither listed nor, if it is a link, followed (ADR-28).
            beyond = bounded and level + 1 > depth
            try:
                if entry.is_symlink():
                    if match is None and not beyond and entry.is_dir():
                        raise SurfaceRefused(
                            "%s is a link to a folder, and the scan follows no link below %s, "
                            "so whether it holds a file the harness loads in every repository "
                            "is unknown (REQ-662 BR-16): put the folder itself there, or move "
                            "the link aside, then run again" % (entry.path, path), entry.path)
                    continue
                if beyond:
                    continue
                if entry.is_dir():
                    if level + 1 > depth:
                        raise _dir_too_big(path, "a folder %d deep (%s)"
                                           % (level + 1, entry.path))
                    below.append((entry.path, name + "/", level + 1))
            except OSError as exc:
                raise _dir_problem(entry.path, exc)
        stack.extend(reversed(below))
    return hits


def file_hits(paths):
    """The :class:`FileHit` s of the ``bypass_config_files`` paths ``paths`` (absolute), in
    order: each one present, read with ``lstat``, so a link counts whatever it points at, a
    dangling one included, and nothing is opened or followed. A path that is absent, or under a
    component that is not a directory, is clean. One whose presence cannot be told (a folder
    above it that cannot be searched) refuses (:class:`SurfaceRefused`), since its presence
    alone would refuse (REQ-662 ADR-32)."""
    hits = []
    for path in paths:
        try:
            os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as exc:
            raise SurfaceRefused("whether %s exists cannot be told (%s), and its presence alone "
                                 "refuses the run (REQ-662 ADR-32): make the folder above it "
                                 "searchable, or move it aside, then run again"
                                 % (path, exc.__class__.__name__), path)
        hits.append(FileHit(path))
    return hits


def path_maps(adapter):
    """Whether the adapter's ``bypass_config_keys`` hold a path-keyed map (REQ-662 ADR-18), so
    the scan needs the main repository roots beside the working copies."""
    keys = (_data(adapter).get("exec") or {}).get("bypass_config_keys") or {}
    return any(items and isinstance(items[0], dict) for items in keys.values())


def bypass_scan(adapter, roots, environ, commit_roots=None, checked=()):
    """BR-16: every :class:`Hit` in the configs ``bypass_config_keys`` names, the user ones
    once and each working-copy one under every root in ``roots``. A key is a hit when the file
    sets it to anything but the value the toolkit's own render of that file sets. A file that
    cannot be read with certainty refuses (:class:`SurfaceRefused`); an absent one is clean.

    ``commit_roots`` maps a working copy in ``roots`` to the commit roots the engine rendered
    into its config (REQ-726 BR-7): that exact list is the toolkit's own value there, read with
    the same reader as every other key, and anything else in that key, there or in the user
    config, is a hit like any other.

    The file is read by its extension: ``.toml`` with ``toml_merge.scan`` and ``.json`` with
    ``exec_trust.read_json_comments`` (whole-line ``//`` comments dropped, duplicate keys
    refused). Any other format has no reader here, so it refuses.

    A file whose list is one path-keyed map (REQ-662 ADR-18) hits on each non-empty entry
    whose location covers a working copy in ``roots`` or a path in ``checked`` (the main
    repository roots); it is read in a JSON config only.

    Each ``bypass_config_files`` path is looked at first (:func:`file_hits`): one that is
    present, a link included, is a :class:`FileHit`, and its bypass keys, if the block lists
    any for it, are not read, since its presence alone refuses (REQ-662 ADR-32). Then each
    ``bypass_config_dirs`` directory is listed (:func:`dir_hits`): a file there the harness
    loads in every repository is a :class:`DirHit`. A value in the map form ``{match, depth}``
    is walked no deeper than its ``depth`` (REQ-662 ADR-28); the list form keeps the walk's
    own."""
    data = _data(adapter)
    block = data.get("exec") or {}
    commit_roots = commit_roots or {}
    targets = list(roots) + [p for p in checked if p not in roots]
    hits = file_hits([user_path(rel, environ) for rel in block.get("bypass_config_files") or ()])
    present = {hit.path for hit in hits}
    for rel, patterns in (block.get("bypass_config_dirs") or {}).items():
        where = user_path(rel, environ).rstrip("/") or "/"
        if isinstance(patterns, dict):
            # The map form declares how deep the harness reads (REQ-662 ADR-28).
            hits += dir_hits(where, list(patterns["match"]), patterns["depth"])
        else:
            hits += dir_hits(where, list(patterns))
    for rel, keys in (block.get("bypass_config_keys") or {}).items():
        user = is_user_path(rel)
        if user:
            paths = [(user_path(rel, environ), None)]
            if paths[0][0] in present:
                continue        # a FileHit already: its presence refuses, its keys are moot
        else:
            paths = []
            for root in roots:
                check(root, rel, "file")
                paths.append((os.path.join(root, *_parts(rel)), commit_roots.get(root)))
        for path, owned_roots in paths:
            owned = _owned_values(data, rel, owned_roots)
            text = _read_config(path, user)
            if text is None:
                continue
            if rel.endswith(".json"):
                hits += _json_hits(path, text, list(keys), owned, targets)
            elif keys and isinstance(keys[0], dict):
                raise SurfaceRefused("%s holds a path-keyed map, which the engine reads in a JSON "
                                     "config only (REQ-662 ADR-18)" % path, path)
            elif rel.endswith(".toml"):
                hits += _toml_hits(path, text, list(keys), owned)
            else:
                raise SurfaceRefused("%s has no reader in the engine, so its bypass keys cannot "
                                     "be scanned (REQ-662 BR-16)" % path, path)
    return hits


def hit_text(data, hit):
    """The refusal for one :class:`Hit`: ``sets <key> = <value>`` for a one-line value, and
    ``sets <key> (<lines>)`` for one that spans lines, which quotes nothing from it (REQ-721
    ADR-6, BR-17). For a :class:`DirHit`, the file found, never its text; for a
    :class:`FileHit`, the path that is present."""
    if isinstance(hit, FileHit):
        return ("harness %s: %s exists, and the engine refuses to run the harness while it does "
                "(bypass_config_files, REQ-662 ADR-32): move it aside for the exec run, then "
                "run again" % (data.get("name"), hit.path))
    if isinstance(hit, DirHit):
        return ("harness %s: %s holds %s, a file matching %s that the harness loads in every "
                "repository (bypass_config_dirs), so the run is refused (REQ-662 BR-16): move "
                "it out of %s, then run again"
                % (data.get("name"), hit.path, hit.entry, hit.pattern, hit.path))
    if hit.lines is not None:
        sets = "%s (%s)" % (hit.key, hit.lines)
    else:
        sets = "%s = %s" % (hit.key, hit.value)
    return ("harness %s: %s sets %s, a bypass_config_keys key that relaxes approval or "
            "sandboxing, so the run is refused (REQ-662 BR-16)"
            % (data.get("name"), hit.path, sets))


# ---- the user policy folder (BR-4) -----------------------------------------------------------
def policy_path(adapter, environ):
    """The absolute path of the adapter's ``exec.user_policy_file``, or None for ``none``."""
    block = _data(adapter).get("exec") or {}
    value = block.get("user_policy_file")
    if not value or value == "none":
        return None
    return user_path(value, environ)


def record_path(adapter, environ):
    """Where the engine keeps the policy folder's manifest: its own state directory, never the
    folder it describes and never a working copy."""
    return os.path.join(el.exec_root(environ), "policy", "%s.json" % _data(adapter)["name"])


@contextlib.contextmanager
def file_lock(path, timeout=LOCK_TIMEOUT_S):
    """A lock directory at ``path + ".lock.d"``, held for the block: ``exec_ledger.mkdir_lock``,
    the allocator's pattern, in a state directory this makes when it is missing. A symlink
    there refuses at once, a lock still held after ``timeout`` seconds (monotonic) refuses,
    each naming it, and the release never masks an exception the block raised."""
    lock = path + ".lock.d"
    os.makedirs(os.path.dirname(lock), mode=0o700, exist_ok=True)
    with el.mkdir_lock(lock, timeout, lambda message: SurfaceRefused(message, lock),
                       holder="another writer of the policy file is running") as held:
        yield held


def _folder_entries(folder):
    """``{name: found}`` for every entry under the policy folder, walked with ``lstat``. The
    folder may be the operator's link; nothing under it is followed."""
    real = os.path.realpath(folder)
    if not os.path.isdir(real):
        return {}
    out = {}
    pending = [""]
    while pending:
        current = pending.pop()
        with os.scandir(os.path.join(real, current) if current else real) as it:
            names = sorted(e.name for e in it)
        for name in names:
            rel = current + "/" + name if current else name
            try:
                st = os.lstat(os.path.join(real, rel))
            except FileNotFoundError:
                continue
            if stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode):
                pending.append(rel)
            else:
                out[rel] = found(real, rel)
    return out


def check_policy(record, strict=True):
    """:func:`policy_problems` under the writers' lock, so a check never sees a writer's temp
    file. ``record`` names its own lock (``record``)."""
    with file_lock(record["record"]):
        return policy_problems(record, strict)


def policy_problems(record, strict=True):
    """Every :class:`Change` between the policy folder and ``record``: the toolkit's file
    missing or drifted, and a stray file. ``strict`` (before a launch and a resume, and when
    the harness exits) also counts an operator file that changed or went since the record; the
    pre-flight of a new batch reads ``strict=False``, because between runs the operator's own
    files are the operator's, and exec never judges or edits them."""
    folder = record["folder"]
    own = os.path.basename(record["path"])
    now = _folder_entries(folder)
    out = []
    if now.get(own) != record["sha256"]:
        out.append(Change(record["path"], record["sha256"], now.get(own)))
    for rel, what in sorted(now.items()):
        if rel == own:
            continue
        if rel not in record["files"]:
            out.append(Change(os.path.join(folder, rel), None, what))
        elif strict and record["files"][rel] != what:
            out.append(Change(os.path.join(folder, rel), record["files"][rel], what))
    if strict:
        for rel in sorted(set(record["files"]) - set(now) - {own}):
            out.append(Change(os.path.join(folder, rel), record["files"][rel], None))
    return out


def policy_refusal(data, problems, where, blocked=None):
    """The refusal of a policy folder that is not what the engine recorded (BR-4): at a
    pre-flight, and at a run's own launch or resume. ``blocked`` names a blocked run whose
    relaunch is refused: the text then says how it goes on once the files are inspected."""
    name = data.get("name")
    head = ("harness %s: the user policy folder is not what the engine recorded, so the %s is "
            "refused (REQ-662 BR-4): %s; " % (name, where,
                                                "; ".join(change_text(c) for c in problems)))
    if blocked is None:
        return head + ("if you changed it yourself, run `adlc harness install --exec --harness "
                       "%s` to write the toolkit's file and record the folder again" % name)
    return head + ("inspect the files named here, then run `adlc harness install --exec "
                   "--harness %s`, which writes the toolkit's file and records the folder "
                   "again, and `adlc sprint-exec answer %s` relaunches the run against that "
                   "record" % (name, blocked))


def violation_refusal(data, files):
    """The pre-flight's refusal while the policy folder's record is marked (BR-4)."""
    return ("harness %s: %s changed during an exec run, and the engine marked the user policy "
            "folder's record, so every pre-flight is refused until you have looked (REQ-662 "
            "BR-4): inspect %s, then run `adlc harness install --exec --harness %s` to write "
            "the toolkit's file and record the folder again"
            % (data.get("name"), ", ".join(files), "it" if len(files) == 1 else "them",
               data.get("name")))


def mark_policy_violation(adapter, environ, problems):
    """Mark the engine's record of the user policy folder violated, naming the files: a run's
    strict check when its harness exited found ``problems``, each a :class:`Change` or a path.
    Only that check marks; one before a launch or a resume refuses that run and marks nothing.
    The ``violated`` list is written atomically under the lock, a
    record that went missing written anew to carry it, and it stays until ``adlc harness
    install --exec`` records the folder again (:func:`install_policy_file`). Meanwhile every
    pre-flight refuses (:func:`ensure_policy_file`): the operator's files may change between
    runs, but one that changed during a run was not necessarily the operator's doing. Returns
    the record; None when the adapter has no policy file, and the record unchanged when
    ``problems`` is empty."""
    data = _data(adapter)
    path = policy_path(data, environ)
    if path is None:
        return None
    names = sorted({str(getattr(p, "path", p)) for p in problems})
    if not names:
        return read_record(data, environ)
    record_file = record_path(data, environ)
    with file_lock(record_file):
        record = el.read_json(record_file)
        if not isinstance(record, dict):
            record = {"harness": data["name"], "path": path, "folder": os.path.dirname(path),
                      "sha256": None, "files": {}, "record": record_file, "recordedAt": None}
        record["violated"] = sorted(set(record.get("violated") or []) | set(names))
        record["violatedAt"] = el.now()
        el.atomic_json(record_file, record)
    return record


def _write_policy(data, path, text, record_file):
    """The toolkit's file written whole and atomically when it is not already ``text``, then
    the folder's manifest recorded, anew: a ``violated`` mark on the last record is gone.
    Called under :func:`file_lock`."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    name = os.path.basename(path)
    want = sha256_text(text)
    if found(folder, name) != want:
        guarded_write(folder, name, text)
    record = {"harness": data["name"], "path": path, "folder": folder, "sha256": want,
              "files": _folder_entries(folder), "record": record_file,
              "recordedAt": el.now()}
    os.makedirs(os.path.dirname(record_file), mode=0o700, exist_ok=True)
    el.atomic_json(record_file, record)
    return record


def read_record(adapter, environ):
    doc = el.read_json(record_path(adapter, environ))
    return doc if isinstance(doc, dict) and isinstance(doc.get("files"), dict) else None


def ensure_policy_file(adapter, environ, text):
    """The pre-flight's write of the user policy file (BR-4), under the lock: a record a run
    marked violated (:func:`mark_policy_violation`) refuses, naming the files and the command
    that clears it; then the folder is checked against the engine's last record of it (a
    missing or drifted toolkit file, or a stray, refuses, naming it; an operator file that
    changed between runs is theirs), then the file is written whole and atomically when the
    render changed, and the folder recorded again. Returns the record, which the run keeps
    and checks before each launch and resume; None when the adapter has no policy file."""
    data = _data(adapter)
    path = policy_path(data, environ)
    if path is None or text is None:
        return None
    record_file = record_path(data, environ)
    with file_lock(record_file):
        raw = el.read_json(record_file)
        if isinstance(raw, dict) and raw.get("violated"):
            raise SurfaceRefused(violation_refusal(data, [str(f) for f in raw["violated"]]),
                                 path)
        last = read_record(data, environ)
        if last is not None and last.get("path") == path:
            problems = policy_problems(last, strict=False)
            if problems:
                raise SurfaceRefused(policy_refusal(data, problems, "launch"), path)
        return _write_policy(data, path, text, record_file)


def install_policy_file(adapter, environ, text):
    """The write ``adlc harness install --exec`` makes, the operator's explicit one: the
    toolkit's file written whole and atomically under the lock, whatever it held, and the
    folder recorded as it now stands, the operator's own files included, which clears a
    ``violated`` mark a run left (:func:`mark_policy_violation`). A second run is a no-op on
    the file. ``text`` is the adapter's ``harness_render.ExecFiles.user_policy_file``
    (``ExecAdapter.rule_files``)."""
    data = _data(adapter)
    path = policy_path(data, environ)
    if path is None:
        raise SurfaceRefused("harness %s declares no exec.user_policy_file" % data.get("name"))
    record_file = record_path(data, environ)
    with file_lock(record_file):
        return _write_policy(data, path, text, record_file)

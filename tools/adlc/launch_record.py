#!/usr/bin/env python3
"""launch_record — what the exec engine records before each launch, and the runner holds every
fence to (REQ-726 ADR-6).

Before each launch, relaunch, resume and close-out launch, ``sprint_exec`` writes one record
per run, ``<ADLC_HOME>/adlc/exec/launch/<run tag>.json``: mode 0600, in a 0700 directory, where
no sandboxed command can write. ``<run tag>`` is ``ADLC_EXEC_RUN_TAG``, which the engine sets
beside ``ADLC_EXEC_RUN`` in every child. For each working copy the launch hands the harness the
record holds its real path, its administrative and common git directories (real paths), its
branch, the remote's URL and push URL, and the effective value of every key of
:data:`CONFIG_KEYS` with the file it came from. Under an exec run ``fence_run`` reads the record
its own environment's tag names and, immediately before the fence, refuses a call whose git
directories moved or whose listed config changed since. The fence itself is given no git
directory: a partial's ``git -C`` in another repository must still reach that repository.

The values are read once, here, by both sides, with git's own config machinery
(``git config --show-origin -z --get-regexp``, which follows ``include.path`` and
``includeIf``), under the runner's pinned git environment with ``GIT_DIR``, ``GIT_WORK_TREE``
and ``GIT_COMMON_DIR`` set to the recorded directories, and with the one git binary the record
names: one reader, so a value the operator set before the launch reads the same at the launch
and at the fence, and only a change refuses.

The tag pattern, the record's directory and the key list live here so ``sprint_exec`` and
``fence_run`` import one copy. The home is ``adlc_home``'s rule, read from the caller's
environment (:func:`home_for`). Standard library only: the runner imports it under
``python3 -I``.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile

import adlc_home

#: The variable that names the run's record, set by the engine beside ``ADLC_EXEC_RUN``.
TAG_ENV = "ADLC_EXEC_RUN_TAG"
#: What the engine's tag is: the first 32 hex digits of a sha256 (``sprint_exec.run_tag``).
TAG_RE = re.compile(r"[0-9a-f]{32}")
#: The record's directory under the ADLC home.
SUBDIR = ("adlc", "exec", "launch")
VERSION = 1
#: The most a record may hold before the runner parses it.
MAX_BYTES = 1 << 20
#: How long one git read of the record's values may take.
GIT_TIMEOUT = 15

#: ADR-6's closed list: every key that names a program, loads another config file, rewrites a
#: URL, chooses the remote a push or fetch goes to, or sets the remote's URL, push URL,
#: refspec or transport. A credential helper, a proxy and a CA file scoped to a URL
#: (``credential.<url>.helper``, ``http.<url>.proxy``, ``http.<url>.sslCAInfo``) are the same
#: keys for that URL, ``protocol.allow`` is the default of every ``protocol.<name>.allow``,
#: ``gpg.<format>.program`` is ``gpg.program`` for that format, and ``remote.origin.proxy`` is
#: ``http.proxy`` for the remote, so each is read too. ``remote.origin.vcs`` hands the remote
#: to a ``git-remote-<vcs>`` helper; a filter, an external diff, a textconv, a merge driver,
#: an editor and ``core.alternateRefsCommand`` (run by a push or fetch to list the refs of an
#: alternate) are programs git runs from config; ``branch.<b>.remote``,
#: ``branch.<b>.pushRemote`` and ``remote.pushDefault`` choose the remote of a push or fetch
#: that names none, and ``push.followTags`` adds tags to a push that names only a branch
#: (REQ-726 Phase 5).
CONFIG_KEYS = ("core.sshCommand", "core.gitProxy", "core.askPass", "core.editor",
               "core.alternateRefsCommand", "push.followTags",
               "sequence.editor", "credential.helper", "credential.<url>.helper",
               "url.<base>.insteadOf", "url.<base>.pushInsteadOf", "remote.origin.url",
               "remote.origin.pushurl", "remote.origin.push", "remote.origin.fetch",
               "remote.origin.receivepack", "remote.origin.uploadpack", "remote.origin.proxy",
               "remote.origin.vcs", "remote.pushDefault", "branch.<name>.remote",
               "branch.<name>.pushRemote", "protocol.allow", "protocol.<name>.allow",
               "include.path", "includeIf.<condition>.path", "http.proxy", "http.<url>.proxy",
               "http.sslCAInfo", "http.<url>.sslCAInfo", "gpg.program", "gpg.<format>.program",
               "gpg.ssh.defaultKeyCommand", "filter.<driver>.clean", "filter.<driver>.smudge",
               "filter.<driver>.process", "diff.external", "diff.<driver>.textconv",
               "merge.<driver>.driver")
#: :data:`CONFIG_KEYS` as git matches a key: section and variable lowercased, a subsection as
#: written. Git's extended regular expressions and Python's read it the same way, and the
#: answer is matched again here.
CONFIG_PATTERN = (r"^(core\.(sshcommand|gitproxy|askpass|editor|alternaterefscommand)|"
                  r"push\.followtags|sequence\.editor|"
                  r"credential\.(.+\.)?helper|url\..+\.(insteadof|pushinsteadof)|"
                  r"remote\.origin\.(url|pushurl|push|fetch|receivepack|uploadpack|proxy|vcs)|"
                  r"remote\.pushdefault|branch\..+\.(remote|pushremote)|"
                  r"protocol\.(.+\.)?allow|include\.path|includeif\..+\.path|"
                  r"http\.(.+\.)?(proxy|sslcainfo)|gpg\.(.+\.)?program|"
                  r"gpg\.ssh\.defaultkeycommand|filter\..+\.(clean|smudge|process)|"
                  r"diff\.external|diff\..+\.textconv|merge\..+\.driver)$")
_CONFIG_RE = re.compile(CONFIG_PATTERN, re.S)
#: The keys that choose which remote a push or fetch naming none goes to. Set to ``origin``,
#: the remote whose every key is on the list, such a key chooses nothing new: the branch push
#: fence's ``git push -u origin <branch>`` writes ``branch.<branch>.remote = origin`` itself,
#: so that value reads as no change (:func:`changed_keys`).
_REMOTE_CHOICE_RE = re.compile(r"^(remote\.pushdefault|branch\..+\.(remote|pushremote))$", re.S)
#: The user part of a URL in a key name: never printed.
_USERINFO_RE = re.compile(r"(://)[^/@]*@")
#: The temp roots a harness sandbox lets a sandboxed command write, beside ``$TMPDIR`` as the
#: harness is handed it: Codex's ``workspace-write`` opens ``$TMPDIR`` and ``/tmp``
#: (``codex-exec-manual.md`` fact 4), ``/private/tmp`` is ``/tmp`` on macOS, and macOS keeps
#: every per-user temp directory under ``/var/folders``. Nothing the runner's checks stand on
#: may lie under one: the home directory (ADR-5) and the launch record (ADR-6, REQ-726 BR-13).
#: ``tests/recording_stubs.narrow_temp_roots`` rewrites the next line by its text in a toolkit
#: copy, so keep it one tuple literal on one line.
TEMP_ROOTS = ("/tmp", "/private/tmp", "/var/folders")


class RecordError(Exception):
    """The record cannot be written, read or trusted, or a value cannot be read. The message
    says why and holds no config value."""


# ---- where it lives --------------------------------------------------------------------------
def home_for(environ):
    """The ADLC home, by ``adlc_home``'s rule, with ``ADLC_HOME`` read from ``environ``: the
    environment the harness is handed, which the runner inherits. A set ``ADLC_HOME`` that is
    empty or not absolute is an error, never a fall-through; an unset one is the pointer or the
    default, read by ``adlc_home`` itself."""
    if adlc_home.ENV in environ:
        value = environ[adlc_home.ENV]
        if not value.startswith("/") or "\x00" in value:
            raise RecordError("ADLC_HOME is %r, not an absolute path, so the launch record "
                              "cannot be found" % value[:80])
        return value.rstrip("/") or "/"
    try:
        return adlc_home.adlc_home()
    except adlc_home.AdlcHomeError as exc:
        raise RecordError("the ADLC home cannot be resolved: %s" % exc)


def launch_dir(home):
    return os.path.join(home, *SUBDIR)


def record_path(home, tag):
    """The record of the run whose tag is ``tag``. A tag of any other shape names none."""
    if not isinstance(tag, str) or not TAG_RE.fullmatch(tag):
        raise RecordError("%s is %r, not a run tag the engine writes (32 lowercase hex "
                          "digits), so no launch record is this run's"
                          % (TAG_ENV, str(tag)[:40]))
    return os.path.join(launch_dir(home), tag + ".json")


# ---- what it holds ---------------------------------------------------------------------------
def git_dirs_env(entry):
    """A recorded working copy's git directories, set when its values are read: by the engine
    as it writes the record and by the runner's check, never for the fence."""
    return {"GIT_DIR": entry["admin"], "GIT_WORK_TREE": entry["path"],
            "GIT_COMMON_DIR": entry["common"]}


def _origin(origin, cwd):
    """A ``file:`` origin as a real path, so a value read from another directory compares."""
    kind, sep, rest = origin.partition(":")
    if kind == "file" and sep and rest:
        return "file:" + os.path.realpath(rest if rest.startswith("/") else
                                          os.path.join(cwd, rest))
    return origin


def read_config(cwd, env, timeout=GIT_TIMEOUT, git="git"):
    """``[[key, value, origin], ...]`` for every key of :data:`CONFIG_KEYS` that ``git`` (the
    binary, by default ``git`` on ``env``'s PATH) reads in ``cwd`` under ``env``, in git's
    order. ``value`` is None for a key written with no ``=``. Raises :class:`RecordError` when
    git cannot read the config, a config file that does not parse among them: nothing it would
    decide can be checked then."""
    try:
        proc = subprocess.run([git, "config", "--show-origin", "-z", "--get-regexp",
                               CONFIG_PATTERN], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RecordError("git config could not be run (%s)"
                          % (getattr(exc, "strerror", None) or type(exc).__name__))
    if proc.returncode == 1 and not proc.stdout:
        return []
    if proc.returncode != 0:
        text = proc.stderr.decode("utf-8", "replace").strip()
        raise RecordError("git config exited %d: %s" % (
            proc.returncode, text.splitlines()[0][:200] if text else "no message"))
    items = proc.stdout.decode("utf-8", "surrogateescape").split("\0")
    if items and items[-1] == "":
        items.pop()
    if len(items) % 2:
        raise RecordError("git config's answer did not parse")
    out = []
    for origin, item in zip(items[0::2], items[1::2]):
        key, sep, value = item.partition("\n")
        if _CONFIG_RE.match(key):
            out.append([key, value if sep else None, _origin(origin, cwd)])
    return out


def remote_url(cwd, env, push=False, timeout=GIT_TIMEOUT, git="git"):
    """The URL git uses for origin (``--push``: the push URL), ``insteadOf`` applied, or None."""
    argv = [git, "remote", "get-url"] + (["--push"] if push else []) + ["origin"]
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    text = proc.stdout.decode("utf-8", "surrogateescape").strip()
    return text if proc.returncode == 0 and text else None


def working_copy_entry(path, admin, common, branch, git_env, git=None):
    """One working copy's part of the record. ``git_env`` is the runner's pinned git
    environment for the run's child (``fence_run.git_env``); the recorded directories are
    added to it here, as the runner adds them when it reads the values again. ``git`` is the
    binary that reads them, by default ``git`` on ``git_env``'s PATH, resolved to its absolute
    path and kept in the entry under ``git``: the runner reads the values again with the same
    binary (:func:`record_git`), since another git reads the system config from another file
    and every origin would differ (REQ-726 Phase 5)."""
    entry = {"path": os.path.realpath(path), "admin": os.path.realpath(admin),
             "common": os.path.realpath(common), "branch": branch}
    found = git or shutil.which("git", path=git_env.get("PATH") or os.defpath)
    entry["git"] = os.path.abspath(found) if found else None
    env = dict(git_env, **git_dirs_env(entry))
    binary = record_git(entry)
    entry["config"] = read_config(entry["path"], env, git=binary)
    entry["remoteUrl"] = remote_url(entry["path"], env, git=binary)
    entry["pushUrl"] = remote_url(entry["path"], env, push=True, git=binary)
    return entry


def record_git(entry):
    """The git binary a recorded working copy's values are read with: the entry's ``git``
    when it is an absolute path to an executable regular file, else ``git`` on the PATH (a
    record an older engine wrote names none)."""
    found = entry.get("git") if isinstance(entry, dict) else None
    if not isinstance(found, str) or not found.startswith("/") or "\x00" in found:
        return "git"
    try:
        st = os.stat(found)
    except OSError:
        return "git"
    return found if stat.S_ISREG(st.st_mode) and os.access(found, os.X_OK) else "git"


def changed_keys(recorded, now):
    """The keys whose values or origins differ between two :func:`read_config` answers, in
    order: one added, one removed, one with another value, and one whose list of values for a
    multi-valued key is in another order. A key that chooses the remote of a push or fetch
    naming none, set to ``origin``, reads as absent on both sides: ``git push -u origin
    <branch>`` writes it, and origin is held by every other key."""
    def by_key(entries):
        out = {}
        for key, value, origin in entries:
            if _REMOTE_CHOICE_RE.match(key) and value == "origin":
                continue
            out.setdefault(key, []).append((value, origin))
        return out
    was, is_ = by_key(recorded), by_key(now)
    return sorted(key for key in set(was) | set(is_) if was.get(key) != is_.get(key))


# ---- where the runner's checks may stand ------------------------------------------------------
def temp_roots(environ):
    """``[(label, root)]``: the temp roots a harness sandbox can write (:data:`TEMP_ROOTS`),
    ``$TMPDIR`` of ``environ`` first when it is an absolute path."""
    roots = []
    tmp = environ.get("TMPDIR") or ""
    if tmp.startswith("/") and "\x00" not in tmp:
        roots.append(("$TMPDIR", tmp))
    return roots + [(root, root) for root in TEMP_ROOTS]


def exposed(path, roots):
    """``(label, root)`` of the first of ``roots`` (``[(label, path)]``) whose real path is
    ``path``'s real path or a directory above it, else None. A link anywhere on either path is
    followed, so no spelling of a temp root or a working copy hides it."""
    real = os.path.realpath(path)
    for label, root in roots:
        if not isinstance(root, str) or not root.startswith("/") or "\x00" in root:
            continue
        top = os.path.realpath(root)
        if real == top or real.startswith(top.rstrip("/") + "/"):
            return label, top
    return None


def shown(text, limit=400):
    """``text`` for a refusal line: the user part of a URL hidden, every character that is not
    printable replaced, and cut at ``limit``."""
    text = _USERINFO_RE.sub(r"\1***@", str(text))
    return "".join(ch if ch.isprintable() else "?" for ch in text)[:limit]


# ---- written by the engine -------------------------------------------------------------------
def write(path, doc):
    """``doc`` at ``path``, replaced whole: a 0600 temp file in the record's 0700 directory,
    then a rename, which replaces a link at ``path`` and never follows it."""
    directory = os.path.dirname(path)
    if os.path.islink(directory):
        raise RecordError("%s is a symlink: refusing to write the launch record through it"
                          % directory)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    os.chmod(directory, 0o700)
    data = (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("utf-8")
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def remove(path):
    """``path`` gone, a link at it included, never what it points at. True when one was there."""
    try:
        os.unlink(path)
    except FileNotFoundError:
        return False
    return True


# ---- read by the runner ----------------------------------------------------------------------
def read(path):
    """The record at ``path``, parsed. Opened without following a link and checked on the
    open descriptor: a regular file, owned by this user, mode no wider than 0600, at most
    :data:`MAX_BYTES`. Anything else is :class:`RecordError`."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | os.O_NONBLOCK | getattr(os, "O_NOCTTY", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        raise RecordError("there is no launch record at %s" % path)
    except OSError as exc:
        raise RecordError("the launch record %s is a symlink or cannot be opened (%s)"
                          % (path, exc.strerror))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise RecordError("the launch record %s is not a regular file" % path)
        if st.st_uid != os.getuid():
            raise RecordError("the launch record %s is not owned by this user" % path)
        if stat.S_IMODE(st.st_mode) & ~0o600:
            raise RecordError("the launch record %s has mode %04o, wider than 0600"
                              % (path, stat.S_IMODE(st.st_mode)))
        chunks, left = [], MAX_BYTES + 1
        while left > 0:
            chunk = os.read(fd, min(left, 1 << 16))
            if not chunk:
                break
            chunks.append(chunk)
            left -= len(chunk)
    except OSError as exc:
        raise RecordError("the launch record %s cannot be read (%s)" % (path, exc.strerror))
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if len(data) > MAX_BYTES:
        raise RecordError("the launch record %s is over %d bytes" % (path, MAX_BYTES))
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise RecordError("the launch record %s does not parse" % path)


def _absolute(value):
    return isinstance(value, str) and value.startswith("/") and "\x00" not in value


def working_copies(doc, tag, req=None):
    """The record's working copies, once ``doc`` is checked to be a record of this version for
    the run ``tag`` names (and, given ``req``, of that REQ), every entry well formed. Anything
    else is :class:`RecordError`."""
    if not isinstance(doc, dict) or doc.get("version") != VERSION:
        raise RecordError("the launch record is not a version %d record" % VERSION)
    if doc.get("tag") != tag or (req is not None and doc.get("req") != req):
        raise RecordError("the launch record is another run's")
    entries = doc.get("workingCopies")
    if not isinstance(entries, list) or not entries:
        raise RecordError("the launch record names no working copy")
    for entry in entries:
        if not isinstance(entry, dict) or not all(_absolute(entry.get(k))
                                                  for k in ("path", "admin", "common")):
            raise RecordError("the launch record holds a working copy that does not read")
        config = entry.get("config")
        if not isinstance(config, list) or not all(
                isinstance(row, list) and len(row) == 3 and isinstance(row[0], str)
                and isinstance(row[2], str) and (row[1] is None or isinstance(row[1], str))
                for row in config):
            raise RecordError("the launch record holds config that does not read")
    return entries

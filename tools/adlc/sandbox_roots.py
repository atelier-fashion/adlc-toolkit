#!/usr/bin/env python3
"""The paths a commit of a linked working copy writes under its git directory (REQ-726
architecture ADR-1).

Codex runs a command no rule matches inside its sandbox, where the git directory of a
linked working copy is not writable. Five hand-run launches on 2026-12-02 (``codex-cli
0.166.0``, git 2.54) found one arrangement that commits with nothing else under the git
directory opened: ``[sandbox_workspace_write] writable_roots`` in the working copy's own
Codex config naming these thirteen paths, file by file. A root may name a file
that does not exist yet; without ``HEAD`` and ``HEAD.lock`` the commit fails at
``HEAD.lock``; a root over the whole common directory fails, because Codex keeps the
working copy's own administrative directory closed inside it.

``<admin>`` is the working copy's administrative directory, ``<common>/worktrees/<name>``,
and ``<branch>`` its checked-out branch, whose ref must be a loose file. The caller
resolves all three to real absolute paths; this module only checks and spells them.

Used by ``adlc harness probe``'s ``git-write-worktree/sandboxed-commit`` variant (handed in
through ``harness.probe_deps``, since the probe imports nothing from the toolkit) and by the
exec engine, so the probe measures the roots the engine writes (LESSON-888).

Pure standard library.
"""

import os
import re
from typing import List, Sequence, Tuple

#: ADR-1's roots, in its order: every template a writable root may be, and what the shipped
#: Codex adapter declares (``harness/codex.yml`` ``exec.sandbox_write.roots``, a test holds the
#: two equal). The adapter loader accepts a declared root only from this list (an allowlist,
#: REQ-726 Phase 5), and the engine renders the adapter's declared list, not this one.
#: ``{admin}``, ``{common}`` and ``{branch}`` are the only placeholders.
COMMIT_ROOT_TEMPLATES: Tuple[str, ...] = (
    "{admin}/index", "{admin}/index.lock", "{admin}/HEAD", "{admin}/HEAD.lock",
    "{admin}/logs", "{admin}/COMMIT_EDITMSG", "{admin}/ORIG_HEAD", "{admin}/AUTO_MERGE",
    "{admin}/AUTO_MERGE.lock",
    "{common}/objects", "{common}/refs/heads/{branch}", "{common}/refs/heads/{branch}.lock",
    "{common}/logs/refs/heads/{branch}",
)

#: Config that keeps a git call from rewriting ``{common}/objects``, the root above that the
#: engine checks after every launch and before the next (REQ-726 Phase 5): no automatic gc or
#: maintenance after a fetch or a commit, and no commit-graph written by a fetch. The one list,
#: pinned for the engine's own git (``exec_safety.Toolbox.git_config_pairs``), for every fence
#: (``fence_run.git_env``) and, on a sandboxing harness, for the session's
#: (``sprint_exec.Orchestrator._child_env``). They decide nothing a fence reaches.
MAINTENANCE_PINS: Tuple[Tuple[str, str], ...] = (
    ("gc.auto", "0"), ("maintenance.auto", "false"), ("fetch.writeCommitGraph", "false"))

#: What no path or branch may hold: a quote or backslash would end or escape the TOML
#: string the roots are written into, and a control character has no place in either.
_UNSAFE = re.compile(r'["\\\x00-\x1f\x7f]')
#: What ``git check-ref-format`` refuses in a component, beyond the rules spelled out below.
_REF_UNSAFE = re.compile(r"[ ~^:?*\[]")


class RootsError(ValueError):
    """The working copy's paths or branch cannot be named as writable roots. The message
    names the field and why."""


def _check_dir(field: str, path: str) -> None:
    if not isinstance(path, str) or not path:
        raise RootsError("%s is empty" % field)
    if _UNSAFE.search(path):
        raise RootsError("%s %r holds a quote, a backslash or a control character" % (field, path))
    if not os.path.isabs(path):
        raise RootsError("%s %r is not an absolute path" % (field, path))
    if ".." in path.split("/"):
        raise RootsError("%s %r holds `..`" % (field, path))
    if os.path.normpath(path) != path or path == "/":
        raise RootsError("%s %r is not a normalized path below the root" % (field, path))


def _check_branch(branch: str) -> None:
    if not isinstance(branch, str) or not branch:
        raise RootsError("branch is empty")
    if ".." in branch:
        raise RootsError("branch %r holds `..`" % branch)
    if _UNSAFE.search(branch) or _REF_UNSAFE.search(branch) or "@{" in branch:
        raise RootsError("branch %r holds a character a branch name cannot" % branch)
    if branch.startswith("refs/"):
        raise RootsError("branch %r is a ref, not a branch name" % branch)
    for part in branch.split("/"):
        if not part or part.startswith(".") or part.endswith(".") or part.endswith(".lock"):
            raise RootsError("branch %r has a component git refuses (%r)" % (branch, part))


def sandbox_commit_roots(admin: str, common: str, branch: str,
                         templates: Sequence[str] = COMMIT_ROOT_TEMPLATES) -> List[str]:
    """The roots ``templates`` name (by default ADR-1's thirteen, in its order; the engine
    passes the adapter's declared ``exec.sandbox_write.roots``) for the linked working copy
    whose administrative directory is ``admin``, whose common directory is ``common`` and
    whose branch is ``branch``.

    Raises :class:`RootsError` when either path is not absolute and normalized, holds
    ``..``, a quote, a backslash or a control character; when ``admin`` is not
    ``<common>/worktrees/<name>``; when ``branch`` is not a branch name git accepts
    (``..``, an empty or dot-led component, a ``.lock`` suffix, a ref path); or when a
    template is not one of :data:`COMMIT_ROOT_TEMPLATES` or the list is empty. Nothing is
    read from disk.
    """
    _check_dir("admin", admin)
    _check_dir("common", common)
    _check_branch(branch)
    if os.path.dirname(admin) != os.path.join(common, "worktrees"):
        raise RootsError("admin %r is not a working copy's directory under %r"
                         % (admin, os.path.join(common, "worktrees")))
    templates = list(templates)
    if not templates:
        raise RootsError("no template is given")
    for template in templates:
        if template not in COMMIT_ROOT_TEMPLATES:
            raise RootsError("template %r is not one of ADR-1's thirteen" % (template,))
    return [t.format(admin=admin, common=common, branch=branch) for t in templates]

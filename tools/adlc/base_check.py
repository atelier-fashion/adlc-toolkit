#!/usr/bin/env python3
"""The rolling base check (REQ-747).

A long ``/proceed`` run re-fetches its integration branch and trial-merges it after
each Phase-4 tier, at Phase-5 entry and at Phase-7 entry, and merges in base work that
touches the REQ's own paths before review, so the panel reviews the code that will
ship (LESSON-960). Every step a test can pin is decided here, and every record is
written here, never from the model's account (BR-10)::

    python3 tools/adlc/base_check.py check     --root WT --integration-branch IB --state FILE
                                               --phase {4,5,7} [--tier N] [--no-fetch]
                                               [--unattended] [--context C] [--ahead-path GLOB ...]
    python3 tools/adlc/base_check.py resolved  --root WT --integration-branch IB --state FILE
                                               --phase P [--tier N] --file PATH ...
                                               --resolved-by {runner,user} --strategy S
    python3 tools/adlc/base_check.py abort     --root WT --integration-branch IB --state FILE
                                               --phase P [--tier N] --file PATH ...
    python3 tools/adlc/base_check.py footprint --root WT --integration-branch IB --spec FILE
                                               [--tasks-dir DIR]

``check`` exit codes: 0 ``none`` or ``merged-base``; 1 ``conflict`` (a merge is left in
progress for the caller to resolve, then ``resolved`` or ``abort``); 3 ``setup-error``
(recorded; the run continues, BR-8); 4 ``blocked`` (an in-flight REQ ranked ahead owns
a conflicting path, BR-5, or the conflict is at Phase 7 in a solo run, BR-6); 2 a usage
error or an unreadable state file. ``--unattended`` (a ``/sprint`` runner) makes a Phase-7
conflict a ``conflict`` like any other, and ``resolved`` then accepts only the bounded
``both-sides-append`` strategy there (BR-6, BUG-207). ``--context`` is how a skill fence
says the same in one quoted value: ``solo`` (the default), ``unattended`` (``--unattended``)
or ``exec-sandboxed`` (``--unattended --no-fetch``: an exec run on a harness whose sandbox
has no network, where the engine fetched before the launch, BR-11). An empty ``--tier`` or
``--ahead-path`` is no value. ``resolved`` exits 0 when it recorded the resolution and 1 when
the resolution does not check out (nothing is recorded). ``abort`` and ``footprint``
exit 0. The first stdout line is always the verdict, ``base-check: <word> …``.

The trial merge is the toolkit's own ``partials/trial-merge.sh`` (``adlc_trial_merge``),
resolved beside this engine, never from the tree under check (LESSON-718). Standard
library only.
"""

import argparse
import datetime
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TRIAL_MERGE = os.path.normpath(os.path.join(HERE, "..", "..", "partials", "trial-merge.sh"))

EXIT_OK, EXIT_CONFLICT, EXIT_USAGE, EXIT_SETUP, EXIT_BLOCKED = 0, 1, 2, 3, 4
PHASES = (4, 5, 7)
#: Branch-name characters only: the name is built into a refspec, never a shell string.
_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")
#: A conflict marker git leaves at the start of a line (BR-4).
_MARKER_RE = re.compile(r"^(<<<<<<< |=======$|>>>>>>> )")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


class UsageError(Exception):
    pass


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _git(root, *args):
    """Run git in ``root``; return (rc, stdout, stderr). Never raises on a non-zero exit."""
    try:
        proc = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
    except OSError as exc:
        return 127, "", str(exc)
    return proc.returncode, proc.stdout, proc.stderr


def _lines(text):
    return [ln for ln in (text or "").splitlines() if ln.strip()]


def check_branch(name):
    parts = (name or "").split("/")
    if not _BRANCH_RE.match(name or "") or any(p in ("", ".", "..") or p.endswith(".lock") for p in parts):
        raise UsageError(f"--integration-branch is not a branch name: {name!r}")
    return name


def repo_root(root):
    rc, out, _ = _git(root, "rev-parse", "--show-toplevel")
    if rc != 0 or not out.strip():
        raise UsageError(f"--root is not a git work tree: {root!r}")
    return os.path.realpath(out.strip())


def rev(root, ref):
    rc, out, _ = _git(root, "rev-parse", "--verify", "-q", ref + "^{commit}")
    sha = out.strip()
    return sha if rc == 0 and _SHA_RE.match(sha) else None


def fetch(root, branch):
    """``(ok, why)``: fetch ``origin/<branch>`` into its remote-tracking ref."""
    rc, _, err = _git(root, "fetch", "--quiet", "origin",
                      f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    if rc != 0:
        why = _lines(err)[-1] if _lines(err) else f"git fetch exited {rc}"
        return False, f"fetch of origin/{branch} failed: {why}"
    return True, ""


def trial_merge(root, base_ref):
    """``(rc, paths)`` from the toolkit's ``adlc_trial_merge``."""
    if not os.path.isfile(TRIAL_MERGE):
        return 3, []
    # Source the partial, then call it, in one shell; the paths travel as arguments.
    script = '. "$1"; adlc_trial_merge "$2" "$3"'
    try:
        proc = subprocess.run(["sh", "-c", script, "sh", TRIAL_MERGE, root, base_ref],
                              capture_output=True, text=True)
    except OSError:
        return 3, []
    return proc.returncode, _lines(proc.stdout)


def overlap(root, base_ref):
    """The paths both the base and the branch changed since their merge-base (BR-2)."""
    rc, out, _ = _git(root, "merge-base", "HEAD", base_ref)
    mb = out.strip()
    if rc != 0 or not _SHA_RE.match(mb):
        return None
    rc1, base_side, _ = _git(root, "diff", "--name-only", "--no-renames", mb, base_ref)
    rc2, ours, _ = _git(root, "diff", "--name-only", "--no-renames", mb, "HEAD")
    if rc1 != 0 or rc2 != 0:
        return None
    return sorted(set(_lines(base_side)) & set(_lines(ours)))


# ---------------------------------------------------------------------------
# state
# ---------------------------------------------------------------------------

def read_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError) as exc:
        raise UsageError(f"the state file could not be read: {exc}")
    if not isinstance(state, dict):
        raise UsageError("the state file is not a JSON object")
    return state


def write_state(path, state):
    """Write a temporary file beside ``path`` and rename it: a reader never sees half a file."""
    path = os.path.abspath(path)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def append(path, key, entry, extra=None):
    """Append ``entry`` to ``state[key]`` (and ``extra`` = (key, entry) too), in one write."""
    state = read_state(path)
    for k, e in ((key, entry),) + ((extra,) if extra else ()):
        lst = state.get(k) if isinstance(state.get(k), list) else []
        lst.append(e)
        state[k] = lst
    write_state(path, state)


def entry(args, action, base_sha, rc, paths=(), reason=None, fetched=True, conflicts=None):
    e = {"at": _now(), "phase": args.phase, "tier": args.tier, "baseSha": base_sha, "rc": rc,
         "overlapPaths": list(paths), "action": action, "fetched": fetched}
    if reason:
        e["reason"] = reason
    if conflicts is not None:
        e["conflicts"] = conflicts
    return e


# ---------------------------------------------------------------------------
# verbs
# ---------------------------------------------------------------------------

def cmd_check(args):
    root = repo_root(args.root)
    read_state(args.state)  # unreadable is a usage error before anything changes
    ib = check_branch(args.integration_branch)
    base_ref = f"refs/remotes/origin/{ib}"
    if args.context in ("unattended", "exec-sandboxed"):
        args.unattended = True
    if args.context == "exec-sandboxed":
        args.no_fetch = True
    fetched = not args.no_fetch

    def setup_error(why, rc=None):
        append(args.state, "baseChecks", entry(args, "setup-error", rev(root, base_ref), rc,
                                               reason=why, fetched=fetched))
        print(f"base-check: setup-error — {why}")
        print("The run continues; Phase 8's trial merge stays authoritative (BR-8).")
        return EXIT_SETUP

    if fetched:
        ok, why = fetch(root, ib)
        if not ok:
            return setup_error(why)
    base_sha = rev(root, base_ref)
    if not base_sha:
        return setup_error(f"origin/{ib} is not fetched")
    rc, paths = trial_merge(root, base_ref)
    if rc in (2, 3):
        why = ("the worktree has uncommitted changes or a merge in progress" if rc == 2
               else f"the trial merge could not start against origin/{ib}")
        return setup_error(why, rc)
    if rc == 0:
        common = overlap(root, base_ref)
        if common is None:
            return setup_error(f"no merge-base of HEAD and origin/{ib}", rc)
        if not common:
            append(args.state, "baseChecks", entry(args, "none", base_sha, rc, fetched=fetched))
            print(f"base-check: none — origin/{ib} at {base_sha[:12]} touches no path this branch changed")
            return EXIT_OK
        mrc, _, err = _git(root, "-c", "core.editor=true", "merge", "--no-ff", "--no-edit",
                           "-m", f"Merge origin/{ib} into the REQ branch (base check, phase {args.phase})",
                           base_ref)
        if mrc != 0:
            _git(root, "merge", "--abort")
            return setup_error(f"the merge of origin/{ib} failed after a clean trial merge: "
                               f"{(_lines(err) or ['?'])[-1]}", rc)
        append(args.state, "baseChecks", entry(args, "merged-base", base_sha, rc, common, fetched=fetched,
                                               conflicts=0))
        print(f"base-check: merged-base — origin/{ib} at {base_sha[:12]} merged into "
              f"{rev(root, 'HEAD')[:12]}; run targeted mode now (BR-7)")
        for p in common:
            print(f"OVERLAP {p}")
        return EXIT_OK
    if rc != 1 or not paths:
        return setup_error(f"adlc_trial_merge returned {rc}", rc)
    ahead = [a for a in (args.ahead_path or ()) if a]
    owned = [p for p in paths if any(fnmatch.fnmatchcase(p, a) for a in ahead)]
    if owned or (args.phase == 7 and not args.unattended):
        reason = "in-flight" if owned else "phase-7-conflict"
        append(args.state, "baseChecks", entry(args, "blocked", base_sha, rc, paths, reason=reason,
                                               fetched=fetched))
        if owned:
            print(f"base-check: blocked — in-flight: a REQ ranked ahead owns {', '.join(owned)} (BR-5)")
        else:
            print("base-check: blocked — phase-7-conflict: a resolution now would be code no "
                  "reviewer saw (BR-6)")
        for p in paths:
            print(f"CONFLICT {p}")
        return EXIT_BLOCKED
    _git(root, "-c", "core.editor=true", "merge", "--no-ff", "--no-commit", base_ref)
    if not _git(root, "rev-parse", "-q", "--verify", "MERGE_HEAD")[0] == 0:
        return setup_error(f"the merge of origin/{ib} did not start", rc)
    print(f"base-check: conflict — origin/{ib} at {base_sha[:12]} conflicts with merged work; "
          "resolve, commit the merge, then run `resolved` (or `abort`)")
    for p in paths:
        print(f"CONFLICT {p}")
    return EXIT_CONFLICT


def _markers(root, path):
    rc, out, _ = _git(root, "show", f"HEAD:{path}")
    if rc != 0:
        return []  # deleted by the resolution: nothing to scan
    return [i + 1 for i, ln in enumerate(out.splitlines()) if _MARKER_RE.match(ln)]


def cmd_resolved(args):
    root = repo_root(args.root)
    read_state(args.state)
    ib = check_branch(args.integration_branch)
    base_ref = f"refs/remotes/origin/{ib}"
    if not args.file:
        raise UsageError("--file is required: name each path the check printed as CONFLICT")
    problems = []
    if _git(root, "rev-parse", "-q", "--verify", "MERGE_HEAD")[0] == 0:
        problems.append("the merge is still in progress: commit it first")
    base_sha = rev(root, base_ref)
    rc, out, _ = _git(root, "rev-parse", "--verify", "-q", "HEAD^2")
    merged = out.strip()
    # The merged side must be the base, or a commit of it: a fetch by anything else between
    # `check` and here may have moved origin/IB on, which does not make the resolution wrong.
    if rc != 0 or not _SHA_RE.match(merged) or not base_sha or \
            _git(root, "merge-base", "--is-ancestor", merged, base_ref)[0] != 0:
        problems.append(f"HEAD is not a merge of origin/{ib} ({(base_sha or '?')[:12]})")
    else:
        base_sha = merged
    if args.phase == 7 and args.strategy != "both-sides-append":
        problems.append("a Phase-7 conflict may be resolved only by the bounded keep-both rule "
                        "(--strategy both-sides-append, BR-6); anything else halts")
    for path in args.file:
        lines = _markers(root, path)
        if lines:
            problems.append(f"{path} still holds a conflict marker at line(s) "
                            f"{', '.join(str(n) for n in lines[:5])}")
    if problems:
        print("base-check: not resolved")
        for p in problems:
            print(f"PROBLEM {p}")
        return EXIT_CONFLICT
    now = _now()
    resolved = {"phase": args.phase, "files": list(args.file), "resolvedBy": args.resolved_by,
                "strategy": args.strategy, "verified": True,
                "verifiedHow": "base_check.py resolved: HEAD merges origin/%s and no resolved file "
                               "holds a conflict marker" % ib,
                "resolvedAt": now, "note": "REQ-747 base check"}
    e = entry(args, "merged-base", base_sha, 1, args.file, conflicts=len(args.file))
    e["at"] = now
    append(args.state, "baseChecks", e, extra=("conflictsResolved", resolved))
    print(f"base-check: merged-base — the conflict with origin/{ib} is resolved and recorded; "
          "run targeted mode now (BR-7)")
    return EXIT_OK


def cmd_abort(args):
    root = repo_root(args.root)
    read_state(args.state)
    ib = check_branch(args.integration_branch)
    _git(root, "merge", "--abort")
    append(args.state, "baseChecks", entry(args, "blocked", rev(root, f"refs/remotes/origin/{ib}"), 1,
                                           args.file or (), reason="unresolved"))
    print("base-check: blocked — unresolved: the merge is aborted; halt #3 (solo) or `blocked` "
          "(/sprint), R5 merge-conflict")
    return EXIT_OK


def _spec_created(spec):
    with open(spec, encoding="utf-8") as fh:
        head = fh.read(4000)
    m = re.search(r"^created:\s*['\"]?(\d{4}-\d{2}-\d{2})", head, re.M)
    return m.group(1) if m else None


def _req_paths(root, base_ref, spec, tasks_dir):
    paths = []
    if tasks_dir and os.path.isdir(tasks_dir):
        for name in sorted(os.listdir(tasks_dir)):
            if not (name.startswith("TASK-") and name.endswith(".md")):
                continue
            with open(os.path.join(tasks_dir, name), encoding="utf-8") as fh:
                section = False
                for ln in fh:
                    if ln.startswith("## "):
                        section = ln.strip() == "## Files to Create/Modify"
                        continue
                    m = re.match(r"^- *`([^`]+)`", ln)
                    if section and m:
                        paths.append(m.group(1))
    if not paths:
        with open(spec, encoding="utf-8") as fh:
            for tok in re.findall(r"`([^`\s]+)`", fh.read()):
                tok = tok.rstrip("/")
                if tok and ".." not in tok and not tok.startswith("-") and \
                        _git(root, "cat-file", "-e", f"{base_ref}:{tok}")[0] == 0:
                    paths.append(tok)
    return sorted({p for p in paths if p and ".." not in p and not p.startswith("/")})


def cmd_footprint(args):
    """Advisory (BR-9): always exits 0, whatever goes wrong."""
    try:
        root = repo_root(args.root)
        ib = check_branch(args.integration_branch)
        base_ref = f"refs/remotes/origin/{ib}"
        created = _spec_created(args.spec)
        if not created:
            print("base footprint: skipped — the spec has no created date")
            return EXIT_OK
        paths = _req_paths(root, base_ref, args.spec, args.tasks_dir)
        if not paths:
            print("base footprint: skipped — this REQ names no path present on the base")
            return EXIT_OK
        rc, out, _ = _git(root, "log", f"--since={created}T00:00:00", "--format=%H %s", base_ref,
                          "--", *paths)
        hits = _lines(out) if rc == 0 else []
        if not hits:
            print(f"base footprint: no base commit since {created} touches this REQ's paths")
            return EXIT_OK
        print(f"base footprint: {len(hits)} base commit(s) since {created} touch this REQ's paths "
              "(advisory; the run continues)")
        for h in hits[:20]:
            sha, _, subject = h.partition(" ")
            print(f"BASE-MOVED {sha[:12]} {subject[:100]}")
        if len(hits) > 20:
            print(f"(+{len(hits) - 20} more)")
    except Exception as exc:  # advisory: a failure is a line, never a halt
        print(f"base footprint: skipped — {type(exc).__name__}: {exc}")
    return EXIT_OK


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _tier(value):
    """A Phase-4 tier, or None for an empty value (Phase 5 and 7 pass none)."""
    if value == "":
        return None
    if not re.match(r"^[0-9]{1,3}$", value):
        raise argparse.ArgumentTypeError(f"--tier must be a small number, got {value!r}")
    return int(value)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _parser(verb):
    p = _Parser(prog=f"base_check.py {verb}", add_help=False)
    p.add_argument("--root", default=".")
    p.add_argument("--integration-branch", required=True)
    if verb == "footprint":
        p.add_argument("--spec", required=True)
        p.add_argument("--tasks-dir")
        return p
    p.add_argument("--state", required=True)
    p.add_argument("--phase", type=int, required=True, choices=PHASES)
    p.add_argument("--tier", type=_tier)
    if verb == "check":
        p.add_argument("--no-fetch", action="store_true")
        p.add_argument("--unattended", action="store_true")
        p.add_argument("--context", default="solo", choices=("solo", "unattended", "exec-sandboxed"))
        p.add_argument("--ahead-path", action="append")
    else:
        p.add_argument("--file", action="append")
    if verb == "resolved":
        p.add_argument("--resolved-by", required=True, choices=("runner", "user"))
        p.add_argument("--strategy", required=True)
    return p


VERBS = {"check": cmd_check, "resolved": cmd_resolved, "abort": cmd_abort, "footprint": cmd_footprint}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    verb = argv[0] if argv else ""
    try:
        if verb not in VERBS:
            raise UsageError(f"usage: base_check.py <{'|'.join(VERBS)}> --root WT --integration-branch IB …")
        return VERBS[verb](_parser(verb).parse_args(argv[1:]))
    except UsageError as exc:
        if verb == "footprint":
            print(f"base footprint: skipped — {exc}")
            return EXIT_OK
        print("base-check: error")
        print(str(exc))
        return EXIT_USAGE
    except Exception as exc:  # an error nobody planned for is never a pass
        if verb == "footprint":
            print(f"base footprint: skipped — {type(exc).__name__}: {exc}")
            return EXIT_OK
        print("base-check: error")
        print(f"{type(exc).__name__}: {exc}")
        return EXIT_USAGE


if __name__ == "__main__":
    raise SystemExit(main())

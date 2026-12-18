#!/usr/bin/env python3
"""adlc harness — which agent harnesses are installed and mounted (REQ-654 BR-7),
and the capability probes that exercise them (REQ-664).

Read-only and pure standard library (LESSON-395): `/init --harness` and the exec
engine will call it to choose defaults before the machine is set up, so it may
depend on nothing it reports on.

For each harness the toolkit knows it reports:

* **binary** — the first of the harness's executable names found on ``PATH``,
  ``present`` or ``absent``. A harness may list more than one name, and any of them
  counts.
* **version** — the first line ``<binary> --version`` prints, under a short
  timeout, or what the harness's adapter declares in its place (``version_lookup``,
  REQ-662 ADR-12: the tokens after the binary and the variables set for the call).
  A non-zero exit, a timeout, an OS error or empty output is
  ``unknown``: never an error, and never a guess (LESSON-581).
* **mount** — ``n/a`` when the binary is absent. Otherwise ``mounted`` when the
  harness's user-level skills directory reaches this toolkit, else
  ``not-mounted``.
* **last_probe** (REQ-664 BR-13) — the ``date`` of the current repository's
  ``.adlc/research/harness-probes/<name>.json``, ``never`` when there is none (or
  no repository), ``unreadable`` when it does not parse. ``probe_file`` is its
  path, or ``None``. Claude Code reads its own skills mount, which install.sh keeps
  whatever ``ADLC_HOME`` says (REQ-654 BR-6), or loads the adlc plugin; the
  doctor's symlink-install test decides which. Most of the others read
  ``$HOME/.agents/skills`` (architecture ADR-7). A harness that reads no such
  directory names its skills in a user-level config file, which its adapter locates:
  that is the ``skills-config`` mount, ``mounted`` when an entry there reaches this
  toolkit (REQ-658 ADR-2).

Absence of every harness is a result, so the command exits 0 whenever it ran.

A harness the toolkit once supported and has retired is in :data:`RETIRED`, never in
:data:`HARNESSES`: detect does not look for it, and every harness command that is given
its name refuses with the entry's text (REQ-739). That entry is the only copy of the
text.

``adlc harness probe`` (REQ-664) lives in ``harness_probe.py``, which is pure
standard library and imports nothing from the toolkit (its AC-14). This module
hands it the toolkit services it needs as a :class:`harness_probe.Deps` value:
the version lookup above, ``ADLC_HOME``, the tool's own version, and :data:`RETIRED`'s
text, so ``adlc harness probe <retired name>`` refuses as the other verbs do.
"""

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from dataclasses import asdict, dataclass
from typing import List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

#: (name, executable names tried in order, where its user-level skills live).
#: ``claude`` is the only harness with its own mount, and ``skills-config`` reads the
#: adapter's skills file; the rest share ``~/.agents/skills``.
HARNESSES: Tuple[Tuple[str, Tuple[str, ...], str], ...] = (
    ("claude", ("claude",), "claude"),
    ("copilot", ("copilot",), "agents"),
    ("codex", ("codex",), "agents"),
    ("gemini", ("gemini",), "agents"),
    ("antigravity", ("agy",), "skills-config"),
)
NAMES = tuple(h[0] for h in HARNESSES)


@dataclass(frozen=True)
class RetiredHarness:
    """A harness the toolkit no longer supports (REQ-739 ADR-1): why, and what a project
    rendered for it is left holding."""

    reason: str
    cleanup: str


#: Retired harness names, each with the one text every refusing surface prints (REQ-739
#: BR-3). A later retirement is one more entry, never a branch on a name. Permanent: a
#: stale ``--harness <name>`` in a script or a doc can turn up at any time (OQ-1).
RETIRED = {
    "cursor": RetiredHarness(
        reason="Cursor is no longer supported: it was renamed Grok Build on 2026-11-30, "
               "and on 2026-12-08 the toolkit retired it rather than support Grok Build "
               "(REQ-739).",
        cleanup="A project rendered for it keeps .cursor/cli.json and "
                ".cursor/permissions.json; the toolkit no longer renders or checks them, so "
                "delete them by hand "
                "(rm .cursor/cli.json .cursor/permissions.json) if nothing else uses them."),
}


def retired_message(name) -> Optional[str]:
    """The two lines a command prints when given a retired harness name, or ``None``."""
    entry = RETIRED.get(name) if isinstance(name, str) else None
    if entry is None:
        return None
    return "%s\n%s" % (entry.reason, entry.cleanup)


#: Seconds a ``--version`` probe may take before it is ``unknown``. Kept short:
#: doctor runs one per harness, and a binary that blocks (a login prompt, a
#: network check) must cost the report seconds, not a hang.
PROBE_TIMEOUT_SECONDS = 3.0

#: The longest version string reported; the rest is cut, not wrapped.
_VERSION_MAX = 120
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


@dataclass
class HarnessProbe:
    """One harness, as BR-7 names the fields."""

    name: str
    binary: str            # the executable name looked up (the first, when absent)
    state: str             # present | absent
    path: Optional[str]    # where the binary is, when present
    version: str           # the version line, or "unknown"; "n/a" when absent
    mount: str             # mounted | not-mounted | n/a
    last_probe: str = "never"          # YYYY-MM-DD | never | unreadable (REQ-664)
    probe_file: Optional[str] = None   # the result file read, when there is one


def _toolkit_root() -> Optional[str]:
    import toolkit_root
    try:
        return toolkit_root.toolkit_root()
    except toolkit_root.ToolkitRootError:
        return None


def _version(exe: str, env: Optional[dict] = None, adapter: Optional[dict] = None) -> str:
    """The first output line of ``exe --version``, or ``unknown``.

    The child gets its own session, so a timeout kills everything it started
    (a wrapper script's ``sleep`` included), and stdin is closed, so a binary
    that asks a question gets end-of-file instead of waiting for an answer.
    ``env`` is the child's environment, this process's when ``None``: the exec
    engine passes its own, as it does for ``--help`` (REQ-662 BR-11).

    ``adapter`` is the loaded adapter of the harness ``exe`` is, when the caller has it: its
    ``version_lookup`` (REQ-662 ADR-12) gives the tokens after ``exe`` and the variables set
    over ``env`` for this one call, so every reader (detect, doctor, the exec gate) reads the
    version the way the harness's launches run. Without one, or with none declared, it is
    ``exe --version`` as before.
    """
    argv, extra = ["--version"], {}
    if adapter is not None:
        import harness_adapter
        lookup = harness_adapter.version_lookup(adapter)
        argv, extra = lookup["argv"], lookup["env"]
    if extra:
        env = dict(os.environ if env is None else env, **extra)
    try:
        proc = subprocess.Popen([exe] + argv, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                start_new_session=True, env=env)
    except OSError:
        return "unknown"
    try:
        out, _err = proc.communicate(timeout=PROBE_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        try:
            proc.communicate(timeout=PROBE_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            pass
        return "unknown"
    if proc.returncode != 0:
        return "unknown"
    for raw in out.decode("utf-8", "replace").splitlines():
        line = _CONTROL.sub("", raw).strip()
        if line:
            return line[:_VERSION_MAX]
    return "unknown"


def _claude_mounted() -> bool:
    """Claude Code reaches a toolkit: its skills mount, or the adlc plugin.

    The mount test is the doctor's own (``checks._symlink_install``: a link to a
    tree with ``partials/`` and the sample skill), so detect and doctor cannot
    disagree about what "mounted" means, and only the doctor's symlink checks
    spell Claude Code's skills path (REQ-669 AC-4).
    """
    try:
        import checks
        if checks._symlink_install() is not None:
            return True
        import doctor
        return doctor.detect_plugin_install().state == "present"
    except Exception:  # a probe must never stop the report
        return False


def _toolkit_roots(root: Optional[str]) -> set:
    """The tree this runs from, and the clone Claude Code's mount points at:
    install.sh builds the view from the latter, so a run from a worktree of that
    clone must still see the view as reaching the toolkit."""
    try:
        import checks
        sym = checks._symlink_install()
    except Exception:  # a probe must never stop the report
        sym = None
    return {os.path.realpath(r) for r in (root, sym[1] if sym else None) if r}


def _reaches_toolkit(directory: str, roots: set) -> bool:
    """At least one ``<directory>/<name>/SKILL.md`` resolves into a toolkit root."""
    if not roots or not os.path.isdir(directory):
        return False
    try:
        names = os.listdir(directory)
    except OSError:
        return False
    for name in names:
        entry = os.path.join(directory, name, "SKILL.md")
        if not os.path.isfile(entry):
            continue
        real = os.path.realpath(entry)
        if any(real == os.path.join(r, name, "SKILL.md") for r in roots):
            return True
    return False


def _agents_mounted(root: Optional[str]) -> bool:
    """At least one toolkit skill resolves into this toolkit through ``~/.agents/skills``."""
    try:
        import checks
        mount = checks._agents_mount()
    except Exception:  # a probe must never stop the report
        return False
    return _reaches_toolkit(mount, _toolkit_roots(root))


def _skills_config_mounted(name: str, root: Optional[str]) -> bool:
    """An ``entries`` path in the file the adapter's ``skills`` surface names reaches
    this toolkit (REQ-658 ADR-2). The path comes from the adapter, so this module holds
    no harness's layout; no adapter, no file, or a file that does not parse reads
    ``False``, because a probe must never stop the report."""
    try:
        import harness_adapter
        adapter = harness_adapter.resolve_adapter(name)
        surface = adapter["paths"][harness_adapter.SKILLS_SURFACE]
        path = harness_adapter.expand_user_path(surface["user"])
        with open(path, encoding="utf-8") as fh:
            entries = json.load(fh).get("entries", [])
    except Exception:  # a probe must never stop the report
        return False
    roots = _toolkit_roots(root)
    for entry in entries if isinstance(entries, list) else []:
        target = entry.get("path") if isinstance(entry, dict) else None
        if isinstance(target, str) and _reaches_toolkit(os.path.expanduser(target), roots):
            return True
    return False


def _shipped_adapter(name: str, root: Optional[str] = None) -> Optional[dict]:
    """The adapter the toolkit at ``root`` ships for ``name`` (this module's toolkit when
    ``root`` is None), for its ``version_lookup``, or ``None`` when none ships or it does not
    load: a probe must never stop the report, and without one the version is ``--version``'s
    (REQ-662 ADR-12). The loader turns every defect it finds into ``AdapterError``; anything
    else is a bug and is raised."""
    # Imported here, as `_version` and `_skills_config_mounted` do: harness_adapter imports this
    # module inside its own functions (`detect_table`, `resolve_adapter`), so neither loads the
    # other until it is called, and `import harness` loads no adapter code.
    import harness_adapter
    try:
        return harness_adapter.resolve_adapter(name, toolkit=root)
    except (harness_adapter.AdapterError, OSError):  # a probe must never stop the report
        return None


def probe(name: str, root: Optional[str] = None) -> HarnessProbe:
    """Probe one harness by name. Never raises for a harness in :data:`NAMES`."""
    for hname, binaries, mount_kind in HARNESSES:
        if hname != name:
            continue
        for binary in binaries:
            path = shutil.which(binary)
            if path:
                if mount_kind == "claude":
                    mounted = _claude_mounted()
                elif mount_kind == "skills-config":
                    mounted = _skills_config_mounted(hname, root)
                else:
                    mounted = _agents_mounted(root)
                return HarnessProbe(name, binary, "present", path,
                                    _version(path, adapter=_shipped_adapter(hname, root)),
                                    "mounted" if mounted else "not-mounted")
        return HarnessProbe(name, binaries[0], "absent", None, "n/a", "n/a")
    raise ValueError("unknown harness %r (known: %s)" % (name, ", ".join(NAMES)))


#: Where `adlc harness probe` writes its results, relative to the repo root.
PROBE_RESULTS = (".adlc", "research", "harness-probes")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _caller_repo_root() -> Optional[str]:
    """The git top level of the cwd, or ``None`` (REQ-664 BR-13: never fails)."""
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=PROBE_TIMEOUT_SECONDS * 2,
                             stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    top = out.stdout.strip()
    return top if out.returncode == 0 and top else None


def last_probe(name: str, repo_root: Optional[str]) -> Tuple[str, Optional[str]]:
    """``(date | never | unreadable, path | None)`` for one harness's result file."""
    if not repo_root:
        return "never", None
    path = os.path.join(repo_root, *PROBE_RESULTS, "%s.json" % name)
    if not os.path.isfile(path):
        return "never", None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return "unreadable", path
    date = data.get("date") if isinstance(data, dict) else None
    if isinstance(date, str) and _DATE.match(date):
        return date, path
    return "unreadable", path


def probe_all() -> List[HarnessProbe]:
    root = _toolkit_root()
    repo = _caller_repo_root()
    out = []
    for name in NAMES:
        p = probe(name, root)
        p.last_probe, p.probe_file = last_probe(name, repo)
        out.append(p)
    return out


def _probe_tool_version() -> str:
    """``<VERSION>+<short sha>`` of the toolkit this runs from; ``-`` with no ``.git``
    (the plugin route's cache copy, REQ-669)."""
    root = _toolkit_root()
    version = "unknown"
    sha = "-"
    if root:
        try:
            with open(os.path.join(root, "VERSION"), encoding="utf-8") as fh:
                version = fh.read().strip() or "unknown"
        except OSError:
            pass
        try:
            out = subprocess.run(["git", "-C", root, "rev-parse", "--short", "HEAD"],
                                 capture_output=True, text=True, timeout=10,
                                 stdin=subprocess.DEVNULL)
            if out.returncode == 0 and out.stdout.strip():
                sha = out.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    return "%s+%s" % (version, sha)


def probe_deps():
    """The services ``harness_probe`` is handed (REQ-664 architecture ADR-1)."""
    import adlc_home
    import harness_probe
    import harness_render
    import sandbox_roots
    return harness_probe.Deps(version_of=_version, adlc_home=adlc_home.adlc_home,
                              tool_version=_probe_tool_version,
                              commit_roots=sandbox_roots.sandbox_commit_roots,
                              copilot_printed_denies=harness_render.copilot_printed_denies,
                              retired={n: retired_message(n) for n in RETIRED})


def _cmd_probe(argv) -> int:
    import harness_probe
    return harness_probe.main(argv, probe_deps())


def format_table(probes: List[HarnessProbe]) -> str:
    rows = [("harness", "binary", "state", "version", "mount", "last_probe")]
    rows += [(p.name, p.binary, p.state, p.version, p.mount, p.last_probe) for p in probes]
    widths = [max(len(r[i]) for r in rows) for i in range(5)]
    lines = []
    for r in rows:
        lines.append("  ".join(r[i].ljust(widths[i]) for i in range(5)) + "  " + r[5])
    return "\n".join(lines)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "probe":
        return _cmd_probe(argv[1:])
    if argv and argv[0] in ("install", "render", "doctor", "drift", "family", "check-name"):
        # REQ-657: the adapter framework's verbs (harness_cli.py).
        import harness_cli
        return harness_cli.main(argv)
    parser = argparse.ArgumentParser(
        prog="adlc harness",
        description="Which agent harnesses are installed, and whether each one's "
                    "skills directory reaches this toolkit (detect, read-only); "
                    "scripted capability probes against one of them (probe).")
    sub = parser.add_subparsers(dest="verb")
    sub.add_parser("probe", add_help=False,
                   help="run the §6 capability probes against one installed harness "
                        "(REQ-664; --list, --dry-run, --recover)")
    for verb, text in (("install", "write a harness's user-level surfaces (REQ-657)"),
                       ("render", "render any surface through an adapter; --check is parity"),
                       ("doctor", "harness:<name> and render-currency:<name> (REQ-657)"),
                       ("drift", "template-posture drift of the project layer (read-only)"),
                       ("family", "the implementer's model family for this process (REQ-722)"),
                       ("check-name", "exit 0 when every name ships an adapter (REQ-739)")):
        sub.add_parser(verb, add_help=False, help=text)
    detect = sub.add_parser("detect", help="report the known harnesses (read-only)")
    detect.add_argument("--json", action="store_true",
                        help="one JSON object per harness, as an array")
    args = parser.parse_args(argv)
    if args.verb != "detect":
        parser.print_usage(sys.stderr)
        return 2
    probes = probe_all()
    if args.json:
        print(json.dumps([asdict(p) for p in probes], indent=2))
    else:
        print(format_table(probes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

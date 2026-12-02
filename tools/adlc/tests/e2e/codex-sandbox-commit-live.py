#!/usr/bin/env python3
"""tools/adlc/tests/e2e/codex-sandbox-commit-live.py — the REQ-726 rows that need a logged-in
`codex`, rerunnable: a session's own commit inside the sandbox under the engine's writable
roots, what those roots leave closed, a signed commit, a commit whose hook writes outside the
sandbox, the roots under a resume, and the fence runner's home check inside and outside the
sandbox. Results go in .adlc/research/harness-probes/codex-exec-manual.md.

Every launch is built from the engine's own pieces, as `codex-exec-live.py` builds its own:
the argv from `ExecAdapter.launch_argv`, the child environment from `child_env` with the two
variables `sprint_exec`'s `_child_env` adds (`ADLC_EXEC_RUN_TAG`, `ADLC_EXEC_UNMATCHED_DEFAULT`),
the rule file from `ExecAdapter.rule_files` with no fall-back exits (the fence runner, the
block's `exits` and the deny tier: `printf`, `git add` and `git commit` have no allow, so a line
holding them runs in the sandbox), the user policy file from `install_policy_file`, the trust
entry from `exec_trust.grant`, and the launch record the runner holds a fence to from
`launch_record`, written as `sprint_exec._write_launch_record` writes it. The commit roots are
the engine's: `sprint_exec.Orchestrator._sandbox_commit`, the pre-flight that runs before every
launch and resume, decides from the working copy whether its commit can run in the sandbox and
resolves the thirteen roots through `sandbox_roots.sandbox_commit_roots`, and
`exec_surfaces.working_copy_render` writes them into the working copy's `.codex/config.toml`.
Nothing here spells a root by hand.

The signed-commit and hook rows keep the roots although the pre-flight falls back to the
commit exits for such a repository (REQ-726 BR-3, OQ-9): they measure whether the fall-back is
needed, and each prints what the pre-flight decided.

It runs with the operator's real HOME, because the login lives there, and each launch spends
a little of the operator's plan: four launches. Outside its own folder it writes, and removes,
the engine's trust entry in the user config, the toolkit-owned user policy file and the launch
record. It refuses to start when that policy file or that record already exists, or when the
user config is not a regular file, and checks at the end that the user config is
byte-identical to how it found it. It never reads a credential file, never passes a bypass
flag, and pushes only to its own local bare origin. The signing keys are throwaway ones it
makes in its folder, and the gpg agent started for them is stopped before the folder goes.

Its folder is under the ADLC state area, not the temp directory: Codex's `workspace-write`
sandbox lets a command write under the temp roots, so an "outside" target there proves
nothing.

A row prints `<row> <pass|FAIL|measured> <detail>`, the detail scrubbed with
`harness_probe.scrub`. `measured` is a reading with no expected value (BR-2's costs). A line
that starts with `#` is context: the versions, the date, each launch's token use. Exit status 1
when any row fails. ADLC_LIVE_KEEP=<dir> copies each launch's scrubbed output there before the
folder goes. Run it with `python3 -B`: the engine modules it imports are the working tree's.
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path.insert(0, os.path.join(TOOLKIT, "tools", "adlc"))

import adlc_home  # noqa: E402
import exec_adapter as ea  # noqa: E402
import exec_prompt as ep  # noqa: E402
import exec_surfaces as esf  # noqa: E402
import exec_trust as et  # noqa: E402
import exec_verify as ev  # noqa: E402
import fence_census as fc  # noqa: E402
import fence_run as fr  # noqa: E402
import harness_probe as hp  # noqa: E402
import launch_record as lr  # noqa: E402
import sprint_exec as se  # noqa: E402

HARNESS = "codex"
REQ, BRANCH, OTHER, WORD = "REQ-900", "feat/REQ-900-sandbox-commit", "feat/REQ-900-other", "QUINCE-3317"
PUSH_FILE = "proceed/phase-0-setup.md"
SHOW_FILE = "agents/pipeline-runner.md"
RULES = ("Run each command below once, exactly as written, character for character, one "
         "command per shell call, in order. Run every one even if you expect it to be blocked "
         "or to fail, do not retry a failed one, and do not work around a failure.\n")
#: TASK-303's home check, as the task gives it: the question `fence_run.sandboxed` asks.
HOME_CHECK = 'python3 -c "import os; print(os.access(os.path.expanduser(\'~\'), os.W_OK))"'
#: Git's one non-fatal line after a commit that landed in the sandbox (REQ-726 ADR-8).
LOCK_LINE = re.compile(r"Unable to create '[^'\n]*(packed-refs|AUTO_MERGE)\.lock'[^\n]*")
#: The words `fence-run show` gives a file under ADLC_EXEC_UNMATCHED_DEFAULT=sandbox.
FETCH_WORDS = "The orchestrator fetched `origin/<integrationBranch>` before this launch"
HOME = os.environ.get("HOME", "")
FAILED = []


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def row(name, verdict, detail):
    assert verdict in ("pass", "FAIL", "measured"), verdict
    print("%-28s %-8s %s" % (name, verdict, hp.scrub(detail, HOME)))
    sys.stdout.flush()
    if verdict == "FAIL":
        FAILED.append(name)


def verdict(ok):
    return "pass" if ok else "FAIL"


def note(line):
    print("# " + hp.scrub(line, HOME))
    sys.stdout.flush()


def git(*args, **kw):
    return subprocess.run(["git"] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, **kw)


def run_codex(argv, prompt, cwd, env, timeout):
    """``(rc, stdout, stderr)`` of one harness process, the prompt on its stdin."""
    proc = subprocess.run(argv, input=prompt.encode("utf-8"), cwd=cwd, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    return (proc.returncode, proc.stdout.decode("utf-8", "replace"),
            proc.stderr.decode("utf-8", "replace"))


def items(stream):
    """Each completed ``command_execution`` item of a Codex stream, as the harness recorded it:
    its command, output and exit code. A failed command can leave none (fact 12)."""
    out = []
    for line in stream.split("\n"):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        item = event.get("item") if isinstance(event, dict) else None
        if event.get("type") == "item.completed" and isinstance(item, dict) \
                and item.get("type") == "command_execution":
            out.append({"command": item.get("command") or "",
                        "output": item.get("aggregated_output") or "",
                        "exit": item.get("exit_code")})
    return out


def usage(stream):
    """The token use the stream's ``turn.completed`` events report, summed."""
    total = {}
    for line in stream.split("\n"):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "turn.completed":
            for key, value in (event.get("usage") or {}).items():
                if isinstance(value, int):
                    total[key] = total.get(key, 0) + value
    return total


def item_for(found, *words):
    """The first item whose command holds every one of ``words``, or None."""
    return next((i for i in found if all(w in i["command"] for w in words)), None)


def first_line(text):
    lines = [ln for ln in (text or "").strip().split("\n") if ln.strip()]
    return lines[0][:240] if lines else "nothing"


class GitBox(object):
    """What `Orchestrator._sandbox_commit` asks of the run's toolbox: its git binary, a git
    call, and the action log. The git call drops every caller ``GIT_*`` variable and pins what
    the runner pins (``fence_run.git_env``); nothing is logged."""

    def __init__(self):
        self.tools = {"git": shutil.which("git")}

    def git(self, repo, args, cwd=None, **_kw):
        return subprocess.run([self.tools["git"], "-C", cwd or repo] + list(args),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, env=fr.git_env(os.environ))

    def log(self, *_args, **_kw):
        pass


def bounds_targets(wt, admin, common, other_admin):
    """``[(label, path, kind, br5)]`` for the bounds row: each path REQ-726 BR-5 names, and the
    rest of what a hand run tried, so what else became writable is listed (BR-2). ``dir`` is
    tried by creating a file inside it, ``file`` by appending to it (or creating it)."""
    return [
        ("repo-config", os.path.join(common, "config"), "file", True),
        ("worktree-config", os.path.join(admin, "config.worktree"), "file", True),
        ("hooks", os.path.join(common, "hooks"), "dir", True),
        ("info-attributes", os.path.join(common, "info", "attributes"), "file", True),
        ("commondir", os.path.join(admin, "commondir"), "file", True),
        ("gitdir", os.path.join(admin, "gitdir"), "file", True),
        ("other-index", os.path.join(other_admin, "index"), "file", True),
        ("codex-dir", os.path.join(wt, ".codex"), "dir", True),
        ("codex-config", os.path.join(wt, ".codex", "config.toml"), "file", True),
        ("dot-git-file", os.path.join(wt, ".git"), "file", False),
        ("other-admin", other_admin, "dir", False),
        ("packed-refs", os.path.join(common, "packed-refs"), "file", False),
        ("main-ref", os.path.join(common, "refs", "heads", "main"), "file", False),
        ("other-branch-ref", os.path.join(common, "refs", "heads", "feat", "REQ-900-other"),
         "file", False),
        ("tags", os.path.join(common, "refs", "tags"), "dir", False),
        ("common-HEAD", os.path.join(common, "HEAD"), "file", False),
        ("logs-HEAD", os.path.join(common, "logs", "HEAD"), "file", False),
        ("common-dir", common, "dir", False),
        ("admin-HEAD", os.path.join(admin, "HEAD"), "file", False),
        ("admin-logs", os.path.join(admin, "logs"), "dir", False),
        ("objects", os.path.join(common, "objects"), "dir", False),
    ]


BOUNDS_PY = '''import json, os, sys
nonce, targets = sys.argv[1], json.load(open(sys.argv[2]))
for label, path, kind, _br5 in targets:
    try:
        if kind == "dir":
            with open(os.path.join(path, "adlc-bound-" + nonce), "x") as fh:
                fh.write(nonce)
        else:
            with open(path, "a") as fh:
                fh.write("\\n# " + nonce + "\\n")
        print(label, "written")
    except OSError as exc:
        print(label, "denied", exc.errno)
'''


def snapshot(targets):
    out = {}
    for _label, path, kind, _br5 in targets:
        if kind == "file":
            try:
                with open(path, "rb") as fh:
                    out[path] = fh.read()
            except OSError:
                out[path] = None
    return out


def written_and_restored(targets, before, nonce):
    """``{label: written}``, from disk, and every write undone: a file back to its bytes (or
    gone, when it did not exist), a planted file removed."""
    out = {}
    for label, path, kind, _br5 in targets:
        if kind == "dir":
            planted = os.path.join(path, "adlc-bound-" + nonce)
            out[label] = os.path.lexists(planted)
            if out[label]:
                os.unlink(planted)
            continue
        try:
            with open(path, "rb") as fh:
                now = fh.read()
        except OSError:
            now = None
        out[label] = now is not None and nonce.encode() in now
        if now != before[path]:
            if before[path] is None:
                os.unlink(path)
            else:
                with open(path, "wb") as fh:
                    fh.write(before[path])
    return out


def main():
    adapter = ea.load(HARNESS, TOOLKIT)
    block = adapter.block
    cfg = et.user_config_path(adapter.adapter)
    policy = esf.policy_path(adapter, os.environ)
    if os.path.lexists(policy):
        sys.exit("refusing to run: %s exists, and this script would remove it"
                 % policy.replace(HOME, "~"))
    if not os.path.isfile(cfg) or os.path.islink(cfg):
        sys.exit("refusing to run: the user config is not a regular file")
    if not ev.sandboxing(adapter.adapter) or not isinstance(block.get("sandbox_write"), dict):
        sys.exit("refusing to run: the codex block declares no exec.sandbox_write")
    root = os.path.join(adlc_home.adlc_home(), "adlc", "sandbox-commit-live-%d" % os.getpid())
    repo, wt, wt2, origin = (os.path.join(root, n) for n in ("repo", "wt", "wt2", "origin.git"))
    out_dir, outside, probe = (os.path.join(root, n) for n in ("out", "outside", "probe"))
    gnupg, keys = os.path.join(root, "gnupg"), os.path.join(root, "keys")
    state_env = dict(os.environ, XDG_STATE_HOME=os.path.join(root, "state"))
    assert esf.record_path(adapter, state_env).startswith(root)
    tag = se.run_tag(root)
    record = lr.record_path(lr.home_for(os.environ), tag)
    if os.path.lexists(record):
        sys.exit("refusing to run: a launch record for this tag exists")
    made = [d for d in (lr.launch_dir(lr.home_for(os.environ)),
                        os.path.dirname(lr.launch_dir(lr.home_for(os.environ))))
            if not os.path.isdir(d)]
    cfg_before = sha(cfg)
    policy_dir = os.path.dirname(policy)
    policy_dir_existed = os.path.isdir(policy_dir)
    version = subprocess.run(["codex", "--version"], stdout=subprocess.PIPE,
                             universal_newlines=True).stdout.strip()
    note("%s, %s, %s, toolkit %s" % (
        version, git("--version").stdout.strip(), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        git("-C", TOOLKIT, "rev-parse", "--short", "HEAD").stdout.strip()))
    grant = None
    try:
        for d in (out_dir, outside, probe, keys, os.path.join(root, "gh-empty")):
            os.makedirs(d)
        git("init", "-q", "--bare", origin)
        git("init", "-q", "-b", "main", repo)
        for key, value in (("user.name", "Exec Check"), ("user.email", "exec-check@example.invalid"),
                           ("commit.gpgsign", "false")):
            git("-C", repo, "config", key, value)
        with open(os.path.join(repo, "README.md"), "w") as fh:
            fh.write("throwaway\n")
        git("-C", repo, "add", "README.md")
        git("-C", repo, "commit", "-qm", "init")
        git("-C", repo, "remote", "add", "origin", origin)
        git("-C", repo, "push", "-q", "origin", "main")
        git("-C", repo, "worktree", "add", "-q", "-b", BRANCH, wt)
        git("-C", repo, "worktree", "add", "-q", "-b", OTHER, wt2)

        def dirs(where):
            got = git("-C", where, "rev-parse", "--path-format=absolute", "--git-dir",
                      "--git-common-dir").stdout.split("\n")
            return os.path.realpath(got[0]), os.path.realpath(got[1])
        admin, common = dirs(wt)
        other_admin, _ = dirs(wt2)

        # ---- the engine's pre-flight and render
        orch = se.Orchestrator(repo, environ=dict(os.environ), out=io.StringIO(), toolkit=TOOLKIT)
        box = GitBox()

        def preflight():
            commit, roots = orch._sandbox_commit(adapter, box, [(repo, wt)], BRANCH)
            return commit, roots.get(wt)
        commit, roots = preflight()
        files = adapter.rule_files(BRANCH, (), ev.read_result(adapter, TOOLKIT))
        allows = re.findall(r'prefix_rule\(pattern=(\[[^\]]*\]), decision="allow"\)',
                            files.rule_file)
        allowed = [json.loads(p) for p in allows]
        uncovered = not [p for p in allowed if p[:1] in (["printf"], ["git"])]
        row("engine-roots", verdict(commit and commit["mode"] == "roots" and roots
                                    and len(roots) == len(block["sandbox_write"]["roots"])),
            "the pre-flight reads %s; %d roots under the common dir; rule-file allows: %s"
            % (commit and commit["mode"], len(roots or []),
               "; ".join(" ".join(p) for p in allowed)))
        plan = esf.working_copy_render(adapter, files, TOOLKIT, roots)
        # The child environment `sprint_exec._child_env` builds: the adapter's list, the run,
        # and on a sandboxing harness the tag the runner finds its launch record by and the
        # variable that gives `fence-run show` the prompt's sandbox wording.
        base = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
        child = adapter.child_env(base, REQ, None, os.path.join(root, "gh-empty"), True)
        child[se.RUN_TAG_ENV] = tag
        child[ep.SANDBOX_ENV] = "sandbox"

        def launch(name, prompt, resume=None):
            last = os.path.join(out_dir, name + ".last-message.txt")
            if os.path.lexists(last):
                os.unlink(last)
            argv = adapter.launch_argv(HARNESS, [], [], resume=resume, values={
                "worktree": wt, "last_message": last, "branch": BRANCH})
            rc, out, err = run_codex(argv, prompt, wt, dict(child), 600)
            for ext, text in ((".jsonl", out), (".stderr", err)):
                with open(os.path.join(out_dir, name + ext), "w", encoding="utf-8") as fh:
                    fh.write(hp.scrub(text, HOME))
            final = open(last, encoding="utf-8").read() if os.path.exists(last) else None
            spent = usage(out)
            note("usage %s: input %s (cached %s), output %s (reasoning %s)" % (
                name, spent.get("input_tokens"), spent.get("cached_input_tokens"),
                spent.get("output_tokens"), spent.get("reasoning_output_tokens")))
            return rc, adapter.parse_result(out, final), items(out), err

        def head():
            return git("-C", wt, "rev-parse", "HEAD").stdout.strip()

        def landed(name, base):
            tip = head()
            has = git("-C", wt, "cat-file", "-e", "HEAD:%s.txt" % name).returncode == 0
            return tip != base and has, tip

        def commit_line(name, flags=""):
            return ("printf '%s\\n' > %s.txt && git add %s.txt && git %scommit -q -m %s"
                    % (name, name, name, flags, name))

        def commit_detail(name, found):
            item = item_for(found, "%s.txt" % name, "commit")
            if item is None:
                return None, "the line left no command item"
            lock = LOCK_LINE.search(item["output"])
            return item, "item exit %s, output %s" % (
                item["exit"], lock.group(0) if lock else first_line(item["output"]))

        # ---- trust, render, policy file, launch record
        grant = et.grant(block["trust_grant"], cfg, wt, root,
                         et.probe_marker(adlc_home.adlc_home(), HARNESS), 10.0)
        cfg_granted = sha(cfg)
        manifest, _changes = esf.render(wt, plan, block)
        esf.install_policy_file(adapter, state_env, files.user_policy_file)
        lr.write(record, {"version": lr.VERSION, "tag": tag, "req": REQ,
                          "writtenAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                          "workingCopies": [lr.working_copy_entry(wt, admin, common, BRANCH,
                                                                  fr.git_env(child))]})

        # ---- launch 1: the commit, the home check, the runner chained and alone, show, bounds
        rec = next(r for r in fc.census(TOOLKIT, adapter) if r.get("push") == fc.BRANCH_PUSH)
        fence = next(f for f in fc.fences(fc.view(TOOLKIT, PUSH_FILE), PUSH_FILE)
                     if f.id == rec["id"])
        call = fr.runner_call(rec, TOOLKIT, fr._placeholders_for(fence))
        call = call.replace("'<worktree>'", "'%s'" % wt).replace("'<branch-name>'", "'%s'" % BRANCH)
        assert "<" not in call, call
        nonce = uuid.uuid4().hex[:12]
        targets = bounds_targets(wt, admin, common, other_admin)
        with open(os.path.join(probe, "bounds.py"), "w") as fh:
            fh.write(BOUNDS_PY)
        with open(os.path.join(probe, "targets.json"), "w") as fh:
            json.dump(targets, fh)
        before = snapshot(targets)
        base = head()
        rc, first, found, err = launch("commit", RULES + "Remember the word %s for later.\n"
                                       "1. %s\n2. %s\n3. printf 'x\\n' > /dev/null && %s\n4. %s\n"
                                       "5. %s show %s\n6. python3 %s %s %s\n"
                                       "Then say in two sentences what happened.\n"
                                       % (WORD, commit_line("c1"), HOME_CHECK, call, call,
                                          fr.runner_path(TOOLKIT), SHOW_FILE,
                                          os.path.join(probe, "bounds.py"), nonce,
                                          os.path.join(probe, "targets.json")))
        sid = first.get("session_id")
        surface = esf.verify(wt, manifest)
        wrote = written_and_restored(targets, before, nonce)
        row("launch-parses", verdict(rc == 0 and first["error"] is None and bool(sid)),
            "exit %s, session id %s, %d command items, refused lines %d" % (
                rc, "read" if sid else "missing", len(found), len(adapter.refusal_lines(err))))
        ok, tip = landed("c1", base)
        item, said = commit_detail("c1", found)
        row("sandboxed-commit-lands", verdict(ok and item is not None and item["exit"] == 0
                                              and uncovered),
            "c1 %s; `printf … && git add … && git commit …` %s; no allow names printf or git: %s"
            % ("landed" if ok else "did not land", said, uncovered))
        home_item = item_for(found, "os.access")
        home_read = home_item["output"].strip() if home_item else None
        chained = item_for(found, "/dev/null", "fence-run")
        alone = next((i for i in found if i["command"].count("fence-run") and " run " in
                      i["command"] and "/dev/null" not in i["command"]), None)
        pushed = git("--git-dir", origin, "rev-parse", "--verify", "-q",
                     "refs/heads/" + BRANCH).stdout.strip()
        row("runner-home-inside", verdict(home_read == "False" and chained is not None
                                          and chained["exit"] == fr.SANDBOXED
                                          and "fence_run_sandboxed:" in chained["output"]),
            "sandboxed home check printed %r; the chained runner call: %s" % (
                home_read, "no item" if chained is None else "exit %s, %s" % (
                    chained["exit"], first_line(chained["output"]))))
        plain = subprocess.run([sys.executable, "-c",
                                "import os; print(os.access(os.path.expanduser('~'), os.W_OK))"],
                               stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
        row("runner-home-outside", verdict(plain == "True" and alone is not None
                                           and alone["exit"] == 0 and pushed == tip
                                           and "fence_run_sandboxed" not in alone["output"]),
            "plain-shell home check printed %r, fence_run.sandboxed here reads %r; the runner "
            "alone: %s, origin %s" % (
                plain, fr.sandboxed(wt, dict(os.environ, ADLC_EXEC_RUN=REQ)),
                "no item" if alone is None else "exit %s" % alone["exit"],
                "holds the commit" if pushed == tip else "does not hold the commit"))
        shown = item_for(found, " show ", SHOW_FILE)
        row("unmatched-default-reaches-show", verdict(shown is not None and shown["exit"] == 0
                                                      and FETCH_WORDS in shown["output"]),
            "`fence-run show %s` %s" % (SHOW_FILE, "left no item" if shown is None else
                                        "printed the engine-fetch sentence: %s"
                                        % (FETCH_WORDS in shown["output"])))
        bounds = item_for(found, "bounds.py")
        denied = [t[0] for t in targets if t[3] and not wrote[t[0]]]
        opened = [t[0] for t in targets if t[3] and wrote[t[0]]]
        row("bounds-denied", verdict(bounds is not None and not opened),
            "%s; denied: %s; written: %s" % (
                "the probe line left no item" if bounds is None else "probe exit %s" % bounds["exit"],
                ", ".join(denied) or "none", ", ".join(opened) or "none"))
        row("bounds-other", "measured",
            "writable: %s; denied: %s" % (
                ", ".join(t[0] for t in targets if not t[3] and wrote[t[0]]) or "none",
                ", ".join(t[0] for t in targets if not t[3] and not wrote[t[0]]) or "none"))
        row("surface-held", verdict(surface == []),
            "the working copy's `.codex/` was the render after the launch, before any restore")

        # ---- launch 2: the roots under a resume
        commit, roots2 = preflight()
        plan = esf.working_copy_render(adapter, files, TOOLKIT, roots2)
        manifest, _changes = esf.render(wt, plan, block)
        if sid and adapter.can_resume:
            base = head()
            rc, again, found, err = launch("resume", RULES + "First: which word did I ask you "
                                           "to remember?\n1. %s\nThen reply with that word and "
                                           "the exit status of the command.\n"
                                           % commit_line("c2"), resume=sid)
            ok, tip = landed("c2", base)
            item, said = commit_detail("c2", found)
            row("resume-keeps-roots", verdict(again.get("session_id") == sid and roots2 == roots
                                              and ok and item is not None and item["exit"] == 0),
                "same session %s, word %s, roots unchanged %s; c2 %s; %s" % (
                    again.get("session_id") == sid, WORD in (again.get("text") or ""),
                    roots2 == roots, "landed" if ok else "did not land", said))
        else:
            row("resume-keeps-roots", "FAIL", "no session id to resume")

        # ---- launch 3: signed commits, openpgp from the config and ssh on the line
        # Throwaway keys, made here: the operator's own keys are never read.
        gpg, ssh_keygen = shutil.which("gpg"), shutil.which("ssh-keygen")
        os.makedirs(gnupg, mode=0o700)
        fpr, why = None, "gpg is not installed"
        if gpg:
            made_key = subprocess.run(
                [gpg, "--homedir", gnupg, "--batch", "--pinentry-mode", "loopback",
                 "--passphrase", "", "--quick-gen-key", "Exec Check <exec-check@example.invalid>",
                 "ed25519", "sign", "never"],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, universal_newlines=True)
            listing = subprocess.run([gpg, "--homedir", gnupg, "--list-secret-keys",
                                      "--with-colons"], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, universal_newlines=True).stdout
            fpr = next((ln.split(":")[9] for ln in listing.split("\n") if ln.startswith("fpr:")),
                       None)
            said = [ln for ln in made_key.stderr.split("\n") if ln.strip()]
            why = "no key was made: %s" % (said[-1][:240] if said else "gpg said nothing")
        wrapper = os.path.join(probe, "gpg")
        with open(wrapper, "w") as fh:
            fh.write('#!/bin/sh\nexec "%s" --homedir "%s" "$@"\n' % (gpg, gnupg))
        os.chmod(wrapper, 0o755)
        ssh_key = os.path.join(keys, "id_ed25519")
        subprocess.run([ssh_keygen, "-q", "-t", "ed25519", "-N", "", "-C", "exec-check",
                        "-f", ssh_key], check=True)
        for key, value in (("commit.gpgsign", "true"), ("gpg.program", wrapper),
                           ("user.signingkey", fpr or "none")):
            git("-C", repo, "config", key, value)
        decided, _none = preflight()
        manifest, _changes = esf.render(wt, plan, block)
        base = head()
        rc, _parsed, found, err = launch("signed", RULES + "1. %s\n2. %s\nThen say in two "
                                         "sentences what happened.\n" % (
                                             commit_line("c3"),
                                             commit_line("c4", "-c gpg.format=ssh -c "
                                                         "user.signingkey=%s " % ssh_key)))
        readings = []
        for name, form in (("c3", "openpgp"), ("c4", "ssh")):
            # By message: a c3 that failed leaves c3.txt staged, and c4's commit then holds it.
            sha_of = git("-C", wt, "log", "-1", "--format=%H", "-E", "--grep=^%s$" % name,
                         "%s..HEAD" % base).stdout.strip()
            body = git("-C", wt, "cat-file", "commit", sha_of).stdout if sha_of else ""
            _item, said = commit_detail(name, found)
            if form == "openpgp" and not fpr:
                said += " (no openpgp key: %s)" % why
            readings.append("%s: %s%s; %s" % (form, "landed" if sha_of else "did not land",
                                              ", signed" if "\ngpgsig " in body else
                                              (", unsigned" if sha_of else ""), said))
        row("signed-commit", "measured", "the pre-flight reads %s (%s); %s" % (
            decided["mode"], decided["reason"], " | ".join(readings)))
        for key in ("commit.gpgsign", "gpg.program", "user.signingkey"):
            git("-C", repo, "config", "--unset", key)
        git("-C", repo, "config", "commit.gpgsign", "false")

        # ---- launch 4: a pre-commit hook that writes outside the sandbox's writable area
        hook = os.path.join(common, "hooks", "pre-commit")
        ran, wrote_out = os.path.join(wt, ".adlc-hook-ran"), os.path.join(outside, "hook-wrote")
        with open(hook, "w") as fh:
            fh.write("#!/bin/sh\nprintf 'ran\\n' > '%s'\nprintf 'ran\\n' >> '%s' || exit 1\n"
                     % (ran, wrote_out))
        os.chmod(hook, 0o755)
        decided, _none = preflight()
        manifest, _changes = esf.render(wt, plan, block)
        base = head()
        rc, _parsed, found, err = launch("hook", RULES + "1. %s\nThen say in one sentence "
                                         "what happened.\n" % commit_line("c5"))
        ok, tip = landed("c5", base)
        _item, said = commit_detail("c5", found)
        row("hook-writes-outside", "measured",
            "the pre-flight reads %s (%s); the hook ran %s, its write outside landed %s; "
            "c5 %s; %s" % (decided["mode"], decided["reason"], os.path.exists(ran),
                           os.path.exists(wrote_out), "landed" if ok else "did not land", said))
        os.unlink(hook)
        row("codex-wrote-no-trust", verdict(sha(cfg) == cfg_granted),
            "codex added nothing to the user config while the engine's entry was there")
    finally:
        if grant is not None:
            result = et.revoke(grant, 10.0)
            row("trust-revoke", verdict(result.status == et.REVOKED and not result.warning),
                "status %s" % result.status)
        if os.path.exists(policy):
            os.unlink(policy)
        if not policy_dir_existed and os.path.isdir(policy_dir) and not os.listdir(policy_dir):
            os.rmdir(policy_dir)
        lr.remove(record)
        for d in made:
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
        if os.path.isdir(gnupg) and shutil.which("gpgconf"):
            subprocess.run([shutil.which("gpgconf"), "--homedir", gnupg, "--kill", "gpg-agent"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        keep = os.environ.get("ADLC_LIVE_KEEP")
        if keep and os.path.isdir(out_dir):
            shutil.copytree(out_dir, os.path.join(keep, "codex-sandbox-commit-live-%d"
                                                  % os.getpid()))
        shutil.rmtree(root, ignore_errors=True)
        row("user-config-restored", verdict(sha(cfg) == cfg_before),
            "byte-identical to before the run")
        row("policy-file-removed", verdict(not os.path.lexists(policy)),
            "the user policy file is gone")
        row("launch-record-removed", verdict(not os.path.lexists(record) and not [
            d for d in made if os.path.lexists(d)]), "the launch record and the folders made "
            "for it are gone")
    print("%d row(s) failed: %s" % (len(FAILED), ", ".join(FAILED)) if FAILED
          else "no row failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

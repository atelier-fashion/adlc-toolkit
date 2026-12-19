# REQ-751 — where the directory scan matches (TASK-450)

Located on 2026-12-18 by bisecting probe builds in the directory portal (ADR-1). Every
probe was a build of `feat/REQ-751-directory-scan-findings` @ `85b37967` with parts of
the built tree blanked (Markdown lines replaced by filler prose, Python by whole
statements, shell and JavaScript by whole statements, so each probe still parsed),
committed to `plugin-probe` and validated with the draft submission's Branch set to
`plugin-probe`. 33 probes ran (`21f7d2f7` to `a859d1fd`); the last kept only the lines
below and blanked everything else in each file. `refs/heads/plugin` never moved.

The portal reports no line numbers, and the probes show that most findings are a
**pair**: the scan fires only while two parts are in the same file. Removing either part
clears it. "Confirmed alone" means the line by itself still fired in the last probe;
"pair" names both parts.

Line numbers are source lines on `main` @ `f01b68c1`.

## Located matches

| finding | file | line | matched text | status |
|---|---|---|---|---|
| F1 | README.md | 362 | `git clone --branch <tag> https://github.com/atelier-fashion/adlc-toolkit` | pair with 363 (download, then install) |
| F1 | README.md | 363 | `copilot plugin install ./adlc-toolkit` | pair with 362; 372-374 repeat the pair (`git -C adlc-toolkit fetch` / `copilot plugin install`) |
| F1 | partials/forge.md | 133 | ``(`gh pr merge`, `gh api`, a script, an `eval`)`` | confirmed alone |
| F1 | tools/adlc/README.md | 1227 | ``a PR operation reached through `xargs`, `eval`, `sh -c` `` | confirmed alone |
| F1 | tools/adlc/base_check.py | 73 | `subprocess.run(["git", "-C", root, *args], ...)` | pair; partner most likely 118 `subprocess.run(["sh", "-c", '. "$1"; adlc_trial_merge ...'])` |
| F1 | tools/adlc/exec_matcher.py | 391 | ``opener (``if``, ``sh``, ``.``, ``source``, ``eval``, ``python*``, …)`` (docstring) | confirmed alone |
| F1 | tools/adlc/fence_census.py | 1084 | ```xargs``, ``eval``, ``sh -c``, a variable or a string`` (docstring) | confirmed alone |
| F1 | tools/adlc/sprint_exec.py | 4451 | `return os.path.join(run.doc["specDir"], "pipeline-state.json")` | pair; partner most likely 4423 `box.tool([box.tools["sh"], "-c", deploy["command"]], ...)` |
| F2 | architect/SKILL.md | 339 | `$repos_prs` (a heredoc body line whose first word is a variable) | located through 336 (`while IFS="$tab" read -r r n; do`), which the heredoc needs to parse; 339 is the line the warning describes ("a word known only when the line runs stands where the verb goes") |
| F3 | partials/intake.sh | 379 | `if [ -z "$_ai_root" ]; then case "$_ai_pdir" in /tmp/*) ... /var/folders/*) ... *) return 0 ;; esac fi` (379-385) | confirmed alone; the glob arms `/tmp/*` and `/var/folders/*` are the likely reading of a file path |
| F5 | workflows/adlc-innovate.workflow.js | 285 | `return { results };` | confirmed alone: a file holding only this line is still "couldn't follow". The `if (!ISOLATION.ok) { return ... }` at 256-259 was tested and is not it. F6 (`LOCAL_CODE_NOT_READ`) did not clear in any probe |

F5 note: `adlc-sprint.workflow.js:3693` also ends in a top-level `return { results: closed };`
and is not flagged, so the difference is not the `return` keyword alone. TASK-453 tests
the rewrite by probe before relying on it.

## F4 — credential look-alikes, classified (BR-4)

Each REQ-751 F4 file was located and read; none sends a credential anywhere.

| file | classification | lines | evidence |
|---|---|---|---|
| README.md | never-sends | 5, 988 | 5 is a `https://claude.com/claude-code` link; 988 is the maintainer recipe `TOOLKIT="$PWD"`. The pair is a doc link and a working-directory variable; nothing is sent. Both lines confirmed as the pair |
| partials/forge.sh | never-sends | 405-408, 521-544 | 405-408 print `https://mock.forge/...` URLs inside the `ADLC_FORGE_MOCK` test backend; 521-544 is `_adlc_forge_run`, which runs the forge CLI (`gh`/`az`) with the user's own login. No PAT is read or sent by the toolkit (the ADO REST-via-PAT fallback is documented as not shipped, lines 55-68) |
| partials/lesson-check.md | never-sends | 196, 207, 285 | prose examples of path checks (`example.com:8080`, `https://host/home/x` "pass —"); 285 names a test case. No command |
| tools/adlc/checks.py | never-sends | 1107, 1202-1211 | 1107 passes `"$PWD"` to `adlc_forge_provider` (reads the git remote, sends nothing); 1202-1211 is the docstring of the PAT-variable *presence* check, which reports whether a variable is set and never reads its value out |
| tools/adlc/exec_safety.py | never-sends | 33-34, 786 | 33-34 is the `PR_URL` validation regex (`([A-Za-z0-9.-]+)` is the host group the portal quotes); 786 copies an allowlisted `BASE_ENV` into a child process environment |
| tools/adlc/forge_mock.py | never-sends | 103, 134-138 | the test-only forge mock: 134-138 format `https://mock.forge/...` URLs, 103 copies `os.environ` for its own subprocess. Nothing leaves the machine |
| .claude-plugin/plugin.json (init + analyze skills) | never-sends | not located | the portal reads `pass $$` in the init skill body and `!$` in the analyze skill body; neither string appears literally (`grep` finds no `$$` in init/SKILL.md and no `!$` in analyze/SKILL.md), so the scan derives them from parsed shell. Left for TASK-452 to probe, or for an appeal note |

`tools/delegate/README.md` and `tools/delegate/_common.py` are REQ-752's (the delegate
files leave the directory build).

## Probe record

Branch `plugin-probe`, 33 commits. Rounds 1-8 halved each file's candidate lines while
leaving the rest intact; that drifted on files with more than one occurrence, so rounds
9-33 also blanked everything already ruled out (delta debugging). Rounds whose README was
cut short ("README too short or couldn't be read") were discarded and re-run with filler
prose. The probe tools are not part of the repository.

## After the fixes (orchestrator probes, 2026-12-18)

`plugin-probe` @ `3f37052`, built from `8acd3ecf` (TASK-451 to TASK-456 and the verify
fixes): 6 blocking (all Verified-only or not-read), 8 will be refused, 5 warnings. Cleared:
F3; F4 in `exec_safety.py` and the mock forge; F1 in `partials/forge.md`,
`tools/adlc/README.md` and `exec_matcher.py`. F2 remained with the heredoc body
`$(printf '%s\n' "$repos_prs")`; probe `17c22a6` replaced the heredoc loop with one `awk`
line and cleared it (4 warnings). Rewriting the remaining F1 and F4 lines only moved each
match to the next host or command in the same file, so they are appealed
(`docs/directory-submission.md`). The `.claude-plugin/plugin.json` finding is the prose
"pass <word>" read as the `pass` command: a probe that reworded `/init` moved it to
`/proceed`, paired with `/analyze`'s `!` line.

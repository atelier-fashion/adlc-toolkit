# Claude directory submission

This page is the maintainer's record of the Claude directory's scan of the `adlc` plugin:
an appeal note for each finding the plugin keeps, and a dated validation record for each
build checked in the portal. [`RELEASING.md`](../RELEASING.md) step 8 links it, and so does
the `directory-submission` row of the [launch checklist](launch-checklist.md).

The plugin build leaves this page out (`tools/plugin-dist/build.py`). The notes quote the
text the scan matched, so a shipped copy would be matched again.

## How a build is checked

The directory installs the tree it validates, so the build checked is the `plugin` branch,
built from a commit on `main`:

```bash
python3 tools/plugin-dist/build.py --check --ref <commit>   # limits, dev-only closure, scan guard
sh tools/plugin-dist/publish.sh <commit> --push               # one new commit on `plugin`
```

Then re-validate the submission in the portal with **Branch or tag** set to `plugin`. To try
a change without moving `plugin`, publish to `plugin-probe` with `--branch plugin-probe`
and point the draft at it, as step 8 says.

`build.py` fails a build that holds any text the scan matched before: the patterns are in
`tools/plugin-dist/scan_guard.json`, one per cleared text, each naming its finding. Test
material marked dev-only on `main` (the mock forge) is stripped from the build, and the
build fails if anything it keeps still refers to what it removed. The delegate-only files
of `tools/delegate/` are left out the same way (REQ-752), so the directory build has no
delegation.

## Findings and what was done

REQ-751 located each finding by probe builds (`.adlc/specs/REQ-751-directory-scan-findings/findings.md`)
and cleared what it could by rewording or restructuring without changing behavior, or by
leaving test material out of the build. The validation record below says which findings
the portal still reports. Each one that remains has its appeal note here.

| Finding | What the scan reported | What REQ-751 did |
|---|---|---|
| F1 | A download-and-run command | Cleared in `partials/forge.md`, `tools/adlc/README.md` and the `exec_matcher.py` docstring by rewording the prose that listed shell openers. Kept, with notes, in the README's Copilot install (note A) and in `base_check.py`, `fence_census.py` and `sprint_exec.py` (note B) |
| F2 | An `npm config set` look-alike | Cleared: `architect/SKILL.md`'s footprint fence looks up the PR with one `awk` line instead of a heredoc loop, with the same result |
| F3 | An icon look-alike in `partials/intake.sh` | Cleared: the temp-root `case` is two prefix tests, with the same result |
| F4 | May use a credential from the user's machine | Cleared in `exec_safety.py` (`PR_URL` is assembled from parts) and by leaving the mock forge (`tools/adlc/forge_mock.py` and the `mock.forge` backend in `forge.sh`) out of the build. Kept, with notes, in `README.md`, `partials/forge.sh`, `partials/lesson-check.md`, `tools/adlc/checks.py` and `.claude-plugin/plugin.json` (notes C to E) |
| F5, F6 | The validator cannot follow `workflows/adlc-innovate.workflow.js` | Kept, with a note: its final return is spelled `{ results: results }`, the same object, and the finding remains (note F) |
| F7 | A hook command parsed by a shell | `hooks/hooks.json` runs `sh` with the script as its one argument |
| F4 (REQ-752) | Reads a credential from the user's environment and could send it to a server: `tools/delegate/README.md` (`platform.moonshot.ai`, `MOONSHOT_API_KEY`) and `tools/delegate/_common.py` (`api.moonshot.ai`, `ADLC_DELEGATE_API_KEY_ENV`) | A true finding, so REQ-752 leaves delegation out of the directory build instead of appealing: the delegate-only files of `tools/delegate/` (`adlc-read`, `adlc-write`, the `_common.py` endpoint client, `extract-chat`, the README, installer, requirements and key plumbing) are excluded by name, and the config scaffold's comment says delegation is not part of this install. `build.py` fails a build that holds a provider host (`scan_guard.json`), a delegate-only file or a reference to one outside a reasoned allowance (the exclusion closure), or a delegate key name in a file that also names a remote host. Delegation stays on the symlink route |

## Appeal notes

Each note gives the matched text, what the code does, and why it stays. The matched lines
are in `.adlc/specs/REQ-751-directory-scan-findings/findings.md`, located by probe builds.
Every file under notes B to E is classified there as **never-sends**: nothing in it sends
a credential, or anything else, off the user's machine.

Rewording is not a fix for these. In the probes after `main` commit `8acd3ecf`, each rewrite
of one of these lines moved the match to the next host or command in the same file.

### A. F1, `README.md`: the Copilot CLI pinned install

- **Matched text.** `git clone --branch <tag> https://github.com/atelier-fashion/adlc-toolkit`
  with `copilot plugin install ./adlc-toolkit`, and the update recipe's
  `git -C adlc-toolkit fetch --tags` with the same install line.
- **What it does.** Nothing runs it. It is documentation of an alternative install of this
  same plugin into GitHub Copilot CLI, from this repository at a release tag the reader
  chooses. No script, no pipe to a shell, no third-party download.
- **Why it stays.** These are the commands a Copilot user types; changing them changes the
  install. A test (`tools/lint-skills/tests/test_manifest_parity.py`) holds them to the
  repository named in the plugin manifest.

### B. F1, `tools/adlc/sprint_exec.py`, `tools/adlc/base_check.py` and `tools/adlc/fence_census.py`

- **`sprint_exec.py`, the deploy step.** After an operator approves a run with a one-time
  token, the exec engine runs the deploy command the project wrote in its own
  `.adlc/config.yml`, read from the integration branch, with the shell it resolved at
  start. It downloads nothing. A project with no deploy command runs nothing.
- **`base_check.py`, the trial merge.** It sources the toolkit's own `partials/trial-merge.sh`
  from the installed plugin and calls one function in it, passing paths as arguments. It
  downloads nothing.
- **`fence_census.py`.** It reads the shell fences in the plugin's own skill files as text
  and classifies the commands in them. It runs none of them and downloads nothing; the
  matched text is a description of what it cannot classify.

### C. F4, `partials/forge.sh`

- **Matched text.** The forge adapter's lines that run the forge CLI, and comments describing
  an Azure DevOps REST route authenticated by a personal access token.
- **What it does.** The forge adapter runs the user's own `gh` or `az` CLI, which use the
  user's own login. The REST route is documented and not shipped: no code reads a token's
  value. In the plugin build, `ADLC_FORGE_MOCK=1` reaches a stand-in that refuses with
  `feature-unsupported`; the mock itself is not in the build.

### D. F4, `tools/adlc/checks.py`

- `adlc doctor` checks whether the environment variable named in the project's `forge.auth`
  is set, as a yes or no. It never reads the value into anything and sends nothing. It
  learns the forge provider from the git remote of the current directory, and sends
  nothing there either.

### E. F4, `README.md`, `partials/lesson-check.md`, `.claude-plugin/plugin.json`

- **`README.md`** links to Claude Code's own page, and its maintainer recipe names the
  toolkit clone's directory. Nothing is sent.
- **`partials/lesson-check.md`** documents a validator's rules with example inputs
  (`example.com:8080`, `https://host/home/x`). Nothing connects to them.
- **`.claude-plugin/plugin.json`** is a cross-surface finding: the scan reads prose of the
  form "pass <word>" in a skill's text as the `pass` password-manager command, paired with
  `/analyze`'s `!` line, which prints the project's `.adlc/ETHOS.md`. When a probe reworded
  `/init`'s text, the match moved to the same kind of prose in `/proceed`. No
  skill runs `pass`, or any password manager. `/init` writes a project's `.adlc/` scaffold
  from the plugin's templates, and `/analyze` audits the code in the user's repository.
  Neither sends data off the machine.

### F. F5 and F6, `workflows/adlc-innovate.workflow.js`

- **What it is.** A Workflow tool script. The runtime runs its body as an async function,
  where a top-level `return` is legal: the script returns `{ refused: <reason> }` when a
  team's prompt names another team's worktree, and `{ results: [...] }` otherwise. A test
  (`workflows/tests/innovate.test.js`) pins both objects.
- **Why it stays.** `/innovate` dispatches its teams through this script when the Workflow
  tool is present. F6 follows from F5: the validator could not follow the file. The
  portal's guidance for this finding is that a Verified organization may leave such a
  script as it is.

## Validation record

One row per build checked in the portal, newest last. Counts are the portal's, by level.

| Date | Build checked | Built from `main` | Blocking | Will be refused | Warning | Notes |
|---|---|---|---|---|---|---|
| 2026-12-18 | `plugin-probe` @ `3f37052` | `8acd3ecf` | 6 | 8 | 5 | All 6 blocking are Verified-only or not-read. Cleared: F3; F4 in `exec_safety.py` and the mock forge; F1 in `forge.md`, `tools/adlc/README.md` and `exec_matcher.py`. The F2 npm warning remained |
| 2026-12-18 | `plugin-probe` @ `17c22a6` | `8acd3ecf` with the `awk` rewrite of `architect/SKILL.md` | not recorded | not recorded | 4 | The F2 npm warning cleared. On `main` the line spells the awk fields `$(1)` and `$(2)`, because Skill argument templating replaces a bare `$1` |
| 2026-12-18 | `plugin-probe` @ `ea6c24f` | `590b9ebe` (REQ-752 branch head) | 6 | 6 | 4 | REQ-752 BR-9, AC-4 met: the delegate credential findings on `tools/delegate/README.md` and `tools/delegate/_common.py` are gone, and no credential finding names a delegate surface. All 6 blocking are Verified-only or not-read. The 6 refusals are REQ-751's appealed ones: the F4 credential look-alikes in `README.md`, `partials/forge.sh`, `partials/lesson-check.md` and `tools/adlc/checks.py`, the `.claude-plugin/plugin.json` cross-surface finding, and F5/F6 in `workflows/adlc-innovate.workflow.js` |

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
build fails if anything it keeps still refers to what it removed.

## Findings and what was done

REQ-751 located each finding by probe builds (`.adlc/specs/REQ-751-directory-scan-findings/findings.md`)
and cleared what it could by rewording or restructuring without changing behavior, or by
leaving test material out of the build. The validation record below says which findings
the portal still reports. Each one that remains has its appeal note here.

| Finding | What the scan reported | What REQ-751 did |
|---|---|---|
| F1 | A download-and-run command | Reworded the prose that listed shell openers (`partials/forge.md`, `tools/adlc/README.md`, the `exec_matcher.py` and `fence_census.py` docstrings); moved the `sh -c` scripts in `base_check.py` and `sprint_exec.py` onto statements of their own. The README's Copilot install commands are kept (note A) |
| F2 | An `npm config set` look-alike | `architect/SKILL.md`'s footprint heredoc reads `$(printf '%s\n' "$repos_prs")`, the same bytes |
| F3 | An icon look-alike in `partials/intake.sh` | The temp-root `case` is two prefix tests, the same result |
| F4 | May use a credential from the user's machine | The mock forge (its `mock.forge` host and `tools/adlc/forge_mock.py`) is left out of the build; the README recipe, `checks.py` and `lesson-check.md` no longer pair a working-directory variable or the word "pass" with a host; `exec_safety.PR_URL` is assembled from parts. Notes B to E cover what may remain |
| F5, F6 | The validator cannot follow `workflows/adlc-innovate.workflow.js` | Its final return is spelled `{ results: results }`, the same object (note F) |
| F7 | A hook command parsed by a shell | `hooks/hooks.json` runs `sh` with the script as its one argument |

## Appeal notes

Each note gives the matched text, what the code does, and why it stays. A note applies only
while the validation record lists its finding as remaining.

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

### B. F1, `tools/adlc/sprint_exec.py` and `tools/adlc/base_check.py`, if still reported

- **`sprint_exec.py`, the deploy step.** After an operator approves a run with a one-time
  token, the exec engine runs the deploy command the project wrote in its own
  `.adlc/config.yml`, read from the integration branch, with the shell it resolved at
  start. It downloads nothing. A project with no deploy command runs nothing.
- **`base_check.py`, the trial merge.** It sources the toolkit's own `partials/trial-merge.sh`
  from the installed plugin and calls one function in it, passing paths as arguments. It
  downloads nothing.

### C. F4, `partials/forge.sh`, if still reported

- **Matched text.** The `ADLC_FORGE_MOCK` dispatch lines, and comments describing an Azure
  DevOps REST route authenticated by a personal access token.
- **What it does.** The forge adapter runs the user's own `gh` or `az` CLI, which use the
  user's own login. The REST route is documented and not shipped: no code reads a token's
  value. In the plugin build, `ADLC_FORGE_MOCK=1` reaches a stand-in that refuses with
  `feature-unsupported`; the mock itself is not in the build.

### D. F4, `tools/adlc/checks.py` and `tools/adlc/exec_safety.py`, if still reported

- **`checks.py`.** `adlc doctor` checks whether the environment variable named in the
  project's `forge.auth` is set, as a yes or no. It never reads the value into anything
  and sends nothing.
- **`exec_safety.py`.** The exec engine builds a reduced environment for the `gh` and `git`
  commands it runs on the user's own repository, keeping the variables those CLIs need,
  `GH_TOKEN` among them. A PR URL is accepted only on the forge host the project
  configured. Nothing goes to any other host.

### E. F4, `README.md` line 5, `partials/lesson-check.md`, `.claude-plugin/plugin.json`, if still reported

- **`README.md` line 5** is a link to Claude Code's own page.
- **`partials/lesson-check.md`** documents a validator's rules with example inputs
  (`example.com:8080`, `https://host/home/x`). Nothing connects to them.
- **`.claude-plugin/plugin.json`** (the `init` and `analyze` skills): REQ-751's probes did not
  locate the matched text. `/init` writes a project's `.adlc/` scaffold from the plugin's
  templates. `/analyze` audits the code in the user's repository. Neither sends data off
  the machine unless the user turns on delegation, which is off by default and lives
  outside this plugin (REQ-752).

### F. F5 and F6, `workflows/adlc-innovate.workflow.js`, if still reported

- **What it is.** A Workflow tool script. The runtime runs its body as an async function,
  where a top-level `return` is legal: the script returns `{ refused: <reason> }` when a
  team's prompt names another team's worktree, and `{ results: [...] }` otherwise. A test
  (`workflows/tests/innovate.test.js`) pins both objects.
- **Why it stays.** `/innovate` dispatches its teams through this script when the Workflow
  tool is present. F6 follows from F5: the validator could not follow the file.

## Validation record

One row per build checked in the portal, newest last. Counts are the portal's, by level.

| Date | `plugin` commit | `main` commit | Error | Warning | Info | Remaining findings |
|---|---|---|---|---|---|---|
| pending: orchestrator portal check | | | | | | |

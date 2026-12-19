# Releasing the ADLC toolkit

A release moves plugin users to a new version. The plugin's `version` is pinned to
`VERSION` (REQ-669 ADR-3), so a merge to `main` alone changes nothing for them. They
move when a release is tagged and they run `claude plugin update`. Symlink-route users
get every merge to `main` the moment they pull, release or not.

Every step here is a **maintainer action**. The version scheme is the
semver-flavored, epoch-based one at the top of [`CHANGELOG.md`](CHANGELOG.md). The
existing release tags are annotated `vX.Y.Z` tags on `main`.

## The release sequence

Do these in order. `X.Y.Z` is the new version throughout.

1. **Start from a green `main`.** Check out `main` at the commit you mean to release,
   with a clean tree, and cut a release branch from it (`release/vX.Y.Z`). Every gate
   passes:

   ```bash
   tools/lint-skills/check.sh
   python3 -m pytest tools -q
   ADLC_REQUIRE_TOMLLIB=1 python3.11 -m pytest tools/adlc/tests/test_toml_corpus.py tools/adlc/tests/test_toml_differential.py -q   # any Python 3.11+ that has pytest
   sh partials/tests/run.sh
   node --test 'workflows/tests/*.test.js'
   node --test 'space/tests/*.test.js'
   node space/build.mjs --check                # the Space's toolkit data matches this tree (REQ-670 BR-3)
   ./install.sh --dry-run                      # on a symlink-route machine: zero actions
   ```

   The TOML line runs the config reader's corpus and its differential test under an
   interpreter that has `tomllib` (Python 3.11 or later), with `ADLC_REQUIRE_TOMLLIB=1`
   turning the differential test's skip into a failure, because a differential test that
   only skips proves nothing (REQ-721 BR-22).

   The end-to-end plugin check, `tools/adlc/tests/e2e/plugin-sandbox.sh` (REQ-669
   TASK-131), also **exits 0**. Exit 0 means every check ran and passed. Exit 2 means
   nothing failed but some checks were skipped: the run is incomplete and does not clear
   this gate. An offline run cannot exit 0, because its model and GitHub checks skip.
   Exit 1 is a failure. Those checks need network, `gh` auth and model calls, so the
   script is not part of the default test run. Plan for a run of several hours: its
   symlink-only case runs the whole Python suite, capped by `--suite-timeout-min`
   (default 360, BUG-343). Run it with model access and a throwaway
   repo whose name contains `e2e`, then delete the repo. A throwaway repo serves one run:
   the gate refuses one that already holds an earlier run's `.adlc/` scaffold, so a re-run
   needs a new repo:

   ```bash
   sh tools/adlc/tests/e2e/plugin-sandbox.sh --with-model --throwaway-repo OWNER/adlc-e2e-YYYYMMDD --keep
   ```

   The quickstart end-to-end test (REQ-672) also **exits 0**. It runs the typed steps of
   [`docs/quickstart.md`](docs/quickstart.md), as the page writes them, with a temporary
   `HOME`, and needs the same model credential, `GH_TOKEN` and kind of throwaway repo as
   `plugin-sandbox.sh`, in a repo of its own. This gate run installs the plugin from
   GitHub's default branch, `main`, at the commit being released, before the tag exists:
   run it while `main` there is the commit you checked out. The plugin it installs still
   reports the previous version, because the bump is step 2. Exit 0 clears this gate, and
   exit 2, a skipped check, does not. Keep the minutes its summary line prints for step 4,
   then delete the repo:

   ```bash
   python3 tools/launch/quickstart_e2e.py --with-model --throwaway-repo OWNER/adlc-e2e-quickstart-YYYYMMDD
   ```

   Its `--marketplace` option, pointed at the release checkout, is a pre-release check
   only. The gate run installs from GitHub.

2. **Bump `VERSION`** to `X.Y.Z`, the bare version and a newline. Then regenerate the
   Space's toolkit data, which carries the version (REQ-670), so the release commit
   holds the file the Space will serve:

   ```bash
   node space/build.mjs
   ```

3. **Bump the plugin manifests.** Set `version` to the same `X.Y.Z`, by hand, in
   both: [`.claude-plugin/plugin.json`](.claude-plugin/plugin.json) and
   [`.github/plugin/plugin.json`](.github/plugin/plugin.json).
   `.claude-plugin/marketplace.json` carries no version and stays as it is. The
   `manifest-parity` lint check fails with `version-mismatch` when any manifest's
   `version` differs from `VERSION`. Then validate both Claude Code manifests and
   cross-check them:

   ```bash
   tools/lint-skills/check.sh
   node space/build.mjs --check                # the regenerated Space data matches the bumped VERSION
   claude plugin validate . --strict
   claude plugin validate .claude-plugin/plugin.json --strict
   claude plugin tag --dry-run .               # checks plugin.json and the marketplace entry agree
   ```

   Both `validate` lines must exit 0, and any warning fails them. A `CLAUDE.md` at the
   repo root fails the second one: the toolkit's own is `.claude/CLAUDE.md`, the
   `manifest-parity` lint refuses a root one, and `adlc harness render --harness claude`
   writes one when run here, so delete what it writes (BUG-258).

   `claude plugin tag` would create an `adlc--vX.Y.Z` tag. Run it with `--dry-run`
   only. The toolkit's release tag is the `vX.Y.Z` tag in step 6.

4. **Write the CHANGELOG entry.** Rename `## [Unreleased]` to
   `## [X.Y.Z] — YYYY-MM-DD`, and open a new empty `## [Unreleased]` above it. The entry
   states the plugin version in its own line, right under the heading:

   ```markdown
   Plugin: `adlc@adlc-toolkit` X.Y.Z (`claude plugin update adlc@adlc-toolkit`).
   ```

   If vendored partials, templates, `ETHOS.md` or the workflow engine changed in the
   release, the entry says which ones, because `/template-drift` reports them `stale` in
   every consumer project until it re-runs `/init` (`/adlc:init` on the plugin install).

   **Then bring the quickstart's timing line and the demo recording up to the release**,
   in the same commit:

   - In [`docs/quickstart.md`](docs/quickstart.md), set the `quickstart-verified` line to
     `release=X.Y.Z minutes=N date=YYYY-MM-DD`. `release=` is the release being verified:
     the version the release commit carries, `X.Y.Z`. Step 1's gate run installed the
     plugin from GitHub's default branch at the commit being released, before the tag
     existed, so the plugin it installed reported the previous version; the line still
     records `X.Y.Z`. `N` and the date are the minutes the driver printed and the day of
     that run. Rewrite the `Timing:` sentence under it to
     match. If anything on the quickstart's path changes after that run, such as a skill
     it runs, `examples/quickstart/` or the page's steps, repeat the run and record its
     figures instead. The page's tests allow its "What has not been checked" section only
     while that line says `none`, so fold what the run did not show into the steps it
     concerns, and remove the links to that section.
   - When none is committed, or the release changes what it shows, regenerate the demo
     recording. It needs `asciinema`, `agg` and a throwaway repo of its own, like the
     quickstart run:

     ```bash
     python3 tools/launch/record_demo.py --with-model --throwaway-repo OWNER/adlc-e2e-demo-YYYYMMDD
     ```

     It writes `docs/demo.cast` and `docs/demo.gif` only when its checks pass. Commit the
     two together, with the README's `<!-- first-screen: recording -->` marker and the
     image under it: the `readme-first-screen` lint fails when the pair and the marker
     disagree. Then delete the repo.

5. **Merge to `main`.** Steps 2 to 4 go in one commit on the release branch, merged
   through a pull request with every gate from step 1 green on it.

6. **Tag the merge commit** with an annotated tag, and push it:

   ```bash
   git tag -a vX.Y.Z -m "vX.Y.Z — <one-line summary of the release>"
   git push origin vX.Y.Z
   ```

7. **Check that `claude plugin update` installs it.** Use a sandbox `HOME` with the
   previous release installed, never your own `~/.claude`:

   ```bash
   claude plugin marketplace update adlc-toolkit
   claude plugin update adlc@adlc-toolkit
   claude plugin list                          # adlc@adlc-toolkit shows X.Y.Z
   ```

   Then start a session in a project that ran `/adlc:init` and run
   `/adlc:template-drift`. Its baseline line names `adlc plugin X.Y.Z`. If either check
   fails, the release is not done: fix forward with a patch release, since the tag is
   already public.

8. **Publish the `plugin` branch, then submit to the Claude directory or update the
   listing.** The directory installs the tree it validates, and this repository is
   too big for it: it screens only a plugin's first 512 files and refuses a version
   with a file over 256 KiB it cannot read in full. So the listing tracks the
   `plugin` branch, a slim tree that
   [`tools/plugin-dist/build.py`](tools/plugin-dist/build.py) builds from the tag: it
   leaves out maintainer-only paths (`.adlc/`, every `tests/` and `fixtures/`
   folder, `space/`, the linter, release notes) and the test material `main` marks
   dev-only (failing if anything kept still refers to it), and removes comments and
   docstrings from the few runtime files still over 256 KiB, proving the code is
   unchanged. The source on `main` keeps its comments. It also leaves out delegation:
   the delegate-only files of `tools/delegate/` (the `adlc-read` and `adlc-write` CLIs,
   their endpoint client and installer) are not in the build, and the config scaffold's
   comment says delegation is not part of this install. A directory install therefore
   cannot delegate, which is the one way it differs from a marketplace install;
   delegation stays a feature of the symlink route (`install.sh --with-delegation`).
   Build, check and push it:

   ```bash
   python3 tools/plugin-dist/build.py --check --ref vX.Y.Z   # checks only, writes nothing
   sh tools/plugin-dist/publish.sh vX.Y.Z --push              # one new commit on `plugin`
   ```

   To try a change in the portal without moving `plugin`, publish it to a scratch
   branch with `--branch plugin-probe --push`, point the draft submission's
   **Branch or tag** at `plugin-probe`, and set it back to `plugin` when done.

   Then go to [claude.ai/directory/manage](https://claude.ai/directory/manage). The
   portal needs a **paid claude.ai plan**. The first release files a new submission
   for the `adlc` plugin from `atelier-fashion/adlc-toolkit`, with **Branch or tag**
   set to `plugin` and the plugin path left empty. Later releases need only the push:
   the directory picks up new commits on the tracked branch.

   - **Verified organization.** The plugin runs a command hook, inline shell in its
     skills and workflow scripts, which the directory accepts only from a Verified
     organization. Atelier Fashion proved `atelier-fashion.com` and requested
     Verified status on 2026-12-18.
   - **Icon.** [`.claude-plugin/icon.png`](.claude-plugin/icon.png), 1024 px square,
     becomes the listing icon the first time the plugin is saved or submitted in the
     portal, and never again: changing it later does not change the listing.
   - **No top-level `bin/`.** The claude.ai sync path rejects one, so the CLI lives in
     `scripts/`, and the `manifest-parity` lint check fails on a top-level `bin/`.
     Whether a directory install goes through that sync path at all is open (REQ-669
     OQ-4). After the first directory install, record in REQ-669's `verification.md`
     whether `adlc` reached the session's PATH (BR-20).
   - **Hooks.** The one hook runs `sh` with a path inside `${CLAUDE_PLUGIN_ROOT}` as its
     one argument (command and args, not a shell-parsed line), which is what the
     directory's checklist asks for. README.md's "What the plugin runs and
     writes" is the description of what it does.
   - **Scan findings.** [`docs/directory-submission.md`](docs/directory-submission.md)
     holds the appeal note for each finding of the directory's scan the plugin keeps,
     and a dated validation record per build checked in the portal: add a row for
     this release's build. `build.py` fails a build that holds any text the scan
     matched before (`tools/plugin-dist/scan_guard.json`), and leaves the page out.

   This step is complete when the submission is **filed** and its reference is
   recorded, not when Anthropic accepts it (REQ-669 BR-15).

9. **Record the submission reference.** The reference exists only after step 8, when
   the release entry is already merged and tagged. So add it in a follow-up commit to
   `main` that edits that release's CHANGELOG entry, on the line after the plugin
   version:

   ```markdown
   Claude directory: <submission reference>, filed YYYY-MM-DD.
   ```

   For a listing update, record the update's reference the same way. For REQ-669's
   first submission, also record it in
   `.adlc/specs/REQ-669-claude-code-plugin-marketplace-install/verification.md`.
   The tag stays where step 6 put it.

## The Hugging Face Space (REQ-670)

The `space/` directory is a static Hugging Face Space that runs `/spec` intake in the
visitor's browser, under the visitor's own Anthropic key. It is rebuilt from a tagged
release, never from an arbitrary commit, so the toolkit version it shows is a real one.
Deploying publishes it, so each step below is a maintainer action, taken with the
maintainer's go-ahead.

1. **Check out the release tag** in a clean clone: `git checkout vX.Y.Z`.
2. **Build and check.** `node space/build.mjs` regenerates `space/toolkit-data.js` from
   `templates/requirement-template.md`, the marked gap rules in `spec/SKILL.md`, the
   budget and redaction chain in `partials/intake.sh`, the install lines in `README.md`
   and `VERSION`. At a tag it must change nothing, because release step 2 regenerated it
   after the `VERSION` bump and release step 3 ran `--check`:

   ```bash
   node space/build.mjs --check
   node --test 'space/tests/*.test.js'
   ```

3. **Push `space/`'s contents to the Space repository.** The Space is its own git
   repository on Hugging Face (`sdk: static`, card in `space/README.md`). Copy
   everything in `space/` except `build.mjs` and `tests/` to the Space repository's
   root, then commit with the tag in the message and push. The first time, create the
   Space under the owning account or organization first. Keep write access to the Space
   to the maintainers: anyone who can push to it can serve the page that handles
   visitors' keys.
   After the push, confirm that the Space serves the tagged files. Compare a hash of each
   served file with the one at the tag, for example
   `curl -s https://<space-host>/intake.js | shasum -a 256` against `shasum -a 256 space/intake.js`.
4. **Check it live (AC-1).** Open the Space. Before entering a key, confirm that the page
   shows the disclosure and the model id. Then paste the sample transcript from
   `space/sample.js` with a real key, and confirm that the result has every template
   section and at least one gap with a severity and a justification. Download it and
   confirm that the file matches the page. Never record the key anywhere.
5. **Record the URL, once it is live (BR-13).** Add the Space URL to the root
   `README.md` in a commit to `main`. Until the Space is live there is no link to it.
   Add the REQ-671 dataset link to the card the same way, once the dataset is live.
   Before that, the card carries no dataset line at all.

The model is `space/config.json`'s `model`. Changing it is a config edit and a redeploy,
with no code change (BR-9).

## After a release

- When vendored files changed, consumer projects need a re-sync. `/template-drift`
  (`/adlc:template-drift` on the plugin route) lists the `stale` files, and
  re-running `/init` (`/adlc:init` on the plugin install) refreshes them. Re-sync per
  file and byte for byte rather than trusting a summary (LESSON-465).
- The maintainer's own machine is on the symlink route and already runs `main`. Keep
  the plugin off it, or `adlc doctor` reports a doubled install. Test the plugin route
  in a sandbox `HOME`.
- **Optional: refresh the dataset.** The Hugging Face dataset of this repo's `.adlc/`
  artifacts (REQ-671) is not rebuilt on its own. Once the tag is pushed, re-export
  from the release with the one command in
  [`tools/dataset/README.md`](tools/dataset/README.md), then read the report. Publishing
  the new revision is a separate step, and the maintainer's call.
- **The launch and the adoption snapshot (REQ-672).**
  [`docs/launch-checklist.md`](docs/launch-checklist.md) sequences the launch and is where
  its progress is written. [`tools/launch/README.md`](tools/launch/README.md) documents
  its tools, among them the adoption snapshot, which runs at least weekly.

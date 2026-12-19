---
id: REQ-751
title: "The Claude directory's scan refuses and warns on nothing in the plugin build that a Verified organization can fix in the toolkit's own text"
status: complete
deployable: true
created: 2026-12-18
updated: 2026-12-18
component: "adlc/plugin-dist"
domain: "adlc"
stack: ["markdown", "shell", "python", "json"]
concerns: ["security", "distribution"]
tags: ["claude-directory", "plugin-validation", "scanner-findings", "hooks"]
lane: "full"
lane_reason: "changes the SessionStart hook declaration (criterion 2) and touches far more than 3 source files across skills, partials and tools (criterion 5)"
lane_forced: false
---

## Description

The toolkit is being submitted to the Claude plugin directory. The submission tracks the `plugin` branch, which `tools/plugin-dist` builds from a release (#494). The directory's portal validated `plugin @ c8e25ae`, built from main `ab4c99b`, and returned 6 blocking findings, 11 that will be refused, and 8 warnings.

Five of the blocking findings apply only to organizations that aren't Verified: the command hook, inline shell in skills, workflow scripts, restricted file types, and the agent frontmatter key `tier`. Anthropic is reviewing the organization's Verified request, and this REQ assumes it is granted. The rest are findings a Verified submission still meets:

| # | Portal finding | Level | Where |
|---|---|---|---|
| F1 | Contains a download-and-run command | Warning | `README.md`, `partials/forge.md`, `tools/adlc/README.md`, `tools/adlc/base_check.py`, `tools/adlc/exec_matcher.py`, `tools/adlc/fence_census.py`, `tools/adlc/sprint_exec.py` |
| F2 | May change which code a package manager installs or runs: `npm config set` ("the scan after you submit refuses this") | Warning | `architect/SKILL.md`, line not named |
| F3 | Image or font file that the plugin's code could run (`UNREAD_ASSET_REFERENCED`) | Will be refused | `partials/intake.sh` is read as naming `.claude-plugin/icon.png` |
| F4 | May use a credential from the user's machine (`MCP_FORWARDS_CREDENTIAL_ENV`) | Will be refused | `README.md` (host `claude.com` + `PWD`), `partials/forge.sh` (host `mock.forge` + `PAT`), `partials/lesson-check.md` (host `example.com` + "pass —"), `tools/adlc/checks.py` (`PWD`), `tools/adlc/exec_safety.py` (a host regex + an env var named at run time), `tools/adlc/forge_mock.py` (host `mock.forge` + an aliased environment read), `.claude-plugin/plugin.json` (the `init` skill "reads … pass" and the `analyze` skill "can send data off the machine") |
| F5 | Scripts the validator couldn't follow | Will be refused | `workflows/adlc-innovate.workflow.js` |
| F6 | Plugin couldn't be read completely (`LOCAL_CODE_NOT_READ`) | Blocking for non-Verified organizations | tied to the part the validator couldn't read |
| F7 | Hook is written as one line of text, not command and args | Note | `hooks/hooks.json`, `SessionStart[0].hooks[0].command` |

Two more credential findings, on `tools/delegate/README.md` and `tools/delegate/_common.py`, are not text matches. The delegate really does send an API key to a third-party endpoint. REQ-752 owns them.

Most of F1 to F4 are matches on wording rather than behavior. The scanner pairs any host name in a file with any credential-looking word in the same file ("PWD", "pass —"), reads a shell `case` pattern as a file reference, and reads documentation, or code that detects download-and-run lines, as a download-and-run line itself. They still decide whether the submission is accepted. This REQ makes the toolkit's text stop matching, without changing what any skill or tool does, and adds a guard so the matches do not come back with the next release.

Background: REQ-669 shipped the plugin route and filed the first directory submission. Its BR-20 requires the submitted plugin to meet the directory's own acceptance rules, and this REQ carries that rule forward to the findings the portal now reports. The `directory-submission` row in `docs/launch-checklist.md` tracks the submission.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| Portal finding | id | string | F1–F7 above, plus any new finding a re-validation reports |
| Portal finding | disposition | enum | `cleared` (absent on re-validation) or `appealed` (kept on purpose, with appeal text) |
| Portal finding | matched text | string | the file and line the scanner matched. Recorded once found, because the portal names files and not always lines |
| Appeal note | text | markdown | one entry per `appealed` finding: what the scanner matched, what the code actually does, and why it stays |
| Validation record | fields | markdown | plugin-branch commit, main commit, date, counts by level, and the findings that remain |

## Business Rules

- [ ] BR-1: No file in the plugin build contains text the directory's scan reads as a download-and-run command (F1). Code that detects or documents such commands keeps detecting them: its tests pass unchanged, except where a test pinned the exact wording this REQ changes.
- [ ] BR-2: The text in `architect/SKILL.md` that the scan reads as `npm config set` (F2) is found and recorded by file and line, then changed so it no longer matches. Two rewordings have already failed: "When $REQ is set" and the single-repo `repo:` line.
- [ ] BR-3: The scan no longer reads `partials/intake.sh` as naming `.claude-plugin/icon.png` (F3). Intake's detection, segmentation, redaction and cleanup behave exactly as before, and `partials/tests` passes.
- [ ] BR-4: Each F4 finding is classified, and the classification recorded, before it is changed: either the file never sends a credential off the machine (the match is a test host, an example value, a regex or prose), or it does. A file that never sends one is changed, or kept out of the build, so that no file pairs a host with a credential word. A file that does send one may only be sending it to a host the user configured for work they asked for, such as their own forge. It keeps doing that, and the finding is cleared by keeping test-only hosts and mocks out of that file, or appealed under BR-8. A file found sending a credential anywhere else is a defect and stops this REQ until it is fixed.
- [ ] BR-5: Files that exist only for tests or development, such as a forge mock, are left out of the plugin build when nothing a user runs needs them, and the build check proves that nothing in the build refers to a file the build left out.
- [ ] BR-6: The reason the validator can't follow `workflows/adlc-innovate.workflow.js` (F5) is found and recorded. Either the script changes so the validator follows it and F6 clears with it, or both findings are appealed under BR-8 with that reason.
- [ ] BR-7: The SessionStart hook is declared as command and args (F7) only if the hook still starts on every platform the toolkit supports today (the platforms the README and `docs/quickstart.md` name, which the architecture records), with the same behavior: it records the plugin root, scaffolds a config with delegation off, and puts `scripts/adlc` on PATH. If it can't, the one-line form stays and the reason is recorded in the appeal notes.
- [ ] BR-8: Every finding kept on purpose has an appeal note in the maintainer's submission docs (`RELEASING.md` step 8, or a page it links). Each note says what the scanner matched and what the code does. A finding is never left without one.
- [ ] BR-9: The plugin build's check fails a build that contains text matching any pattern this REQ cleared. The guard is built from the matched text BR-1 to BR-4 record, so the next release can't bring a cleared finding back unnoticed. Its patterns run in linear time on long lines (informed by LESSON-908, BUG-295).
- [ ] BR-10: This REQ removes no skill, agent, partial or tool feature, and changes no behavior a user can observe. The release gates in `RELEASING.md` step 1 pass on the merged change.
- [ ] BR-11: After the change merges, the `plugin` branch is rebuilt and re-validated in the portal, and a validation record is written: commit, date, counts by level, and the findings that remain. The `directory-submission` row in `docs/launch-checklist.md` links to it.

## Acceptance Criteria

- [ ] A portal re-validation of a `plugin` branch built from the merged change shows none of F1, F2 or F3. F7 is absent, or kept with the reason BR-7 requires. Any F4, F5 or F6 finding that remains has an appeal note.
- [ ] The F4 findings on `README.md`, `partials/forge.sh`, `partials/lesson-check.md`, `tools/adlc/checks.py`, `tools/adlc/exec_safety.py`, `tools/adlc/forge_mock.py` and `.claude-plugin/plugin.json` are cleared, or each has an appeal note.
- [ ] The matched text for F1 to F5 is recorded by file and line, and each F4 file's classification under BR-4 is recorded. The guard in BR-9 has a test for each recorded pattern that fails on the old text and passes on the new, and it passes on the full cleaned build (its benign path).
- [ ] `tools/lint-skills/check.sh`, `pytest tools/plugin-dist`, the session-start tests, the workflow tests and the full Python suite pass.
- [ ] The SessionStart hook still writes `~/.claude/adlc/plugin-root`, scaffolds the delegation-off config, and puts `scripts/adlc` on PATH on a fresh plugin install.
- [ ] The validation record exists, and the launch checklist row links to it.

## External Dependencies

- The Claude directory portal (claude.ai/directory/manage) and its validator. It names files but not always lines, and its rules can change between validations.

## Assumptions

- The organization's Verified request is granted. Without it, the five Verified-only blocking findings stand, and so does the 500 KiB cap on non-image files, so the toolkit can't be listed whatever this REQ does.
- The scanner's matches are reproducible: the same text gives the same finding on re-validation. The portal re-scans the tracked branch about every 6 hours, and on demand with Re-validate.
- The Inline shell span notes (18) and the "Images and fonts passed without a code check" note are informational for a Verified organization and need no change.

## Open Questions

- [ ] For a Verified organization, is "Scripts the validator couldn't follow" still a refusal? The portal says a Verified organization "can also leave the scripts as they are, unless another finding refuses them", yet lists it as Will be refused. Asking directory support may settle this faster than experiments.
- [x] Which platforms must the SessionStart hook start on? Answered at architecture (ADR-5): `README.md` and `docs/quickstart.md` name only macOS and Linux with a POSIX shell, and nothing claims Windows. The hook moves to command and args.

## Sequencing

REQ-752 also changes the plugin build's exclusions and check, and the SessionStart hook's scaffold text. The two REQs touch the same files, so they run one after the other, not in parallel. This one goes first, because REQ-752's re-validation is recorded in this REQ's validation record.

## Out of Scope

- The Verified-only blocking findings, which clear when the organization is Verified.
- The delegate's credential findings on `tools/delegate/README.md` and `tools/delegate/_common.py`, and any cross-surface finding they cause: REQ-752.
- The portal's Content, Listing, Data handling and Compliance steps, and the final Submit. The maintainer answers and files these, tracked by the `directory-submission` row in `docs/launch-checklist.md`.
- Making the toolkit acceptable to an organization that isn't Verified.

## Retrieved Context

- REQ-658 (spec, score 8): Antigravity CLI adapter: `agy` as a harness, evidence first, then `harness/antigravity.yml` and the route the evidence supports
- REQ-656 (spec, score 8): Copilot CLI and Cursor harness adapters on the REQ-657 framework
- REQ-657 (spec, score 8): Harness adapter framework — shipping the `claude` adapter only
- REQ-655 (spec, score 7): Codex CLI harness adapter: `harness/codex.yml` and the Codex render targets
- REQ-659 (spec, score 7): /sprint exec engine — a shell orchestrator that runs one headless harness process per REQ, stops at the merge gate, and performs every one-way move itself after `/sprint approve`
- REQ-736 (spec, score 7): Copilot probe rows for the merge-fence deny and for reads of the toolkit, and a printed line whose skill reads stop prompting
- REQ-725 (spec, score 7): Probe run integrity: one harness version per result, proof of submission from the harness's own transcript, one baseline rule that REQ-662 BR-11 can pass, and no launch able to read another launch's records
- REQ-732 (spec, score 7): Copilot CLI adapter on probe evidence: prove submission from Copilot's JSON stdout, record the deny results, allow reads of the toolkit
- LESSON-900 (lesson, score 7): A runner fence loses a bound value silently: `name=` or `for name` in a string unbinds it, and `${NAME:-default}` loses its default
- REQ-662 (spec, score 6): Exec adapters for Copilot CLI, Codex, Gemini CLI and Cursor, accepted only on passing REQ-664 probes
- REQ-738 (spec, score 6): The exec engine reads each Codex launch's own version from its rollout and refuses a run whose session ran on a version other than the one its verdict checked
- REQ-726 (spec, score 6): On Codex an exec session's own work stays inside the sandbox and works there, the fence runner is the one way out, and every line the harness refused or contained is recorded and shown
- REQ-720 (spec, score 6): A blocked exec run is answered with a one-time token from the operator's dashboard, and a dispatch whose caller the kernel cannot name is refused
- LESSON-908 (lesson, score 6): A regex copied from sed or grep into Python or JavaScript keeps its text and loses its cost: time the copy at two line lengths, and bound every repeat that can start anywhere in a long run
- BUG-295 (bug, score 6): Three arms of the credential chains backtrack quadratically, or worse, on one long line: in Python and in the Space's JavaScript, not in macOS sed or grep

---
id: REQ-752
title: "The Claude directory build carries no code that sends a credential from the user's machine to a model endpoint; delegation stays on the symlink route"
status: complete
deployable: true
created: 2026-12-18
updated: 2026-12-18
component: "adlc/delegate"
domain: "adlc"
stack: ["python", "json"]
concerns: ["security", "privacy"]
tags: ["claude-directory", "credentials", "userConfig", "delegation"]
lane: "full"
lane_reason: "changes how secrets are handled in a distributed build (criterion 2: auth, security, secrets)"
lane_forced: false
---

## Description

The directory's portal refuses a plugin that "reads a credential (a token or API key) from the user's environment or files and could send it to a server." On the `plugin` branch it flags `tools/delegate/README.md`, which names `platform.moonshot.ai` and `MOONSHOT_API_KEY`, and `tools/delegate/_common.py`, which names `api.moonshot.ai` and `ADLC_DELEGATE_API_KEY_ENV`. Unlike the text matches REQ-751 handles, these findings describe what the code really does. When delegation is opted in, `adlc-read` and `adlc-write` read an API key from an environment variable and send file contents to a third-party, OpenAI-compatible endpoint. Skills reach them through the delegate gate, or through cross-family review, which calls `adlc-read`. Today that is `/spec`, `/analyze`, `/proceed` (Phase 5), `/wrapup` and the `/sprint` workflow. The other Python helpers in `tools/delegate/` don't reach a model endpoint: `arbiter.py` and `spec_attack.py` import no `subprocess`, and `innovate.py` runs local commands only.

The portal's suggested fix doesn't fit. It suggests a `userConfig` option marked `sensitive: true`, but Claude Code exports a sensitive option only to hook processes, as `CLAUDE_PLUGIN_OPTION_<KEY>`. Commands Claude runs through the Bash tool, which is how every delegate call starts, never see it.

The maintainer has decided that the directory build leaves delegation out. This matches the plugin route today: the plugin installs no delegation CLIs, the SessionStart hook scaffolds a config with delegation off, and every skill already has a fallback for when delegation is disabled or unavailable. Delegation stays a symlink-route feature, where `install.sh --with-delegation` sets it up and the adopter accepts the data-handling terms.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| Directory build | delegation | capability | absent: nothing in the build can send to a delegate endpoint |
| Delegate key names | names | list | `ADLC_DELEGATE_API_KEY_ENV` and the variable it names, `MOONSHOT_API_KEY`, `KIMI_API_KEY`, and the key-env name in the machine config |
| Delegation-independent helpers | files | list | what skills call whether or not delegation is on, such as the skill-flag and telemetry helpers that `partials/delegate-tools-path.sh` resolves |

## Business Rules

- [ ] BR-1: The directory build holds no code path that reads an API key or token from the user's environment, files or credential store and sends it, or file contents, to a model endpoint. Code that talks to the user's own forge (GitHub, Azure DevOps) to do the work the user asked for is not a delegate path, and REQ-751 covers it.
- [ ] BR-2: Every skill and workflow in the directory build behaves as it does today when the delegate gate reports delegation disabled or unavailable. It takes the existing fallback, raises no error, and adds no prompt. A delegated step that has no fallback today is found and given one, or noted as absent from the directory build in its skill text.
- [ ] BR-3: The helpers skills call whether or not delegation is on keep working in the directory build. These include skill-flag creation, telemetry emit and run-outcome recording. Their telemetry records report delegation as unavailable, not as a failure or a ghost skip.
- [ ] BR-4: No file in the directory build tells the user to set a delegate API key, including the comment in the machine config the SessionStart hook scaffolds, which today says to "provide an API key per the provider you choose", names a delegate provider's API host, or documents a delegate configuration. Where a user-facing document mentions delegation, the directory build says it is a feature of the symlink install and links to the repository for it.
- [ ] BR-5: Nothing changes on the symlink route and on main, which the self-hosted marketplace install reads. Delegation, its configuration precedence and its privacy defaults work as they do today there.
- [ ] BR-6: The plugin build's check fails a directory build that contains a delegate provider host (such as `api.moonshot.ai`), a file the delegate exclusion removed or a reference to one, or a delegate key name in a file that also names a remote host. A key name in a file with no host, such as the gate and redaction code that exists to recognize those names, does not fail it (amended at architecture, ADR-4: the portal's credential rule pairs a host with a credential in one file). Each guard has a test that fails when the excluded text is put back (informed by LESSON-949).
- [ ] BR-7: The SessionStart hook in the directory build still scaffolds a machine config with delegation off. That config can't turn on a path the build doesn't have: a user who sets `delegate.enabled: true` gets the existing unavailable fallback, and no key is read.
- [ ] BR-8: The directory install departs from REQ-669 BR-20 ("a directory install works as well as a marketplace install") in exactly one way: it has no delegation. A marketplace install whose user ran `install.sh --with-delegation` can delegate, and a directory install can't. This difference is stated in the README's install section and in `RELEASING.md` step 8, and nothing else differs between the two installs.
- [ ] BR-9: A portal re-validation of a `plugin` branch built from the merged change shows no credential finding on any delegate file, and no cross-surface credential finding that names a delegate surface.

## Acceptance Criteria

- [ ] A directory build from the merged change contains no `adlc-read`, `adlc-write` or delegate endpoint client, and BR-6's check proves it.
- [ ] Running every skill and workflow that reaches the delegate (today `/spec`, `/analyze`, `/proceed` Phase 5 with cross-family review, `/wrapup` and the `/sprint` workflow) from a fresh directory build with `delegate.enabled: true` in the config completes through their fallbacks. Nothing reads an API key, nothing contacts a delegate host, and telemetry records `unavailable`.
- [ ] The same runs on the symlink route with delegation enabled still delegate as before.
- [ ] Portal re-validation shows the credential findings on `tools/delegate/README.md` and `tools/delegate/_common.py` gone. The result is recorded in REQ-751's validation record.
- [ ] `RELEASING.md` step 8 and the README say the directory build ships without delegation and where delegation is available.
- [ ] The full release gates in `RELEASING.md` step 1 pass.

## External Dependencies

- None new. The directory portal is the same dependency REQ-751 uses.

## Assumptions

- Directory users accept a toolkit without delegation. Delegation is off by default today, so the default experience doesn't change.
- Skills reach every delegate step through the shared gate (`partials/delegate-gate.sh`) or a delegate CLI found on PATH, so removing the CLIs sends every caller down its existing unavailable branch (informed by LESSON-008).
- Claude Code exports sensitive `userConfig` values only to hook processes, never to Bash-tool commands (plugins reference, read 2026-12-18). If that changes, a later REQ can bring delegation to the directory build through `userConfig`.

## Open Questions

- None. Validation settled the earlier question of whether the arbiter and cross-family review reach a model by another route. Cross-family review reaches one only through `adlc-read`, and the arbiter reaches none.

## Sequencing

This REQ runs after REQ-751. Both change the plugin build's exclusions and check, and the SessionStart hook's files, so running them in parallel would conflict. REQ-751's validation record holds this REQ's re-validation.

## Out of Scope

- Bringing delegation to directory users through `userConfig`, an MCP server or the hook.
- Changing delegation on the symlink route.
- The text-match findings REQ-751 owns, including the forge adapter's credential findings.
- The portal's listing, data-handling and compliance answers. The maintainer gives these.

## Deferred

- Phase-5 Minor (deferred, spec-gap): `partials/delegate-gate.md` ships in the directory build and still describes delegate configuration (BR-4). ADR-4 kept it and left the call to the portal re-validation. That re-validation (plugin-probe @ ea6c24f, built from 590b9ebe) no longer reports the delegate credential findings, so no change is planned unless a later portal scan flags the file.

## Retrieved Context

- LESSON-916 (lesson, score 8): An exemption from credential redaction must be checked against what the repository holds, never against a grammar: a credential can always be shaped to fit the grammar
- LESSON-760 (lesson, score 8): A transcript parser must allow record types, not sniff for message shape: Claude Code's api-request-blob records looked like Human turns
- LESSON-969 (lesson, score 7): A recorder that redacts what it stores does not cover the prompts built from the same object: hand every leaf the recorder's stored form, through a ported reducer held equal by a parity test
- LESSON-949 (lesson, score 7): A value scrubbed from a fixture comes back through a test that pins it: grep the whole tree for it
- LESSON-746 (lesson, score 7): Claude Code session records carry the account email — a credential redaction chain is not enough for a committed transcript
- REQ-671 (spec, score 7): Public Hugging Face dataset of the toolkit's own ADLC artifacts, exported through a fail-closed scrub, with a companion blog post
- LESSON-008 (lesson, score 7): When a Claude skill delegates to a cheaper model and feeds the result back to itself, the output is untrusted data — sanitize citation tokens, wrap in delimiters, use mktemp, and emit one stderr line per invocation
- REQ-415 (spec, score 7): Kimi hotfix bundle: path-traversal regex, broader credential redaction, install.sh shell detection + launchctl, gitignore pipeline-state, Prerequisites blocks, stale tags
- REQ-658 (spec, score 6): Antigravity CLI adapter: `agy` as a harness, evidence first, then `harness/antigravity.yml` and the route the evidence supports
- REQ-656 (spec, score 6): Copilot CLI and Cursor harness adapters on the REQ-657 framework
- REQ-655 (spec, score 6): Codex CLI harness adapter: `harness/codex.yml` and the Codex render targets
- REQ-659 (spec, score 6): /sprint exec engine — a shell orchestrator that runs one headless harness process per REQ, stops at the merge gate, and performs every one-way move itself after `/sprint approve`
- REQ-736 (spec, score 6): Copilot probe rows for the merge-fence deny and for reads of the toolkit, and a printed line whose skill reads stop prompting
- REQ-725 (spec, score 6): Probe run integrity: one harness version per result, proof of submission from the harness's own transcript, one baseline rule that REQ-662 BR-11 can pass, and no launch able to read another launch's records
- REQ-732 (spec, score 6): Copilot CLI adapter on probe evidence: prove submission from Copilot's JSON stdout, record the deny results, allow reads of the toolkit

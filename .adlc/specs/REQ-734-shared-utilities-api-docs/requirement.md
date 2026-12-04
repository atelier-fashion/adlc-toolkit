---
id: REQ-734
title: "Document tokenApprox and retry in shared utilities"
status: approved
deployable: false
created: 2026-12-03
updated: 2026-12-03
component: "api/documentation"
domain: "shared utilities"
stack: ["markdown", "api"]
concerns: ["documentation", "developer-experience"]
tags: ["tokenApprox", "retry", "shared-utilities"]
lane: "lite"
lane_reason: "documentation only: one component, no schema, API contract, infrastructure, dependency or multi-repo change"
lane_forced: false
---

## Description

Document the `tokenApprox` and `retry` exports in `api/SHARED_UTILITIES.md` so
callers can understand what each utility does and choose it for the right
situation. The reference should remain concise and user-focused, with the export
names, their purpose, and practical guidance on when to use and not use each
utility.

## System Model

_No runtime entities or permissions are added by this documentation-only change._

## Business Rules

- [ ] BR-1: `api/SHARED_UTILITIES.md` must contain an entry for `tokenApprox` that identifies the export and explains its purpose.
- [ ] BR-2: `api/SHARED_UTILITIES.md` must contain an entry for `retry` that identifies the export and explains its purpose.
- [ ] BR-3: Each entry must state when to use the utility and include or clearly link to an example of appropriate usage.
- [ ] BR-4: The documentation must distinguish approximate token-counting behavior from exact counting if exact behavior is not guaranteed.
- [ ] BR-5: The documentation must not imply that every retryable failure is safe to retry; callers must be directed to retry only suitable operations and failure modes.
- [ ] BR-6: The entries must use stable export names and must not describe implementation details as public API behavior. (informed by LESSON-764)

## Acceptance Criteria

- [ ] `api/SHARED_UTILITIES.md` exists and is discoverable within the repository.
- [ ] Searching the document for `tokenApprox` returns its purpose and guidance on when to use it.
- [ ] Searching the document for `retry` returns its purpose and guidance on when to use it.
- [ ] The `tokenApprox` entry warns about approximation where applicable.
- [ ] The `retry` entry identifies relevant constraints or failure classes before recommending retry.
- [ ] The documentation introduces no unrequested executable code or configuration change.

## External Dependencies

- None

## Assumptions

- `api/SHARED_UTILITIES.md` is the intended shared-utilities reference and may be created if it does not already exist.
- Existing implementations of `tokenApprox` and `retry` determine their signatures and behavior; this REQ documents the public contract rather than changing it.

## Open Questions

- None

## Out of Scope

- Implementing or changing `tokenApprox`
- Implementing or changing `retry`
- Adding new shared utility exports
- Defining runtime configuration or infrastructure for these utilities

## Retrieved Context

- LESSON-764 (lesson, score 5): A parallel REQ landing turns "in flight" and "not shipped yet" into false statements, and a clean rebase will not tell you
- REQ-658 (spec, score 3): Antigravity CLI adapter: `agy` as a harness, evidence first, then `harness/antigravity.yml` and the route the evidence supports
- REQ-672 (spec, score 3): Newcomer path and launch: a README that leads with outcomes, a five-minute quickstart, a reproducible demo recording, a launch checklist, and adoption signals without install telemetry
- LESSON-899 (lesson, score 3): A model runs a fence where it reads it, not where a later step names it: put the precondition and the meaning of its failure line beside the fence
- LESSON-900 (lesson, score 3): A runner fence loses a bound value silently: `name=` or `for name` in a string unbinds it, and `${NAME:-default}` loses its default
- BUG-287 (bug, score 3): The first real `/sprint --exec` pipeline run ends before the gate four times, and reaches the merge with both PRs still drafts
- BUG-289 (bug, score 3): An exec session that stamps the harness before the state file exists can report `blocked` and lose the launch
- REQ-664 (spec, score 3): Harness capability probes: scripted, repeatable §6 experiments with a machine-readable result per harness
- LESSON-786 (lesson, score 3): A refusal whose precondition the tool can itself remove is a one-way door: check at validation that every refusal leaves a remedy the operator can still run
- REQ-663 (spec, score 3): Opt-in, reversible toolkit home migration: `install.sh --migrate-home <dir>` and `--migrate-home --back`
- BUG-224 (bug, score 3): The preamble-grammar paragraph names two rules Teton Code lifted in REQ-620
- REQ-655 (spec, score 3): Codex CLI harness adapter: `harness/codex.yml` and the Codex render targets
- REQ-656 (spec, score 3): Copilot CLI and Cursor harness adapters on the REQ-657 framework
- REQ-657 (spec, score 3): Harness adapter framework — shipping the `claude` adapter only
- REQ-665 (spec, score 3): Plugin manifests as an alternative install, kept in step by a manifest-parity lint

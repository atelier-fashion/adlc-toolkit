---
id: REQ-737
title: "Document createSnakeCaseConverter in shared utilities reference"
status: complete
deployable: false
created: 2026-12-05
updated: 2026-12-05
component: "API/utils"
domain: "developer-experience"
stack: ["javascript", "markdown"]
concerns: ["documentation"]
tags: ["snake-case-converter", "shared-utilities"]
lane: "lite"
lane_reason: "one component, documentation only: no schema, API, validator, code, test, config or dependency change"
lane_forced: false
---

## Description

Document the existing `createSnakeCaseConverter` utility in `api/SHARED_UTILITIES.md` so maintainers and callers can understand how to configure its field map and what the converter returns. The entry must reflect the behavior in `api/src/utils/snakeCaseConverter.js`, including how it handles undefined values and source fields that are not mapped. This follows the existing shared utility reference format for describing exports, behavior and usage (informed by REQ-735, BUG-042).

## System Model

Not applicable; this change documents an existing utility without changing its data model or runtime behavior.

## Business Rules

- [ ] BR-1: The documentation must describe both supported field-map entry shapes: `[snakeKey, camelKey]` and `[snakeKey, camelKey, transformFn]`.
- [ ] BR-2: The documentation must state that each mapped snake-case key is present in the output even when its source camel-case value is `undefined`.
- [ ] BR-3: The documentation must state that source object fields not named by a field-map entry are omitted from the output.
- [ ] BR-4: The documentation must describe the transform function as receiving the mapped source value and its return value being assigned to the corresponding snake-case key.

## Acceptance Criteria

- [ ] `api/SHARED_UTILITIES.md` has a `createSnakeCaseConverter` section that names the source path and named export, and describes the behavior in BR-1 through BR-4 (informed by REQ-735).
- [ ] The section includes a concise usage example that demonstrates both entry shapes and matches the current implementation.
- [ ] The documentation-only change contains no code, test, API, schema or validator changes.

## External Dependencies

- None

## Assumptions

- None

## Open Questions

- None

## Out of Scope

- Changing `api/src/utils/snakeCaseConverter.js` or any runtime behavior.
- Adding or changing tests, APIs, schemas or validators.
- Updating other utility documentation or synchronizing utilities across repositories.

## Retrieved Context

- REQ-735 (spec, score 8): Document tokenApprox and retry shared utility usage
- BUG-042 (bug, score 5): api/CLAUDE.md barrel-exclusion paragraph doesn't list worldOutfitData.js (also: knowledgeIngestService.js post-REQ-386)
- BUG-110 (bug, score 2): Style-briefs refresh cron targets run.app URL unreachable under prod ingress restriction
- LESSON-936 (lesson, score 1): Feature PRs must target dev before staging
- LESSON-351 (lesson, score 1): Lowering an effective cap below its slow-path trigger leaves an unenforced band
- LESSON-353 (lesson, score 1): Re-validate an inherited AC's premise against current code before implementing it
- LESSON-194 (lesson, score 1): Re-validate spec-cited CI/test escape hatches against current enforced policy
- REQ-395 (spec, score 1): Investigate root cause of Anthropic suggestedOutfit empty-items transient
- LESSON-185 (lesson, score 1): Jest ESM mocks do not transit through re-exports
- REQ-384 (spec, score 1): Test determinism hardening — eliminate timing/state races across iOS and API suites
- REQ-379 (spec, score 1): Add CI workflow that creates promote/<sha> snapshot PR on staging green
- LESSON-164 (lesson, score 1): Drift workflows that share auth with terraform-plan.yml MUST also share its env block
- LESSON-165 (lesson, score 1): workflow_dispatch inputs need env-var pattern + regex validation, never inline shell interpolation
- LESSON-166 (lesson, score 1): Pick the lowest-coordination alert destination — operational friction beats elegant design
- LESSON-REQ-369 (lesson, score 1): Standalone workflows trump path-filter trickery for byte-identical promotions

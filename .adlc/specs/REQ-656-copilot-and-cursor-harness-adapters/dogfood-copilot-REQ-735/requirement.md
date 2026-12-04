---
id: REQ-735
title: "Document tokenApprox and retry shared utility usage"
status: complete
deployable: false
created: 2026-12-03
updated: 2026-12-03
component: "API/utils"
domain: "developer-experience"
stack: ["javascript", "markdown"]
concerns: ["developer-experience", "reliability"]
tags: ["shared-utilities", "token-approximation", "retry", "documentation"]
lane: "lite"
lane_reason: "documentation-only update to one API reference file; no schema, API contract, infrastructure, dependency, or cross-repo change"
lane_forced: false
---

## Description

Extend `api/SHARED_UTILITIES.md` so developers can identify the existing `approxTokenCount` and retry utilities, understand what each exports, and choose the correct utility for a new API call path. The documentation must distinguish approximation from exact token counting and distinguish unconditional retry from the canonical transient-error retry policy.

## Business Rules

- [ ] BR-1: `api/SHARED_UTILITIES.md` MUST document `api/src/utils/tokenApprox.js` as a local approximation utility whose export is `approxTokenCount(text)`, with a default export of the same function.
- [ ] BR-2: The token-approximation documentation MUST state that `approxTokenCount` uses the existing length/4 heuristic and rounds up, and MUST NOT describe it as an exact SDK tokenizer or guarantee provider-compatible counts.
- [ ] BR-3: `api/SHARED_UTILITIES.md` MUST document `api/src/utils/retry.js` exports `isTransientError(err)` and `withRetry(fn, options)`, including the supported options `maxAttempts`, `baseDelayMs`, `retryableStatuses`, and `isRetryable`.
- [ ] BR-4: The retry documentation MUST explain that `isRetryable` is the sole classifier when supplied, while omitting it preserves the existing status/network-message default behavior.
- [ ] BR-5: The documentation MUST include guidance for choosing `isTransientError` plus `withRetry` for transient-gated operations and `isRetryable: () => true` only when a call site intentionally retains unconditional retry behavior (informed by LESSON-362).
- [ ] BR-6: The documentation MUST add examples or usage guidance sufficient for a developer to determine when to use `approxTokenCount` versus provider or SDK token-counting facilities.

## Acceptance Criteria

- [ ] AC-1: `api/SHARED_UTILITIES.md` contains an entry for `tokenApprox.js` that names the module path, named export, default export, behavior, and recommended use.
- [ ] AC-2: `api/SHARED_UTILITIES.md` contains an entry for `retry.js` that names both exported functions and the retry options that affect behavior.
- [ ] AC-3: The guidance distinguishes exact provider/SDK token counts from the existing approximate heuristic.
- [ ] AC-4: The guidance distinguishes transient-gated retry from unconditional retry and identifies the status/network compatibility default.
- [ ] AC-5: The documentation's examples and descriptions match the current implementations in `api/src/utils/tokenApprox.js` and `api/src/utils/retry.js`.

## External Dependencies

- None

## Assumptions

- `approxTokenCount` and `retry.js` already exist in the current API and are the utilities this REQ documents, not utilities to be newly implemented (informed by REQ-496).
- Documentation-only changes do not alter runtime behavior or API contracts.

## Open Questions

- None

## Out of Scope

- Changing `approxTokenCount` or `retry.js` implementations
- Adding new retry call sites or migrating existing retry loops
- Changing retry counts, backoff values, transient-error classification, or provider SDK behavior
- Adding provider-specific exact tokenizers

## Retrieved Context

- LESSON-362 (lesson, score 5): Retry loop is not transient-gated retry; audit each loop's actual condition before consolidation
- LESSON-200 (lesson, score 5): Verify-and-record when a spec baseline is stale against current code
- LESSON-201 (lesson, score 5): Keep coverage/spec baselines fresh when parallel work can move them
- BUG-042 (bug, score 5): Keep mirrored documentation and implementation/config surfaces in sync
- REQ-496 (spec, score 5): Consolidates transient-error classification and retry onto a single withRetry utility

---
id: REQ-731
title: "Reject Negative Pagination Limits"
status: cancelled
deployable: true
created: 2026-12-02
updated: 2026-12-10
component: "API/pagination"
domain: "pagination"
stack: ["javascript", "express"]
concerns: ["reliability", "validation", "testing"]
tags: ["parsePageParams", "negative-limit", "pagination", "query-validation"]
lane: "full"
lane_reason: "fixes API query validation for a shared pagination parser"
lane_forced: false
---

> **Cancelled 2026-12-10.** This is the copy of the lite REQ the Copilot dogfood run (REQ-656) wrote in `atelier-fashion`, kept as that run's record. It is not toolkit work, and the operator closed it here. Nothing in `atelier-fashion` is changed by this.

## Description

Prevent the shared API pagination parser from passing negative `limit` query values to route and repository code. `parsePageParams` in `api/src/utils/pagination.js` currently accepts `?limit=-5` as `-5`, despite its test naming that negative values should fall back to the default limit.

The corrected behavior keeps pagination query handling reliable across the follows, users, and publications routes that share `parsePageParams`.

## System Model

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| `pagination_params_parsed` | A route receives a paginated GET request | Parsed positive page limit and optional before cursor |
| `invalid_negative_limit_normalized` | The request supplies a negative numeric `limit` | Default page limit |

## Business Rules

- [ ] BR-1: `parsePageParams` must return `defaultLimit` for negative integer `limit` values.
- [ ] BR-2: Valid positive integer values must remain clamped by `maxLimit`.
- [ ] BR-3: Existing fallback behavior must remain unchanged for missing, empty, zero, and non-numeric `limit` values.
- [ ] BR-4: Custom `defaultLimit` and `maxLimit` options must continue to govern fallback and clamping.
- [ ] BR-5: The existing test named "falls back to defaultLimit for negative values" must assert `defaultLimit`, not `-5` (informed by LESSON-095).

## Acceptance Criteria

- [ ] `parsePageParams(mockReq({ limit: '-5' }))` returns `20` under default options.
- [ ] Negative limits also return a configured custom `defaultLimit`, for example `10`.
- [ ] Positive values above `maxLimit` remain clamped to `maxLimit`.
- [ ] Missing, empty, zero, and non-numeric limits continue to return `defaultLimit`.
- [ ] The pagination unit test suite passes.
- [ ] API coverage remains at or above the repository's 95% gate (informed by REQ-303).

## External Dependencies

- None

## Assumptions

- Negative decimal strings such as `"-5.7"` are invalid pagination limits and fall back to `defaultLimit`.
- The caller should receive a safe default limit rather than an HTTP 4xx error for this fix.
- The affected pagination surface is the shared API utility; route-specific pagination behavior is outside this requirement.

## Open Questions

- None

## Out of Scope

- Changing iOS pagination state machines or request construction
- Adding pagination support to routes that do not currently use `parsePageParams`
- Introducing API error responses for invalid query parameters
- Changing cursor semantics or the `paginateResults` limit-plus-one behavior

## Retrieved Context

- LESSON-323 (lesson, score 5): Validate Model IDs Against Live Provider
- REQ-446 (spec, score 5): Test Backfill Security and AI Services
- REQ-303 (spec, score 5): API Branch Coverage Restoration
- REQ-287 (spec, score 5): Service Repo Unit Test Backfill
- LESSON-326 (lesson, score 4): Incremental Xcodebuild Stale Binary Snapshot Regen
- LESSON-108 (lesson, score 4): Extract State-Gated Subviews for Snapshot Coverage
- REQ-304 (spec, score 4): IOS Snapshot State Extraction
- 2026-04-23-integration-only-coverage-not-enough (lesson, score 4): Integration-Only Coverage Is Not Enough
- LESSON-095 (lesson, score 4): Vacuous Snapshot Tests CI Enforced
- REQ-285 (spec, score 4): Snapshot Test Hygiene
- LESSON-423 (lesson, score 3): Global Single-Slot Lock Wedges Silently
- LESSON-410 (lesson, score 3): Cascade-Delete Reconcile on Cloud Delete Not Full Success
- REQ-529 (spec, score 3): Wardrobe Delete Outfit Cascade
- REQ-527 (spec, score 3): Test Backfill Security Boundaries and CI Gates
- REQ-528 (spec, score 3): Decompose Rating Service and Rate-Limit Engine

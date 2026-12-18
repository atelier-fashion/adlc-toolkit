---
id: REQ-xxx
title: "Feature Title"
status: draft
deployable: true
created: YYYY-MM-DD
updated: YYYY-MM-DD
component: ""       # narrow area, e.g., "API/auth", "iOS/SwiftUI", "adlc/spec"
domain: ""          # broad area, e.g., "auth", "payments", "ui"
stack: []           # tech layers touched, e.g., ["express", "firestore"]
concerns: []        # cross-cutting dimensions, e.g., ["security", "performance", "a11y"]
tags: []            # free-form keywords, e.g., ["password-reset", "tokens"]
# Lane fields (REQ-652). /spec Step 1.7 writes the first three; no default here,
# because a spec with no lane field runs the full lane. Quote every string value:
# an unquoted ": " inside lane_reason makes this frontmatter unparseable.
# lane: "full"                  # "lite" or "full" only
# lane_reason: "forced by --full"   # one line: why triage chose the lane, or the flag that forced it
# lane_forced: true             # true when --lite or --full chose the lane; false when triaged
# lane_escalated: 'YYYY-MM-DD — <trigger>: <detail>'   # set only by /proceed on escalation (single-quoted); lane is rewritten to "full" at the same time
---

## Description

What the feature does and why.

## System Model

_Define the structured data model for this feature. Remove sections that don't apply._

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| [EntityName] | [field] | [string/number/boolean/timestamp] | [required, unique, max length, etc.] |

### Events

| Event | Trigger | Payload |
|-------|---------|---------|
| [event_name] | [What causes it] | [Key data included] |

### Permissions

| Action | Roles Allowed |
|--------|---------------|
| [action_name] | [authenticated, owner, admin, etc.] |

## Business Rules

_Explicit, testable constraints governing this feature's behavior._

- [ ] BR-1: [Rule statement — e.g., "Only item owner can delete wardrobe items"]
- [ ] BR-2: [Rule statement]

## Acceptance Criteria

- [ ] Criterion 1
- [ ] Criterion 2

## External Dependencies

- None

## Assumptions

- None

## Open Questions

- [ ] Open question 1

## Out of Scope

- Items explicitly excluded

<!--
OPTIONAL — intake only (REQ-594). When /spec Step 1.4 drafts a REQ from an
unstructured source (a transcript, meeting notes, a ticket dump), it appends a
`## Provenance` section here recording what the spec was derived from and what the
source did not answer:

## Provenance

- Source: `<basename>` (kind: transcript | notes | ticket | prose)
- Intake date: YYYY-MM-DD

| Section | Severity | Gap | Disposition |
|---|---|---|---|
| System Model | blocking | Who is allowed to archive a project? | answered |
| Business Rules | assumption | Does archiving cascade to child items? | assumed |

OMIT this section entirely for a spec written without intake — do not emit an empty
heading or a placeholder. The section is additive, which is why existing specs stay
valid without migration.
-->

<!--
OPTIONAL — a bake-off brief (REQ-741). Add an `## Innovation Brief` section here only
for a spec that `/innovate` will build with competing teams. `/innovate` drafts it when
it is missing, and `/validate` checks it only when it is present. The format is fixed,
because code parses it: the fixed interface every entry must expose, the open axes where
entries may differ, the weighted criteria with a measure each, the optional benchmark
table, and two to four stances with unique slug names (`gate` is reserved):

## Innovation Brief

**Fixed interface:** `rank(items: list[Item]) -> list[Item]` in `pkg/ranker.py`

**Open axes:**
- the ranking algorithm
- the data structures behind it

| Criterion | Weight | Measure |
|---|---|---|
| correctness | 3 | test: AC-1 |
| speed | 2 | benchmark: rank-10k |
| clarity | 1 | review: one obvious place to change the scoring rule |

| Benchmark | Command | Direction |
|---|---|---|
| rank-10k | `python3 bench/rank.py` | lower-is-better |

| Stance | Directive |
|---|---|
| minimal | The smallest change that meets every criterion. |
| ideal | The best design if no constraint but the brief applied. |
| invert | Remove the need for the work, or attack the problem from the opposite end. |

OMIT this section entirely for a spec that will not run a bake-off — do not emit an
empty heading or a placeholder. The section is additive, which is why existing specs
stay valid without migration.
-->

<!--
OPTIONAL — appended by /spec Step 1.6. Lists every retrieved prior-art document as
`ID (corpus, score): title`. Omitted only when the skill has not run retrieval.

## Retrieved Context
-->

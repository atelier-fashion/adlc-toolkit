---
id: REQ-001
title: "Purge an archived workspace and everything in it"
status: draft
deployable: true
created: 2026-12-15
updated: 2026-12-15
component: "notely/workspaces"
domain: "notely"
stack: ["javascript", "express", "postgresql"]
concerns: ["data-retention"]
tags: ["workspace", "purge", "delete"]
lane: "full"
lane_reason: "a destructive API endpoint, a database migration and a scheduled job"
lane_forced: false
---

## Description

Workspaces can already be archived: an archived workspace is read-only and hidden
from the workspace list. Archived workspaces are never removed, so the database
keeps every note of every workspace a team has finished with, and customers have
asked for a way to remove their data for good. This REQ adds a purge: removing an
archived workspace and every notebook and note in it, permanently.

## System Model

### Entities

| Entity | Field | Type | Constraints |
|--------|-------|------|-------------|
| Workspace | archivedAt | timestamp | null unless archived |
| Workspace | purgeRequestedAt | timestamp | null unless a purge is pending |
| PurgeLog | workspaceId | uuid | the purged workspace's id |
| PurgeLog | purgedAt | timestamp | when the purge completed |
| PurgeLog | noteCount | integer | notes removed |

## Business Rules

- [ ] BR-1: Only an archived workspace can be purged. A purge request for a workspace that is not archived is refused with 409.
- [ ] BR-2: `DELETE /workspaces/:id/purge` requests the purge. It sets `purgeRequestedAt` and returns 202.
- [ ] BR-3: A purge removes the workspace, every notebook in it and every note in those notebooks. It runs as one database transaction: either everything is removed or nothing is.
- [ ] BR-4: The purge runs 7 days after it is requested, from the nightly job. Until then, `POST /workspaces/:id/purge/cancel` cancels it by clearing `purgeRequestedAt`.
- [ ] BR-5: Each completed purge writes one `PurgeLog` row. The log keeps no note content.

## Acceptance Criteria

- [ ] Requesting a purge of an archived workspace returns 202 and sets `purgeRequestedAt`.
- [ ] Requesting a purge of a workspace that is not archived returns 409 and changes nothing.
- [ ] The nightly job removes a workspace whose `purgeRequestedAt` is 7 or more days old, with its notebooks and notes, and writes one `PurgeLog` row.
- [ ] A cancelled purge does not run.
- [ ] A purge that fails part-way leaves the workspace, notebooks and notes as they were.

## External Dependencies

- None.

## Assumptions

- The nightly job runner already exists and can run one more task.

## Open Questions

## Out of Scope

- Purging a single notebook or note.
- Exporting a workspace before purging it.

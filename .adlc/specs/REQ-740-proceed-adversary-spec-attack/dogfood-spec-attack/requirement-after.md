---
id: REQ-001
title: "Purge an archived workspace and everything in it"
status: approved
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
| Workspace | purgeRequestedBy | uuid | the owner who requested the pending purge; null with `purgeRequestedAt` |
| PurgeLog | workspaceId | uuid | the purged workspace's id |
| PurgeLog | purgedAt | timestamp | when the purge completed |
| PurgeLog | noteCount | integer | notes removed |
| PurgeLog | requestedBy | uuid | the owner who requested the purge |
| PurgeLog | requestedAt | timestamp | when the purge was requested |

## Business Rules

- [ ] BR-1: Only an archived workspace can be purged. After BR-6's role check passes, a purge request for a workspace that is not archived is refused with 409.
- [ ] BR-2: `DELETE /workspaces/:id/purge` requests the purge. It sets `purgeRequestedAt` and `purgeRequestedBy` and returns 202. A request while a purge is already pending is refused with 409 and changes nothing, so a repeat request cannot postpone the purge.
- [ ] BR-3: A purge removes the workspace, every notebook in it, every note in those notebooks, every membership of the workspace, and every other row that references the workspace, a notebook or a note. It runs as one database transaction: either everything is removed or nothing is.
- [ ] BR-4: The purge runs 7 days after it is requested, from the nightly job. Inside the purge transaction, the job locks the workspace row and purges only if `purgeRequestedAt` is still set and 7 or more days old and `archivedAt` is still set; otherwise it skips the workspace. Until then, `POST /workspaces/:id/purge/cancel` cancels it by clearing `purgeRequestedAt` and `purgeRequestedBy`, under the same row lock, and returns 204; with no purge pending it returns 409. Unarchiving a workspace clears a pending purge the same way.
- [ ] BR-5: Each completed purge writes one `PurgeLog` row, including who requested it and when. The log keeps no note content.
- [ ] BR-6: Only an `owner` of the workspace (`roleIn`) may request or cancel its purge. For any other caller, including one with no role in the workspace and a workspace id that does not exist, both endpoints return 404 and change nothing. This check runs before BR-1's and BR-2's.

## Acceptance Criteria

- [ ] Requesting a purge of an archived workspace returns 202 and sets `purgeRequestedAt`.
- [ ] Requesting a purge of a workspace that is not archived returns 409 and changes nothing.
- [ ] The nightly job removes a workspace whose `purgeRequestedAt` is 7 or more days old, with its notebooks and notes, and writes one `PurgeLog` row.
- [ ] A cancelled purge does not run.
- [ ] A purge that fails part-way leaves the workspace, notebooks and notes as they were.
- [ ] An editor, a viewer and a user with no role each get 404 from both endpoints, and nothing changes; an owner gets 202 and 204.
- [ ] A cancel that commits while the nightly job is waiting on the workspace row lock prevents the purge.
- [ ] A workspace unarchived after a purge request is not purged.
- [ ] A second purge request while one is pending returns 409 and leaves `purgeRequestedAt` unchanged.
- [ ] The `PurgeLog` row names the owner who requested the purge.

## External Dependencies

- None.

## Assumptions

- The nightly job runner already exists and can run one more task.

## Open Questions

## Out of Scope

- Purging a single notebook or note.
- Exporting a workspace before purging it.
- Database backups, replicas and point-in-time recovery. The purge removes live data only; backups age out on their own retention schedule, which this REQ does not change.
- Alerting on a purge that keeps failing; the nightly job runner's monitoring covers job failures (adversary A9, deferred).

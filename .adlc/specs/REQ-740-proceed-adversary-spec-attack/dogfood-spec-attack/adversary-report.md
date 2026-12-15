# Adversary report

- Target: `.adlc/specs/REQ-001-workspace-purge/requirement.md`
- Lens: spec
- Verdict: found problems
- Findings: 1 critical, 4 major, 5 minor

## Coverage

Lenses run: omissions, untestable rules, contradictory rules, unstated assumptions, scope holes

Lenses skipped:

None.

Rules:

- BR-1: attacked
- BR-2: attacked
- BR-3: attacked
- BR-4: attacked
- BR-5: attacked
- AC-1: attacked
- AC-2: attacked
- AC-3: attacked
- AC-4: attacked
- AC-5: attacked

## Findings

### A1 critical BR-2 (high confidence)

- Break scenario: No rule says who may request or cancel a purge. Notely users hold owner, editor or viewer roles in a workspace project-overview.md , and roleIn userId, workspaceId exists for exactly this check, but n
- Refutation attempt (survived): Searched the BRs, ACs, Assumptions and Out of Scope for a role, permission or owner rule on either endpoint and found none. The convention that every service function takes the acting user only passes
- Disposition: fixed
- Note: BR-6 gains who may request and cancel a purge: workspace owners only anyone else gets 404

### A2 major BR-3 (high confidence)

- Break scenario: BR-3 lists exactly what a purge removes: the workspace, its notebooks and their notes. Users belong to workspaces with a role project-overview.md , so a membership row points at each workspace, and th
- Refutation attempt (survived): Considered that an implementer would cascade the deletes anyway. BR-3 reads as a complete list and leaves memberships out, AC-3 checks only notebooks and notes, and Out of Scope excludes only single n
- Disposition: fixed
- Note: BR-3 names memberships and every other row that references the workspace

### A3 major BR-4 (medium confidence)

- Break scenario: Cancel races the nightly job. The job picks a workspace whose purgeRequestedAt is 7 or more days old and starts its transaction. Meanwhile POST /workspaces/:id/purge/cancel clears purgeRequestedAt and
- Refutation attempt (survived): BR-3 s single transaction makes the delete atomic, but atomicity does not stop a delete that was decided before the cancel committed. That needs the job to re-check purgeRequestedAt or lock the row, a
- Disposition: fixed
- Note: BR-4 has the job lock the workspace row and re-check purgeRequestedAt before deleting

### A4 major BR-4 (medium confidence)

- Break scenario: BR-1 checks that the workspace is archived only when the purge is requested. BR-4 has the job purge any workspace with an old enough purgeRequestedAt and never re-checks archivedAt. Suppose a workspac
- Refutation attempt (survived): If archiving cannot be undone, this case cannot happen. But the spec never says archiving is permanent: the Description says only that workspaces can already be archived , and Assumptions doesn t ment
- Disposition: fixed
- Note: BR-4 re-checks archivedAt at run time, and unarchiving clears purgeRequestedAt

### A5 major BR-5 (medium confidence)

- Break scenario: The spec never records who requested a permanent deletion. purgeRequestedAt is only a timestamp, and PurgeLog keeps only workspaceId, purgedAt and noteCount. After the job runs, the workspace row is g
- Refutation attempt (survived): Checked the Entities table and BR-2, BR-4 and BR-5 for a requester or canceller field, and found none. The convention passes the acting user into service functions but does not store them. No note con
- Disposition: fixed
- Note: PurgeLog and the workspace record who requested the purge

### A6 minor BR-2 (high confidence)

- Break scenario: No rule covers a purge request for a workspace that already has one pending. A second DELETE on day 6 either resets purgeRequestedAt, pushing the purge back to day 13 so repeated requests can delay it
- Refutation attempt (survived): Read BR-2 s sets purgeRequestedAt as maybe implying an overwrite. That is still a choice the spec doesn t make explicitly overwrite, keep, or 409 , and no AC covers a repeat request, so the behaviour
- Disposition: fixed
- Note: BR-2: a repeat request while one is pending returns 409 and changes nothing

### A7 minor BR-4 (high confidence)

- Break scenario: The cancel endpoint has no success status and no error rules. Nothing says what POST /workspaces/:id/purge/cancel returns on success, or when no purge is pending, the workspace is unknown, or the purg
- Refutation attempt (survived): Looked for a conventions rule that would settle it. conventions.md fixes status codes only for DELETE 204 and for resources the caller cannot see 404 . It says nothing about a POST action or a no-op c
- Disposition: fixed
- Note: BR-4: cancel returns 204, 409 when no purge is pending, 404 when the workspace is gone

### A8 minor BR-1 (medium confidence)

- Break scenario: Read literally, BR-1 refuses any workspace that is not archived with 409, and a workspace id that does not exist is not archived either. So DELETE /workspaces/ unknown-id /purge returns 409 under BR-1
- Refutation attempt (survived): An implementer might apply the 404 convention first anyway. Nothing in the spec says so, though, and AC-2 is written only for an existing workspace that isn t archived, so a 409 for an unknown id pass
- Disposition: fixed
- Note: BR-6 orders the checks: role first 404 , then archived 409

### A9 minor AC-5 (medium confidence)

- Break scenario: AC-5 requires a failed purge to leave data untouched, but nothing covers what happens next. PurgeLog is written only for completed purges, and no rule calls for retrying, alerting or recording a failu
- Refutation attempt (survived): purgeRequestedAt survives the rollback, so the job does implicitly retry each night. That gives a retry, but not visibility: no BR or AC requires the failure to be logged or reported, or limits how ma
- Disposition: deferred
- Note: Failure alerting for the nightly job belongs to the job runner s own monitoring REQ

### A10 minor Out of Scope (medium confidence)

- Break scenario: The Description promises customers a way to remove their data for good , and the REQ carries the data-retention concern. But BR-3 deletes only live rows, and nothing mentions database backups, replica
- Refutation attempt (survived): Considered that backups could legitimately be out of scope for an API REQ. Out of Scope lists only purging a single notebook or note and exporting before a purge, and it does not exclude backups. The
- Disposition: fixed
- Note: Out of Scope names backups and states the purge removes live data only

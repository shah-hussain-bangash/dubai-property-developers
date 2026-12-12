# M1t: reviewed local operator reauthentication and recovery

11 December 2026. Extends [durable operator sessions](OPERATOR-DURABLE-SESSIONS.md).
This is a local transaction service with server-configured reviews. It adds no HTTP login,
replacement or recovery endpoint and is not selected by application startup. Identity/MFA
assertions and approval setup remain synthetic; no external proof verifier is enabled.

## Separate review and fresh proof

`ReviewedOperatorReplacement` pins a unique replacement review, the canonical access review,
the exact predecessor session UUID, a separate reviewer UUID, the mode and a window of at
most ten minutes. It must fit inside the access review's window. The reviewer cannot be the
subject operator. The immutable review represents trusted local approval configuration;
it is not a browser request or a real reviewer-MFA verification result.

The subject must supply the existing trusted operator assertion with an MFA timestamp newer
than the predecessor's and no earlier than this replacement review. The existing five-minute
MFA and current access-review checks still apply. Both organizations and the subject account
must remain active/approved. The separate reviewer must currently be an active, approved
account in the reviewed platform organization. No email match, request role or old cookie can
construct that proof. The transaction uses the existing ordered organization/account locks.

Reauthentication requires the matching old credential and a session that is still active.
Recovery accepts no old credential and requires the predecessor to be expired or revoked.
Unknown or mismatched predecessors, changed access reviews, stale/future proof, revoked
reauthentication sessions and active recovery sessions fail without replacement.

## Atomic one-use replacement and audit

Migration `0016_operator_replacements` adds an empty receipt table and a scope-qualified
parent-session unique constraint. Receipt review IDs are primary keys; predecessor and
successor IDs are independently unique. Composite foreign keys bind both sessions to the
same organization. Constraints reject equal predecessor/successor IDs, invalid mode and
invalid review fingerprints. No existing session or account is rewritten by this migration.

In one bounded transaction, the service creates a new opaque session, revokes the predecessor
if needed, inserts the single-use receipt and appends issue/revoke and replacement audits.
An already revoked timestamp/audit is preserved. The raw replacement token is returned only
after commit and is excluded from its result's representation. Audit/receipt records contain
review, reviewer and session references, never raw credentials or token digests.

Concurrent calls produce one successor and one receipt. Replaying a consumed ticket or using
a different recovery ticket against its consumed predecessor is denied. A lost replacement
response cannot retrieve or regenerate the committed credential by replay; an independently
reviewed recovery of the recorded successor is a separate control. Receipt or audit failures
roll back the predecessor change, new session and receipt together. Other independent sessions
are retained. This is not account-wide revocation. Existing trusted fixture `issue()` remains
available for bootstrap; no public route exposes it or automatically replaces sessions.

## Verification and reproduction

```powershell
python -m pytest tests/unit/test_operator_recovery.py tests/unit/test_operator_session_review.py tests/unit/test_browser_migration_review.py -q
```

The new policy tests cover canonical review inputs, bounded windows, immutable fingerprints,
self/ambiguous review rejection and pre-storage denial of stale, future or untrusted requests.

Run the [disposable local database/browser wrapper](INVITATION-OUTCOME-REVIEW.md#reproduction-and-evidence)
using existing Python/Chromium executables and a new output directory. It migrates only its
new owned database through `0016`. It now runs 59 isolated checks: seven retained browser
journeys, 29 retained database cases, 22 new replacement/page-boundary cases and one new
receipt-migration rehearsal. It removes only its owned temporary database.

The actual PostgreSQL cases cover successful active reauthentication, expired/revoked recovery,
fresh proof, independent current reviewer approval, simultaneous replacement, old-cookie denial,
lost-ack replay, independent-session preservation and receipt/audit rollback. The migration
rehearsal checks scope, uniqueness and restrictive foreign keys, then empty downgrade/re-upgrade
while preserving unrelated sentinel/session rows.

A real ASGI/SQL test also uses the actual protected review page: old cookie fails after
replacement; the new cookie with the old page's CSRF fails; a fresh page load obtains a new
binding and can inspect. The seven existing Chromium cases remain regression evidence, not
new browser acceptance of replacement/recovery. There is no new UI or screenshot in this slice.

See [local results and source hashes](../verification/operator-reauthentication-recovery-2026-12-11.json).
The exact published revision and final CI results are recorded in
[PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Remaining gates

The next bounded slice is actual local browser acceptance of replacement/recovery with fresh
cookie and CSRF handling, retaining synthetic identity/MFA. Real identity/provider verification,
platform enrollment and externally approved recovery procedures remain pending. Recovery of
inactive/unapproved accounts or outside the original access-review window is not implemented.
Existing legacy/request/job cutover and recovery/fencing/publication-gap blockers remain open.
Session verification applies at admission; no in-flight cancellation or server-push invalidation
is claimed. No primary migration, merge, deployment, real provider call, customer message,
paid service or live payment occurred.

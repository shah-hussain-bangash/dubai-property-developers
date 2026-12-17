# M1r: reviewed durable local operator sessions

11 December 2026. Extends the [local operator contract](OPERATOR-LOCAL-AUTHENTICATION.md).
This is an unregistered development/test repository and empty additive migration. It does
not activate production authentication or provide platform enrollment, MFA or a login endpoint.

## Reviewed authority and persistence

`ReviewedOperatorAccess` pins a review UUID, operator UUID, distinct platform and target
organization UUIDs, and a bounded review window. Its fingerprint covers all those values.
`ReviewedOperatorSessions` requires explicit development/test configuration, at most 25
unambiguous reviews, trusted storage and a session lifetime no longer than five minutes.
It never discovers authority from email, request roles or an unreviewed organization ID.

Trusted local composition may issue a session from an already verified synthetic operator
with fresh MFA. Before issue, verification and revocation, the repository locks the configured
organizations in UUID order and requires both to be active and the exact platform account
to remain active and approved. Verification checks the current review fingerprint and window,
organization, operator, purpose, issuance time, expiry, MFA deadline and revocation state.
There is no refresh, sliding expiry, legacy/member-session conversion or fallback to memory.

Migration `0015_operator_sessions` creates an empty `operator_sessions` table. It stores only
unique token digests, exact scope/review bindings and timestamps. Foreign keys bind the target
organization and platform account; constraints enforce a distinct platform, fixed purpose,
hash formats and a maximum five-minute session/MFA window. It imports no existing sessions,
adds no account approval and rewrites no user records. No primary database was migrated.

## Audit and failure behavior

Issue commits `operator_session.issued` with the session insert before returning the raw token.
The returned credential is excluded from the result's representation. Revocation commits
`operator_session.revoked` with its timestamp update. Concurrent or repeated revocation
adds one revocation audit. Another organization cannot revoke or verify the credential.
Verification itself does not append a second authentication audit; the existing outcome
inspection service records its own successful reads.

Audit details contain session/review references and the review fingerprint, never the raw
token or token digest. Audit persistence failures roll back the session mutation and return
a sanitized authentication failure. Storage operations have bounded timeouts. A new repository
instance reads persisted expiry/revocation state; changing the review invalidates old sessions.
Revocation requires a current reviewed operator with fresh MFA. Recovery outside the review
window or while an organization is inactive remains a separate unimplemented control.

## Reproduction and evidence

```powershell
python -m pytest tests/unit/test_operator_session_review.py tests/unit/test_browser_migration_review.py -q
```

Use the [disposable local database/browser wrapper](INVITATION-OUTCOME-REVIEW.md#reproduction-and-evidence)
with an existing Python and Chromium executable and a new evidence directory. It migrates
only its new owned database through `0015` and now runs the six retained browser cases,
twelve existing operator outcome tests, sixteen durable operator-session tests and one
migration constraint/reversibility test. It removes only its own temporary database.

The durable tests verify persistence through repository recreation, separate scopes,
concurrent/idempotent revocation, independent sessions, exact expiry, future time, changed
reviews, withdrawn approvals, inactive accounts/organizations and atomic audit rollback.
An actual HTTP test injects the durable verifier into the existing strict cookie dependency,
then verifies denial after durable revocation. It is a protected test route, not product login.
The migration rehearsal uses a newly owned schema, checks invalid scopes/lifetimes/hashes,
unique digests and restrictive foreign keys, and downgrades/re-upgrades the empty table while
preserving unrelated sentinel data.

The existing six browser journeys still use their explicitly labelled mock operator sessions.
They are regression evidence, not a claim of browser acceptance with this new durable store.
There is no UI change or new screenshot for this storage slice. See the
[local result and source-hash record](../verification/operator-durable-sessions-2026-12-11.json).
The published revision and final CI results are recorded in
[PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Remaining gates

No application installer selects this repository yet. Real identity/MFA proof, platform
enrollment/recovery, approved provider acceptance and legacy/request/job cutover remain pending.
Verification applies at request admission; a separate business transaction is not cancelled
by later revocation. Existing recovery/fencing and publication-gap expected failures remain
release blockers. No merge, deployment, customer message, paid service or live payment occurred.
The next bounded slice is an explicit local composition of durable operator verification with
the protected outcome page and a browser acceptance test, retaining synthetic identity/MFA.

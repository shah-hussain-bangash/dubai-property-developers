# M1c: staged membership-bound sessions

10 December 2026. Parent revision: `56b740c6669e222584320883624be12339875ba5`.
This adds a durable session boundary on [reviewed organization setup](ORGANIZATION-SETUP.md)
and the [membership services](MEMBERSHIP-FOUNDATION.md). No router, cookie transport, runtime
registration, provider verifier, production identity binding or MFA enrollment is enabled.

## Identity contract and current provider limit

`VerifiedOrganizationIdentity` is **trusted verifier output**, never an HTTP request model,
decoded-but-unverified JWT, demo principal or client MFA flag. Before constructing it, an adapter
must verify signature/keys, exact issuer and audience, nonce/state, lifetime, subject and actual
provider authentication/MFA assurance. MFA time must belong to that authentication event.
The existing Google adapter does not establish privileged MFA assurance; do not invent it from
email verification or authentication success. Real provider verification and privileged sign-in
acceptance remain separate gates.

`MembershipSessions.issue()` accepts an exact server-approved organization context and an issuer
allowed for that organization. It resolves the existing `user_external_identities` row by exact
organization/issuer/subject, then its tenant-qualified account and active membership. It never
accepts a claimed app user ID, membership version, role or email; it never creates, links, merges
or approves an account. Unknown subjects fail. A new M1b owner has no identity link and therefore
cannot log in through this slice until a reviewed identity-binding ceremony is implemented.

The existing 0010 identity table still restricts issuer to `https://accounts.google.com`.
0012 **does not relax that restriction** or enable Keycloak, despite the future provider-neutral
assertion/configuration shape. Keycloak requires a separately reviewed schema/binding policy and
actual verifier/MFA integration. Merely adding an issuer to configuration cannot create a mapping.
The allowed issuer mapping is copied and immutable per service instance; configuration changes
require trusted composition to rebuild the instance and durably revoke affected sessions where
required. No live provider calls are made by these services/tests.

## Stored sessions and current authority

Migration `0012_membership_sessions` follows 0011. It adds an initially empty `membership_sessions`
table and a tenant/user/id unique key on the existing identity table for a composite foreign key.
Each session pins organization/user/identity IDs, identity fingerprint, membership version,
authentication/MFA timestamps, issue/expiry/revocation times and a unique token digest.
Database checks enforce positive versions, digest shape and timestamp ordering. Identity unlink
cascades to its sessions. Existing identity links, account approvals, legacy sessions and roles
are not rewritten or converted; no new identity, grant or session is backfilled.

Tokens contain 256 random bits, are canonical base64url, and are returned only after transactional
session/audit commit. Only SHA-256 digests are stored. The returned dataclass hides its token from
representation; never put the token in logs, audit, URLs or generic exports. Legacy `AccountSessions`
and these sessions use separate tables and do not accept one another's tokens.

Issuance requires authentication under five minutes old, with no future event time. Owners and
managers also need verified MFA under five minutes old. Session TTL is one hour by default,
bounded to one minute–eight hours. Every verification derives IDs from the stored token, checks
the current allowed issuer and identity fingerprint, active organization/account, approved
account, active membership and **exact original membership version**. Role comes from current
membership, with no automatic ADMIN/SYSTEM/legacy-role conversion. Privileged sessions additionally
require MFA under 15 minutes old by default (configurable within one minute–one hour), even before
the session itself expires. Agents/auditors do not acquire privileged authority by omitting MFA.

Membership suspension/reactivation or role changes through the versioned membership service
invalidate old sessions permanently, including after reactivation. This is not yet a guarantee
for arbitrary legacy User/approval/password mutations: they must atomically revoke affected
sessions or advance membership versions at cutover. An inactive/unapproved account is refused
while that state holds; reactivation alone must not be used as a substitute for durable revocation.
Identity rebinding must unlink/revoke old sessions and allocate a new reviewed link; unsupported
in-place database edits/restoration are outside the lifecycle guarantee. Provider disabling and
reenabling also needs an explicit durable revocation policy, not just a temporary config omission.

Organization-before-account/session locking coordinates with staged membership/account services.
Fresh authentication/MFA is rechecked after an awaited session insert; verification uses a fresh
clock after authority/identity reads that may wait. Revocation is audited, atomic and idempotent,
including concurrent logout or an inactive organization. Audit failure rolls issuance/revocation
back. A returned verification snapshot proves authority at that check, not permission for an
unbounded later action: protected writes/jobs must recheck current membership under their own
transactional authority boundary.

## Verification, migration and rollback

```sh
python -m pytest tests/unit/test_membership_sessions.py tests/unit/test_browser_migration_review.py -q
# Only with RUN_INTEGRATION_TESTS=1 and an approved disposable DATABASE_URL:
python -m pytest tests/integration/test_membership_sessions.py tests/integration/test_membership_session_migration.py -q
python -m alembic upgrade head --sql
python -m alembic downgrade 0012_membership_sessions:0011_organization_memberships --sql
```

Tests use explicitly synthetic provider/MFA assertions, pre-approved test operators and two owned
organizations with the same provider subject. Cases cover scoped mapping, hash-only tokens,
privileged MFA and renewal, membership-version revocation, current approval/activity/issuer/link
checks, unlink cascade, legacy token separation, concurrent logout, audit rollback, delayed expiry,
tenant foreign keys and timestamp constraints. The migration rehearsal uses an owned schema,
preserves synthetic existing identities/legacy sessions and checks upgrade/downgrade/re-upgrade.
Local skips are not passes. [Local evidence](../verification/membership-sessions-local-2026-12-10.json)
and PR #87 record actual revision-specific results; no new signed-in/browser/provider acceptance
is claimed.

The graph assertion now checks 0012 → 0011 → 0010. Legacy inspection/upgrade helpers intentionally
retain their reviewed 0010 target and must keep refusing later heads until a new primary migration
plan, independent backup/key recovery and approval are reviewed. Do not use metadata autogeneration
to replace these explicit auth migrations. No primary schema was changed. Downgrade destroys only
new session records and the added identity key; it does not make stale legacy sessions safe.
Before cutover/rollback, freeze issuance, reconcile and revoke affected credentials, validate the
old/new authorization behavior and restore under a reviewed plan rather than enabling old login.

Next: reviewed identity linking/enrollment, a real provider verifier and privileged MFA assurance,
membership-pinned request/job authority and recovery/revocation integration; then scoped onboarding
routes/UI and signed-in two-organization acceptance. Provider test accounts remain pending.
The subsequent [M1d enrollment slice](IDENTITY-ENROLLMENT.md) stages initial reviewed identity
binding with synthetic proof tests. It does not enable a verifier or bypass legacy sign-in cutover.

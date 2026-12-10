# M1a: membership and invitation storage foundation

10 December 2026. Parent: `394db5213dd6dec31471f0f23815aaad989ea1dc` (M0).
This is an additive, staged persistence/service slice. It does **not** complete M1 onboarding.
No HTTP router, identity verifier, mail sender or runtime membership adapter is enabled by it.
No primary database or current portal records were migrated.
The subsequent [M1b setup service](ORGANIZATION-SETUP.md) adds reviewed organization/first-owner
creation and exact approved-account selection; identity/session composition remains pending.

## Stored authority

Migration `0011_organization_memberships` follows `0010_account_auth_storage`. It creates
`organization_memberships` and `organization_invitations`, with tenant-qualified foreign keys to
the existing `users` and `organizations`. Existing user IDs remain authoritative for these services;
there is no new account directory. The ORM now declares the `(organization_id, id)` user uniqueness
already created by 0010, so its metadata can express the same composite relationships.

Membership roles are owner, manager, agent and auditor; states are active, suspended and revoked.
Platform authority is deliberately not an invitable tenant role. Organization and first-owner
creation/bootstrap are still missing. The migration creates empty tables, grants no rights and
does not infer owners from legacy admin roles, emails or pilot configuration.

Every mutation in `OrganizationMembershipStore` locks the organization before checking current
account/membership authority and writing. Owner-only invitation and membership changes derive the
owner role from storage, not a request role. Changes are optimistic/versioned and audited in the
same transaction. A failed audit rolls back the grant. Concurrent last-owner demotions through this
service cannot leave the organization without an active owner.

## Invitation contract

- Issue a cryptographically random 256-bit token; store only its SHA-256 digest. Return the token
  once after transaction commit. Its dataclass representation hides it; never serialize it into
  logs, audit details or generic exports. No invitation is delivered by this slice.
- The lifetime is server-clock based, one minute to seven days (48 hours by default), with at most
  100 unexpired pending invitations per organization. These are safety bounds, not paid-plan limits.
- One pending invitation per organization/canonical address prevents silent overwrite. Reissuing
  an expired one revokes the old row transactionally. Revocation preserves history and is replay-safe.
- Redemption requires a trusted identity adapter's explicit verified-email assertion **and** an
  existing organization-qualified app account ID. This assertion class is not an HTTP request model
  or cryptographic verifier. Email matching never creates, merges, selects or links an account.
- Domain normalization follows the email validator. Local-part case/Unicode is not case-folded into
  another address; callers must use the provider's verified canonical address.
- Recheck organization/account activity, expiry, exact recipient/account address, current inviter
  owner role and the inviter's captured membership version. Suspension or a version change through
  this boundary invalidates an outstanding invitation, even if the inviter later regains the role.
  Check expiry again immediately before constructing the grant, after account/authority reads
  that may have waited for locks; an invitation expiring during verification must grant nothing.
- A redeemed token is terminal, including retries. A lost response is recovered by reading current
  membership through authenticated composition, not by replaying the invitation as another grant.
- An invitation cannot upgrade, unsuspend or overwrite an existing membership. Use an explicit
  owner-reviewed, versioned membership change instead.

## Membership version and identity composition

`MembershipActor` contains trusted organization/user IDs and a pinned membership version; it carries
no claimed role. `require_membership` rechecks current organization/account/membership activity and
version. A suspension/revocation/reactivation sequence increments versions, so an old snapshot
remains invalid after reactivation. Audit events retain actor, resource and before/after role/state.

This is a **service invariant**, not yet a claim that deployed sessions, workers, files, exports or
queued approvals enforce it. M1b must bind verified issuer/subject and MFA assurance to the correct
existing account, create a signed/server-held pinned version, and call the live resolver at every
protected boundary. Never refresh a stale client's claimed version merely to bypass revocation.

Legacy `user_roles`, account approval and JSON portal sessions are unchanged. Before commercial
activation, route account deactivation/deletion, organization suspension and all role mutations
through one reviewed authority/locking policy; direct legacy/DB writes are outside this service's
last-owner guarantee. Existing approval decisions require explicit reconciliation, not automatic
approval during invitation redemption. Test sessions and queued actions against that cutover.

## Migration and rollback rehearsal

No application data is backfilled by 0011. Native portal brands can reuse legacy record/user IDs;
an eventual PostgreSQL import must allocate tenant-qualified canonical IDs and retain a reviewed
source mapping, rather than merging by identical ID or email. Reconcile counts, roles, owners,
permissions, duplicate decisions and session revocations before cutover.

The older browser-auth upgrade/inspection helpers intentionally pin their reviewed target to
0010. They are not authorization to upgrade a primary database to 0011; an unexpected-head
refusal must remain until a new upgrade plan and backup manifest are reviewed. Do not silently
change those helpers' target or reuse an old approval for this schema change.

Offline review, from the repository root:

```sh
python -m alembic upgrade head --sql
python -m alembic downgrade 0011_organization_memberships:0010_account_auth_storage --sql
```

The integration rehearsal uses a randomly named PostgreSQL schema, minimal synthetic legacy parent
rows and the real migration operations. It checks empty new tables/no automatic grants, preservation
of legacy rows, downgrade and clean re-upgrade. It drops only its owned schema afterward. This is
not a primary-data migration or independent production backup/key-recovery acceptance.

Downgrade deletes membership/invitation data, including consumed-token history. Before a real
rollback, stop new writers, retain an independent encrypted backup/key and reconciliation manifest,
review the old authorization behavior and reconcile grants/revocations. Do not activate a legacy
login route with stale permissions as an automatic rollback.

## Verification commands and remaining gates

```sh
python -m pytest tests/unit/test_organization_membership_contracts.py -q
# Only with RUN_INTEGRATION_TESTS=1 and DATABASE_URL for an approved disposable test database:
python -m pytest tests/integration/test_organization_memberships.py tests/integration/test_membership_migration_rehearsal.py -q
```

Database cases cover two organizations reusing the same email, cross-tenant FK enforcement,
single-use concurrent redemption, stale versions, owner races, inactive accounts/organizations,
expiry/revocation, prevention of invitation-based privilege upgrades and transactional audit rollback.
An expiry regression advances a controlled server clock during authority verification and checks
that the database transaction leaves no membership and the invitation remains pending. A unit
case models an account-lock wait; this is deterministic fault injection, not a timed browser test.
Local skips remain skips; exact final-revision CI is recorded in PR #87 and the verification evidence.

Next: reviewed first-owner/organization provisioning and existing-account reconciliation, then
trusted OIDC/MFA/session binding and scoped onboarding APIs/UI. Provider sandboxes remain pending;
continue local synthetic/mocked identity contracts without provisioning or real outreach.

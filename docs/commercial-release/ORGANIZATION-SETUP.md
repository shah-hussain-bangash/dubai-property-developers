# M1b: reviewed organization and first-owner setup

10 December 2026. Parent revision: `eaa1961e88965d540999270a86765e25b7ba0fb1`.
This is a staged PostgreSQL service on the [membership foundation](MEMBERSHIP-FOUNDATION.md),
not completed onboarding or production identity. No route, CLI or runtime registration enables it.
The default configuration has no reviewed plans and refuses every setup request.

## Authority and review contract

`ReviewedOrganizationSetup` is immutable **server-held configuration**, not a browser request.
It pins the review ID, named operator, canonical organization/owner IDs, exact organization name
and slug, owner name/address, explicit NEW/EXISTING mode and a review window of at most seven days.
Duplicate review IDs or target organizations in one configuration are refused. Email normalization
preserves distinct local parts. An email, domain, host, legacy admin role or first login never
selects the owner or grants platform authority.

`VerifiedSetupOperator` must come from a future trusted identity/MFA adapter. Its timestamp must
represent an actual verified MFA event, not a client field. The service checks the configured
operator ID, a non-future MFA age under five minutes, review validity, current account approval,
account activity and organization activity. The operator must belong to a separate platform
organization and cannot provision itself as the first owner. No crypto verifier or platform
operator enrollment/revocation adapter is supplied by this slice; do not expose these assertions
as HTTP models or infer platform authority from existing ADMIN or SYSTEM principals.

Before activation, establish the initial platform operator through a separately reviewed identity
and approval ceremony. The tests seed only an explicitly synthetic, pre-approved platform operator;
that fixture is not a production bootstrap procedure. Removing/replacing reviewed configuration and
current account deactivation must be wired into operational platform-authority revocation.

## Atomic setup and reconciliation

| Mode | Preconditions | Committed outcome |
| --- | --- | --- |
| NEW | Canonical organization and owner IDs are unused; slug uniqueness passes; exact reviewed plan is still current. | One active organization, a new owner account with no password or external identity, explicit account approval attributed to the platform operator, owner membership version 1 and one review-linked audit event. |
| EXISTING | Exact active organization snapshot; no membership or invitation history; exact tenant-qualified active account ID, name/address and recorded approved status. | One owner membership and audit event. Existing account approval, credentials and other users/roles are unchanged. NULL, pending or rejected approvals are refused. |
| Replay | Same review/fingerprint, active approved operator/owner/org, unchanged active owner membership version 1 and fresh MFA/review. | Return the existing membership with no additional account, grant or audit. Changed/revoked/demoted/versioned authority is refused, never restored. |

NEW approval uses the existing 0009 decision fields and its foreign key to the named platform
operator. It does not self-approve the owner. EXISTING neither updates approval nor imports legacy
roles. Only the specified user ID is eligible: an approved user in another tenant with the same
email cannot be selected. Repeated addresses across organizations remain separate accounts.

PostgreSQL transaction-scoped advisory locking serializes setup even when the target organization
does not yet exist. Advisory-key collisions only serialize unrelated operations. Existing organization
rows lock in UUID order, followed by account rows, consistent with cooperating membership/account
services' organization-before-account ordering. All records and the audit commit together; failure
rolls everything back. Review/MFA time is rechecked after authority reads, new account inserts
and the awaited approval write, immediately before constructing the grant. Unique-ID/slug
failures return a sanitized conflict. There is no memory fallback.

The audit stores operator/review/owner IDs, mode and a plan fingerprint, without owner name/email.
The review ID is not a credential. Keep the source review containing personal data restricted.
Replay uses the durable audit event and current membership; deleting audit history defeats that
receipt and requires a separately reviewed retention/reconciliation policy, never an automatic reset.

## Verification and operational limits

From the repository root:

```sh
python -m pytest tests/unit/test_organization_setup_contracts.py -q
# Only with RUN_INTEGRATION_TESTS=1 and DATABASE_URL for an approved disposable database:
python -m pytest tests/integration/test_organization_setup.py -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
```

The PostgreSQL cases cover two organizations sharing an owner email, concurrent/replayed setup,
exact existing-account selection, approval states, changed/inactive authority, audit rollback,
expiry during verification/insertion, changed reviews, stale membership history, cross-tenant
owner selection, platform self-setup refusal and slug collision. These use owned synthetic UUIDs
and clean only those records. Local database skips are not passes. Final-revision CI is recorded
in PR #87; the [local evidence](../verification/organization-setup-local-2026-12-10.json) records
commands, actual results and acceptance limits.

No DDL migration is introduced: 0009–0011 must already be present in a disposable database for
the tests. Do not loosen the legacy helpers' pinned 0010 upgrade gate. No primary migration,
account import, provider call, invitation, session or legacy role is created by merely installing
this code. A successful NEW setup leaves no login credential/identity; membership alone does not
prove email ownership or enable sign-in. API/worker/file/knowledge boundaries still need trusted
identity composition and current membership enforcement before activation.

No destructive undo is provided. After a committed setup, an expiry or revoked membership cannot
be bypassed by rerunning bootstrap. Use reviewed membership/organization lifecycle and retention
procedures. New approval decisions reference the platform operator; future controlled deletion must
preserve/reconcile those historical foreign keys rather than deleting that account blindly.

Next: trusted issuer/subject mapping, privileged MFA assurance, membership-pinned sessions and
revocation, then scoped onboarding APIs/UI. Full legacy-account/source mapping, organization
suspension/export/deletion and the complete two-organization customer journey remain release gates.
External provider acceptance is pending approved test accounts; no paid services are provisioned.
The subsequent [M1c session slice](MEMBERSHIP-SESSIONS.md) provides staged membership-version-bound
tokens for existing identity links; real identity linking, provider/MFA verification and cutover remain pending.

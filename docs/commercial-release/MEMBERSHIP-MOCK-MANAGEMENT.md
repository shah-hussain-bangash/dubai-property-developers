# M1j: opt-in session-bound staff management

11 December 2026. Parent: `2692566f7707218b01118e26ec464f143ccc8457`.
Publication revision and final CI: [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).
This builds on the [protected mock session transport](MEMBERSHIP-MOCK-TRANSPORT.md).
No live sign-in, running application activation, primary migration or deployment is enabled.

## Implemented: request identity retained through the command transaction

The session transport now constructs `SessionMembershipActor`, an internal subclass carrying
organization/user/membership version plus the verified durable session ID. No HTTP payload can
construct or select those values. The session ID is not a new bearer credential.

`MembershipSessions.membership_store()` binds the existing membership repository to the same
database factory, clock and issuer/MFA policy. Session verification shares `_verify_current` with
the existing opaque-token verifier: organization, identity link/fingerprint, approval, member status/
version, revocation, session expiry and privileged MFA freshness are rechecked in that transaction.
A request-bound store refuses a plain membership actor; an unbound store refuses a request actor.
Existing internal reviewed foundation callers remain compatible, without becoming HTTP authority.

Staff commands and management reads lock the organization first. Request authority is checked
inside the transaction, owner role is checked under current membership/account locks, then authority
is rechecked after awaited work and before commit. Expiry/MFA failure rolls back both the command
and its audit, including a row already flushed to PostgreSQL. Current-status reads use the same
transaction boundary. No second membership/session store or copied role database is introduced.

Session revocation also locks the organization: command/revocation order is determined by the
database transaction order. A revocation committed before the command transaction blocks a previously
verified actor. A command holding the organization lock can commit before a concurrent revocation.
This is same-database serialization evidence, not cross-system fencing, crash/failover or cluster-wide
back-channel revocation acceptance. Current request identity still does not authorize unrelated
business records; property/enquiry/job commands require their own resource and permission contracts.

## Implemented: explicitly installed mock HTTP surface

`membership_routes_enabled=True` is an additional installer flag, disabled by default. It requires
the existing opt-in session transport and the actual durable `MembershipSessions` callback issuer.
Configuration validation precedes application mutation. The management router in
`apps/api/app/membership_management.py` is never installed by `main.py`.

All paths below are under `/api/v1/membership-auth`. They inherit the M1i trusted-host/session/
CSRF/duplicate-cookie/mixed-auth checks and private mock response handling.

| Request | Permission and outcome |
| --- | --- |
| `GET /onboarding` | Current approved member sees own organization/user/role/version and a staff-management capability hint. Creation and recipient redemption explicitly report disabled. |
| `GET /members?limit=50` | Owner-only, own-organization bounded member IDs, roles, statuses and versions. No provider/session credentials. |
| `GET /invitations?limit=50` | Owner-only, own-organization bounded invitation metadata including email, role, status, version and dates. No token or token digest. Expired pending rows are labelled expired in the view; this does not rewrite them. |
| `POST /invitations` | Owner-only creation through the existing invitation repository. Returns a fresh opaque token once with `delivery=not_sent`; stores only its digest. No email/message is sent. |
| `POST /invitations/{id}/revoke` | Owner-only, tenant-qualified, version-checked revocation; already-revoked replay remains revoked. |
| `PATCH /members/{user_id}` | Owner-only, tenant-qualified role/status change with expected version. Existing last-owner safeguards remain. Self-changes are refused in this HTTP profile. Target version changes invalidate its earlier sessions. |

Manager, agent and auditor memberships cannot list staff/invitations, issue/revoke invitations or
change roles. They can read their own status subject to current session/MFA policy. Platform authority
is not a request role. This slice is not the complete six-role commercial permission implementation.

Writes require one exact `application/json` content type, no query selectors, at most 4 KiB of UTF-8
JSON and a two-second read deadline. Duplicate fields, non-finite numbers, extra authority fields,
unknown roles, boolean/nonpositive versions and invalid lifetimes fail. Invitation lifetime is
1–10,080 minutes, default 2,880. IDs are canonical nonzero UUIDs. Reads reject bodies; roster/list
limits are 1–100, default 50. These are bounded snapshots, not complete paginated exports.
Each service operation has a three-second request deadline. Errors preserve relevant 401/403/404/
409 status, use generic redacted details, and do not return provider/database errors or submitted data.

Duplicate pending email invitations are rejected by the existing tenant-scoped transaction/unique
constraint and capacity cap. Creation has no automatic retry or recoverable raw-token response replay.
After an uncertain response, metadata can identify the pending invitation; an authorized operator
must reconcile, revoke and deliberately reissue if its token was lost. Listing never re-exposes it.
The roster and versioned mutations expose existing memberships; they never create/approve accounts,
match identities by email, import legacy roles or automatically enroll a recipient.

## Explicitly pending onboarding/recipient proof

There is no public organization creation, self-registration, invitation redemption or token-in-URL
route. The current signature verifier deliberately does not supply verified recipient-email proof.
Accepting `email_verified`, user/organization IDs or a desired role from a redemption body would not
establish that proof. The existing reviewed bootstrap and `VerifiedInvitationRecipient` repository
contract remain separate; a trusted proof adapter and controlled onboarding acceptance come next.
No account recovery, platform enrollment, real provider MFA, shared-identity legacy cutover, frontend
staff-management UI or actual browser acceptance is claimed by these endpoints.

## Automated verification and reproduction

```sh
python -m pytest tests/unit/test_membership_management.py tests/unit/test_membership_browser.py tests/unit/test_membership_sessions.py tests/unit/test_organization_membership_contracts.py -q
python -m pytest tests/integration/test_membership_management.py --fixtures-per-test -q
# Only with approved disposable PostgreSQL and RUN_INTEGRATION_TESTS=1:
python -m pytest tests/integration/test_membership_management.py tests/integration/test_oidc_callback.py tests/integration/test_organization_memberships.py -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml
```

Thirty new unit/HTTP cases cover owner/non-owner boundaries, strict payloads, CSRF, private failures,
bounded lists, metadata/token separation, self-change refusal and closed redemption/registration.
Nine new PostgreSQL cases cover two owner namespaces, duplicate/foreign invitations, non-owner denial,
versioned target changes/session invalidation, revocation after initial request verification, expiry
and MFA timeout during command/audit rollback, and actor-policy downgrade refusal. Existing callback,
membership and session cases also run. Fixtures clean only their owned synthetic records.

**Owner MFA in these tests is a directly supplied synthetic trusted assertion.** The Google callback
does not establish privileged MFA; these tests do not demonstrate real provider/MFA sign-in.
ASGI/TestClient is not actual browser acceptance. Local database skips remain skips. See
[local evidence and remaining release gates](../verification/membership-mock-management-local-2026-12-11.json).
Existing recovery/fencing expected failures and dependency/resource warnings remain visible.
No primary schema/data migration, paid provisioning, real message/payment/provider call, merge or
deployment occurred; credentials, knowledge sources, preview and unrelated work are preserved.

Follow-up: [M1k controlled invitation redemption](INVITATION-CONTROLLED-REDEMPTION.md) now verifies
signed recipient-email proof and atomically composes reviewed invitation, membership and identity
enrollment as an unmounted server-only rehearsal. M1j evidence remains historical; public redemption is still disabled.

# M1k: signed recipient proof and controlled atomic redemption

11 December 2026. Parent: `523017e57b854b5d9cfdfda21f6a9036acd398b8`.
Publication revision and final CI: [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).
This continues [mock staff management](MEMBERSHIP-MOCK-MANAGEMENT.md). It is a server-only,
operator-reviewed local rehearsal, not a public or self-service invitation endpoint.

## Implemented: verified email claims retain their server context

`OIDCIDTokenVerifier.verify_recipient` shares the existing RS256 signature, issuer/audience/authorized
party, key snapshot, lifetime, authentication age, nonce and one-use browser-state verification.
It additionally requires a signed `email` and literal boolean `email_verified=true`; missing,
malformed or string/numeric verification flags fail. The normal `verify` contract remains an
identity assertion without email and requires no new claim.

The returned immutable `VerifiedInvitationIdentity` contains the verified identity and normalized
email, plus an expiry bounded by token, key snapshot, login attempt and five-minute authentication
freshness. Email/issuer/subject are hidden from its repr. Organization comes from the consumed
server login-attempt context; client comes from the pinned verifier configuration. They never come
from token tenant/role fields or a client body. Durable attempts now return their existing organization
ID in the context; no schema column/migration is needed. Older contexts remain compatible for normal
identity verification but are refused for recipient proof if they lack organization scope.

Email is a condition on a reviewed target, not an account identifier. The
[Google OIDC reference](https://developers.google.com/identity/openid-connect/openid-connect)
distinguishes stable subject identity from mutable email. This narrow synthetic profile does not
establish real-provider email authority or domain policy; provider/client consent, email scope,
claim typing and domain rules require actual acceptance before enabling a provider adapter.

## Implemented: one transaction for the reviewed invitation and identity

`ReviewedInvitationRedemption` pins an existing `ReviewedIdentityEnrollment` (operator, exact
organization/user/issuer/subject, initial membership version one, review ID/window), one invitation
ID and an expected client ID. Plans are immutable and server supplied. Duplicate/ambiguous reviews
are rejected by the existing enrollment rules and invitation checks. Nothing selects a target user
by searching or matching email.

`ControlledInvitationRedemption.redeem` requires a current `VerifiedSetupOperator`, review ID,
verified recipient assertion and invitation token. Current operator MFA/review freshness and exact
subject/org/client/proof expiry are checked before storage and again after awaited work.
The approved target account must already exist. No account creation, approval, role request,
default identity or legacy-account matching is performed.

| Stage | Invariant |
| --- | --- |
| Lock accounts | Reuses enrollment's globally ordered platform/target organization locks and ordered account locks; both organizations/accounts must be active, approved and separate. |
| Pin invitation | Exact reviewed invitation ID, organization and token digest must agree. Only agent/auditor invitations are supported. The current inviter must remain approved. |
| Redeem | Reuses the existing membership redemption implementation: exact verified email matches both the invitation and reviewed account; current inviter role/version is checked; pending/unexpired/single-use invitation and absent target membership are required. Role comes from the stored invitation. |
| Enroll | Reuses initial enrollment in the same transaction after membership flush. Existing conflicting identity mappings/history cause refusal; no automatic relinking or reconciliation. |
| Audit/commit | Invitation acceptance, membership, identity mapping and both enrollment/redemption audits commit together. Final proof/operator checks run after flush; expiry or any failure rolls everything back. |

Existing public repository methods retain their original transaction wrappers and call the same
extracted locked helpers. The coordinator supplies one transaction and those helpers' required locks;
it does not nest independent transactions. The operation has a three-second deadline. Cancellation
propagates and uncertain failures are not retried automatically. No migration or new session/identity
authority is introduced.

Privileged owner/manager redemption is deliberately refused, even if a trusted assertion contains
MFA. The present Google-only enrollment schema and verifier profile do not establish that product
journey. Real privileged onboarding needs its separately accepted provider/schema/MFA policy.

## Replay, session issuance and deliberate limits

The existing invitation row supplies durable single use: concurrent acceptances produce one
membership/mapping/receipt; an already-accepted invitation conflicts instead of minting another
membership or issuing a second session. The composed audit includes the review fingerprint,
invitation ID, user ID and identity ID, without token, provider subject or email.

Application session issuance is a separate existing service call after redemption commits. If that
call or its response fails, the committed membership/identity may exist without a delivered session.
Reconcile the invitation/audit and use fresh normal sign-in; do not automatically repeat redemption.
This milestone does not promise atomic HTTP delivery of a session with the database transaction.
Nonce consumption also precedes the redemption transaction: rollback does not restore OAuth state.

There is no route, CLI or runtime installer for the coordinator, and `/onboarding` still reports
recipient redemption disabled. A future browser flow must bind a distinct recipient purpose,
review/invitation intent, exact redirect/client and browser state in durable server records, protect
submission against CSRF, reconcile uncertain outcomes and review secret/logging/retention behavior.
It must never accept `email_verified`, user/organization IDs, role or a prebuilt proof as client
authority. The normal mock sign-in start still requests only its original scope.

This service writes the same identity table honored by legacy sign-in. It must remain outside
primary data until the actual shared-identity/legacy/session/request/job cutover is complete.
Signature verification does not confer real-time provider revocation, email-domain authority,
account recovery or operational key custody. Those remain acceptance gates.

## Automated evidence and reproduction

```sh
python -m pytest tests/unit/test_invitation_recipient_proof.py tests/unit/test_oidc_verification.py tests/unit/test_identity_enrollment.py -q
python -m pytest tests/integration/test_invitation_redemption.py --fixtures-per-test -q
# Only with approved disposable PostgreSQL and RUN_INTEGRATION_TESTS=1:
python -m pytest tests/integration/test_invitation_redemption.py tests/integration/test_identity_enrollment.py tests/integration/test_organization_memberships.py tests/integration/test_oidc_attempts.py -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml
```

Twenty-five new unit cases exercise real generated RSA signatures, verified-email typing/shape,
key/lifetime caps, organization-context refusal, one-use state and compatibility of normal identity
verification. An offline SQL regression also checks inviter approval uses the actual tenant columns.
Sixteen database cases use durable attempts and locally signed recipient tokens:
two reviewed organizations with repeated subject/email progress from staff invitation to owned
member/identity, then an existing app session and protected `/me` read. They also cover namespace/
client/subject/email/invitation/review mismatches, privileged-role refusal, concurrent acceptance,
audit/expiry/conflicting-identity rollback and current recipient/operator/inviter approvals.

Owner and platform MFA in fixtures are direct synthetic trusted assertions, **not actual Google
or other provider MFA acceptance**. All accounts/data are fictional. ASGI reads do not prove an actual
browser recipient flow. Local database skips are not passes. See [local evidence and remaining
gates](../verification/invitation-controlled-redemption-local-2026-12-11.json).
Known recovery/fencing expected failures and dependency/resource warnings remain visible.
No real provider/messages/payments, paid provisioning, primary schema/data changes, merge or deployment
occurred; credentials, knowledge sources, preview and unrelated work remain preserved.

# M1d: reviewed initial identity enrollment

10 December 2026. Parent: `a7fcad24b1564ff72861d60a7ec49745a743de4c`.
This stages the missing bridge between [approved organization setup](ORGANIZATION-SETUP.md)
and [membership-bound sessions](MEMBERSHIP-SESSIONS.md). It adds no route, CLI, runtime
registration, actual verifier or primary identity mapping. Empty review configuration refuses
all enrollment. No new migration is introduced; the synthetic database journey uses 0009–0012.

## Two independent trusted inputs

`ReviewedIdentityEnrollment` is immutable, access-controlled **server configuration**, never an
HTTP request or customer-supplied approval. It pins review/operator/organization/account IDs,
the expected membership version, exact provider issuer/subject and a review window of at most
seven days. It does not infer an account from email, name, host, legacy admin role or first login.
Its fingerprint detects a changed plan against the durable receipt; the hash is not a signature
or proof that a human approved the review. The trusted configuration source must establish that.

Enrollment also requires `VerifiedOrganizationIdentity` from a real trusted provider verifier,
with fresh proof of the exact subject selected in the plan. That contract alone does not verify
JWT signatures/audience/state/nonce or MFA. Raw browser claims, a decoded token, an email match
or a caller's MFA boolean are not evidence. Authentication must be under five minutes old,
with no future timestamp. Owners/managers need their own verified MFA under five minutes old;
the operator's MFA does not substitute for the target person's assurance. Agents/auditors do not
gain privileged assurance by leaving MFA absent.

The explicitly named operator must supply fresh verified MFA, belong to a separate active
platform organization and have a current active approved account. The target must be the exact
tenant-qualified active approved account with an active membership at the reviewed version.
Both organizations must be active. No platform operator is created/enrolled by this service;
initial platform enrollment and operational authority revocation still need their own ceremony.

The current schema remains Google-only. Plans reject other issuers before storage, and each
organization also needs an exact currently configured allowed issuer. This does not enable
Keycloak. The existing Google adapter does not establish privileged MFA; no production adapter
supplies the required operator/target assurance yet. Tests explicitly use synthetic assertions.

## Initial binding, receipt and replay

`IdentityEnrollment.enroll()` locks platform/target organizations in UUID order, then exact
accounts and membership, coordinating with the staged setup/membership services. It inserts one
existing-schema `user_external_identities` row and a review-linked audit event atomically.
Account approval, credentials, membership role/version and existing sessions are not rewritten.
It returns only identity/account/organization IDs and the membership version, without a session
token or raw provider subject. Subject/issuer are hidden in the review representation, and audit
details contain IDs and a plan fingerprint rather than subject/email/token data.

Same-review replay requires fresh operator and subject proof, unchanged current authority and
the exact original identity row/receipt. Concurrent replay produces one binding and one audit.
Review IDs cannot be reused for another account in the same organization. Reusing a review with
changed subject/version/window or trying a different review for the same enrolled account fails.
Existing identity rows are refused even if their subject already matches: this slice never
silently adopts legacy bindings, adds an alias, takes another account's subject or overwrites a
mapping. Same provider subjects in separate organizations remain separate reviewed account links.
Review expiry blocks enrollment/replay; it does not remove a committed binding or revoke sessions.
Those require the separately reviewed identity/account lifecycle and revocation policy.

Unlink/recovery is deliberately separate. A removed or changed binding cannot be recreated through
the old receipt or a new initial-enrollment review. Recovery needs a reviewed replacement policy,
independent assurance, session revocation and history preservation. Direct database/audit edits,
restores and legacy lifecycle changes are outside this initial-enrollment guarantee.

Operator/review validity and subject/MFA freshness are rechecked after awaited reads and after
identity insertion, before recording enrollment. Expiry or audit failure rolls back both the link
and receipt. Database uniqueness races return a sanitized conflict without leaking a subject or SQL.

## Mandatory legacy sign-in cutover gate

The identity table is shared with existing Google registration/sign-in. **Adding a real link can
make that account discoverable by legacy sign-in paths**, which do not enforce the new membership
version or privileged MFA policy. Enrollment alone does not revoke existing legacy tokens or
prevent those paths issuing new ones. A successful staged service test is not sign-in acceptance.

Do not configure real plans or invoke this service against primary identities before reviewing
and implementing legacy-route/session cutover, current membership enforcement and recovery.
Merely installing this unregistered code changes no live login. Before enabling any route, bind
actual verified operator/target identities, apply cookie/CSRF/session policies, disable or gate
legacy issuers, revoke/reconcile old credentials and prove the two-organization signed-in journey.
Keep the older primary upgrade helper's reviewed 0010 pin; it is not authorization to migrate or
activate the 0011/0012 identity/session changes.

## Verification and next work

```sh
python -m pytest tests/unit/test_identity_enrollment.py tests/unit/test_membership_sessions.py -q
# Only with RUN_INTEGRATION_TESTS=1 and an approved disposable DATABASE_URL:
python -m pytest tests/integration/test_identity_enrollment.py -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
```

Database tests use owned synthetic organizations/accounts and go from reviewed setup through
enrollment to distinct membership-bound sessions in two organizations sharing a provider subject.
They verify preserved account approval, concurrent replay, current approval/activity/version and
MFA, tenant boundaries, legacy/conflicting binding refusal, changed/unlinked history, review reuse,
audit rollback and expiry during insert. Local database skips are not passes. The
[local evidence](../verification/identity-enrollment-local-2026-12-10.json) and PR #87 record exact
revision-specific results. No actual provider, privileged MFA, browser or full customer journey
acceptance is claimed.

Next: real provider-verification/MFA integration with signed-token fault cases, reviewed platform
enrollment and replacement/recovery contracts, then legacy/session/request/job cutover and scoped
onboarding UI. External acceptance still awaits approved provider test accounts; no paid services,
messages, payments, primary-data migration, merge or deployment are part of this milestone.
The subsequent [M1e verifier](OIDC-VERIFICATION.md) supplies staged signature/claim validation;
actual provider assurance, durable callback state and legacy cutover remain required before activation.

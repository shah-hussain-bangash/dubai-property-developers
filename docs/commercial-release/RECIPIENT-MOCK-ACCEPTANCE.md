# M1l: protected mock recipient acceptance

Date: 11 December 2026. Baseline: `a8b3b745edb31dd8f840b83a2d8aafc7ade845a7` on
[PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).
This adds an opt-in development/test HTTP transport to the
[controlled redemption coordinator](INVITATION-CONTROLLED-REDEMPTION.md).
It does not enable public onboarding or production sign-in.

## Flow and authority

1. A trusted organization dependency selects the configured tenant; a reviewed server plan
   pins the invitation, approved existing account, operator, initial membership, issuer,
   subject and recipient client. POST `/api/v1/membership-recipient/start` requires exact
   Origin, `X-DPD-Recipient: 1`, and strict JSON `{review_id, token}`. Neither the request
   nor its URL can select a role, user, subject or organization. The raw token stays in
   the request body and is never placed in the authorization URL.
2. A transaction creates both the existing encrypted-PKCE login attempt and a separate
   recipient-purpose intent. Organization, browser/state hashes, provider epoch, review
   fingerprint and invitation digest are pinned. The five-minute maximum is shortened
   by invitation/review expiry. Invalid invitations roll back both inserts.
3. GET `/callback` accepts exactly one state, code and issuer. It verifies the browser,
   recipient profile and pinned review, records only a code digest, and sets an encrypted,
   purpose/context-authenticated HttpOnly code cookie. It redirects to a fixed local
   path. **The callback neither exchanges the code nor creates membership/session access.**
4. GET `/intent` exposes only mock status, expiry and an HMAC bound to organization,
   origin, state and browser. POST `/accept` requires exact same-origin context, that
   HMAC, the encrypted code cookie, the raw invitation token again and a fresh trusted
   operator dependency. It claims the intent and durable attempt once, performs exactly
   one mock code exchange, verifies a real signed recipient token, consumes its nonce,
   and invokes the existing atomic redemption transaction.
5. Success clears recipient cookies and returns `fresh_member_sign_in`. No member session
   is minted. Existing normal sign-in remains a distinct client and redirect. A separate,
   fresh member sign-in is required after the invitation transaction commits.

Normal/legacy session credentials are rejected on these recipient routes. Recipient and
member profiles must have different client IDs and callbacks. The installer requires the
exact already installed member flow, before startup; repeated/partial/live installation
is refused. Every response is private/no-store with no-referrer and a mock marker. Rate
limiting and operator verification are mandatory injected dependencies, not client claims.
No network transport is accepted by the mock exchange.

## Storage, keys and uncertain outcomes

Migration `0014_recipient_intents` adds an empty table and scoped parent uniqueness/FKs.
It does not backfill accounts, identities or memberships. Lifecycle, hash and bounded-time
checks are enforced in PostgreSQL. Deleting an expired parent attempt cascades its intent;
existing attempt pruning is the cleanup mechanism, not a newly scheduled background job.
The primary upgrade helper remains capped at `0010`; no primary database is upgraded here.

Raw invitation tokens, OAuth codes, recipient emails and subjects are absent from intent
rows. The short-lived code cookie uses AES-256-GCM with a separate purpose/AAD domain from
PKCE ciphertext. Its immutable context binds tenant, browser, state, review, invitation,
provider and lifetime. Keys are caller-supplied; tests generate separate ephemeral keys.
A new store instance can resume a ready intent with retained keys. This is not independent
key-custody, backup/restore or deployed restart acceptance.

A repeated identical callback may replace a lost encrypted cookie while the intent is ready;
a different code or terminal intent cannot replace it. Acceptance cannot automatically retry.
A timeout, verification error or redemption failure marks the claimed intent failed when
storage permits. Cancellation or unavailable storage can leave it accepting for review.
A lost completion acknowledgement after redemption may leave membership committed while
HTTP returns failure; tests preserve this case explicitly. The operator must reconcile the
invitation/identity audit and require fresh normal sign-in. No compensating deletion, automatic
second exchange or automatic session issuance is attempted.

## Reproduction and evidence scope

```text
python -m pytest tests/unit/test_recipient_flow.py tests/unit/test_oidc_attempts.py tests/unit/test_browser_migration_review.py tests/unit/test_membership_management.py tests/unit/test_membership_browser.py -q
python -m pytest tests/integration/test_recipient_flow.py tests/integration/test_recipient_migration.py -q
python -m alembic upgrade head --sql
python -m alembic downgrade 0014_recipient_intents:0013_oidc_login_attempts --sql
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml
```

The integration commands require the existing disposable development/test PostgreSQL setup,
`RUN_INTEGRATION_TESTS=1` and migrations through head. Existing CI creates and migrates fresh
PostgreSQL/Redis services and rejects unexpected skips. Do not run these migrations or fixtures
against a primary/customer database. All data and operator MFA assertions are synthetic.

Automated unit checks cover signed verification, explicit acceptance, invalid browser/issuer/
state/CSRF/operator/token/cookie, normal-login state confusion, strict JSON, one-shot failure,
no session creation, cookie encryption/domain separation, tampering and key rotation.
Database checks cover two tenant journeys, transaction rollback, concurrency, restart composition,
epoch/review refusal, cleanup and migration upgrade/downgrade/re-upgrade. See
[recorded local results](../verification/recipient-mock-acceptance-local-2026-12-11.json) and
PR #87 for exact CI revisions/results. Skipped local database tests are not passes.

Manual work in this slice is source/SQL review. No actual browser journey, screenshots,
real provider, ingress or hosted MFA acceptance was performed. The default redirect landing
`/recipient-review` is a future UI integration point; no recipient review page is mounted by
this change. ASGI redirect assertions do not prove that a page exists.

Next: build the explicitly labelled local recipient review UI and exercise the same flow in
an actual browser using approved synthetic composition. Public activation still requires
provider/email/MFA, key custody, access-log redaction, ingress/rate policy, operator approval
and legacy shared-identity/session/request/job cutover acceptance. Known recovery/fencing
expected failures remain unresolved. No merge, deployment, real message/payment or paid
service provisioning occurred.

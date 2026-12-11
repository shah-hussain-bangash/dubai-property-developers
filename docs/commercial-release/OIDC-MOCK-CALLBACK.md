# M1g: mock-only protected membership callback

Date: 11 December 2026. Parent revision: `34b2d6ed736ae122a624ef4ee4c3b19c35835f33`.
This adds an explicitly installed development/test router and HTTPX mock token exchange.
It does not activate real sign-in, enroll identities or change the existing application.
The tested publication revision and CI results are recorded in [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Composition and trust

`core/security/oidc_callback.py` composes the [durable attempt store](OIDC-LOGIN-ATTEMPTS.md),
one code exchange, the [RS256 verifier](OIDC-VERIFICATION.md) and the existing
[membership session issuer](MEMBERSHIP-SESSIONS.md). Session issuance requires a previously
reviewed issuer/subject mapping and current approved membership. Email never selects an account;
unknown subjects fail. Google fixtures do not assert privileged MFA. The integration fixture
explicitly enrolls its synthetic identities before login and uses agent memberships.

`apps/api/app/membership_application.py` exposes an installer, disabled by default. Opt-in
requires development/test, explicit services, exact organization-to-HTTPS-origin mapping,
a trusted organization dependency and a rate guard. Install before application startup.
The installer rejects existing legacy authentication/account routes, repeat installation,
origin/redirect mismatches and unsafe landing paths. It is not called from `main.py`.
Future composition must prevent adding conflicting legacy routes after installation, preserve
host/origin headers at trusted ingress, and review CORS, request limits and access-log redaction.
No client organization, issuer, endpoint, receipt or PKCE verifier selects trust.

| Request | Contract |
| --- | --- |
| `POST /api/v1/membership-auth/start` | Exact same-origin header, `X-DPD-Login: 1`, same-origin fetch metadata when present, no query/body; two-second empty-body read limit. Returns labelled mock authorization URL, not an app session. |
| Authorization URL | Pinned endpoint/client/exact redirect, `openid`, code/query response, fresh durable state/nonce, S256 challenge and five-minute max authentication age. |
| `GET /api/v1/membership-auth/callback` | Bounded query; duplicate/unknown fields and provider errors refused. Exact response `iss`, state, code and browser cookie required before claiming/exchanging. |
| Success | One ID token is cryptographically verified and its receipt-scoped nonce consumed. Existing identity mapping issues an opaque app session. Fixed local 303 landing; no token in response body/URL. |
| Failure/replay | Generic response, no new cookie/session and no code retry. Existing member cookie is preserved; another pending tab's binding is not cleared. |

Browser binding and member cookies use per-organization `__Host-` names, Secure, HttpOnly,
SameSite=Lax, Path=/ and no Domain. Binding lifetime is five minutes; member lifetime follows
the issued session, capped at eight hours. Duplicate protected cookie names/headers fail.
Response headers include no-store, no-cache, no-referrer and an explicit mock mode marker,
including dependency/rate-guard failures. These are server response assertions, **not an actual
browser cookie-policy or sign-in acceptance test**. Binding possession does not replace CSRF
protection for subsequent application writes; no member-session request reader is enabled here.

## Mock exchange and uncertain outcomes

`MockOIDCCodeExchange` accepts only an explicit `httpx.MockTransport`; real transports are refused.
It sends one form POST with authorization code, exact redirect and S256 verifier, using explicit
public-client or `client_secret_basic` authentication. Basic credentials are form-encoded before
HTTP Basic encoding. No environment proxy, redirect following, retry or discovery is used.
Mock transport handlers must remain local test doubles: the type restriction does not audit
arbitrary caller-supplied handler code. A real adapter is a separate reviewed milestone.

Responses require HTTP 200, JSON MIME, no compression, bounded 32 KiB body and a bounded ID token.
Duplicate keys, non-finite JSON values, errors and unsupported token types fail. Access/refresh
tokens are neither retained nor used. Endpoint bodies, codes, credentials and ID tokens are not
returned in errors. Cleanup warnings contain a fixed message only. Exchange has a five-second
total deadline inside a ten-second callback deadline; existing durable transactions are bounded.

State is claimed before exchange; PKCE ciphertext is erased by that transaction. Timeout,
signature failure or uncertain provider outcome never retries the authorization code. Best-effort
receipt-scoped failure cleanup is bounded to two seconds. Cancellation/crash or cleanup loss can
leave an exchanging attempt; start a fresh login. Nonce consumption precedes session issuance,
so an unknown subject may leave a consumed attempt with no session. A lost response after session
commit may leave an unused session until expiry/revocation; replay must not mint another one.
Database attempt/session/audit commit remains the authority, not delivery of an HTTP response.

This narrow profile **requires** the authorization-response issuer parameter. It does not claim
every provider supports that profile. Exact issuer binding follows the
[RFC 9207 response contract](https://www.rfc-editor.org/rfc/rfc9207.html); replay, PKCE and redirect
review also follow the [OAuth security BCP](https://www.rfc-editor.org/rfc/rfc9700.html).
The transport is HTTPX's [mock transport](https://www.python-httpx.org/advanced/transports/).

## Reproduction and evidence

```sh
python -m pytest tests/test_oidc_callback.py -q
python -m pytest tests/integration/test_oidc_callback.py --fixtures-per-test -q
# Only against an approved disposable migrated PostgreSQL database:
RUN_INTEGRATION_TESTS=1 python -m pytest tests/integration/test_oidc_callback.py -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml
```

The local command uses the repository Python environment; set environment variables with the
host shell's syntax. Fixture preflight does not execute database tests. Existing CI runs the whole
integration directory in disposable PostgreSQL on both configured Python versions and rejects
unexpected skips. No schema changes are introduced in M1g; the existing 0013 migration is required.

Automated local tests use generated RSA keys and synthetic provider/attempt/session doubles.
They exercise PKCE/form authentication, token response limits/ambiguity, no-retry failures,
issuer/state/browser checks, cookie/privacy headers, replay, unknown identity, cleanup failure,
origin/host restrictions and opt-in configuration. Five database cases compose real durable
attempts, reviewed enrollment, real signed synthetic tokens and real session persistence through
ASGI HTTP: distinct ownership across two organizations, timeout, bad signature, unlinked subject,
and wrong issuer/missing browser binding. Only provider HTTP is mocked in those database cases.

See [local automated evidence and remaining gates](../verification/oidc-mock-callback-local-2026-12-11.json).
Historical M1f results remain in their own document. Local database skips are not passes.
Manual browser, real provider, MFA and external sandbox acceptance have not run.

## Remaining release gates

No commercial readiness or complete two-organization browser journey is accepted. Next is
provider/key lifecycle composition and legacy authentication cutover planning with tests, followed
by approved provider/MFA acceptance, platform enrollment/recovery and protected session/request/job
integration. Real endpoint discovery/JWKS refresh, secret custody/rotation, backup/key recovery,
ingress abuse limits, cleanup/retention scheduling and callback-log redaction remain unaccepted.
The Google-only identity schema and privileged MFA restrictions remain. Existing recovery/fencing
expected failures and Authlib JOSE deprecation are unchanged. No live provider calls, primary
schema/data changes, merge or deployment occurred; credentials, sources and preview are preserved.

Follow-up: [M1h mock key lifecycle and cutover guard](OIDC-MOCK-KEYS-AND-CUTOVER.md) binds explicit
public-key refresh/expiry/invalidation to the callback verifier and rejects the reverse legacy
installer order. The M1g evidence above remains historical; real sign-in remains disabled.

# M1i: opt-in mock membership sessions, CSRF and logout

11 December 2026. Parent: `d329f2acbdca96428bec1524a737617f604c4a09`.
Publication revision and final CI: [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).
This continues the [mock key lifecycle and composition guard](OIDC-MOCK-KEYS-AND-CUTOVER.md).
It enables no real sign-in, running application routes, business writes or legacy cutover.

## Implemented request boundary

`apps/api/app/dependencies/membership_browser.py` reuses the existing PostgreSQL-backed
`MembershipSessions` verifier/revoker. It creates no second session store and translates no legacy
roles or principals. The callback issuer is exposed as a read-only property; the installer requires
the exact same service instance for callback issuance and request verification/revocation.

`install_mock_membership_auth` remains disabled by default and restricted to development/test.
Session routes additionally require `session_routes_enabled=True`, that service, and an explicitly
supplied dedicated 32–64 byte CSRF HMAC secret. Supplying service/secret without the flag fails.
Validation finishes before application mutation. Existing callback-only callers remain compatible.
No call is added to `main.py`, no environment file changes and no preview restart occurs.

Each request takes the organization from the injected trusted server dependency and checks the exact
configured HTTPS origin against the request URL. Only the current organization's canonical opaque
`__Host-dpd_member_<organization hex>` cookie is accepted. Duplicate protected names (including
malformed bare names), multiple cookie headers, quoted/noncanonical tokens, any Authorization header
and known legacy account/portal cookies are refused. Other organizations' cookie names do not select
authority. Trusted ingress must preserve the reviewed host/scheme; arbitrary forwarded headers are
not a trust source here.

| Route under `/api/v1/membership-auth/session` | Behavior |
| --- | --- |
| `GET /me` | Verifies current durable membership/session and returns organization/user IDs, role, membership version, session ID and expiry, labelled mock. No raw token, issuer/subject or provider credentials. |
| `GET /csrf` | Requires a current valid session and returns a session/origin/organization-bound HMAC token. Never returns the opaque session cookie. |
| `POST /logout` | Requires the correct session cookie, exact Origin and CSRF header; performs scoped durable idempotent revocation, then clears only that organization's membership/binding cookies. No business principal is granted. |

All three routes reject query/body payloads; empty-body reading has a two-second deadline.
Verification/revocation have three-second transport deadlines. Named route responses and handled
dependency errors use the shared private route class in `membership_http.py`: no-store, no-cache,
no-referrer, explicit mock header and generic failures. Unexpected service failures return 503 on
session operations; invalid sessions return 401. Actual ingress/logging/CORS/browser acceptance and
error handling for arbitrary newly mounted routes remain composition work.

## CSRF, current authority and protected route dependencies

The HMAC domain includes a membership-specific version, exact origin, organization ID and opaque
session value. The custom `X-CSRF-Token` header must contain one canonical lowercase 64-character
hex value and pass constant-time comparison. Unsafe methods also require one exact Origin header;
duplicate security headers fail. If present, Fetch Metadata must say `same-origin`, including reads.
The API profile is intended for same-origin fetches, not direct cross-site API navigation. There is
no Referer fallback. Missing Fetch Metadata does not bypass the Origin/token requirement on writes.

The secret must be independently generated and managed, shared only among approved instances and
distinct from OAuth client secrets, PKCE encryption keys and other signing secrets. No default,
persisted source secret, provider secret provisioning or key rotation mechanism is added. Rotating
it invalidates CSRF values; a still-valid session can obtain a fresh value. HMAC tokens have no
independent expiry: business requests always recheck durable session expiry, current membership
version/status, approval, identity mapping and privileged MFA through the existing verifier.

This combines session-bound token and Origin checks with the cookie defenses described by
[OWASP's CSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).
SameSite cookies alone are not treated as CSRF authorization. XSS prevention, a reviewed CORS policy
and actual browser enforcement remain separate acceptance gates.

After installation, trusted composition can use `app.state.membership_mock_session_transport`
(`router`, `get_session`, `get_actor`). The actor contains the verified internal organization, user
and membership version. Request bodies cannot choose these values. Protected business routers must
use `PrivateMockAuthRoute` for private error responses. These dependencies establish current request
identity; they do not implement the commercial permission matrix or make all legacy endpoints safe.
Each future business command must recheck role/version/resource ownership in its own transaction,
since membership can change after request verification. No background-job authority is wired here.
The protected echo route used by tests is synthetic and is not application functionality.

The repository's `verify` and `revoke` now accept an optional expected `organization_id`; the HTTP
transport always supplies it. The first token lookup and subsequent token row query/update include
that tenant scope. A token presented in another organization's namespace cannot read or revoke its
session. Existing internal callers retain their prior optional-argument behavior; new request/job
boundaries must explicitly supply their trusted organization.

## Logout and uncertain outcomes

Logout deliberately does not require business membership to remain valid: with a previously obtained
session-bound CSRF value it can revoke after expiry, membership version change/suspension or an
inactive organization. The revoker scopes the token to that organization and accepts already-revoked
or missing scoped rows idempotently. This operation conveys no permission to read or change business
records. Revocation audit is emitted once by the existing repository transaction.

Only a completed boolean revocation acknowledgment permits 204 and cookie deletion. Failure/timeout
returns generic 503 and preserves cookies; it may be uncertain whether the database committed.
There is no automatic retry. A repeat logout with the same cached CSRF value safely reconciles an
already-completed revocation. External cancellation propagates. Cache deletion or client sign-out
alone is not claimed as server revocation. Other organizations' sessions are unaffected.

## Automated evidence and remaining acceptance

```sh
python -m pytest tests/unit/test_membership_browser.py tests/test_oidc_callback.py tests/unit/test_auth_mode_cutover.py tests/unit/test_membership_sessions.py -q
python -m pytest tests/integration/test_oidc_callback.py --fixtures-per-test -q
# Only with approved disposable PostgreSQL and RUN_INTEGRATION_TESTS=1:
python -m pytest tests/integration/test_oidc_callback.py -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml
```

Forty-two new unit/HTTP cases use synthetic sessions and generated RSA callback tokens. Existing
callback, composition and session tests also run. The thirteen database callback cases now opt into
the actual transport. Six new cases cover two owned organizations through me/CSRF/protected actor/
durable idempotent logout, cross-organization token rejection, and current version/suspension/
organization/expiry changes while preserving the ability to revoke. The fixture registers every
shared setup/enrollment/attempt dependency. Local database skips are not passes.

See [local automated evidence](../verification/membership-mock-transport-local-2026-12-11.json).
ASGI/TestClient checks do not prove actual signed-in browser, provider/MFA or full customer journey
acceptance. No schema migration is introduced. Existing recovery/fencing expected failures and
dependency/resource warnings remain visible. Next: exercise membership-scoped business permissions
and invitation/onboarding requests through these dependencies, while provider/MFA, platform recovery,
frontend/ingress and actual legacy/request/job cutover remain pending. Nothing merged or deployed;
no primary data, live provider/messages/payments, credentials, knowledge sources or unrelated work changed.

Follow-up: [M1j mock staff management](MEMBERSHIP-MOCK-MANAGEMENT.md) retains the session ID in the
internal actor and rechecks durable authority inside owner-only invitation/membership transactions.
The M1i results above remain historical; real provider/browser and actual cutover acceptance remain pending.

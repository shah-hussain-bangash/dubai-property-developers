# M1e: staged cryptographic ID-token verification

10 December 2026. Parent: `69d130aee7dadae0cd6a45a07119ece7e14fb3d4`.
This supplies a cryptographic producer of `VerifiedOrganizationIdentity` for the staged
[enrollment](IDENTITY-ENROLLMENT.md) and [session](MEMBERSHIP-SESSIONS.md) contracts. It is not a
complete OAuth client, actual provider/MFA acceptance or enabled sign-in. No routes, real keys,
realm configuration, provider calls, identity migrations or production nonce store are installed.

## Signature and claim boundary

`OIDCIDTokenVerifier` uses the existing Authlib 1.x JWT implementation and cryptography RSA public
keys. Verification accepts only compact RS256 JWS with the configured issuer/client and a known
key ID from an immutable server-supplied public JWKS snapshot. It rejects unsigned/HMAC/JWE tokens,
other token types, embedded keys, remote key URLs, critical/unknown headers, duplicate JSON members,
noncanonical base64url, oversized input and non-finite numeric claims. Parsing a header selects only
an already trusted key; parsed payload data becomes authority only after signature verification.

The accepted profile is deliberately narrower than all possible OIDC implementations: `typ=JWT`,
RSA 2048–4096 bits with exponent 65537, exact issuer, bounded audience list/authorized-party rules,
required subject/nonce/issue/expiry/authentication times, no future events, expiry strictly after
now, token lifetime at most one hour and authentication under five minutes old. Optional not-before
must be current. No email, claimed app account, organization, role or privilege is returned.
The result carries exact issuer/subject and validated authentication/MFA timestamps only.

This follows the validation boundary in [OIDC Core](https://openid.net/specs/openid-connect-core-1_0.html#IDTokenValidation)
and uses algorithm selection plus post-decode claim validation described by
[Authlib](https://docs.authlib.org/en/stable/jose/jwt.html). These references do not certify the
application or establish acceptance of a hosted provider.

## Trusted key snapshots and one-time state

Public key snapshots require explicit fetched/expiry times with validity at most one hour.
Duplicate key IDs/private key material are refused. Non-RS256/non-signing keys are not selected;
certificate metadata does not replace the pinned RSA public parameters. Unknown keys and expired
or future snapshots fail closed without network fetching. Rebuilding with a reviewed rotated
snapshot can remove old keys; this does not instantly update other instances or revoke opaque
sessions already issued. Trusted discovery/JWKS retrieval, TLS/issuer binding, bounded refresh,
compromise handling and durable session revocation remain operational integration gates.

A mandatory `NonceConsumer` checks provider/client/attempt/browser binding and consumes the attempt
atomically once. The verifier validates token signature/claims before calling it, applies a two-second
deadline, then checks the returned context's issuer/client, hashed nonce, creation/expiry and token
issue time. All key/token/authentication/MFA/time conditions are checked again after that await.
Every login attempt is bounded to five minutes. Provider/store errors, missing state, replay,
wrong browser binding and uncertain timeout return one sanitized authentication failure.

There is **no production nonce consumer or attempt-creation endpoint in this slice**. The
in-memory consumer in `tests/oidc_test_support.py` is a test double using a local asyncio lock;
it does not prove persistence, multi-process atomicity or failover safety. A production adapter
must generate unique unpredictable nonce/state/PKCE values, bind attempts to a protected server
browser session and exact provider/client/redirect context, persist hashed bindings/nonces and
enforce expiry/one-use across instances. Callback inputs must never supply a preapproved context.
After failed/uncertain consumption, start a new login attempt rather than replaying an old one.

Authorization-code exchange, exact redirect policy, PKCE/state creation, cookies/CSRF, callback
transport and account recovery are still unwired. ID tokens belong at that verified callback
boundary; protected APIs use membership-bound app sessions, not arbitrary bearer ID tokens.

## MFA is explicit and off by default

Without `TrustedMFAMapping`, even signed generic `acr`, `amr` or MFA-like fields yield no MFA
assertion. Google MFA mapping is explicitly refused. For a future reviewed realm, opt-in mapping
requires an allowed ACR, at least two configured AMR factor labels and a separate signed
provider-owned timestamp claim. That event must be no later than verified authentication and
under five minutes old. Invalid present assurance/time data is refused; missing event timestamp
does not silently become MFA. Do not reuse token issue/authentication time as an MFA timestamp.

The test claim `dpd_mfa_verified_at` is an application-specific example, **not a standard or
assumed native Keycloak claim**. A real provider must derive it from a locked server authentication
flow, never editable user attributes, and prove its freshness/step-up behavior with actual test
accounts before activation. [Keycloak step-up guidance](https://www.keycloak.org/docs/latest/server_admin/index.html#_step-up-flow)
describes configurable assurance/freshness policy; an ACR label alone is not this application's
MFA acceptance evidence. No real realm/mapper was configured or accepted here.

The identity schema and initial-enrollment policy remain Google-only. Keycloak-shaped signed
fixtures exercise this standalone verifier; they cannot create Keycloak identity mappings in
the current database. Extending that policy/schema requires a separate review. The database
journey instead uses locally generated keys with Google-shaped non-MFA claims and seeded agent
memberships. Privileged operator assurance remains a synthetic fixture prerequisite. This is
not Google signature, privileged owner sign-in, hosted Keycloak or browser acceptance.

## Verification and remaining gates

```sh
python -m pytest tests/unit/test_oidc_verification.py tests/unit/test_identity_enrollment.py -q
# Safe local preflight without running database fixtures: both tests must list setup_case.
python -m pytest tests/integration/test_oidc_enrollment.py --fixtures-per-test -q
# Only with RUN_INTEGRATION_TESTS=1 and an approved disposable DATABASE_URL:
python -m pytest tests/integration/test_oidc_enrollment.py -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
```

Keys are generated in test memory; no private key or real token is committed. Tests verify real
RS256 signatures and adversarial claims/headers/serialization, key rotation, concurrent replay,
browser/provider binding, delayed expiry, bounded nonce-store failure and explicit MFA mapping.
The disposable database flow verifies signed synthetic tokens → initial enrollment → distinct
agent sessions in two organizations, plus refusal before enrollment for an invalid signature.
[Local evidence](../verification/oidc-verification-local-2026-12-10.json) and PR #87 distinguish
actual passes, local database skips and final-revision CI.
The initial CI run at `ca19f66fd8b21d9d4606d91f3895e0dc143ff8be` exposed a missing transitive
`setup_case` fixture registration, so neither new database case ran. The integration module now
registers it explicitly; the fixture preflight above lists the dependency for both cases. Final CI
must execute the cases successfully before claiming the signed-token database journey passed.

The existing `authlib>=1.9.1,<2.0` dependency is unchanged. Its JOSE module emits a deprecation
warning recommending joserfc; keep it visible and migrate/retest before removing the 2.0 bound.
This milestone does not change dependencies or suppress that warning.

Next: durable browser-bound nonce/PKCE lifecycle and callback composition, reviewed platform
enrollment/recovery, trusted key refresh and actual provider/MFA acceptance. The mandatory legacy
sign-in/session cutover gate remains: do not add primary identity bindings until those routes and
old credentials are gated/reconciled. No merge, deployment, primary migration, paid provisioning,
live message or payment occurred.
The subsequent [M1f PostgreSQL adapter](OIDC-LOGIN-ATTEMPTS.md) supplies staged durable nonce/
PKCE attempt storage and exchange receipts; actual callback/provider transport remains disabled.

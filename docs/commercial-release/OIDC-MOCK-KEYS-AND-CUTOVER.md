# M1h: mock public-key lifecycle and authentication composition guard

11 December 2026. Parent: `6779300ec887980c5d979e0c6cbfe0012c3c8cc8`.
Publication revision and final CI: [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).
This continues the [mock callback](OIDC-MOCK-CALLBACK.md); real authentication remains disabled.

## Implemented: explicit mock public-key lifecycle

`core/security/oidc_key_registry.py` adds `MockOIDCKeyRegistry` and immutable per-organization
`MockOIDCKeySource` configuration. Configuration pins provider epoch, issuer, client, exact redirect,
exact HTTPS key endpoint and a 30–3,600 second snapshot lifetime (default 300). Binding a verifier
factory requires the complete callback provider map to match exactly, including configuration IDs.
Sources are copied; no token, query, email or header selects the key endpoint or tenant.

Only explicit `httpx.MockTransport` is accepted. A trusted composition operation calls
`refresh(org, expected_generation=...)`; it makes one pinned GET with a five-second total deadline,
no environment proxies, redirects, authentication cookies or retry. It shares the callback's bounded
JSON response reader in `oidc_mock_http.py`: HTTP 200, JSON MIME, identity encoding, at most 32 KiB,
no duplicate keys/non-finite numbers. No real discovery, network fetch or scheduled refresh is added.
Mock handler code is supplied by the trusted caller; transport type alone cannot audit its behavior.

The narrow JWKS profile has only a `keys` top-level member and public JWK fields
`kty`, `kid`, `n`, `e`, `alg`, `use`, `key_ops`. Private material, remote key URLs, certificate metadata
and arbitrary extra metadata are refused. The existing RS256 verifier validates supported public
RSA keys, key count, IDs, algorithm/use and strength. Public JSON is serialized into the snapshot;
each verifier receives a fresh parsed copy. No private signing, encryption or client keys are stored.

| Operation | Observable behavior |
| --- | --- |
| Initial state | Keys unavailable; no built-in/default key or disk fallback. |
| Refresh claim | Compare the expected generation; one in-flight fetch per organization. Advance generation and clear prior authority before I/O. Stale/invalid expectations do not evict a valid snapshot. |
| Refresh success | Install only after full validation and generation/lifetime rechecks. Lifetimes begin before the fetch, using UTC and monotonic deadlines; slow responses and wall-clock rollback cannot extend the elapsed lifetime. |
| Failure/cancellation | Old keys stay unavailable; no retry/stale fallback. Cancellation propagates and releases the in-flight reservation. A fresh explicit refresh is required. |
| Invalidate | Advance the organization generation and discard its snapshot. A late fetch cannot reinstall it. Other organizations remain independent. |
| Verify | Unknown `kid` fails without fetching. Previously constructed verifiers check current generation/expiry before and after durable nonce consumption. An interrupted consume can burn state but cannot return identity proof. |

`status` exposes generation, availability, expiry and a SHA-256 public snapshot fingerprint, without
raw keys or endpoints. The registry belongs to one event loop; cross-loop mutation/verification is
refused. It is a volatile, per-process verification cache, **not a durable cluster-wide revocation
authority**. Restart requires explicit preload. No startup/readiness integration is enabled.

The [OIDC signing-key rotation section](https://openid.net/specs/openid-connect-core-1_0.html#RotateSigKeys)
describes key IDs and overlapping published keys. The local test rehearses overlap, rotation and
removal. This mock deliberately requires an explicit refresh instead of fetching on unfamiliar tokens;
provider-specific refresh scheduling, bounded miss refresh, cache metadata and interoperability remain
future acceptance work. See HTTPX's [mock transport contract](https://www.python-httpx.org/advanced/transports/).

Invalidating provider keys does not revoke existing app sessions or identity proof already returned
before invalidation. A session transaction may already be in progress. Incident response must separately
revoke affected durable sessions, gate issuance/requests/jobs and propagate policy across instances.
Those controls and simultaneous issuance/invalidation acceptance are not delivered by this cache.
The PKCE AES keyring, client secret custody, secure backups and independent key recovery are unchanged.

## Implemented: reject mixed authentication installers

The membership mock installer already rejected pre-existing legacy account/sign-in routes.
Inspection found the reverse installation order could add legacy routes afterward. The legacy
`install_browser_auth` now rejects the membership installation marker or reserved membership route
prefix before changing middleware/routes. Regression tests exercise both actual installer orders,
an unmarked reserved route and disabled installers; failure leaves the app unchanged.

This is an accidental-composition guard, not a completed cutover or proof that arbitrary manually
mounted routes are safe. No legacy identity, role, approval, session, credential or source was changed.
No new routes are mounted in `main.py`; the existing preview remains unchanged.

## Planned: mandatory legacy cutover acceptance

Before enabling membership authentication, inventory the actual Python legacy Google/account routes,
API token principals, portal sign-in/role stores, identity links, sessions and worker consumers. The
legacy identity table is shared; an installer guard does not isolate two separate app processes.
Record exact revisions, schema heads, counts, owners and approved target configuration. The primary
upgrade helper remains pinned to its separately reviewed 0010 target; M1h introduces no migration.

Rehearse explicit issuer/subject enrollment, approved memberships, platform enrollment/recovery and
privileged MFA. Never infer account links from email or automatically promote legacy roles. Implement
and verify member-session request readers, CSRF, logout, revocation and membership-version checks
across requests and jobs before exposing the new surface. Drain legacy callbacks and authority-bearing
work, reconcile records, revoke legacy sessions and gate old routes atomically under the approved
operational plan; demonstrate both new-mode acceptance and old-mode rejection in isolated accounts.

Rollback must retain a write gate until authority and session state are reconciled. Do not automatically
reopen old sign-in, resurrect revoked sessions or downgrade to demo principals. Real provider/MFA,
browser/ingress, multi-instance policy propagation, key/backup recovery and customer sign-off remain
pending. No configuration, primary database or deployment change is authorized by this checklist.

## Automated evidence and reproduction

```sh
python -m pytest tests/unit/test_oidc_key_registry.py tests/unit/test_auth_mode_cutover.py tests/unit/test_browser_application.py tests/test_oidc_callback.py -q
python -m pytest tests/integration/test_oidc_callback.py --fixtures-per-test -q
# Only with approved disposable PostgreSQL and RUN_INTEGRATION_TESTS=1:
python -m pytest tests/integration/test_oidc_callback.py -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml
```

Unit/HTTP tests use generated signing keys, synthetic subjects, mock endpoints and injected clocks.
The existing five PostgreSQL callback cases now preload/bind the key registry; two added cases verify
rotation requires explicit refresh before new owned sessions, and invalidating one tenant's keys
leaves the other's owned callback working. Existing app sessions remain valid after ordinary key
rotation; this is verified without claiming compromise-response revocation. ASGI HTTP is not an
actual browser or real-provider acceptance test. Fixture preflight does not execute a database.

See [local automated evidence, skips and remaining gates](../verification/oidc-mock-keys-local-2026-12-11.json).
Manual browser/provider/restore acceptance has not run. Existing recovery/fencing expected failures
and dependency/resource warnings remain visible; no warning suppression or test exceptions were added.
Next: protected membership-session requests, CSRF and logout using these staged contracts, followed
by approved provider/MFA and actual legacy cutover acceptance. No merge, deployment, live provider
call, message/payment or primary migration occurred.

Follow-up: [M1i opt-in mock membership transport](MEMBERSHIP-MOCK-TRANSPORT.md) now composes scoped
current-session reads, CSRF and durable logout with the callback service. The M1h results above remain
historical; business permissions, actual provider/browser acceptance and legacy cutover remain pending.

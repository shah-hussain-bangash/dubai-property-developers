# M1m: local recipient review UI

11 December 2026. Parent: `5e2cdd1780d2dd61b01590fd63a1992c401223aa`.
Publication and exact CI results: [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).
This completes the local review-page integration point from
[protected mock acceptance](RECIPIENT-MOCK-ACCEPTANCE.md).

## Explicit local composition

The existing `install_mock_recipient_auth` accepts `review_page_enabled=True` only with
explicitly enabled development/test recipient transport. It mounts a self-contained HTML
page at the reviewed `landing_path` (default `/recipient-review`) after validating the
complete installer configuration. The page remains off by default; application startup does
not mount it. Root/API/occupied paths and invalid page flags fail before partial installation.
Trusted host/organization, rate dependency and recipient credential-boundary checks apply to
both the page and existing API. Query parameters are refused; URL fragments are not imported.

The page uses the existing same-origin `/intent` and `/accept` contracts. It shows the mock
scope, status, expiry, masked invitation-token input and a deliberate confirmation button.
A status read or OAuth callback never accepts an invitation. Ready state and a correctly
shaped supplied token enable the button; expiry clears the field and blocks submission.
Accepted state requires a fresh, separately reviewed member sign-in and creates no session.
There is no link to a legacy sign-in page that could imply identity/session compatibility.

Submission locks synchronously before the request. An eight-second client timeout, transport
failure or unexpected response is an uncertain result: the page clears the field, hides the
form, prohibits a second submission, and asks for operator audit reconciliation. It never
retries acceptance automatically. A server transaction can still finish after the browser
times out; the previous milestone's committed-but-unacknowledged database case remains relevant.
A safe status-read button can retry reads before submission. No background polling is added.

Assets are self-contained. Hash-based CSP permits only the exact inline script/style and
same-origin connections, and blocks framing, base URL changes and form navigation. Responses
are private/no-store/no-referrer, with nosniff and denied camera/microphone/location permissions.
Script updates use text content, not supplied HTML. No token, CSRF value or code is written to
local/session storage or URL. Recipient HttpOnly cookies remain managed by the existing backend.
Fields are labelled, status updates announced, focus visibly outlined, and layout wraps at
375px without horizontal overflow. This is limited evidence, not a full accessibility audit.

## Automated checks

```text
python -m pytest tests/unit/test_recipient_review.py tests/unit/test_recipient_flow.py tests/unit/test_membership_browser.py -q
python -m pytest tests/integration/test_recipient_flow.py tests/integration/test_recipient_migration.py -q
python -m ruff check .
python -m ruff format --check .
python -m mypy agents core tools integrations schemas database knowledge workflows apps/api apps/worker
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml
python -m scripts.maintenance.check_recipient_browser --browser-executable /absolute/path/to/chrome --output-dir /new/evidence/directory
```

The first command includes twelve new page/security cases. They check opt-in/default-off,
no acceptance during page reads, exact CSP hashes, authentication/host/query refusal and
collision/partial-installation guards. The new database case reads the page alongside a
real durable ready intent, confirms it stays pending, accepts explicitly, and confirms that
cleared cookies cannot read the intent. Existing database cases are retained. Run database
fixtures only in the existing disposable integration setup, never customer storage.

The standalone browser command uses existing development dependencies and an explicitly
selected Chromium binary. It creates its own profile, TLS certificate, loopback-only server,
synthetic review/identity and signed mock exchange. The certificate exception applies only
to that disposable test process. It does not connect to an identity provider or visit the
mock provider authorization URL. It closes its browser and server after the run.

**Browser persistence is deliberately simulated in memory.** The test checks real HTML,
JavaScript, HTTPS requests, secure cookies and signed-token verification, with a fake
redemption side effect. Its screenshots and six scenarios are local browser evidence;
they do not prove PostgreSQL commit durability. Existing/new disposable-database CI cases
verify that boundary separately. A single real-browser-plus-PostgreSQL journey remains a gate.

The six browser scenarios cover no intent, desktop/mobile ready state, duplicate submission,
uncertain provider response without retry, client expiry and absence of external tab requests,
script exceptions, token-bearing URLs or browser storage. Evidence outputs are
`recipient-browser-report.json`, `recipient-ready-desktop.png`, `recipient-ready-mobile.png`
and `recipient-accepted-desktop.png` in the caller-selected output directory.
See [local results and evidence provenance](../verification/recipient-review-ui-local-2026-12-11.json).
The [browser report](../verification/recipient-review-browser-local-2026-12-11.json) records its exact scope.
Screenshots: [desktop ready](../verification/screenshots/recipient-review-dec11/recipient-ready-desktop.png),
[mobile ready](../verification/screenshots/recipient-review-dec11/recipient-ready-mobile.png), and
[accepted](../verification/screenshots/recipient-review-dec11/recipient-accepted-desktop.png).

## Remaining acceptance

Next: compose the local review page and fresh normal member sign-in with the disposable
durable database in one browser journey, retaining separate profiles and explicit operator
approval. Main/public mounting, provider email/MFA, key custody/restore, ingress/log redaction,
legacy identity/session/request/job cutover and recovery/fencing gaps remain pending.
No public activation, primary database change, external message/payment, paid provisioning,
merge or deployment is part of this change. Earlier milestone reports remain historical.

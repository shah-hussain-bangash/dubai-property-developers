# M1n: durable recipient-to-member browser journey

11 December 2026. Parent: `36c605f1eeb3e684189f221dc09767479321d401`.
Exact publication and CI results: [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).
This verifies the [local review UI](RECIPIENT-REVIEW-UI.md) against real disposable PostgreSQL,
then requires fresh normal member sign-in. It adds test composition, reproducible local
execution and CI evidence; application/runtime mounting and authentication policy are unchanged.

## What is now exercised together

Two actual Chromium cases cover separately reviewed agent and auditor organizations. They
reuse the existing fictional organization/account/invitation fixtures, durable PKCE/intent
repositories, atomic redemption coordinator, identity mappings and membership sessions.
Issuer/subject/email are deliberately repeated across tenants. Provider exchanges are
`httpx.MockTransport` with locally generated real RSA signatures; platform/operator MFA is
a direct synthetic assertion. No Google/provider browser login or real MFA acceptance occurs.

For each case, the browser:

1. Opens the real review page on an ephemeral HTTPS loopback server, starts one reviewed
   fictional invitation, and receives the mock recipient callback. No code exchange or
   session is granted at callback time. A matching normal browser-binding cookie is supplied
   deliberately: the normal callback still refuses the recipient profile/state before exchange.
2. Enters the fictional invitation token and submits twice. Only one signed recipient exchange
   and real database redemption occur. Invitation, member, initial identity and audits commit
   through the existing coordinator. Recipient cookies clear, and a protected member read is
   still denied: acceptance itself does not issue a member session.
3. Starts normal member sign-in with a separate client, redirect, fresh state and nonce. Its
   signed mock callback issues a real database session for the same reviewed target account.
   The browser reads the real protected `/session/me` API and sees the expected organization,
   user, membership version and agent/auditor role in a **test-only** member landing shell.
4. Replays the consumed normal callback; no second exchange/session replaces the valid session.
   It also renames the raw session under the other organization's cookie name; the other
   organization's API refuses it. The original scoped session remains valid.
5. Obtains the real session-bound CSRF value and logs out. Cookies clear and protected reads
   fail. A fresh engine/session-store instance independently refuses the revoked token.

Independent database reads confirm the accepted intent, consumed recipient/member attempts,
cleared PKCE, owned identity, review-linked audit, hashed session token and durable revocation.
The other organization's pending recipient remains unchanged. The report contains synthetic
record IDs for traceability; raw invitation/session tokens and OAuth codes are excluded.

The member landing shell is a fixture, not the dashboard or a new customer-facing member UI.
Its static HTML can be reached after a callback redirect; actual identity data comes from
an authenticated same-origin API fetch. This preserves existing Fetch Metadata protection
without treating a navigation response as a same-origin data request. The screenshot is
explicitly labelled fictional and must not be presented as product dashboard acceptance.

## Reproduction

Windows, from the repository root, using existing Docker and Chromium:

```powershell
./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable /path/to/python.exe -BrowserExecutable /path/to/chrome.exe -OutputDirectory /new/evidence/directory
```

The wrapper uses the **cached** `pgvector/pgvector:pg16` image with `--pull never`, a unique
label/name, random generated password and an automatically allocated `127.0.0.1` port. It
mounts no host data and migrates only the freshly created `dpd_recipient_browser` database.
A separate empty Docker configuration avoids existing registry credentials. Cleanup checks
the exact container ID and ownership label, then stops that container; `--rm` removes its
anonymous database storage. Existing containers, images, primary data and previews are preserved.
Process environment settings are restored. A new output directory is required.

The seven unit guard cases require explicit integration/disposable flags, development/test
mode, a loopback database from the narrowly allowed disposable profile, and an existing
browser executable. The CI-only `dubai_ai` database is accepted only inside GitHub Actions.
Do not point these fixtures at customer or ordinary development storage.

For an already prepared disposable CI environment:

```text
python -m pytest tests/unit/test_recipient_durable_browser_guard.py -q
python -m pytest tests/browser/test_recipient_durable_browser.py -q --junitxml=recipient-browser-results.xml
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml
```

The browser command requires `RUN_INTEGRATION_TESTS=1`, `RUN_RECIPIENT_DB_BROWSER_TESTS=1`,
`RECIPIENT_BROWSER_DISPOSABLE_DB=1`, `RECIPIENT_BROWSER_EXECUTABLE`, and the disposable test
`DATABASE_URL`. `RECIPIENT_BROWSER_OUTPUT` selects the new report/screenshot directory.
Existing development dependencies include the required TLS, ASGI and WebSocket libraries.
Profiles and certificates are disposable; certificate exceptions apply only to those test
browser processes. Access logs and background networking are disabled in the fixture.

CI's existing Python 3.12 PostgreSQL job now runs these two browser cases after its normal
integration suite. It discovers the installed Chrome binary and fails if unavailable. An
additional XML guard requires exactly two executed cases and no skips. Reports and screenshots
are uploaded as `recipient-durable-browser` for seven days. Python 3.15 retains the ordinary
database suite; the general backend run intentionally skips the explicitly opt-in browser cases.

## Evidence and remaining gates

[Local verification](../verification/recipient-durable-browser-local-2026-12-11.json) separates
normal backend results, actual browser/database execution and earlier failed fixture attempts.
The [two traceable journeys](../verification/recipient-durable-browser-journeys-local-2026-12-11.json)
include organization/user/review/invitation/intent/identity/audit/session references and outcomes.
Screenshots show [ready review](../verification/screenshots/recipient-durable-browser-dec11/agent-ready.png),
[agent member fixture](../verification/screenshots/recipient-durable-browser-dec11/agent-member.png)
and [auditor member fixture](../verification/screenshots/recipient-durable-browser-dec11/auditor-member.png).

No application blocker required a production-code fix. Fixture failures exposed shared Windows
temporary-folder permissions, Chromium's long profile path and a landing page that initially
required same-origin navigation metadata. The wrapper now owns its pytest folder, Chromium uses
a new short profile, and the fixture shell loads protected data through a same-origin request.
Server shutdown is bounded. Earlier failed runs are not counted as passes; their temporary
databases were removed, and the corrected exact journey was rerun successfully.

Next: durable browser interruption/revocation/suspension cases and operator reconciliation.
Real provider/email/MFA, ingress and access-log policy, independent key recovery, platform
recovery, legacy identity/session/request/job cutover and full organization lifecycle remain
gates. Four known local recovery/fencing expected failures and the database publication-gap
expected failure remain visible. No public activation, primary migration, real message/payment,
paid provisioning, merge or deployment occurred.

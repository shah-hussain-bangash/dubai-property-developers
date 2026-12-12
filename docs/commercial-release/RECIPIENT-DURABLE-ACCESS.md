# M1o: durable browser access changes and interrupted acceptance

11 December 2026. Parent: `8ae54dfabc50173aa55f3ab41a344c2047596fa6`.
Exact publication and CI outcomes: [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).
This extends the [durable browser journey](RECIPIENT-DURABLE-BROWSER.md) with three negative
and recovery cases. Application authentication policy, runtime mounting and primary data are unchanged.

## Actual browser and database cases

All cases use real Chromium, loopback HTTPS, freshly migrated disposable PostgreSQL,
the existing controlled redemption coordinator and durable session stores. Provider exchanges
use signed local mock tokens; owner/platform MFA is a directly trusted synthetic fixture.
Mutations use the existing owner HTTP API with real session-bound CSRF and current authority checks.
No owner role is granted to the recipient as part of a test mutation.

| Case | Trigger and observed behavior | Independent evidence |
| --- | --- | --- |
| Invitation revoked after browser-ready state | Owner revokes version 1 to version 2. Recipient confirmation cannot create access; the form clears and blocks submission. Reload and forced direct acceptance replay are refused. | Invitation remains revoked, intent failed, one revocation audit; no target member, identity, redemption audit or session; other organization unchanged. |
| Existing member suspended and reactivated | Owner suspends version 1 to version 2. Existing browser session immediately loses API access. Reactivation at version 3 does not restore the version-1 token; fresh normal sign-in creates a different session at version 3. | Membership active/version 3, session rows at versions 1 and 3; old token stays invalid and fresh session is logged out. A fresh engine independently refuses both old/logged-out tokens. |
| Successful commit followed by truncated HTTP acknowledgement | Test-only ASGI transport cuts the response body after the real coordinator and intent transaction have completed. The browser displays an uncertain result, clears the token, creates no member session and never resubmits automatically. | Independent test-side audit inspection finds one accepted intent/member/identity and one matching review-linked redemption audit. Fresh normal sign-in recovers existing owned access, then logs out; no second redemption. |

Revocation is checked authoritatively inside redemption. A ready recipient can perform one
signed mock exchange before the revoked invitation is rejected; this slice does **not** claim
zero provider exchanges after revocation. The resulting intent is terminal and direct retry
does not exchange again. There are no real provider calls in these tests.

The interruption fault exists only in the test application composition. It sends an incomplete
JSON success response and closes that transport after commit; persistence and redemption are
not mocked. The real page catches the transfer/JSON failure. The test verifies committed records
before fresh sign-in. It does not compensate, delete, repeat redemption or automatically grant
a session. This is a lost-acknowledgement case, not process/power-loss or independent backup acceptance.

Audit reconciliation here is **test-side record inspection** against a trusted fixture plan.
No new operator inspection UI, decision endpoint or production approval workflow is implemented.
Those remain a separate deliverable. The member landing page remains a labelled fixture shell,
with identity data obtained through the existing protected same-origin API.

## Reproduction and CI

The existing local wrapper now runs the complete five-case suite (two happy paths plus three
access/interruption cases), creates only its own cached-image database and closes its browser,
servers and labelled temporary container after execution:

```powershell
./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable /path/to/python.exe -BrowserExecutable /path/to/chrome.exe -OutputDirectory /new/evidence/directory
```

Use a fresh output directory. The disposable loopback/environment guards and exact ID/label
cleanup from M1n are retained. Do not direct these fixtures at primary or ordinary development storage.
The opt-in suite can also be run in the already prepared disposable integration environment:

```text
python -m pytest tests/browser -q --junitxml=recipient-browser-results.xml
python -m pytest tests/unit/test_recipient_durable_browser_guard.py tests/browser -q
python -m pytest --cov --cov-report=term --junitxml=backend-results.xml
```

The first command requires the M1n disposable database flags, installed Chromium path and test
`DATABASE_URL`. Without explicit opt-in, the general backend suite records five browser skips;
these are not passes. The standalone local run and dedicated CI step establish actual execution.
CI now requires **all five exact case names**, no duplicates and no skips, then uploads XML,
reports and screenshots as `recipient-durable-browser` with seven-day retention. Existing
normal database checks and their unexpected-skip guard are retained.

[Local verification](../verification/recipient-durable-access-local-2026-12-11.json) records the
normal backend results separately from the actual five-case browser/database run.
[Scenario traces](../verification/recipient-durable-access-scenarios-local-2026-12-11.json)
retain synthetic organization/user/review/invitation/intent/audit/session references and outcomes.
Screenshots: [revoked invitation](../verification/screenshots/recipient-durable-access-dec11/revoked-no-access.png),
[suspended member](../verification/screenshots/recipient-durable-access-dec11/suspended-no-access.png),
[uncertain acknowledgement](../verification/screenshots/recipient-durable-access-dec11/interrupted-unknown-outcome.png).
Raw invitation/session tokens, OAuth codes and signing keys are excluded from these reports.

Explicit browser network counts require one acceptance POST for suspension/interruption; the
revocation case allows exactly two only because it deliberately forces one direct replay.
Backend deduplication cannot mask an accidental UI retry.

No application blocker was observed that required an authentication-policy fix. Current
revocation, membership versions, explicit confirmation and uncertain-outcome behavior passed
the real browser/database checks. Public activation, real provider/email/MFA, ingress/log policy,
independent recovery, platform/legacy cutover and complete organization lifecycle remain pending.
The four known local recovery/fencing expected failures and database publication-gap expected
failure remain visible. No merge, deployment, primary migration, real CRM/email/message/payment
or paid provisioning occurred.

Next: a reviewed operator outcome-inspection/reconciliation surface for uncertain invitations,
with explicit authority and no automatic re-exchange or session issuance.

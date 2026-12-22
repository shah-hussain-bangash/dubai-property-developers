# M1s: durable operator review page and browser acceptance

11 December 2026. Connects the [durable operator-session foundation](OPERATOR-DURABLE-SESSIONS.md)
to the [protected outcome page](INVITATION-OUTCOME-REVIEW.md) through an explicit local installer.
Identity/MFA assertions and the identity provider remain synthetic. No production activation occurred.

## Explicit composition

`install_local_durable_operator_review` is disabled by default and rejects production.
It requires trusted storage, the exact installed recipient flow, reviewed operator access,
trusted organization routing/origins, a rate guard and a dedicated CSRF key. Each operator
access plan must match the recipient review's organization, operator UUID, review UUID and
review window. The existing durable repository and outcome authority checks are reused.
Incomplete or mismatched configuration fails before any new route is mounted.

The result exposes the durable authentication repository and outcome service to trusted
local composition. It adds only the existing inspection API and, on separate explicit opt-in,
the existing HTML page. There is no credential-issuance, refresh, login or recovery endpoint.
Application startup does not select this installer. Tests issue credentials only through
trusted fixture setup after supplying the reviewed synthetic operator/MFA assertion.

## Actual browser journeys

Two real Chromium/HTTPS/PostgreSQL cases now replace the earlier single mock-authenticated
operator case. Each uses its own new fixture and separate recipient/operator browser profiles:

1. The recipient accepts a reviewed invitation. A test-only transport fault interrupts the
   response after the real acceptance commit; the page reports uncertainty and cannot retry.
2. The operator page rejects missing authentication and a durable credential issued for the
   other organization. No inspection audit is created by either denied read.
3. The correct durable credential opens the actual page. It reads the committed acceptance
   and refreshes once, appending two inspection audits in total. SQL confirms one redemption,
   its accepted membership, one operator-session issue audit and no recipient member session.
4. In one case, an independent repository instance revokes the operator session twice.
   SQL records one revocation audit. In the other, the controlled server clock reaches the
   session's exact expiry; independent durable verification denies it without a revoke audit.
5. Refresh hides the old result and reports unavailability. A new page load is also denied.
   SQL confirms that inspection audits remain at two and no access or redemption was repeated.
6. The recipient signs in normally in its separate profile and logs out. The other tenant's
   invitation/membership remains unchanged. Owned operator-session fixture rows are removed
   before the parent fixture tears down its accounts.

Sanitized reports link the review, operator-session UUID, authentication audit UUIDs and
inspection audit UUIDs. They contain no raw credentials, invitation tokens, code/state or
identity-provider subjects. Screenshots show actual synthetic local UI states:
[acceptance recorded](../verification/screenshots/durable-operator-accepted-2026-12-11.png),
[revoked](../verification/screenshots/durable-operator-revoked-2026-12-11.png), and
[expired](../verification/screenshots/durable-operator-expired-2026-12-11.png).

The five other existing browser cases remain unchanged. CI now requires all seven exact
case names and rejects skips. This acceptance uses the durable verifier for both operator
scenarios; the other five remain regression coverage of their existing mock compositions.

## Reproduction and evidence

```powershell
python -m pytest tests/unit/test_operator_composition.py tests/unit/test_invitation_outcomes.py tests/unit/test_operator_session_review.py -q
```

Run the [disposable database/browser wrapper](INVITATION-OUTCOME-REVIEW.md#reproduction-and-evidence)
with existing Python/Chromium executables and a new output directory. It creates and migrates
only its owned loopback database, executes seven actual browser cases and the retained 29
focused database checks, then removes only that database. No primary database is used.

The [local evidence record](../verification/operator-durable-review-browser-2026-12-11.json)
contains commands, counts, both durable browser traces and tested source hashes. The exact
published revision and final CI results are recorded in
[PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Remaining gates

Real identity/MFA verification, platform enrollment/reauthentication/recovery and approved
external-provider acceptance remain pending, as do legacy/request/job cutover and the existing
recovery/fencing/publication-gap expected failures. Session verification applies at request
admission; later revocation does not cancel an already admitted business operation. Old visible
data is hidden on failed refresh, not by server push. No merge, deployment, primary migration,
real provider call, customer message, paid provisioning or live payment occurred.
The next bounded slice is reviewed local operator reauthentication/recovery controls, without
exposing credential issuance or claiming external MFA acceptance.

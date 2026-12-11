# M1p: protected local invitation outcome review

11 December 2026. Continues the [durable access rehearsal](RECIPIENT-DURABLE-ACCESS.md).
This is an opt-in development/test implementation. It is not deployed or mounted by application
startup. Real operator authentication, MFA and identity-provider acceptance remain pending.

## Behavior and authority

`InvitationOutcomeReview` reads only a server allowlist of reviewed organization/review pairs
(at most 25 per organization). The injected trusted operator must match the reviewed operator,
have MFA within five minutes and hold current approved, active account authority. The platform
and target organizations and target account must remain active and approved. Ordered account
locks reuse the existing redemption authority checks. An expired review cannot be inspected;
an authorized operator needs a separate current review. This slice does not provide recovery
for retired/unapproved accounts or issue new platform authentication.

The optional page is `/operator/invitation-review/{review_id}`. Its API is a same-origin
`POST /api/v1/membership-operator/reviews/{review_id}/inspect` with an empty JSON object.
The installer requires the exact already-installed recipient flow, dedicated CSRF key,
trusted organization routing, trusted operator authentication and a rate guard. It rejects
production installation and legacy authentication overlap. The page's host-only secure,
HttpOnly nonce cookie is a CSRF binding, not an operator login credential. The test-only
operator fixture validates a separate random opaque cookie and returns synthetic verified
identity/MFA; no public route issues that cookie or substitutes request claims for authority.

Both routes reject ambiguous origins, query parameters, bearer authentication and mixed
legacy/member/recipient contexts. CSRF binds the origin, organization, review, operator,
MFA timestamp and nonce. Responses are private/no-store; the page uses hashed script/style
CSP, no embedding and text-only rendering. Failed refreshes hide the previous result.

## Recorded outcomes and audit

An accepted result requires agreement between the exact invitation, target membership,
issuer/subject identity mapping and one matching successful redemption audit. The current
membership status/version is shown independently: a recorded acceptance does not override
suspension or issue access. A failed intent acknowledgement can coexist with a committed
acceptance. Partial/conflicting records, ambiguous audit receipts, mismatched intent bindings
or a bounded sample exceeding 50 intents return `unconfirmed`. Pending, revoked and expired
invitations have distinct results. In-flight acceptance without durable agreement remains
unconfirmed. Only selected record UUIDs, statuses and counts leave the service; raw identity
subjects, email addresses, invitation tokens, codes, state, hashes and session secrets do not.

Each successful inspection appends `invitation.outcome_inspected` in the same bounded
transaction; no result is returned before commit. Failed audit persistence returns a generic
failure without a snapshot. The page can refresh this audited read. It cannot retry redemption,
alter roles, reactivate membership, exchange a provider code or create a member session.

## Reproduction and evidence

Focused unit checks:

```powershell
python -m pytest tests/unit/test_invitation_outcomes.py -q
```

For an explicitly disposable local PostgreSQL database and existing Chromium executable:

```powershell
./scripts/maintenance/check_recipient_durable_browser.ps1 `
  -PythonExecutable <existing-python-path> `
  -BrowserExecutable <existing-chromium-path> `
  -OutputDirectory <new-evidence-directory>
```

This creates an owned loopback database from the cached pgvector image, migrates only that
new database, executes six real browser cases plus the focused operator database tests and
removes the owned container. It never mounts host data or pulls an image. Readiness waits
for PostgreSQL TCP startup. Chromium uses its own temporary profile; its port-file read
tolerates the observed bounded Windows write-handle race. Existing profiles are not reused.

The new browser case interrupts the recipient response after a real commit, denies an
unauthenticated operator read, then opens a separate operator profile with explicit synthetic
authentication. The actual page reconciles recorded acceptance and refreshes once; independent
SQL checks prove two inspection audits, one redemption and zero recipient sessions before
fresh member sign-in. The recipient then signs in normally and logs out. The second tenant
remains unchanged. The other five browser cases are retained. CI requires all six exact
case names and rejects skips.

The [local evidence record](../verification/invitation-outcome-review-local-2026-12-11.json)
records commands, counts, limitations and the sanitized browser trace. The
[operator screenshot](../verification/screenshots/operator-outcome-local-2026-12-11.png)
shows synthetic records only. Final CI results and the exact published revision are recorded
in [PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Remaining gates

No primary migration, merge, deployment, real provider call or customer message occurred.
External identity/MFA acceptance, platform enrollment/recovery, legacy/session/request/job
cutover, broader operational reconciliation and the existing recovery/fencing expected failures
remain open. The next bounded development slice is an explicit local platform-operator
authentication contract and expiry/revocation tests before any externally authenticated activation.

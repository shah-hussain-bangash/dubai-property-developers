# M1q: local operator authentication expiry and revocation

11 December 2026. Builds on the [protected outcome review](INVITATION-OUTCOME-REVIEW.md).
No login endpoint, production registration, identity provider or MFA verifier is enabled.

## Contract and implementation

`OperatorAuthentication.verify(token, organization_id=...)` returns only a trusted
`VerifiedSetupOperator`. The HTTP dependency selects the organization from injected server
routing, requires its exact configured origin and one canonical host-scoped operator cookie,
and rejects duplicate cookie headers/names, bearer authentication, missing/malformed values
and other organization/member cookies as authentication substitutes. Request role, identity
or MFA claims cannot construct the operator. The existing outcome service still checks the
exact reviewed operator, fresh MFA and current account/organization approvals in its transaction.

`MockOperatorSessions` is an explicit development/test implementation. Trusted local fixture
composition seeds a synthetic verified operator; no public route can seed, renew or revoke it.
Sessions bind an immutable actor and organization, expire within five minutes of issue and
no later than the actor's MFA deadline, and reject times before issuance. Reads never extend
expiry. Only token hashes are held in a bounded process-local map (128 sessions across at most
25 configured organizations). An expired entry may be pruned during trusted seeding.
Scoped revocation removes the matching session; another organization cannot revoke it.
Restart loses the map and denies old tokens. Unknown, expired and revoked sessions fail closed.

The test composition now uses this contract instead of comparing a static fixture cookie
and returning a mutable actor. It has no fallback to legacy or member authentication. The
existing optional review installer remains disabled by default and prohibited in production.
No database schema or application startup configuration changed.

## Verification and reproduction

```powershell
python -m pytest tests/unit/test_operator_authentication.py tests/unit/test_invitation_outcomes.py -q
```

The 26 new unit cases check pinned identity, hash-only storage, non-sliding expiry, exact
session/MFA deadlines, future timestamps, scoped/idempotent revocation, separate sessions,
restart rejection, bounded capacity, forbidden production configuration and HTTP authentication
ambiguity. The existing 37 outcome unit cases are retained.

Run the disposable database/browser wrapper as described in the
[outcome review reproduction](INVITATION-OUTCOME-REVIEW.md#reproduction-and-evidence).
It now executes six real browser journeys and twelve focused operator database tests.
The database checks deny inspection and a fresh page load after revocation or exact expiry,
even with the earlier page's CSRF value; no inspection audit or access grant is created.
Existing current-approval and account checks remain exercised.

The actual Chromium operator journey still reconciles an interrupted acceptance, then
refreshes once successfully. Trusted test control revokes its operator session. The next
page refresh hides the previous outcome and displays an unavailable message; independent
SQL confirms the inspection audit count remains two, there is one redemption and no member
session. The recipient uses its separate profile for fresh normal sign-in and logout.
All six existing named browser cases remain mandatory in CI, without skips.

See the [local evidence and source hashes](../verification/operator-local-authentication-2026-12-11.json)
and [actual revoked-session screenshot](../verification/screenshots/operator-revoked-local-2026-12-11.png).
The exact published revision and final CI results are recorded in
[PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).

## Limits and next gate

This process-local mock proves the local contract, not durable or distributed platform
authentication. Checks occur at request admission; revocation does not cancel an already
admitted in-flight request. A displayed outcome is hidden on the next failed refresh, not by
a server push. Real MFA, identity mapping, platform enrollment/recovery, durable session/audit
storage and external provider acceptance remain pending. The next bounded slice is a reviewed
durable operator-session storage and audit contract, still isolated from production activation.
Existing recovery/fencing and publication-gap expected failures remain release blockers.
No merge, deployment, primary migration, customer message, live payment or paid service occurred.

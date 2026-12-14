# Facilities member permissions — local verification

14 December 2026. Base revision: `1b4d7ffaa830b95d3bc1b97385c6fbc663f23df8`, PR #87. All 11 CI jobs and Dependency Review passed on that base before this increment. Those are historical base results.

## Connected scope

An existing organization owner can follow **Organization location registry → Manage permissions** to `/api/v1/membership-auth/facilities/setup/permissions`. The screen inspects and explicitly allows or revokes a member's direct `report` or `review` grant at an exact location. The existing audited command API remains the authority. It checks current owner/session authority, target membership version, grant version, account approval and active hierarchy for activation. Revocation remains possible for an inactive location or member under the existing policy.

The form selects existing members from a new bounded owner-only projection of the current organization's membership records. It includes display names, references, commercial roles, status and versions, but no email addresses. Pages default to 25 and permit at most 50 rows, using a keyset cursor. The read model reuses current owner/session checks and the existing membership snapshot representation; it does not create or approve members. Its new endpoint is `/api/v1/membership-auth/facilities/setup/members`.

After choosing the member, exact location reference from the registry and permission, the owner must inspect the saved state and explicitly check the scope-review box before changing anything. Inspected scope is frozen until the owner chooses another scope. The server rechecks current authority and optimistic versions for each write. The commercial membership role is unchanged.

**Direct grant is not effective access.** The screen explicitly explains that a parent building or unit grant may still provide access after a direct grant is revoked. Parent grants must be inspected separately. The tested reporter had no other Facilities grants, so revoking its direct report grant removed access in that particular journey. This screen does not provide a complete effective-access explanation tree.

Conflicting or uncertain writes clear the confirmed grant state and disable changes. **Recheck saved permission** performs a GET and never repeats a permission write. A lost acknowledgement can therefore be reconciled with the current saved grant before the owner considers another explicit action. After membership-version changes, the owner must also refresh member choices. There is no automatic write retry or role change.

The navy/gold theme, English/Arabic RTL, named fields, keyboard-focus styles and mobile layout reuse the existing visual system. Normal runtime entry points remain unchanged; everything here is opt-in local composition.

## Checks and measured results

- Initial focused run: **65 passed**, two dependency warnings, 21.10 seconds.
- Combined run: **81 passed**, zero failed/skipped, two warnings, 53.66 seconds. Includes all **18 actual browser journeys**, 30 setup HTTP cases, 16 provisioning integration cases and 17 composition unit cases.
- Final focused run after clarifying direct versus inherited grants: **49 passed**, zero failed/skipped, two warnings, 14.53 seconds. Screenshots below come from this final run.
- New browser cases: `test_facilities_owner_permissions_browser[grant-revoke]` and `[lost-ack]` in [test_facilities_grant_browser.py](../../tests/browser/test_facilities_grant_browser.py).
- The grant/revoke journey verifies inspection and review before allowing access, a distinct agent's successful fictional report, explicit revocation, and denied report access afterward. Independent SQL checks the original report owner, unchanged commercial role/status/membership version, grant versions 1→2 and exactly two grant-change audits.
- The lost-response journey commits one permission change then simulates a missing acknowledgement. Reinspection reads the saved active version 1 with exactly **one write attempt and one audit**. No second permission write is sent.
- Setup HTTP checks cover owner/agent page access, query/body/cross-site rejection, organization-filtered membership pagination, minimal response fields and invalid/scope-selecting queries. Existing provisioning tests cover stale membership/grant versions, inactive/unapproved targets and hierarchy boundaries.
- Scoped Ruff check/format passed for seven Python files; Mypy passed for four changed source modules. Node accepted the form script syntax.
- The workflow now requires all **18 named browser cases**, without skips. Its exact assertion passed against the combined JUnit, and missing/skipped-case negative controls were rejected. Workflow YAML parsed successfully.
- The final publication scope passed the existing redacted credential scan without new exceptions.

Full backend suite: **3,614 passed, 527 skipped, 4 known expected failures and 7 warnings**, 227.18 seconds; **81.49% line coverage** exceeds the required 80%. Browser/integration opt-ins were exercised separately above.

Browser sessions are preissued synthetic fixture sessions. Fresh mock-provider sign-in is independently covered by F07; no real provider or production acceptance is claimed. No Next.js frontend source changed, so its separate suite was not repeated. Existing recovery/fencing expected failures remain unresolved.

## Actual local screenshots

Inspected member, location and direct permission:

![Owner permission inspection](assets/facilities-permissions-2026-12-14/inspect-permission.png)

Confirmed direct revocation:

![Saved direct permission state](assets/facilities-permissions-2026-12-14/saved-permission.png)

Arabic mobile state and explicit controls:

![Arabic permission controls at mobile width](assets/facilities-permissions-2026-12-14/permission-arabic-mobile.png)

Unconfirmed write with changes disabled and a read-only recheck:

![Unconfirmed permission change](assets/facilities-permissions-2026-12-14/unconfirmed-permission.png)

The final desktop inspection, mobile state and uncertain-write captures were visually inspected. Browser checks assert RTL and no document overflow at 320 pixels. These are not full accessibility, real-device or linguistic acceptance claims. [Machine-readable results](facilities-permissions-local-2026-12-14.json) retain executed case names, fictional grant/report references, write-attempt counts and SQL verification outcomes. [Source checksums](facilities-permissions-source-manifest-2026-12-14.json) identify the publication scope.

## Reproduction

From the repository root, with an existing development interpreter, installed Chromium, Docker access and cached `pgvector/pgvector:pg16` image:

```powershell
$pythonPath = (Resolve-Path '..\.venv\Scripts\python.exe').Path
$browserPath = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
$evidenceDirectory = Join-Path (Split-Path (Get-Location) -Parent) ('facilities-permissions-' + [guid]::NewGuid().ToString('N'))
$cases = @(
  'tests/browser',
  'tests/integration/test_facilities_setup_http.py',
  'tests/integration/test_facilities_provisioning.py',
  'tests/unit/test_facilities_http_composition.py'
)
& ./scripts/maintenance/check_recipient_durable_browser.ps1 -PythonExecutable $pythonPath -BrowserExecutable $browserPath -OutputDirectory $evidenceDirectory -TestPaths $cases
```

Adjust interpreter/browser paths for your checkout. The existing guarded runner creates and migrates only its labelled temporary database on a generated loopback port. Tests own their TLS material, fresh browser profiles and HTTP processes. Successful runs removed their databases and stopped their own browser/server processes. The original preview and other services remain untouched; test ports are not persistent preview links.

## Remaining work

Persistent local activation, complete Next.js portal browser acceptance, effective inherited-access explanations, the remaining authorized workspaces, work-order delivery, technician updates, repair verification and remaining Facilities capabilities remain pending. Approved external identity/maintenance provider accounts and configuration have not been confirmed. No schema, existing write policy, primary accounts/data, live integration, merge or deployment was changed. Facilities completion and the paused operator-authentication reminder remain false.

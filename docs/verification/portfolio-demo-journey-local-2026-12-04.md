# Portfolio/demo journey — local HTTP acceptance

Executed **4 December 2026**, Asia/Dubai, against the dashboard sources at parent
revision `5ed03de7fdd02343f5667da34785c9df25afe9c4` plus this change's narrowly
updated dependency lock. The selected scope is a **portfolio/demo SaaS**;
subscriptions and live provider certification are optional business extensions.

## Observed trace

| Check | Actual local result |
| --- | --- |
| Fictional intake receipt | `DPD-E-4CFA959A` |
| Enquiry ID | `4cfa959a9d4a19bde34f21881023c43e` |
| Recorded permission and origin | `permission=enquiry`, `source=website`, `page=home` |
| Approved Alpha operator | `a01ad53e7aae5340545ddf567ba8e6f3` |
| Owned client brief | `e1fc743c810b47159dc768e1380d3762` |
| Source linkage | Enquiry `clientId` matched the brief ID; enquiry assignee matched brief owner. Brief notes retained the receipt and fictional original message. |
| Duplicate intake | Reusing the same intake ticket returned the same receipt; Admin's queue still contained one enquiry. |
| Authorization | Anonymous Admin queue request returned 401; Beta's Admin queue request returned 403. |
| Other operator | Beta's own workspace had zero enquiries and zero briefs; attempted conversion of Alpha's enquiry returned 404. |
| Restart | A fresh Next.js server retained Alpha's source linkage and Beta's empty workspaces. |
| Backup restore | After the server was stopped, its private portal files were copied to a new directory. A new server using that restored copy retained the same ownership and visibility. |
| External effects | Zero connectors and zero follow-up tasks in the disposable portal store; no external service credentials were inherited. |

This is an **automated HTTP rehearsal of the real Next.js routes**, not browser
automation or hosted acceptance. It includes real local owner sign-in, two member
registrations, access requests, Admin approval, intake, assignment and conversion.
Each test run creates its own empty private data directory and loopback-only
server; it does not target an existing customer workspace. Passwords are generated
in memory and supplied only to the local process and requests, never published.
The helper stops its owned process and removes the disposable account/data files.

The backend agent service is not part of this portal HTTP journey. Its encrypted
approval/outcome restart and restore checks are documented separately in
[durable action verification](durable-actions-local-2026-12-04.md). No claim of
end-to-end live CRM/email/WhatsApp delivery follows from either record.

## Observed dependency blocker and narrow fix

The initial CI frontend job stopped at its dependency audit before running tests:
one critical `cross-spawn` finding and one high `ws` finding were reported.
The affected advisories cover [Windows command injection](https://github.com/advisories/GHSA-ghv9-86vm-4v8m),
[Windows argument injection](https://github.com/advisories/GHSA-m6qr-m48x-3xhh), and
[unbounded automatic pong responses](https://github.com/advisories/GHSA-37g9-w4hg-h9qr).
Only the two affected package entries changed in the lockfile:

- `cross-spawn`: `7.0.6` → `7.1.2`.
- `ws`: `8.22.0` → `8.23.1`.

The package manifest and application sources were unchanged. A clean, separate
dependency installation preserved the existing checkout's linked `node_modules`.
The new lock's audit reports **zero known vulnerabilities** as of this run; that
is an audit result on this date, not a permanent security guarantee.

## Current local checks

- Clean installation from the updated lock: passed.
- Dependency audit at the existing moderate threshold: **zero known vulnerabilities**.
- TypeScript check: passed.
- ESLint: passed with 27 existing warnings.
- Complete dashboard suite: **1,255 tests passed across 117 files** in 84.57 seconds.
- Production build: exit zero; the clean checkout generated a usable local build
  for this HTTP rehearsal. Existing lint warnings remain.
- New rehearsal helper: executed successfully; Ruff, formatting and its focused
  mypy check passed.
- Backend results and expected-failure/skip counts belong to the separate durable
  action record, not this dashboard run.

## Reproduction

Use a disposable checkout at this change's revision. Install dashboard dependencies
and produce a local build, then run from the repository root:

```text
python scripts/maintenance/check_portal_journey.py --dashboard apps/dashboard --output local-portal-journey.json
```

The Python environment needs the repository's development dependencies; Node.js
must be available. The helper rejects a different package name or missing build,
selects a loopback port, creates all credentials/data itself and prints only a
completion message. The resulting JSON contains the actual fictional record IDs
from that run, never the generated password or session cookies. Do not commit a
real customer's records. Repeated runs produce different fictional identifiers.

For the dashboard checks, from `apps/dashboard`:

```text
npm ci --no-audit --no-fund
npm audit --audit-level=moderate
npm run typecheck
npm run lint
npm test
npm run build
```

## Remaining public-demo condition

A reachable hosted release with a confirmed revision and synthetic test accounts
is still required to repeat this journey publicly and verify its agent-service
connection. The previous staging health URL timed out during this session.
No merge or deployment was performed. Local recovery and test evidence do not
establish hosted acceptance, full-system production disaster recovery or live
provider delivery.

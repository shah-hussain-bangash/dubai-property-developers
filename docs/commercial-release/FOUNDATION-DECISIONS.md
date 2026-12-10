# Foundation decisions and operator gates

10 December 2026. Status: M0 implemented for review; subsequent commercial contracts proposed.
No provider account has been confirmed by the owner. No paid service, live message, live payment,
primary-data migration or deployment is authorized by this document.

## M0: fail closed before accepting work

Both API and worker use `build_runtime`. Outside development/test, configuration must specify:

```dotenv
ENVIRONMENT=staging
AUTH_MODE=token
ENABLE_DEV_ROUTES=false
LEAD_STORE_BACKEND=postgres
WORKFLOW_STORE_BACKEND=postgres
READINESS_CHECKS_REQUIRED=true
```

Provide private `SECRET_KEY`, `DATABASE_URL`, `REDIS_URL` and exact CORS origins through the
operator's secret configuration, not this repository. Default development database credentials are
not production configuration. Staging and production must use separate databases, Redis namespaces,
credentials, storage, domains and provider configurations. Never point a rehearsal at primary data.

Construction rejects unsafe settings before creating adapters or pools. API injection of a differently
configured runtime is also refused outside development/test. Initialization checks PostgreSQL then
Redis, with a separate `READINESS_PROBE_TIMEOUT_SECONDS` deadline for each (default three seconds).
Failure leaves initialization incomplete and raises a sanitized configuration error; it does not fall
back to memory. Startup callers still own shutdown/disposal. Cancellation propagates.

This check establishes connectivity, not schema compatibility, high availability, queue recovery,
identity readiness or production acceptance. The existing readiness endpoint continues to probe after
startup. Development/test explicitly retain memory/mocks and do not require external services.
Other runtime stores remain reference implementations and are separately blocked by the release matrix.

Rollout effect: an old staging/production configuration using either memory backend or skipped checks
now fails intentionally. Prepare the approved database/migrations and secrets before changing profiles.
Do not downgrade to a development principal or disable the gate to bypass missing infrastructure.
No existing services or environment files were edited in this milestone.

## Provider recommendations and future access

Use one provider per category first. Recommendations preserve existing adapters where available;
they are not configured integrations or provider acceptance results.

| Category | Recommended provider | Required access at its milestone | Local work now |
| --- | --- | --- | --- |
| CRM | EspoCRM | Dedicated synthetic instance/scope, least-privilege API user, private API/HMAC credentials, unique enquiry-reference field/index and authorized read/reconcile access | Existing adapters plus deterministic HTTP doubles. [Official API/authentication](https://docs.espocrm.com/development/api/). |
| Communication | Meta WhatsApp Cloud API | Approved developer/business app, test business phone assets, explicitly authorized test recipient, private token/app signing secret and webhook endpoint. Provider rules/version must be rechecked then. | Existing mock/HTTP adapters; no sends. [Official setup](https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started). Pilot email capture remains a local receipt, not this provider. |
| Identity | Keycloak via OIDC | Isolated realm/client, trusted issuer/discovery, exact redirect/logout URLs, private client configuration, synthetic users and privileged MFA/recovery policy. Production hosting/ownership needs separate region/cost/data-location approval. | Contract doubles for verified issuer/subject, audience, expiry, MFA assurance and internal membership. [OIDC](https://www.keycloak.org/securing-apps/oidc-layers), [administration/recovery/authentication](https://www.keycloak.org/docs/latest/server_admin/index.html). Existing Google-only adapter remains separate until explicitly mapped. |
| Subscription payment | Stripe hosted Checkout in a sandbox | Owner-approved sandbox access, test credentials, webhook signing secret, test products/prices, allowed return URLs and permission to simulate payment events. No live keys or charging. | Signed fixture events, entitlement state machine and hosted-session contract tests. [Sandboxes](https://docs.stripe.com/sandboxes), [hosted Checkout](https://docs.stripe.com/payments/checkout). |

No current prices, hosting availability or compliance certification are asserted. Before provisioning,
record provider/region, data/subprocessor locations, estimated ongoing and recovery costs, funding cap,
operational owner, secret rotation, backup/key recovery and cancellation/rollback. Plans, trial length,
seat/usage quotas, cancellation behavior, grace periods, invoicing/tax and commercial terms require
business approval and relevant professional review. Card data stays with the hosted payment provider.

## Durable work and migration decision

Reuse the encrypted PostgreSQL `job_outbox` and existing dispatch/processor repositories. Do not enable
automatic dispatch in the current worker until authenticated claim/replay, abandoned reservation,
retry and cross-system fencing invariants pass. Merely publishing an outbox generation does not close
the interval where PostgreSQL ownership advances but Redis still accepts an old generation.
`test_recovery_publication_gap.py` remains an explicit release blocker. Keep its expected failure;
neither delete it nor mark the prototype production-safe from a green CI job.

Production source-of-truth decisions and the required staged migration are in
[authority contracts](AUTHORITY-AND-PERMISSIONS.md). This milestone adds no database migration because
it changes startup safety, not persisted schema. M1 must introduce/review tenant membership/invitation
schema and its rollback/rehearsal before the corresponding application surface is enabled.

## Privacy, advertising and communication review

Authoritative sources checked on the audit date; applicability still requires the customer's legal
entity, jurisdiction, channels, controller/processor responsibilities and qualified review:

- UAE government [data protection overview](https://u.ae/en/about-the-uae/digital-uae/data/data-protection-laws)
  and [Federal Decree-Law 45/2021 text](https://www.uaelegislation.gov.ae/en/legislations/1972/download):
  assess lawful purposes, rights/withdrawal, retention, processors, security and cross-border transfers;
  determine any applicable free-zone/special regime before writing a policy.
- Dubai Land Department [advertising permit service](https://backoffice.dubailand.gov.ae/en/eservices/real-estate-ad-permit/)
  and [Madmoun verification](https://dubailand.gov.ae/en/news-media/dubai-land-department-provides-madmoun-service-to-verify-validity-of-real-estate-ads-via-qr-codes):
  the business must determine its permit/advertising obligations and supply validated advert metadata.
- [Cabinet Resolution 56/2024](https://uaelegislation.gov.ae/en/legislations/2519/download)
  and [TDRA telemarketing guidance](https://tdra.gov.ae/en/consumer-tool-hub/topics/telemarketing-voice-spam):
  review channel-specific marketing rules and DNCR obligations before enabling any applicable outreach.

An enquiry's service-response permission is not an unrestricted marketing authorization. Technical
permission tests, approved templates or signed webhooks do not confer a licence or regulatory approval.
No certification, tax/invoice compliance or legal conclusion is claimed.

## Evidence and operations still required

The same final revision must identify CI, browser scripts/fixtures, schema head, image digest, configuration
fingerprint and deployment/rollback records. Exercise independent encrypted backup restoration with
separate key recovery. Customer adoption uses the existing pilot scorecard only after cohort, targets,
owners and baseline are agreed. Local mocks, hypothetical performance targets and historical screenshots
cannot substitute for a provider receipt, measured result or authorized environment sign-off.

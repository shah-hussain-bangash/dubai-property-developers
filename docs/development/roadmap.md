# Roadmap and known gaps

## Done (foundation)

- Monorepo structure, packaging, lint/type/test/CI configuration.
- Shared core: config, exceptions, structured logging with redaction, tracing facade, usage/cost
  tracking, RBAC, password hashing, sanitization, webhooks, approvals, prompt-safety boundary,
  retries, idempotency, event bus, audit sink, LLM router (mock provider), conversation memory.
- 13 agents with typed contracts, allowlists and tests. The lead vertical slice is end-to-end.
- ToolGateway with approval, RBAC, idempotency and audit. 15 tools.
- 8 integration adapters (mock; HTTP for EspoCRM, Meta, n8n, Slack).
- Database schema (24 tables) + initial Alembic migration + fictional seed loader.
- RAG pipeline (in-memory store; pgvector search implemented, persisted ingestion pending).
- 6 workflows + the re-qualification sub-flow.
- FastAPI app with health, readiness, agents, workflows, approvals, integrations and the dev demo.
- Worker with a Redis queue, retries and a dead-letter queue.
- Next.js dashboard shell with labelled demo data.

## Next phase (recommended order)

### SaaS completion checkpoints â€” 4 December 2026

The selected product scope is a **local-only portfolio/demo**, confirmed on
4 December 2026. The [local demo guide](local-demo.md) records the completed local
milestone, its verified revision and startup/reproduction instructions. Hosting,
billing and real-provider certification are optional later phases; unavailable
staging does not block the local handoff. Local evidence remains distinct from
unverified hosted and production acceptance.

| Checkpoint | Current evidence / remaining dependency |
| --- | --- |
| Durable approvals and action outcomes | Optional encrypted SQLite storage is implemented for mock integrations, including process restart, restored backup, tenant boundaries and API-to-worker container replacement. See [4 December local verification](../verification/durable-actions-local-2026-12-04.md). Interrupted attempts require review and are never automatically retried. This does not resolve the existing Redis/PostgreSQL recovery handoff gap or validate live provider delivery. |
| Enquiry-to-owned-client-brief journey | Fresh 4 December local HTTP acceptance passed intake, consent, assignment, owned brief, duplicate intake, other-operator isolation, restart and restored backup; see [demo journey evidence](../verification/portfolio-demo-journey-local-2026-12-04.md). All 36 companion tests passed. The previous staging health endpoint timed out; hosted acceptance still needs a reachable release and synthetic accounts. |
| Hosted account lifecycle and organization isolation | [Fresh local account acceptance](../verification/portal-accounts-local-2026-12-04.json) passed registration, approval, password/session changes, suspension/reactivation, operator isolation and retained ownership after restart; 90 focused automated tests also passed. Local recovery email is unconfigured and reports that explicitly. Hosted signup/invitation, role changes, successful account recovery and organization isolation still require selected-release acceptance. Browser portal identity and backend token verification must be checked together. |
| Hosted per-agent knowledge acceptance | Existing local 13-agent acceptance is historical evidence. Rerun imports, citations, approval withdrawal, source removal and cross-agent/organization refusals on the hosted release. |
| Provider sandbox acceptance | Requires authorized provider sandbox identities and fictional contacts. Mock approval/outcome persistence does not validate CRM or message delivery, provider reconciliation or deduplication. |
| Operational recovery and monitoring | Encrypted action backup restoration has local process evidence. A [disposable knowledge recovery rehearsal](../verification/knowledge-database-restore-local-2026-12-04.json) also covers all 13 agents, permissions, review history and separate evaluations across two fictional organizations. Recovery retains backup-time state; later revocations must be reconciled. Full-system backup/restore, retention, health alerts and recovery drills remain release conditions. Preserve the private action key separately from its database backup. |
| Paid SaaS lifecycle | Outside the selected portfolio/demo scope. Subscription, billing, cancellation and paid entitlements would require a later product decision and sandbox provider configuration. |

### Optional production and business implementation work

1. **Persistence wiring:** DB-backed `LeadStore`, `ApprovalStore`, `AuditSink`, `WorkflowRunStore`,
   `ExecutionRecorder`. Redis idempotency and rate limiting in the runtime. `PgVectorStore.upsert`.
   The optional mock-only encrypted approval/outcome store above is a limited local
   persistence option, not completion of this production persistence work.
2. **Authentication:** OIDC/JWT `TokenVerifier`, user and role management, dashboard login.
3. **LLM provider adapter** + prompt templates + evaluation set for sales drafts (keep approval gating).
4. **Real embedding provider** + retrieval evaluation thresholds.
5. **Webhook endpoints:** Meta WhatsApp inbound (signature + parser already exist), CRM sync events.
6. **Follow-up scheduler:** optional durable SQLite tasks and worker draft preparation are implemented; see [local verification](../verification/durable-followup-preparation-local-2026-11-30.md). This prepares only, with no automatic dispatch. Durable approved-send recovery and verified contact/portal linkage remain future work.
7. **Dashboard to API:** leads, approvals queue, conversations, analytics endpoints.
8. **Live integration validation** in sandbox accounts (EspoCRM, Meta).
9. **Security hardening:** RLS, payload encryption, retention job, threat model, pen test.
10. **Observability:** OTLP exporter, metrics endpoint, dashboards and alerts.

## Explicitly not implemented

- Voice/STT/telephony (interface only).
- Bayut / Property Finder live access (pending authorized API access; no scraping).
- Google Calendar live adapter.
- Opportunity management in the CRM agent.
- Generative (LLM) answers anywhere. All drafts are deterministic templates or extracted passages.

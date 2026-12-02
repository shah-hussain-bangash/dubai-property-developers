# Two-brand staging rollout

The staging stack runs the pilot dashboard behind Caddy on a dedicated Docker host with two DNS names. The dashboard uses a separate named volume and has no published host port. Ingress serves the pilot page, pilot API and compiled assets on the two configured hosts. The container health check must identify both workspaces at the release revision before ingress starts.

## Prepare an isolated staging host

1. Choose two dedicated staging hostnames and point their DNS to the staging ingress. Make ports 80 and 443 available to Caddy for automatic HTTPS. Use synthetic enquiries, pilot-specific accounts and a separate volume.
2. In the host's protected Compose environment file, set `PILOT_HOST_A` and `PILOT_HOST_B` to the DNS hostnames. Set `DUBAI_PORTAL_SAAS_PILOT` to the two matching canonical HTTPS origins and their organization IDs and owner credentials. Follow the [pilot configuration](SHARED-DEPLOYMENT-PILOT.md). Single-quote JSON values in the environment file so Compose treats the dollar signs in password hashes literally.
3. Add `DUBAI_PORTAL_SAAS_CRM` only for approved CRM sandboxes. Configure destinations and verify their field and index before syncing. [CRM setup and replay](CRM-RECONCILIATION.md)
4. From the approved staging checkout, use the following commands. Set `PILOT_ENV_FILE` to the operator-managed environment file first.

```sh
export PILOT_REVISION="$(git rev-parse HEAD)"
docker compose --env-file "$PILOT_ENV_FILE" -f infra/saas-pilot/compose.yml config --quiet
docker compose --env-file "$PILOT_ENV_FILE" -f infra/saas-pilot/compose.yml up -d --build --wait
```

Run the HTTPS preflight from outside the staging host after DNS and certificate issuance. Replace the example origins with the approved staging URLs and use the pinned deployment revision.

```sh
node apps/dashboard/scripts/saas-pilot-preflight.mjs "$PILOT_REVISION" \
  cedar=https://cedar.staging.example.com pearl=https://pearl.staging.example.com
```

The preflight verifies the trusted HTTPS connection, exact brand and revision, portal response, staff access gates, and rejection of cross-origin intake and legacy routes. It uses no customer data, credentials or provider calls. Then run the two-brand browser walkthrough with synthetic records and collect any authorized provider receipts. Keep hosted evidence separate from the local checks.

## Rollback

Record the active revision and retain a consistent backup of the staging volume before switching versions. To withdraw staging access, stop its ingress. For a rollback, build from the prior approved checkout and its protected configuration. Reuse the staging volume if the prior version supports its data. Preserve the current volume and reconcile any pilot-period records before using an older copy. Include CRM attempt markers, follow-up receipts and viewing history in the reconciliation.

## Verification

Local verification used Docker Compose config validation and Caddy config validation. The preflight passed against an actual Caddy process and the standalone dashboard on loopback with a verified test certificate and two fictional brands. Hosted container startup, public DNS, and the provider sandboxes require the staging host and its approved access.

[Browser and rollout rehearsal](BROWSER-AND-ROLLOUT-REHEARSAL.md) · [Pilot acceptance criteria](PILOT-ACCEPTANCE.md)

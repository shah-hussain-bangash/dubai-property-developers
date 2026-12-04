'use client';

import { useApiHealth } from '@/hooks/useApiHealth';
import { StatusBadge } from '@/components/ui/StatusBadge';

/** Keep connectivity and service checks visibly separate. */
export function ApiStatusIndicator() {
  const { status, health, readiness } = useApiHealth();

  let label = 'Checking APIâ€¦';
  let title = 'Checking the API connection and required services.';
  if (status === 'online' && health) {
    label = `API online Â· v${health.version}`;
    title = readiness?.status === 'ready' ? 'The API responds and required service checks passed.'
      : readiness?.status === 'degraded' ? 'The API responds. Service checks are not enabled for this workspace.'
      : readiness?.status === 'not_ready' ? 'The API responds, but a required service is unavailable.'
      : 'The API responds, but service checks could not be verified.';
  } else if (status === 'offline') {
    label = 'API offline';
    title = 'The API could not be reached. Some tools may be unavailable.';
  }

  return (
    <span role="status" aria-live="polite" aria-atomic="true" title={title} style={{display: 'inline-flex', gap: '0.4rem', flexWrap: 'wrap'}}>
      <StatusBadge status={status} label={label} size="sm" />
      {status === 'online' && <StatusBadge
        status={readiness?.status ?? 'unknown'}
        label={readiness?.status === 'ready' ? 'Services checked'
          : readiness?.status === 'degraded' ? 'Checks skipped'
          : readiness?.status === 'not_ready' ? 'Service issue' : 'Checks unavailable'}
        tone={readiness?.status === 'ready' ? 'success' : readiness?.status === 'not_ready' ? 'danger' : 'warning'}
        size="sm"
      />}
    </span>
  );
}

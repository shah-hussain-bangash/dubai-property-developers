'use client';

import { useEffect, useState } from 'react';
import { describeError, getHealth, getReadiness } from '@/services/api';
import type { HealthResponse, ReadinessResponse } from '@/types/api';

export type HealthStatus = 'checking' | 'online' | 'offline';

export interface ApiHealthState {
  status: HealthStatus;
  health: HealthResponse | null;
  readiness: ReadinessResponse | null;
  readinessError: string | null;
  error: string | null;
}

const DEFAULT_POLL_MS = 30_000;

/** Poll both probes independently; liveness never implies service readiness. */
export function useApiHealth(pollIntervalMs: number = DEFAULT_POLL_MS): ApiHealthState {
  const [state, setState] = useState<ApiHealthState>({ status: 'checking', health: null, readiness: null, readinessError: null, error: null });

  useEffect(() => {
    let active = true;
    let controller: AbortController | null = null;

    const check = () => {
      controller?.abort();
      const current = new AbortController();
      controller = current;
      const options = {signal: current.signal, timeoutMs: 4000};
      Promise.allSettled([getHealth(options), getReadiness(options)]).then(([health, readiness]) => {
        if (!active || current.signal.aborted) return;
        setState({
          status: health.status === 'fulfilled' ? 'online' : 'offline',
          health: health.status === 'fulfilled' ? health.value : null,
          error: health.status === 'rejected' ? describeError(health.reason) : null,
          readiness: readiness.status === 'fulfilled' ? readiness.value : null,
          readinessError: readiness.status === 'rejected' ? describeError(readiness.reason) : null,
        });
      });
    };

    check();
    const interval = window.setInterval(check, pollIntervalMs);

    return () => {
      active = false;
      window.clearInterval(interval);
      controller?.abort();
    };
  }, [pollIntervalMs]);

  return state;
}

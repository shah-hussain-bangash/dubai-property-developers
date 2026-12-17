/** Server-owned local handoff. No token, role or return URL crosses this boundary. */
export function facilitiesEntryUrl(enabled: string | undefined, origin: string | undefined, portalHost: string | null): string | null {
  if (enabled !== '1' || !origin || !portalHost) return null;
  try {
    const target = new URL(origin);
    const portal = new URL(`http://${portalHost}`);
    if (target.protocol !== 'https:' || origin !== target.origin || target.username || target.password ||
        !['127.0.0.1', 'localhost', '[::1]'].includes(target.hostname) ||
        portal.username || portal.password || portal.host !== portalHost ||
        !['127.0.0.1', 'localhost', '[::1]'].includes(portal.hostname) ||
        portal.hostname === target.hostname) return null;
    return `${target.origin}/api/v1/membership-auth/facilities/entry`;
  } catch { return null; }
}

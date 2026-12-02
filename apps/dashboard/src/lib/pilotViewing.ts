export const viewingDurationMs = 30 * 60 * 1000;
const dubaiOffsetMs = 4 * 60 * 60 * 1000;

export type PilotViewing = {
  id: string;
  enquiryId: string;
  agentId: string;
  location: string;
  startsAt: number;
  status: 'proposed' | 'confirmed' | 'cancelled';
  proposedAt: number;
  confirmedAt: number | null;
  cancelledAt: number | null;
};

export type ViewingAction = 'propose' | 'confirm' | 'cancel';

export function parseDubaiViewingTime(value: unknown): number | null {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return null;
  const timestamp = Date.parse(value + ':00+04:00');
  return Number.isFinite(timestamp) &&
    new Date(timestamp + dubaiOffsetMs).toISOString().slice(0, 16) === value ? timestamp : null;
}

function validPilotViewing(row: PilotViewing): boolean {
  const id = (value: unknown) => typeof value === 'string' && /^[a-f0-9]{32}$/.test(value);
  return Boolean(row && id(row.id) && id(row.enquiryId) && id(row.agentId) &&
    typeof row.location === 'string' && row.location.length > 0 && row.location.length <= 160 &&
    Number.isSafeInteger(row.startsAt) && Number.isSafeInteger(row.proposedAt) &&
    (row.confirmedAt === null || Number.isSafeInteger(row.confirmedAt)) &&
    (row.status === 'proposed' ? row.confirmedAt === null && row.cancelledAt === null :
      row.status === 'confirmed' ? row.confirmedAt !== null && row.cancelledAt === null :
        row.status === 'cancelled' && Number.isSafeInteger(row.cancelledAt)));
}

export function validPilotViewings(rows: PilotViewing[]): boolean {
  if (!Array.isArray(rows) || rows.length > 1000 || !rows.every(validPilotViewing)) return false;
  const active = rows.filter(row => row.status !== 'cancelled');
  return new Set(rows.map(row => row.id)).size === rows.length &&
    new Set(active.map(row => row.enquiryId)).size === active.length;
}

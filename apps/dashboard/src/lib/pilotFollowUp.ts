export type PilotFollowUp = {
  enquiryId: string;
  agentId: string;
  recipient: string;
  message: string;
  status: 'pending' | 'approved' | 'declined' | 'captured';
  version: number;
  draftedAt: number;
  reviewedAt: number | null;
  capturedAt: number | null;
  receipt: string | null;
};

export type FollowUpAction = 'draft' | 'approve' | 'decline' | 'capture' | 'opt-out';

export function validPilotFollowUp(row: PilotFollowUp): boolean {
  const id = (value: unknown) => typeof value === 'string' && /^[a-f0-9]{32}$/.test(value);
  return Boolean(row && id(row.enquiryId) && id(row.agentId) &&
    typeof row.recipient === 'string' && row.recipient.length > 0 && row.recipient.length <= 254 &&
    typeof row.message === 'string' && row.message.length > 0 && row.message.length <= 1200 &&
    ['pending', 'approved', 'declined', 'captured'].includes(row.status) &&
    Number.isSafeInteger(row.version) && row.version > 0 && Number.isFinite(row.draftedAt) &&
    (row.status === 'pending' ? row.reviewedAt === null : Number.isFinite(row.reviewedAt)) &&
    (row.status === 'captured'
      ? id(row.receipt) && Number.isFinite(row.capturedAt)
      : row.receipt === null && row.capturedAt === null));
}

# Reviewed email follow-up

The assigned agent can draft an email for an eligible website enquiry. The owner reviews the exact message and recipient, approves or declines it, then can capture the approved follow-up. Capture creates a durable local receipt and sends no email. The pilot page labels the receipt as local.

## Review rules

- Drafting requires an open website enquiry, an approved assigned agent, a preferred email contact, and enquiry-only contact permission.
- Approval and capture recheck the current permission, recipient and assignment. Recording an opt-out blocks capture even if the owner already approved the draft. Other enquiries with the same email in that brand are also blocked by the follow-up check.
- Review actions use a version check. Capture and the permission check run under the same organization-store lock as opt-out. A repeat capture returns the same receipt.
- Owners review and capture for their own brand. The assigned agent can see the draft history for their enquiry. One draft is kept per enquiry. A declined draft can be replaced for a fresh review.

## Verification

The two-brand route rehearsal blocked agent self-approval, capture without approval and cross-brand reads. Pearl recorded an opt-out after approval, and the capture returned a permission conflict without a receipt. Cedar captured successfully and simultaneous retries returned the same receipt.

The two-brand Chromium rehearsal repeated drafting, owner approval and local capture through the staff portal for both fictional brands.

For a hosted pilot, connect an authorized email sandbox and implement delivery against its provider receipt. The delivery path needs a final permission check and reconciliation of uncertain sends. Confirm viewing bookings separately with an authorized booking provider.

[Back to pilot acceptance](PILOT-ACCEPTANCE.md)

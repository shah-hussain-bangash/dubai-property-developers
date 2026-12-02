# Pilot viewing bookings

The assigned agent opens a website enquiry in the pilot portal, chooses a Dubai date and time and enters a meeting location. The workspace owner confirms the proposed 30-minute viewing. The portal displays a stable `DPD-V-` reference under the original enquiry and retains the agent who owns the booking.

## Booking rules

- A new proposal requires an open enquiry with current contact permission and an approved assigned agent. Owner confirmation rechecks the time, permission and assignment.
- The same agent cannot have overlapping confirmed viewings within a brand. Independent brand workspaces can use the same time slot.
- A repeated confirmation returns the original booking ID and timestamp. A cancelled booking remains in history, and the agent may propose a new one.
- The workspace records pilot confirmations locally. Calendar events, attendee invitations and provider cancellation receipts require a booking sandbox.

## Verification

The route test exercised both brands at the same synthetic Dubai time and verified that each confirmation pointed to the correct enquiry and agent. Simultaneous confirmation retries returned one booking for each enquiry. Separate checks rejected agent self-confirmation, cross-brand access, an invalid date, a second overlapping viewing for the same agent, and confirmation after a contact opt-out. A cancelled booking retained its confirmation history when a replacement was proposed.

The Chromium rehearsal confirmed a viewing through each brand's portal and recovered the same booking reference after restoring the test volume.

For hosted acceptance, configure an authorized booking sandbox. Verify that one provider event links to the original enquiry and local booking reference after confirmation retries. Verify cancellation against the same event and record the sandbox evidence. Preserve the viewing records and history during migration and rollback.

[Back to pilot acceptance](PILOT-ACCEPTANCE.md)

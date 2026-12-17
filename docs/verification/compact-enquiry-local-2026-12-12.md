# Reference-style compact enquiry form · 12 December 2026

Follow-up to `440a75f5d95b7b6fd9285efddf84d11eac1ce765`. The user supplied an image showing left-aligned introduction, architectural backdrop and a compact white form on the right.

## Change

Added a homepage-only compact presentation to the existing `PublicEnquiryForm`: Name/Email, Phone/Budget, full-width Area preference and Message, with a gold Send button. Visible placeholders retain accessible field labels. Contact-channel and property-purpose selectors remain available in a keyboard-operable preferences disclosure. Email is the default contact channel; changing it retains the selected-channel requirement. Phone and budget are optional when email is selected. Area starts empty and is required, rather than silently defaulting to “Investor brief”.

Consent remains explicit, required and unchecked, with privacy/terms links. Preparation tickets, honeypot, pending snapshots, disabled uncertain submissions, original-body retry and receipt validation use the same existing code. Standalone `/enquire` and pilot forms retain the default layout/submit wording. Compact-mode mocked tests verify the receipt and exact original retry body. Receipt heading colour is explicitly navy on its white card.

The homepage section uses the actual illustrative reference background bundled locally (99,174-byte AVIF), white text, a compact white form and the established navy/gold colours. No external tracking script, CAPTCHA imitation, provider key or third-party form endpoint was copied. Existing local preparation/anti-abuse controls remain in place. [Asset source, hash and check record](compact-enquiry-local-2026-12-12.json).

## Automated and HTTP checks

- **51 tests passed in seven files:** CompactEnquiryForm (three new cases), PublicEnquiryPreparation, PublicEnquirySubmissionRecovery, EditorialHome, InvestorConversion, PublicEnquirySubmissionTimeout and PublicEnquiryPreparationTimeout.
- Scoped ESLint passed on PublicEnquiryForm, ReferenceHome and CompactEnquiryForm tests. Whole frontend TypeScript passed with `tsc --noEmit --incremental false`.
- Final isolated production build passed with the final source. The initial build hit a native V8 memory failure; the same owned build succeeded outside the workspace process limit. No running preview was restarted or user data removed.
- Read-only local HTTP checks passed: homepage 200 with compact field placeholders/preferences markup; background image 200 and expected byte count. This does not verify browser hydration or final appearance.

From `apps/dashboard`:

```text
node --max-old-space-size=1536 node_modules/vitest/vitest.mjs run src/__tests__/CompactEnquiryForm.test.tsx src/__tests__/PublicEnquiryPreparation.test.tsx src/__tests__/PublicEnquirySubmissionRecovery.test.tsx src/__tests__/EditorialHome.test.tsx src/__tests__/InvestorConversion.test.tsx src/__tests__/PublicEnquirySubmissionTimeout.test.tsx src/__tests__/PublicEnquiryPreparationTimeout.test.tsx --maxWorkers=1 --pool=threads
node node_modules/eslint/bin/eslint.js src/features/enquiries/PublicEnquiryForm.tsx src/features/portal/ReferenceHome.tsx src/__tests__/CompactEnquiryForm.test.tsx
node --max-old-space-size=1024 node_modules/typescript/bin/tsc --noEmit --incremental false
node node_modules/next/dist/bin/next build
```

Vite emitted the existing native-config-loader compatibility warning. Test submissions used mocked fetch and synthetic details; no real enquiry was submitted to the user's store.

## Manual verification still required

The reference’s background image and markup were inspected through the connected browser, and the downloaded image was visually inspected. After implementation, browser screenshot capture failed and both fresh and existing local webviews timed out attaching. Therefore **the final form's desktop/mobile visual, focus and live browser submission checks remain pending**, and no new application screenshot is published or claimed. The README links this record instead of reusing an earlier form screenshot.

Preview once the browser connection is restored: `http://localhost:3137/#enquiry`. Confirm two-column desktop presentation, stacked small-screen fields, readable receipt/error text, unchecked consent, preference validation and recovery before visual sign-off. A pixel-identical result is not certified.

New-head GitHub CI is separate. No merge, deployment, live provider action or account change. Broader Facilities work remains open.

## Follow-up · 14 December

The browser connection recovered. [Actual desktop/mobile and fictional submission acceptance](compact-enquiry-browser-local-2026-12-14.md) now closes the visual gap recorded above. The earlier pending status remains historical.

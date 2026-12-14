# Compact enquiry browser acceptance · 14 December 2026

Application revision `d34497f794e639f4f6a1bebb0940d2bdbcaf6001`; this follow-up changes two test files and documentation/assets only. It resolves the visual-verification gap recorded on 12 December. No application or palette change was needed.

## Browser checks

Restored the stopped local preview, then inspected the current six-field form and reference background. The regular preview initially lacked `DUBAI_PORTAL_DATA_DIR` and returned “Enquiry services are temporarily unavailable”. Configured a new dedicated local demo folder in that preview copy’s private `.env.local`; existing stores and credentials were not changed. It now prepares the form and enables Send. This does not restore owner/Admin credentials; those remain separate configuration. The `.env.local` and demo runtime data are not published.

On a separate loopback production-build fixture with synthetic accounts/data:

- Desktop form visually inspected; fresh screenshot saved. Native keyboard Enter opens the preferences disclosure. Selecting Phone makes phone required and email optional; switched back to Email afterward.
- At 320px the six fields stack, each 235px wide at x=35; no horizontal overflow. Screenshot shows the introduction and upper form at that viewport. Temporary viewport override reset afterward.
- Filled fictional name/email/area/message and clicked Send with consent unchecked. Browser blocked submission, focused the consent input and showed no receipt. After explicitly checking consent, Send saved **DPD-E-BE2FD730**.
- Read-only corroboration of the synthetic store confirmed website/home source, permission `enquiry`, preference Email and status New. Receipt heading computed navy `rgb(16,39,68)` against white and remained readable. No real message, email or call was sent. No enquiry was submitted to the regular preview’s store.

[Desktop form](assets/form-acceptance-2026-12-14/desktop-form.jpg) · [320px viewport](assets/form-acceptance-2026-12-14/mobile-form.jpg) · [Saved fictional receipt](assets/form-acceptance-2026-12-14/saved-receipt.jpg) · [Manifest and hashes](assets/form-acceptance-2026-12-14/manifest.json).

This covers the form and intake acknowledgement, not a new operator assignment/client-brief journey or exhaustive accessibility/device acceptance. The earlier owned-brief journey remains separately dated evidence.

## Automated checks and CI correction

At the application revision, [CI run 48961769532](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/48961769532) passed both backend/database integrations and seven durable browser cases. Python 3.12 database report: 410 passed and one documented expected failure. Frontend had 1,553 passes and two stale expectations: Admin console versus current Admin sign in, and Submit property enquiry versus compact Send/default-empty area.

Updated PortalWebsite to check the current Admin sign-in link inside website navigation and retain its `/admin/login` destination assertion. Updated WebsitePhases to use Send, explicitly fill a fictional area and verify that exact area in the posted payload. Retained no-automatic-POST, consent, source and receipt assertions. No tests or assertions were removed.

**All 1,555 frontend tests in 159 files passed locally**, with the complete suite:

```text
node --max-old-space-size=1536 node_modules/vitest/vitest.mjs run --maxWorkers=1 --pool=threads
node node_modules/eslint/bin/eslint.js src/__tests__/WebsitePhases.test.tsx src/__tests__/PortalWebsite.test.tsx
node --max-old-space-size=1024 node_modules/typescript/bin/tsc --noEmit --incremental false
```

Scoped lint and whole-project TypeScript passed. Existing Vite config-loader compatibility warning remains. No new production build was needed for tests/docs-only changes; the actual browser fixture used the existing final production build from the recorded application revision.

The previous browser-connection failure remains a historical fact; desktop/mobile and actual fictional submission were completed on 14 December. New-head GitHub checks remain separate from these local results. No merge or deployment. Broader Facilities development remains open.

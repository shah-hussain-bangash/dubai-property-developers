# Supplied-reference footer · 12 December 2026

CSS-only follow-up to `f39035a8e44ba5d83278293b6be38dddf8302b8e`.

The user clarified the intended treatment with a screenshot: a navy-to-black footer and white lower cards. This supersedes the earlier interpretation that all footer panels should be black. Kept the established #031329 navy, black, white and existing text/gold tokens. Retained this portfolio’s branding, information and destinations; no third-party company claims/contact details were added.

Updated the shared public footer with a radial navy-to-black background, aligned three-column rows, aligned white cards, navy card copy, rounded enquiry link, compact spacing and inherited responsive stacking. The header, other sections, authentication and intake behaviour are unchanged.

## Checks and evidence

- Actual local browser at `http://localhost:3137/`: footer computed gradient uses `rgb(3, 19, 41)` to `rgb(0, 0, 0)`; all three lower panels white, copy `rgb(16, 39, 68)` and their top edges aligned at 743 CSS pixels in the captured viewport. No horizontal overflow at that desktop viewport.
- Visually inspected the current footer against the supplied screenshot. [Actual browser capture](assets/current-ui-2026-12-12/website-footer-reference.jpg), with source hash/provenance in the [manifest](assets/current-ui-2026-12-12/manifest.json). This is a reference-inspired treatment using our own content, not pixel-identical certification.
- Isolated production build passed with final stylesheet (`node node_modules/next/dist/bin/next build` in the owned build copy). Existing preview and user data preserved. Scoped whitespace check passed.
- No application tests added or rerun for this visual CSS change. Browser-startup acceptance at the preceding revision remains separate; new GitHub checks must not be inferred from older counts.

The README now shows this version; earlier screenshots and the previous footer record are historical. No form submission, real customer/provider action, merge or deployment.

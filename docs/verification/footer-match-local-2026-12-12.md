# Shared footer colour correction · 12 December 2026

Local CSS-only follow-up to `fe4fcc8f24c8e99f4aec27c64b896cf315b33ed5`.

The public header and footer backgrounds were already black, but three footer panels used white surfaces and navy text. Changed those panel surfaces to the existing black token, with white copy, existing gold headings, subtle white borders and matching gold link hover/focus. Content, routes, account logic and global palette tokens are unchanged.

## Verification

- Browser at `http://localhost:3137/` and `/catalogue`: header, footer and all three panel backgrounds measured `rgb(0, 0, 0)`; panel copy `rgb(255, 255, 255)` and headings `rgb(215, 166, 77)`. The catalogue had no horizontal overflow at the existing desktop viewport; its 19 footer links remain present.
- Visually inspected the full desktop footer. Screenshot: [matched footer](assets/current-ui-2026-12-12/website-footer.jpg); provenance/hash in the adjacent [manifest](assets/current-ui-2026-12-12/manifest.json).
- Isolated production build passed using `node node_modules/next/dist/bin/next build` in the owned build copy, with the final stylesheet copied from the main checkout. This includes framework type validation. Existing preview service and user data were preserved.
- `git diff --check -- apps/dashboard/src/features/portal/ReferenceHome.module.css` passed. No new automated tests added or application suite rerun for this visual CSS correction. Earlier frontend counts and the known durable-browser CI startup failure remain historical, not new results for this increment.

The README includes the new footer capture and explicitly identifies the preceding catalogue capture as predating this styling fix. No form submission, account change, merge or deployment.

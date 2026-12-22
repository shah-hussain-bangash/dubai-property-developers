# Frontend test query typing — local correction

12 December 2026 (Asia/Dubai). Base application revision: 82b782aa7e5be4622faa2a86ffab7f69a19e0fb5.

GitHub frontend job 150568430981 in run 48954259661 passed lint but rejected unsupported `exact` properties in Testing Library role-query options. This included earlier website tests and the new gap regression. The focused Vitest run transpiled these tests without type checking; the isolated build snapshot had older test copies. No application failure or palette change is implied by this test-type error.

Removed the unsupported properties in DevelopersWebsite, EditorialHome, InvestorGuide and WebsiteGaps tests. Literal accessible-name matching and all assertions remain. Current scoped test copies were also placed in the owned build snapshot so its future type validation does not silently use these older copies. No type checks or lint rules were disabled.

## Final local validation

- Whole frontend TypeScript passed: `node --max-old-space-size=2048 node_modules/typescript/bin/tsc --noEmit --incremental false`.
- Whole frontend test suite passed: **157 files / 1,550 tests**, in 218.62 seconds. Command: `node --max-old-space-size=1536 node_modules/vitest/vitest.mjs run --maxWorkers=1 --pool=threads`.
- Scoped ESLint passed for the four corrected test files. Scoped redacted credential scan passed.
- No application source or CSS changed in this correction. The built browser/HTTP journey, public-page checks and unchanged palette evidence at the base application revision remain applicable to the application; the earlier test source manifest is a snapshot of that revision, superseded for these four test files by the hashes below.

The previous run's frontend failure is historical. New-head CI must be checked separately; no merge or deployment occurred. Physical-device, screen-reader, other-engine and real-user performance acceptance remain outside the recorded local checks.

## Corrected test source SHA-256

- apps/dashboard/src/__tests__/DevelopersWebsite.test.tsx: `959cb8ea94f3b9c1196fc45518fad8324b90853846631a1cddd28efe1401fe7d`
- apps/dashboard/src/__tests__/EditorialHome.test.tsx: `0ef4a653ca70f073ac75269d7c03a81335a9d4bdf0e01581cf03b9bf13499aea`
- apps/dashboard/src/__tests__/InvestorGuide.test.tsx: `98fc0a27bd103c283777576224c069925f265d0ba7644d7158206878db48ea63`
- apps/dashboard/src/__tests__/WebsiteGaps.test.tsx: `6709717bb52b37ec4a47ae29c8f98e8ebde94f4f00225c239314a4136b5fabfc`

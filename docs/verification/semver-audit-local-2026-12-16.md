# Dashboard semver audit correction — local verification

16 December 2026. Base revision: `32318a259f8a6a355a8f5e390045db088cb37eb8`, PR #87.

The frontend CI job was blocked by the moderate `semver` range-parsing advisory [GHSA-rfgr-cjwv-66j6](https://github.com/advisories/GHSA-rfgr-cjwv-66j6). Its patched releases include 6.3.2 and 7.8.6. The lockfile now resolves the root semver 6.3.1 → 6.3.2 and is-bun-module's nested semver 7.8.5 → 7.8.6. Exactly these two package entries changed, within their existing major versions. The manifest, overrides, audit threshold and workflow remain unchanged.

The published base's manifest and lockfile were copied into an isolated directory. `npm update semver --package-lock-only --ignore-scripts --no-fund` resolved the patches; semantic comparison confirmed only the two entries changed. A subsequent clean `npm ci --no-audit --no-fund` succeeded. A fresh `npm audit --audit-level=moderate --json` against the public registry reported **zero vulnerabilities at all severity levels**.

Validation against the clean installation:

- **1,572 frontend tests passed across 160 files**, zero failures/skips, 103.02 seconds.
- Typecheck passed.
- Lint passed with zero errors and 11 existing image-optimization warnings.
- Production build passed using task-owned TEMP/TMP paths; no private environment/data files were copied.
- The final publication scope passed the existing redacted credential scanner without new exceptions.

The initial isolated test attempt omitted `vitest.setup.ts` and could not start any tests. After correcting the validation copy, the complete suite above passed. That initial failure is retained locally and is not counted as application test results. An initial audit request without registry access also failed; the successful fresh registry audit above is the reported result.

Reproduce from `apps/dashboard` with the supported Node version:

```powershell
npm ci --no-audit --no-fund
npm audit --audit-level=moderate
npm run lint
npm run typecheck
npm test -- --maxWorkers=2
npm run build
```

Use a disposable checkout/build directory to preserve any running app and its dependencies. On this Windows host, the isolated build used a directory-local TEMP/TMP to avoid unrelated inaccessible temporary paths. Backend/browser suites were not repeated because no application source or backend dependency changed. Existing backend expected failures remain historical in the Facilities verification documents.

[Machine-readable results](semver-audit-local-2026-12-16.json) and [source checksums](semver-audit-source-manifest-2026-12-16.json) identify the local evidence and published files. No UI screenshot is added because the change has no visual behavior. GitHub checks on the new revision still need verification; local success does not claim a CI result.

Facilities activation, remaining workspaces, work-order lifecycle and external-provider acceptance remain pending. No merge or deployment occurred.

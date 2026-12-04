# Local-only portfolio demo

Scope confirmed on **4 December 2026**: demonstrate the application locally with
fictional records and mock integrations. Hosted acceptance, deployment, billing
and real-provider delivery are optional future work, not exit conditions for this
local demonstration. The PR remains open for review; this is not merge approval.

## Verified baseline

Application revision: `b703add6713239e176d8fdb23387158aa6290cd3` in
[PR #87](https://github.com/shah-hussain-bangash/dubai-property-developers/pull/87).
All **12 checks passed** at that revision in the
[reference CI run](https://github.com/shah-hussain-bangash/dubai-property-developers/actions/runs/47279917417).

| Evidence | Recorded scope and result |
| --- | --- |
| [Fresh local portal journey](../verification/portfolio-demo-journey-local-2026-12-04.md) | Real Next.js HTTP routes: fictional intake, consent, approved assignment, owned brief, source linkage, duplicate prevention, other-operator isolation, restart and restored backup passed. Receipt `DPD-E-4CFA959A`. This is HTTP acceptance, not a new browser run. |
| Dashboard checks | 1,255 tests across 117 files, type check, lint and production build passed in the clean 4 December run. The dependency audit reported zero known vulnerabilities on that date. |
| [Durable mock actions](../verification/durable-actions-local-2026-12-04.md) | 45 focused checks passed, including separate-process execution/replay, restored backup, encryption and blocked retry of unfinished attempts. Network-disabled API/worker replacement passed. |
| Backend CI | Python 3.15 recorded 2,782 passed, 156 skipped and four existing xfails, with 84.26% coverage. Both Python versions and both database integration jobs succeeded. Skips and xfails are not passes. |
| [Per-agent source acceptance](../verification/all-agent-knowledge-acceptance-local-2026-11-26.md) | Historical local 13-agent source-format, citation and abstention evidence; its date and tested revision remain explicit. Current CI does not turn that older browser record into a fresh browser run. |
| [Supplied website checks](../verification/supplied-website-faq-ranking-local-2026-12-04.md) | A later local import exposed a FAQ ranking tie. The fix at `7e51daf30006e148d7e9c92583ab8b856284fcf2` passed 94 focused and 2,790 full local backend tests; actual browser checks confirmed the cited answer and source boundaries. |
| [Supplied knowledge restore](../verification/supplied-knowledge-restore-local-2026-12-04.md) | A private backup restored the supplied Supervisor page and separate question set; 2/2 checks passed, the other 12 agents and another organization stayed excluded, and active records remained unchanged. This was scripted TestClient verification, not browser or full-system recovery. |

This scope decision changes documentation only. It does not rerun the application,
replace the recorded revisions, or certify every planned agent capability.

## Set up a separate local checkout

Use a fresh checkout of the PR branch to preserve any existing work or data.
Requirements: Git, Python 3.12+ and Node.js 22.12+. Docker is optional for this
demonstration. From PowerShell:

```powershell
git clone --branch test/all-agent-source-api-boundaries https://github.com/shah-hussain-bangash/dubai-property-developers.git dubai-property-demo
Set-Location dubai-property-demo
powershell -File scripts/setup/setup-windows.ps1
```

The setup installs development dependencies and creates `.env` only if absent.
Keep mock integration/model settings and use fictional inputs throughout.

## Reproduce the verified disposable journey

From that checkout's root:

```powershell
New-Item -ItemType Directory -Path .data -Force | Out-Null
Push-Location apps/dashboard
npm.cmd run build
Pop-Location
& .\.venv\Scripts\python.exe scripts/maintenance/check_portal_journey.py --dashboard apps/dashboard --output .data/local-portal-journey.json
```

The helper creates its own local Admin/operator credentials, starts a loopback-only portal,
verifies the journey through restart and a restored copy, then stops its server
and removes its temporary accounts/data. The JSON records that run's fictional
IDs; passwords and cookies are excluded. The backend agent service is outside
this portal-only rehearsal.

## Open the interactive local application

For a persistent fictional workspace, use two PowerShell terminals in the fresh
checkout. In **terminal 1**, start the mock API:

```powershell
$env:ENVIRONMENT = 'test'
$env:INTEGRATIONS_MODE = 'mock'
$env:LLM_PROVIDER = 'mock'
$env:AUTH_MODE = 'dev'
& .\.venv\Scripts\python.exe -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000
```

In **terminal 2**, choose a local Admin password through the hidden prompt, set a
separate private portal-data path and start the dashboard:

```powershell
$env:DUBAI_PORTAL_ADMIN_EMAIL = 'fictional.admin@example.test'
$env:DUBAI_PORTAL_DATA_DIR = Join-Path (Get-Location).Path '.data\local-demo\portal'
$env:DUBAI_PORTAL_PASSWORD_HASH = & .\.venv\Scripts\python.exe -c "import getpass,hashlib,secrets; p=getpass.getpass('Choose a local Admin password (12-128 characters): '); assert 12 <= len(p) <= 128; s=secrets.token_bytes(16); h=hashlib.scrypt(p.encode(),salt=s,n=32768,r=8,p=3,maxmem=64*1024*1024,dklen=64); print(chr(36).join(['scrypt','32768','8','3',s.hex(),h.hex()]))"
if ($LASTEXITCODE -ne 0) { throw 'Choose a valid password before starting the dashboard.' }
$env:NEXT_PUBLIC_API_BASE_URL = 'http://localhost:8000'
$env:NEXT_PUBLIC_PORTAL_PROXY = '0'
Push-Location apps/dashboard
npm.cmd run dev -- --hostname 127.0.0.1 --port 3000
```

Open [the local website](http://localhost:3000), then sign in as Admin using
`fictional.admin@example.test` and the password you chose. Members register
separately; Admin approves operator access in Agent management. Use the
[recorded journey](../verification/portfolio-demo-journey-local-2026-12-04.md)
as the walkthrough. Each agent's Knowledge page accepts its assigned sources;
an empty or unsupported question should abstain. Source-only quotations and
mock/deterministic responses are not model training or general AI generation.

This manual startup recipe is separate from the executed disposable HTTP
rehearsal; no fresh interactive browser acceptance is claimed by these commands.
Local portal sign-in and backend development authentication are separate
boundaries. They do not establish a production identity integration.

## Stop, retain and describe the demo

Press **Ctrl+C** in each terminal. The interactive portal remains under
`.data/local-demo/portal`; default knowledge/memory/task files use the private
paths in `.env`. Preserve these separately if you want to retain fictional work.
Optional encrypted action storage also needs its matching private key to restore;
follow its verification guide before enabling it. Do not delete an existing
workspace merely to reset a demo.

Use this portfolio description:

> A locally verified, full-stack property enquiry and operations demo with
> agent-specific source knowledge, ownership controls, approval safeguards,
> automated tests and tested local recovery. External delivery uses mocks;
> production and hosted acceptance are separate future work.

The four recorded recovery/fencing expected failures, production identity,
contact-wide consent synchronization, live providers, voice/telephony and paid
plans remain documented limitations or extensions. The local-only choice does
not claim those capabilities are complete.

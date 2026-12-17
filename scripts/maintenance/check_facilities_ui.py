"""Inspect an explicitly enabled loopback synthetic Facilities preview in owned Chromium."""

import argparse
import hashlib
import json
import time
import traceback
from pathlib import Path
from urllib.parse import urlsplit

from tests.browser.browser_runtime import isolated_chromium


def run(url, binary, output):
    parsed = urlsplit(url)
    if (
        parsed.hostname not in {"127.0.0.1", "localhost"}
        or parsed.path != "/facilities-preview"
        or parsed.scheme not in {"http", "https"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Explicit loopback Facilities preview URL required")
    output.mkdir(parents=True, exist_ok=False)
    fixture = output / "fictional-repair.svg"
    fixture.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="500" height="220"><rect width="500" height="220" fill="#15354d"/><text x="30" y="70" fill="#ffe0a0" font-size="23">FICTIONAL REPAIR EVIDENCE</text><text x="30" y="120" fill="white" font-size="18">UI sample only - not a real repair</text><path d="m40 165 20 20 40-45" fill="none" stroke="#7affc0" stroke-width="6"/></svg>',
        encoding="utf-8",
    )
    source_root = Path(__file__).resolve().parents[2]
    paths = sorted((source_root / "apps/dashboard/src/features/facilities").glob("*"))
    paths += [
        source_root / path
        for path in [
            "apps/dashboard/src/app/facilities-preview/page.tsx",
            "apps/dashboard/src/app/(dashboard)/facilities/page.tsx",
            "apps/dashboard/src/lib/navigation.ts",
        ]
    ]

    def manifest():
        return {
            path.relative_to(source_root).as_posix(): hashlib.sha256(
                path.read_text(encoding="utf-8").replace("\r\n", "\n").encode()
            ).hexdigest()
            for path in paths
            if path.is_file()
        }

    report = {
        "scope": "Actual local browser; synthetic UI fixtures, no backend integration or production acceptance",
        "passed": False,
        "checks": [],
        "screenshots": [],
        "source_sha256_lf": manifest(),
    }
    start = time.monotonic()
    try:
        with isolated_chromium(binary, output) as browser:
            browser.call("Page.navigate", {"url": url})
            browser.wait(
                "document.body.textContent.includes('SYNTHETIC UI PREVIEW') && document.activeElement?.tagName==='H2'",
                timeout=25,
            )
            browser.call("Accessibility.enable")

            def click(name, tag="button"):
                browser.evaluate(
                    "(()=>{const item=[...document.querySelectorAll("
                    + json.dumps(tag)
                    + ")].find(e=>(e.getAttribute('aria-label')||e.textContent.trim())==="
                    + json.dumps(name)
                    + "&&e.getClientRects().length);if(!item||item.disabled)throw Error('Unavailable UI action: '+"
                    + json.dumps(name)
                    + ");item.click();})()"
                )

            def field(label, value):
                browser.evaluate(
                    "(()=>{const label=[...document.querySelectorAll('label')].find(e=>e.firstChild?.textContent.trim()==="
                    + json.dumps(label)
                    + ");const input=label?.querySelector('input,select,textarea');if(!input||input.disabled)throw Error('Unavailable field');input.focus();Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input),'value').set.call(input,"
                    + json.dumps(value)
                    + ");input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));})()"
                )

            def text(expected):
                browser.wait("document.body.textContent.includes(" + json.dumps(expected) + ")")

            def role(value):
                field("Preview workspace persona (simulation)", value)

            def screenshot(name):
                browser.evaluate(
                    "window.scrollTo(0,0)"
                    if name == "01-overview-desktop"
                    else "document.querySelector('h2[tabindex]')?.scrollIntoView({block:'start'})"
                )
                browser.evaluate(
                    "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))"
                )
                browser.screenshot(output / (name + ".png"))
                report["screenshots"].append(name + ".png")

            def note(value):
                field("Action reason, details or related-report reference", value)

            screenshot("01-overview-desktop")
            assert browser.evaluate(
                "getComputedStyle([...document.querySelectorAll('label')].find(e=>e.textContent.startsWith('Facilities page'))).display==='none'"
            ), "Desktop uses sidebar rather than a duplicate page selector"
            report["contrast"] = browser.evaluate("""(()=>{
                const root=document.querySelector('[dir][lang]');
                const rgb=value=>value.match(/[\\d.]+/g).slice(0,3).map(Number);
                const luminance=color=>rgb(color).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4}).reduce((n,v,i)=>n+v*[.2126,.7152,.0722][i],0);
                const pairs=[['body',root,document.querySelector('main')],['muted',root.querySelector('small'),root.querySelector('small')?.closest('div')],['button',root.querySelector('button'),root.querySelector('button')],['input',root.querySelector('select'),root.querySelector('select')],['banner',root.firstElementChild,root.firstElementChild]];
                return pairs.map(([name,foreground,background])=>{const a=getComputedStyle(foreground).color;const b=getComputedStyle(background).backgroundColor;const x=luminance(a),y=luminance(b);return {name,foreground:a,background:b,ratio:Number(((Math.max(x,y)+.05)/(Math.min(x,y)+.05)).toFixed(2))};});
            })()""")
            assert all(pair["ratio"] >= 4.5 for pair in report["contrast"]), report["contrast"]
            report["checks"].append(
                "Measured five representative rendered text/surface contrast pairs at 4.5:1 or higher; not an exhaustive accessibility certification"
            )
            click("Supervisor review")
            click("Simulate AI unavailable")
            text("AI is unavailable. Manual assessment and urgent notification remain available.")
            click("Acknowledge urgent alert")
            click("Record manual assessment")
            click("Approve this version and assignment")
            click("Simulate approval expiry")
            click("Simulate dispatch")
            text("Approval is expired or no longer matches")
            note("Fictional details changed; require a fresh review")
            click("Change report; require re-review")
            click("Record manual assessment")
            click("Approve this version and assignment")
            click("Simulate dispatch")
            click("Simulate lost response")
            text("Do not dispatch again.")
            assert browser.evaluate(
                "![...document.querySelectorAll('button')].some(e=>e.textContent.trim()==='Simulate dispatch')"
            )
            screenshot("02-uncertain-delivery-desktop")
            click("Reconcile simulated receiver")
            role("technician")
            click("Technician workspace")
            note("Fictional repair notes for a UI verification sample")
            dom = browser.call("DOM.getDocument")
            node = browser.call(
                "DOM.querySelector",
                {"nodeId": dom["root"]["nodeId"], "selector": "input[type=file]"},
            )
            browser.call(
                "DOM.setFileInputFiles",
                {"nodeId": node["nodeId"], "files": [str(fixture.resolve())]},
            )
            text("fictional-repair.svg")
            browser.call(
                "Emulation.setDeviceMetricsOverride",
                dict(width=390, height=844, deviceScaleFactor=1, mobile=True),
            )
            screenshot("03-technician-mobile")
            assert browser.evaluate(
                "getComputedStyle([...document.querySelectorAll('label')].find(e=>e.textContent.startsWith('Facilities page'))).display!=='none'"
            ), "Mobile page selector must be available"
            assert browser.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            click("Submit repair for verification")
            role("supervisor")
            # Mobile navigation is a native selector; hidden desktop controls are not used.
            field("Facilities page", "verification")
            note("Fictional repair incomplete; return to technician")
            click("Return incomplete repair")
            role("technician")
            field("Facilities page", "technician")
            note("Fictional revised repair notes")
            dom = browser.call("DOM.getDocument")
            node = browser.call(
                "DOM.querySelector",
                {"nodeId": dom["root"]["nodeId"], "selector": "input[type=file]"},
            )
            browser.call(
                "DOM.setFileInputFiles",
                {"nodeId": node["nodeId"], "files": [str(fixture.resolve())]},
            )
            click("Submit repair for verification")
            role("supervisor")
            field("Facilities page", "verification")
            note("Fictional revised evidence verified")
            click("Verify repair and close")
            role("resident")
            field("Facilities page", "resident")
            screenshot("04-resident-mobile")
            note("Fictional persistent issue; please review")
            click("Request reopening")
            role("supervisor")
            field("Facilities page", "review")
            note("Fictional reopening approved for reassessment")
            click("Approve reopening")
            report["checks"].append(
                "Actual UI journey: independent urgent acknowledgement, stale approval denial, lost-response reconciliation, repair rejection/rework, supervisor closure and resident reopening"
            )

            browser.call(
                "Emulation.setDeviceMetricsOverride",
                dict(width=1365, height=1000, deviceScaleFactor=1, mobile=False),
            )
            click("Incidents & reporting")
            field("Report title", "Fictional unsaved draft")
            click("Building & portfolio reports")
            text("Keep your unsaved preview draft?")
            assert browser.evaluate("document.activeElement.textContent==='Keep editing'")
            for modifiers, expected in [(8, "Discard preview draft"), (0, "Keep editing")]:
                browser.call(
                    "Input.dispatchKeyEvent",
                    dict(
                        type="keyDown",
                        key="Tab",
                        code="Tab",
                        windowsVirtualKeyCode=9,
                        modifiers=modifiers,
                    ),
                )
                browser.call(
                    "Input.dispatchKeyEvent",
                    dict(
                        type="keyUp",
                        key="Tab",
                        code="Tab",
                        windowsVirtualKeyCode=9,
                        modifiers=modifiers,
                    ),
                )
                browser.wait("document.activeElement.textContent===" + json.dumps(expected))
            click("Keep editing")
            assert browser.evaluate(
                "[...document.querySelectorAll('input')].some(e=>e.value==='Fictional unsaved draft')"
            )
            click("Building & portfolio reports")
            click("Discard preview draft")
            report["checks"].append(
                "Unsaved-draft confirmation traps keyboard focus and preserves text when editing continues"
            )

            role("admin")
            click("Buildings, units & assets")
            click("Add fictional record", "summary")
            for label, value in [
                ("Building name", "Fictional Cedar B"),
                ("Portfolio reference", "PORTFOLIO-DEMO"),
                ("Accountable owner", "Fictional manager"),
                ("Location and access notes", "Fictional access context; no real codes"),
            ]:
                field(label, value)
            click("Add to fictional sample")
            text("Fictional Cedar B")
            click("Review update")
            field("Building name", "Fictional Cedar B updated")
            field("Reason / evidence / update details", "Fictional directory review")
            click("Apply reviewed sample update")
            text("Fictional Cedar B updated")
            screenshot("05-directory-desktop")
            click("Units")
            click("Add fictional record", "summary")
            for label, value in [
                ("Unit reference", "303"),
                ("Building reference", "Fictional Cedar B updated"),
                ("Permitted occupant / owner reference", "RES-03"),
                ("Access restrictions", "Synthetic only"),
            ]:
                field(label, value)
            click("Add to fictional sample")
            click("Assets")
            click("Add fictional record", "summary")
            for label, value in [
                ("Asset work category", "water"),
                ("Asset reference", "PIPE-303"),
                ("Building / unit", "Fictional Cedar B updated / 303"),
                ("Maintenance owner", "Fictional plumbing"),
                ("Asset type and service context", "Synthetic water asset"),
            ]:
                field(label, value)
            click("Add to fictional sample")
            role("supervisor")
            click("Incidents & reporting")
            field("Permitted location and asset", "SAMPLE-assets-3")
            field("Report title", "Fictional Cedar B water report")
            field(
                "Observed details; do not infer cause or safety",
                "Fictional observed water; no diagnosis",
            )
            click("Create sample report")
            text("Fictional Cedar B updated / 303 / PIPE-303")
            role("resident")
            click("Incidents & reporting")
            assert browser.evaluate(
                "![...document.querySelectorAll('select[name=assetRef] option')].some(e=>e.textContent.includes('303')) && !document.body.textContent.includes('Fictional Cedar B water report')"
            )
            report["checks"].append(
                "New building, unit and category-linked asset flow into incident intake; another resident preview scope cannot select or see that report"
            )

            role("supervisor")
            click("Maintenance calendar")
            click("Add fictional record", "summary")
            for label, value in [
                ("Inspection / schedule title", "Fictional weekly inspection"),
                ("Building / unit / asset", "Cedar A / 101 / PIPE-101"),
                ("Assigned inspector", "TECH-01"),
                ("First due date", "2026-12-15"),
                ("Inspection checklist and completion evidence", "Fictional checklist reference"),
            ]:
                field(label, value)
            click("Add to fictional sample")
            click("Create sample inspection occurrence")
            click("Simulate missed task")
            text("Missed task; follow-up required")
            text("3 scheduled sample dates in this month")
            click("Inspect 2026-12-22: 1 scheduled samples")
            text("Individual occurrence outcomes remain unconnected.")
            screenshot("06-maintenance-desktop")
            click("Handover & warranty")
            click("Add fictional record", "summary")
            for label, value in [
                ("Defect / inspection title", "Fictional handover defect"),
                ("Building / unit / asset", "Cedar A / 202 / AC-202"),
                ("Claim owner", "Fictional warranty reviewer"),
                ("Coverage start", "2026-01-01"),
                ("Coverage end", "2027-01-01"),
                ("Defect evidence and claim reason", "Fictional handover evidence only"),
            ]:
                field(label, value)
            click("Add to fictional sample")
            text("Fictional handover defect")
            screenshot("07-handover-desktop")
            report["checks"].append(
                "Directory create/edit, assigned maintenance occurrence/missed-task state and handover/warranty evidence editor operate on synthetic memory only"
            )

            screens = [
                "Facilities overview",
                "Buildings, units & assets",
                "Incidents & reporting",
                "Supervisor review",
                "Evidence & procedures",
                "Work orders & delivery",
                "Technician workspace",
                "Verify repairs",
                "Recurring faults",
                "Contractors & performance",
                "Maintenance calendar",
                "Handover & warranty",
                "Resident requests",
                "Utility readings",
                "Building & portfolio reports",
                "Audit history",
                "Staff & settings",
            ]
            for index, name in enumerate(screens):
                if name == "Staff & settings":
                    role("admin")
                elif name == "Technician workspace":
                    role("technician")
                elif name == "Resident requests":
                    role("resident")
                else:
                    role("supervisor")
                click(name)
                browser.wait("document.activeElement?.tagName==='H2'")
                screenshot(f"screen-{index + 1:02d}")
                assert browser.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), name
            report["checks"].append(
                "All seventeen workspace screens inspected in actual desktop Chromium without document horizontal overflow"
            )

            role("supervisor")
            click("Utility readings")
            click("Validate sample readings")
            text("more validated contiguous daily input is required")
            csv = "meter,date,value,unit\n" + "\n".join(
                f"M,2026-01-{i + 1:02d},{20 if i == 14 else 10},kWh" for i in range(15)
            )
            field("Fictional CSV readings", csv)
            click("Validate sample readings")
            text("median 10, latest 20")
            text("Not a prediction.")
            screenshot("08-utilities-desktop")
            click("العربية")
            browser.call(
                "Emulation.setDeviceMetricsOverride",
                dict(width=768, height=1024, deviceScaleFactor=1, mobile=False),
            )
            screenshot("09-arabic-tablet")
            assert browser.evaluate(
                "document.querySelector('[dir=rtl][lang=ar]')!==null && document.documentElement.scrollWidth<=innerWidth+1"
            )
            browser.call(
                "Emulation.setDeviceMetricsOverride",
                dict(width=320, height=760, deviceScaleFactor=1, mobile=True),
            )
            screenshot("10-arabic-small-mobile")
            assert browser.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            click("English")
            # 600 CSS pixels rendered at 2x is recorded as a reflow equivalent, not native zoom certification.
            browser.call(
                "Emulation.setDeviceMetricsOverride",
                dict(width=600, height=900, deviceScaleFactor=2, mobile=False),
            )
            screenshot("11-reflow-200-equivalent")
            assert browser.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            report["checks"].append(
                "Arabic RTL at tablet/320px mobile, English mobile and 200%-equivalent reflow checked; native zoom and real-device/screen-reader acceptance remain pending"
            )
            ax = browser.call("Accessibility.getFullAXTree")
            unnamed = [
                n
                for n in ax["nodes"]
                if not n.get("ignored")
                and n.get("role", {}).get("value") in {"button", "combobox", "textbox", "link"}
                and not n.get("name", {}).get("value")
            ]
            assert not unnamed
            report["checks"].append(
                "Chrome accessibility tree has named buttons, links, textboxes and comboboxes in the inspected view; not a WCAG certification"
            )
            api_requests = [value for value in browser.urls if "/api/" in value]
            assert not api_requests, api_requests
            assert not browser.errors, browser.errors
            report["network"] = {
                "api_requests": len(api_requests),
                "scope": "Own preview assets/HMR only; UI actions do not send operations",
            }
            report["browser"] = browser.call("Browser.getVersion")["product"]
            assert report["source_sha256_lf"] == manifest(), "Source changed during browser check"
            report["passed"] = True
    except Exception:
        report["failure"] = traceback.format_exc()
        raise
    finally:
        report["seconds"] = round(time.monotonic() - start, 2)
        (output / "facilities-browser-report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
    print(
        json.dumps(
            {
                "passed": report["passed"],
                "checks": len(report["checks"]),
                "screenshots": len(report["screenshots"]),
                "seconds": report["seconds"],
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--browser", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    run(args.url, args.browser.resolve(strict=True), args.output.resolve())

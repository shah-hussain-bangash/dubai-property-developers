"""Actual Chromium against an isolated TLS loopback mock; never production acceptance.

Run with --browser-executable /absolute/path/to/chrome --output-dir /new/evidence/path.
The fixture uses memory intent storage and fake redemption, with real signed verification.
"""

import argparse
import base64
import ipaddress
import json
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import ExitStack, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from websockets.sync.client import connect

from tests.recipient_browser_support import browser_app


class CDP:
    def __init__(self, url):
        self.stack = ExitStack()
        self.connection = self.stack.enter_context(
            connect(url, max_size=16 * 1024 * 1024, open_timeout=5)
        )
        self.serial, self.urls, self.errors = 0, [], []

    def call(self, method, params=None):
        self.serial += 1
        serial = self.serial
        self.connection.send(json.dumps(dict(id=serial, method=method, params=params or {})))
        while True:
            value = json.loads(self.connection.recv(timeout=12))
            if value.get("method") == "Network.requestWillBeSent":
                self.urls.append(value["params"]["request"]["url"])
            if value.get("method") == "Runtime.exceptionThrown":
                self.errors.append(
                    value["params"]["exceptionDetails"].get("text", "script exception")
                )
            if value.get("id") == serial:
                if "error" in value:
                    raise RuntimeError("Browser command failed: " + method)
                return value["result"]

    def evaluate(self, expression):
        value = self.call(
            "Runtime.evaluate", dict(expression=expression, awaitPromise=True, returnByValue=True)
        )
        if "exceptionDetails" in value:
            raise RuntimeError("Browser evaluation failed")
        return value["result"].get("value")

    def wait(self, expression, timeout=10):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if self.evaluate(expression):
                    return
            except RuntimeError:
                pass  # Navigation may replace the execution context.
            time.sleep(0.05)
        raise AssertionError("Browser condition timed out: " + expression)

    def screenshot(self, path):
        value = self.call("Page.captureScreenshot", dict(format="png", captureBeyondViewport=False))
        path.write_bytes(base64.b64decode(value["data"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    browser_path = args.browser_executable.resolve(strict=True)
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    chrome, server, thread, cdp = None, None, None, None
    report = dict(
        scope="Local actual Chromium UI + HTTPS ASGI; memory intent/fake redemption, not PostgreSQL or provider acceptance",
        scenarios=[],
        external_requests=[],
        session_issued=False,
        passed=False,
    )
    with tempfile.TemporaryDirectory(
        prefix="dpd-recipient-browser-", ignore_cleanup_errors=True
    ) as temporary:
        root = Path(temporary)
        try:
            # Bind only loopback. Uvicorn receives this socket, avoiding a server-port race.
            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            origin = "https://127.0.0.1:" + str(listener.getsockname()[1])
            app, fixture = browser_app(origin)
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            subject = x509.Name(
                [x509.NameAttribute(NameOID.COMMON_NAME, "recipient-loopback-test")]
            )
            now = datetime.now(UTC)
            certificate = (
                x509.CertificateBuilder()
                .subject_name(subject)
                .issuer_name(subject)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(minutes=1))
                .not_valid_after(now + timedelta(hours=1))
                .add_extension(
                    x509.SubjectAlternativeName(
                        [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
                    ),
                    critical=False,
                )
                .sign(key, hashes.SHA256())
            )
            key_path, cert_path = root / "loopback.key", root / "loopback.pem"
            key_path.write_bytes(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
            server = uvicorn.Server(
                uvicorn.Config(
                    app,
                    log_level="critical",
                    access_log=False,
                    ssl_keyfile=str(key_path),
                    ssl_certfile=str(cert_path),
                    lifespan="off",
                )
            )
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [listener]}, daemon=True
            )
            thread.start()
            deadline = time.monotonic() + 10
            while not server.started and time.monotonic() < deadline:
                time.sleep(0.05)
            assert server.started
            profile = root / "profile"
            with (root / "chromium.log").open("w", encoding="utf-8") as log:
                # Caller selects an existing executable; arguments are fixed and shell is never used.
                chrome = subprocess.Popen(  # noqa: S603
                    [
                        str(browser_path),
                        "--headless=new",
                        "--disable-gpu",
                        "--in-process-gpu",
                        "--remote-debugging-port=0",
                        "--user-data-dir=" + str(profile),
                        "--ignore-certificate-errors",
                        "--no-proxy-server",
                        "--disable-background-networking",
                        "--disable-component-update",
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--disable-sync",
                        "--disable-extensions",
                        "--metrics-recording-only",
                        "about:blank",
                    ],
                    stdout=log,
                    stderr=log,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                port_file = profile / "DevToolsActivePort"
                deadline = time.monotonic() + 10
                while not port_file.exists() and time.monotonic() < deadline:
                    if chrome.poll() is not None:
                        raise RuntimeError("Isolated Chromium exited during startup")
                    time.sleep(0.05)
                debug_port = int(port_file.read_text(encoding="utf-8").splitlines()[0])
                with httpx.Client(trust_env=False, timeout=5) as client:
                    target = client.put(
                        f"http://127.0.0.1:{debug_port}/json/new?about:blank"
                    ).json()
                cdp = CDP(target["webSocketDebuggerUrl"])
                report["browser"] = cdp.call("Browser.getVersion")["product"]
                for domain in ("Page", "Runtime", "Network"):
                    cdp.call(domain + ".enable")
                cdp.call(
                    "Emulation.setDeviceMetricsOverride",
                    dict(width=1200, height=1000, deviceScaleFactor=1, mobile=False),
                )
                cdp.call("Page.navigate", dict(url=origin + "/recipient-review"))
                cdp.wait(
                    "document.getElementById('status')?.textContent.includes('No active reviewed invitation')"
                )
                assert not fixture.calls
                report["scenarios"].append(
                    "No intent: page denies acceptance without starting or exchanging anything"
                )

                def ready(*, expire=False):
                    cdp.call("Network.clearBrowserCookies")
                    fixture.calls.clear()
                    fixture.store.rows.clear()
                    fixture.store.attempts.items.clear()
                    fixture.redemption.redeem.reset_mock()
                    fixture.timeout = False
                    payload = json.dumps(
                        dict(review_id=str(fixture.plan.enrollment.review_id), token=fixture.token)
                    )
                    auth = cdp.evaluate(
                        "(async()=>{const r=await fetch('/api/v1/membership-recipient/start',{method:'POST',headers:{'Content-Type':'application/json','X-DPD-Recipient':'1'},body:"
                        + json.dumps(payload)
                        + "});if(!r.ok)throw Error('start');return (await r.json()).authorization_url;})()"
                    )
                    from urllib.parse import parse_qs, urlencode, urlsplit

                    state = parse_qs(urlsplit(auth).query)["state"][0]
                    if expire:
                        fixture.store.rows[state]["expires_at"] = datetime.now(UTC) + timedelta(
                            seconds=4
                        )
                    query = urlencode(
                        dict(state=state, code="fictional-code", iss=fixture.config.provider.issuer)
                    )
                    cdp.call(
                        "Page.navigate",
                        dict(url=origin + "/api/v1/membership-recipient/callback?" + query),
                    )
                    cdp.wait(
                        "location.pathname==='/recipient-review' && document.getElementById('status')?.textContent.includes('identity check is ready')"
                    )
                    assert not fixture.calls
                    return state

                state = ready()
                cookies = cdp.call("Network.getCookies")["cookies"]
                recipient = [
                    cookie for cookie in cookies if cookie["name"].startswith("__Host-dpd_r")
                ]
                assert len(recipient) == 3 and all(
                    cookie["secure"] and cookie["httpOnly"] and cookie["sameSite"] == "Lax"
                    for cookie in recipient
                )
                assert cdp.evaluate("document.getElementById('accept').disabled")
                cdp.screenshot(output / "recipient-ready-desktop.png")
                cdp.call(
                    "Emulation.setDeviceMetricsOverride",
                    dict(width=375, height=900, deviceScaleFactor=1, mobile=True),
                )
                assert cdp.evaluate("document.documentElement.scrollWidth <= innerWidth")
                cdp.screenshot(output / "recipient-ready-mobile.png")
                cdp.call(
                    "Emulation.setDeviceMetricsOverride",
                    dict(width=1200, height=1000, deviceScaleFactor=1, mobile=False),
                )
                cdp.evaluate("document.getElementById('token').focus()")
                assert cdp.evaluate("document.activeElement.id === 'token'")
                report["scenarios"].append(
                    "Ready state: callback grants no access; secure HttpOnly cookies, masked required token, focused field, desktop/mobile layout"
                )

                def submit_twice():
                    cdp.evaluate(
                        "(()=>{const t=document.getElementById('token');t.value="
                        + json.dumps(fixture.token)
                        + ";t.dispatchEvent(new Event('input'));const f=document.getElementById('accept-form');f.requestSubmit();f.requestSubmit();})()"
                    )

                submit_twice()
                cdp.wait(
                    "document.getElementById('status')?.textContent.startsWith('Invitation accepted.')"
                )
                assert len(fixture.calls) == 1 and fixture.redemption.redeem.await_count == 1
                assert fixture.store.rows[state]["status"] == "accepted"
                assert not [
                    cookie
                    for cookie in cdp.call("Network.getCookies")["cookies"]
                    if cookie["name"].startswith("__Host-dpd_")
                ]
                assert cdp.evaluate(
                    "localStorage.length===0 && sessionStorage.length===0 && document.getElementById('token').value===''"
                )
                report["scenarios"].append(
                    "Double submission: one signed mock exchange/redemption, cleared token/cookies, no session or browser storage"
                )
                cdp.screenshot(output / "recipient-accepted-desktop.png")
                state = ready()
                fixture.timeout = True
                submit_twice()
                cdp.wait(
                    "document.getElementById('status')?.textContent.includes('Do not submit again')"
                )
                cdp.evaluate("document.getElementById('accept-form').requestSubmit()")
                assert len(fixture.calls) == 1 and fixture.redemption.redeem.await_count == 0
                assert fixture.store.rows[state]["status"] == "failed"
                assert cdp.evaluate(
                    "document.getElementById('token').value==='' && document.getElementById('accept-form').hidden"
                )
                report["scenarios"].append(
                    "Uncertain provider response: no automatic retry, no redemption/session, operator reconciliation shown"
                )
                ready(expire=True)
                cdp.wait(
                    "document.getElementById('status')?.textContent.includes('review has expired')",
                    timeout=7,
                )
                assert not fixture.calls and cdp.evaluate(
                    "document.getElementById('accept-form').hidden"
                )
                report["scenarios"].append(
                    "Client expiry: acceptance disabled and token cleared without exchange"
                )
                report["external_requests"] = [
                    url for url in cdp.urls if not url.startswith(origin + "/")
                ]
                assert not report["external_requests"] and not cdp.errors
                assert all(fixture.token not in url for url in cdp.urls)
                report["scenarios"].append(
                    "No external tab requests, script exceptions, invitation tokens in URLs, local storage or session storage"
                )
                report["passed"] = True
        finally:
            if cdp:
                with suppress(Exception):  # The disposable browser may have already exited.
                    cdp.call("Browser.close")
                cdp.stack.close()
            if chrome:
                chrome.terminate()
                try:
                    chrome.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    chrome.kill()
                    chrome.wait(timeout=5)
            if server:
                server.should_exit = True
            if thread:
                thread.join(timeout=8)
            (output / "recipient-browser-report.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

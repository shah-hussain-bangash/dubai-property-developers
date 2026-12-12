"""Disposable TLS and Chromium utilities for the durable browser fixture."""

import ipaddress
import subprocess
import tempfile
import time
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from scripts.maintenance.check_recipient_browser import CDP


def loopback_tls(root):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "durable-recipient-loopback")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    key_file, cert_file = root / "loopback.key", root / "loopback.pem"
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return key_file, cert_file


@contextmanager
def _launch_chromium(binary, root, profile_root):
    profile = profile_root / "profile"
    cdp, process = None, None
    with (root / "chromium.log").open("w", encoding="utf-8") as log:
        try:
            # Explicit caller-selected executable, fixed arguments and no shell.
            process = subprocess.Popen(  # noqa: S603
                [
                    str(binary),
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
            # A busy shared CI runner may need more than ten seconds to publish the port.
            # Keep this bounded; do not relaunch the browser or retry any business action.
            deadline = time.monotonic() + 30
            while True:
                if process.poll() is not None:
                    raise RuntimeError("Disposable browser exited during startup")
                try:
                    port = int(port_file.read_text(encoding="utf-8").splitlines()[0])
                    if not 1 <= port <= 65535:
                        raise ValueError("Invalid disposable browser port")
                    break
                except (OSError, ValueError, IndexError):
                    # Windows can observe this file before Chromium releases its write handle.
                    if time.monotonic() >= deadline:
                        raise RuntimeError(
                            "Disposable browser port was not readable in time"
                        ) from None
                    time.sleep(0.05)
            with httpx.Client(trust_env=False, timeout=5) as client:
                target = client.put(f"http://127.0.0.1:{port}/json/new?about:blank").json()
            cdp = CDP(target["webSocketDebuggerUrl"])
            for domain in ("Page", "Runtime", "Network"):
                cdp.call(domain + ".enable")
            cdp.call(
                "Emulation.setDeviceMetricsOverride",
                dict(width=1200, height=1000, deviceScaleFactor=1, mobile=False),
            )
            yield cdp
        finally:
            if cdp:
                with suppress(Exception):
                    cdp.call("Browser.close")
                cdp.stack.close()
            if process:
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


@contextmanager
def isolated_chromium(binary, root):
    # Chromium's Windows cache paths can exceed MAX_PATH under long workspace paths.
    # This newly owned short profile never reuses a personal browser or pytest cache.
    with tempfile.TemporaryDirectory(
        prefix="dpd-durable-", ignore_cleanup_errors=True
    ) as temporary:
        profile_root = Path(temporary).resolve(strict=True)
        assert profile_root.parent == Path(tempfile.gettempdir()).resolve()
        assert profile_root.name.startswith("dpd-durable-")
        with _launch_chromium(binary, root, profile_root) as browser:
            yield browser

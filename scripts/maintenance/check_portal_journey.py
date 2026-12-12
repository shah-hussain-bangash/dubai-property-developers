"""Fictional HTTP acceptance against a fresh, loopback-only built dashboard.

Owns its server and temporary data only. Never points at an existing hosted site.
No browser automation, backend agent integration or external delivery is claimed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx


def rehearse(
    dashboard: Path, check_accounts: bool = False, check_photos: bool = False
) -> dict[str, Any]:
    manifest = json.loads((dashboard / "package.json").read_text(encoding="utf-8"))
    if manifest.get("name") != "@dubai-real-estate-ai/dashboard":
        raise ValueError("Choose the Dubai dashboard checkout.")
    if not (dashboard / ".next/BUILD_ID").is_file():
        raise ValueError("Run npm ci and npm run build in that isolated checkout first.")
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node.js is required.")
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        port = available.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    password = secrets.token_urlsafe(30)
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=32768, r=8, p=3, maxmem=64 * 1024 * 1024, dklen=64
    )
    environment = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "SYSTEMDRIVE",
            "COMSPEC",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
        }
    }
    environment.update(
        {
            "NODE_ENV": "production",
            "NEXT_TELEMETRY_DISABLED": "1",
            "DUBAI_PORTAL_ADMIN_EMAIL": "fictional.admin@example.test",
            "DUBAI_PORTAL_PASSWORD_HASH": f"scrypt$32768$8$3${salt.hex()}${digest.hex()}",
        }
    )
    with tempfile.TemporaryDirectory(prefix="dubai-fictional-journey-") as temporary:
        root = Path(temporary)
        data = root / "portal-data"
        data.mkdir(mode=0o700)
        log = (root / "server.log").open("w", encoding="utf-8")
        process: subprocess.Popen[str] | None = None

        def stop() -> None:
            nonlocal process
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                process = None

        def start(directory: Path) -> None:
            nonlocal process
            environment["DUBAI_PORTAL_DATA_DIR"] = str(directory)
            process = subprocess.Popen(  # noqa: S603 - fixed local test server, shell disabled
                [
                    node,
                    str(dashboard / "node_modules/next/dist/bin/next"),
                    "start",
                    "--hostname",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=dashboard,
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("The isolated dashboard stopped during startup.")
                try:
                    if (
                        httpx.get(
                            origin + "/api/public/enquiries", timeout=2, trust_env=False
                        ).status_code
                        == 200
                    ):
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(0.2)
            raise RuntimeError("The isolated dashboard did not become ready.")

        def client() -> httpx.Client:
            return httpx.Client(
                base_url=origin, headers={"Origin": origin}, timeout=15, trust_env=False
            )

        def call(
            who: httpx.Client, method: str, path: str, body: Any = None, status: int = 200
        ) -> Any:
            response = who.request(method, path, **({"json": body} if body is not None else {}))
            if response.status_code != status:
                raise AssertionError(
                    f"{method} {path}: expected {status}, got {response.status_code}"
                )
            return response.json()

        admin, alpha, beta, visitor = client(), client(), client(), client()
        try:
            start(data)
            call(
                admin,
                "POST",
                "/api/portal-auth/login",
                {"email": "fictional.admin@example.test", "password": password, "portal": "admin"},
            )
            for person, label in ((alpha, "Alpha"), (beta, "Beta")):
                call(
                    person,
                    "POST",
                    "/api/portal-auth/signup",
                    {
                        "name": f"Fictional Operator {label}",
                        "email": f"fictional.{label.lower()}@example.test",
                        "password": password,
                        "role": "agent",
                        "company": "Fictional demo",
                        "interest": "Synthetic acceptance",
                        "consent": True,
                    },
                    status=201,
                )
                call(person, "POST", "/api/agent-portal/access", {})
                if check_accounts:
                    pending = call(person, "GET", "/api/agent-portal/workspace")
                    assert pending["access"] == "pending"
                    assert all(pending[key] == [] for key in ("enquiries", "clients", "properties"))
            members = call(admin, "GET", "/api/agent-portal/admin")["members"]
            ids = {member["name"]: member["id"] for member in members}
            for identity in ids.values():
                call(
                    admin,
                    "PATCH",
                    f"/api/agent-portal/admin/access/{identity}",
                    {"status": "approved"},
                )
            call(visitor, "GET", "/api/enquiries/admin", status=401)
            call(beta, "GET", "/api/enquiries/admin", status=403)
            ticket = call(visitor, "GET", "/api/public/enquiries")["ticket"]
            message = "Fictional enquiry only: two-bedroom apartment in Dubai Marina."
            intake = {
                "ticket": ticket,
                "consent": True,
                "website": "",
                "name": "Fictional Demo Enquirer",
                "email": "fictional.enquirer@example.test",
                "phone": "",
                "interest": "Dubai Marina apartment",
                "message": message,
                "purpose": "Sale",
                "budgetMax": 2500000,
                "preference": "Email",
                "page": "home",
            }
            receipt = call(visitor, "POST", "/api/public/enquiries", intake, status=201)
            duplicate = call(visitor, "POST", "/api/public/enquiries", intake)
            assert duplicate["duplicate"] is True and duplicate["reference"] == receipt["reference"]
            queue = call(admin, "GET", "/api/enquiries/admin")["enquiries"]
            assert len(queue) == 1
            enquiry = queue[0]
            assert (
                enquiry["permission"] == "enquiry"
                and enquiry["source"] == "website"
                and enquiry["page"] == "home"
            )
            assigned = call(
                admin,
                "PATCH",
                f"/api/enquiries/{enquiry['id']}",
                {
                    "version": enquiry["version"],
                    "enquiry": {
                        "assignedTo": ids["Fictional Operator Alpha"],
                        "status": "Assigned",
                        "notes": "Synthetic acceptance only",
                    },
                },
            )["enquiry"]
            alpha_queue = call(alpha, "GET", "/api/agent-portal/workspace")["enquiries"]
            assert len(alpha_queue) == 1 and alpha_queue[0]["id"] == enquiry["id"]
            brief = {
                "name": intake["name"],
                "email": intake["email"],
                "phone": "",
                "purpose": "Sale",
                "budgetMin": 0,
                "budgetMax": 2500000,
                "community": "Dubai Marina",
                "type": "Apartment",
                "minBeds": 2,
                "stage": "New",
                "notes": f"Source enquiry {receipt['reference']}\n{message}",
            }
            converted = call(
                alpha,
                "POST",
                f"/api/enquiries/{enquiry['id']}/convert",
                {"version": assigned["version"], "client": brief},
            )
            owned = converted["client"]
            assert converted["enquiry"]["clientId"] == owned["id"]
            assert (
                owned["agentId"]
                == converted["enquiry"]["assignedTo"]
                == ids["Fictional Operator Alpha"]
            )
            assert receipt["reference"] in owned["notes"] and message in owned["notes"]

            photo_path: str | None = None
            photo_bytes = b""
            photo_results: dict[str, Any] = {}
            if check_photos:
                property_record = call(
                    alpha,
                    "POST",
                    "/api/agent-portal/properties",
                    {
                        "title": "Fictional preview apartment",
                        "location": "Dubai Marina",
                        "type": "Apartment",
                        "purpose": "Sale",
                        "price": 2000000,
                        "beds": 2,
                        "baths": 2,
                        "area": 1200,
                        "description": "Fictional photo preview acceptance only.",
                        "cover": "marina",
                        "status": "Draft",
                    },
                    status=201,
                )["property"]
                photo_bytes = (dashboard / "public/images/developers/villa.webp").read_bytes()
                upload = alpha.post(
                    f"/api/agent-portal/properties/{property_record['id']}/photos",
                    content=photo_bytes,
                    headers={
                        "Content-Type": "image/webp",
                        "X-Property-Version": str(property_record["version"]),
                    },
                )
                assert upload.status_code == 201
                photo = upload.json()["property"]["photos"][0]
                photo_path = (
                    f"/api/agent-portal/properties/{property_record['id']}/photos/{photo['id']}"
                )

            def verify_photo_visibility() -> None:
                if photo_path is None:
                    return
                response = alpha.get(photo_path + "?preview=640")
                assert response.status_code == 200
                assert response.headers["Content-Type"] == "image/webp"
                assert response.headers["X-Photo-Variant"] == "preview-640"
                assert response.headers["Cache-Control"] == "private, no-store"
                assert len(response.content) < len(photo_bytes)
                assert response.content[:4] == b"RIFF" and response.content[8:12] == b"WEBP"
                assert admin.get(photo_path + "?preview=320").status_code == 200
                assert beta.get(photo_path + "?preview=640").status_code == 404
                assert visitor.get(photo_path + "?preview=640").status_code == 401
                assert alpha.get(photo_path + "?preview=4096").status_code == 400
                assert alpha.get(photo_path).content == photo_bytes
                photo_results.update(
                    original_bytes=len(photo_bytes),
                    preview_bytes=len(response.content),
                    owner_and_admin="passed",
                    anonymous_and_other_operator="refused",
                    invalid_width="refused",
                    no_store="passed",
                    original_unchanged=True,
                )

            def verify_visibility() -> None:
                a = call(alpha, "GET", "/api/agent-portal/workspace")
                b = call(beta, "GET", "/api/agent-portal/workspace")
                assert len(a["clients"]) == len(a["enquiries"]) == 1
                assert (
                    a["clients"][0]["id"] == owned["id"]
                    and a["enquiries"][0]["clientId"] == owned["id"]
                )
                assert b["clients"] == b["enquiries"] == []
                call(
                    beta,
                    "POST",
                    f"/api/enquiries/{enquiry['id']}/convert",
                    {"version": assigned["version"], "client": brief},
                    status=404,
                )
                verify_photo_visibility()

            verify_visibility()
            stop()
            start(data)
            verify_visibility()
            stop()
            restored = root / "restored"
            shutil.copytree(data, restored)
            start(restored)
            verify_visibility()
            final = json.loads((restored / "agent-portal.json").read_text(encoding="utf-8"))
            assert len(final.get("connectors", [])) == 0 and len(final.get("tasks", [])) == 0
            account_results = None
            if check_accounts:
                if TYPE_CHECKING or __package__:
                    from .portal_account_checks import verify_accounts
                else:
                    from portal_account_checks import verify_accounts

                account_results = verify_accounts(
                    call,
                    client,
                    admin,
                    alpha,
                    beta,
                    visitor,
                    ids["Fictional Operator Alpha"],
                    password,
                )
                verify_visibility()
                stop()
                start(restored)
                verify_visibility()
                account_results["rotated_session_and_owned_brief_after_restart"] = "passed"
                account_results["pending_approval_exposes_no_workspace_records"] = "passed"
            return {
                "environment": "disposable-local",
                "method": "real Next.js HTTP routes; no browser automation",
                "receipt": receipt["reference"],
                "enquiry_id": enquiry["id"],
                "client_id": owned["id"],
                "owner_id": owned["agentId"],
                "consent": "enquiry",
                "source": "website",
                "page": "home",
                "source_and_ownership_retained": True,
                "duplicate_intake_creates_no_extra_record": True,
                "other_operator_enquiries": 0,
                "other_operator_clients": 0,
                "restart_visibility": "passed",
                "quiesced_backup_restore": "passed",
                "external_actions": 0,
                "backend_agent_integration_tested": False,
                **({"account_lifecycle": account_results} if check_accounts else {}),
                **(
                    {
                        "private_photo_previews": {
                            **photo_results,
                            "restart_and_restored_copy": "passed",
                        }
                    }
                    if check_photos
                    else {}
                ),
            }
        finally:
            stop()
            for who in (admin, alpha, beta, visitor):
                who.close()
            log.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dashboard", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check-accounts", action="store_true")
    parser.add_argument("--check-photos", action="store_true")
    args = parser.parse_args()
    evidence = rehearse(
        args.dashboard.resolve(), check_accounts=args.check_accounts, check_photos=args.check_photos
    )
    args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print("Fictional local HTTP enquiry, ownership, restart and restore checks passed.")


if __name__ == "__main__":
    main()

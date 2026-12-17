"""Multi-organization/auth-retry boundaries and explicit reference-only launcher."""

import secrets
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from apps.api.app.maintenance_reference import create_reference_receiver
from scripts.maintenance.serve_maintenance_reference import main
from tests.unit.test_maintenance_reference import (
    client,
    encryption_key,
    order,
    path,
    signed_headers,
)
from tests.unit.test_maintenance_reference import receiver as receiver


@pytest.mark.asyncio
async def test_org_keys_and_same_source_reference_do_not_cross_organization(receiver):
    c = receiver
    other = order(source_reference=c.item.source_reference)
    key = SecretStr(secrets.token_hex(32))
    c.store.accept(c.item)
    expected = c.store.accept(other)
    app = create_reference_receiver(
        store=c.store,
        secrets={c.item.organization_id: c.key, other.organization_id: key},
        environment="test",
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:9087"
    ) as http:
        url = path(other)
        wrong = signed_headers(c.now[0], c.key, "GET", url, b"")
        assert (await http.get(url, headers=wrong)).status_code == 403
        correct = signed_headers(c.now[0], key, "GET", url, b"")
        result = await http.get(url, headers=correct)
        assert result.status_code == 200 and result.json()["external_order_id"] == str(
            expected.external_order_id
        )
        assert result.json()["organization_id"] == str(other.organization_id)


@pytest.mark.asyncio
async def test_lookup_retry_has_fresh_signed_context_after_consumed_first_request(
    receiver, monkeypatch
):
    c = receiver
    expected = c.store.accept(c.item)
    original = c.store.lookup
    seen = []
    inner = httpx.ASGITransport(app=c.app)

    def flaky(org, ref):
        if len(seen) == 1:
            raise RuntimeError("Synthetic lookup failure after authentication")
        return original(org, ref)

    monkeypatch.setattr(c.store, "lookup", flaky)

    async def wire(request):
        seen.append(
            (
                request.method,
                request.headers["X-Maintenance-Nonce"],
                request.headers["X-Maintenance-Signature"],
            )
        )
        return await inner.handle_async_request(request)

    sender = client(c, httpx.MockTransport(wire))
    try:
        result = await sender.deliver(c.item)
        assert result.state == "confirmed_reference" and result.receipt == expected
        assert (
            [row[0] for row in seen] == ["GET", "GET"]
            and seen[0][1] != seen[1][1]
            and seen[0][2] != seen[1][2]
        )
    finally:
        await sender.aclose()


@pytest.mark.asyncio
async def test_sender_org_mismatch_and_unknown_lookup_never_write(receiver):
    c = receiver
    calls = []

    def wire(request):
        calls.append(request.method)
        return httpx.Response(404)

    sender = client(c, httpx.MockTransport(wire))
    try:
        with pytest.raises(ValueError):
            await sender.deliver(order())
        assert calls == []
        assert (await sender.reconcile(c.item)).state == "uncertain" and calls == ["GET"]
    finally:
        await sender.aclose()


@pytest.mark.parametrize("kind", ["missing_keys", "bad_port", "production"])
def test_launcher_refuses_incomplete_or_nonlocal_activation_without_creating_file(
    tmp_path, monkeypatch, kind
):
    monkeypatch.delenv("MAINTENANCE_REFERENCE_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("MAINTENANCE_REFERENCE_SIGNING_KEY", raising=False)
    target = tmp_path / "not-created.sqlite"
    args = [
        "--database",
        str(target),
        "--organization-id",
        str(uuid4()),
        "--environment",
        "production" if kind == "production" else "test",
    ]
    if kind == "bad_port":
        args += ["--port", "80"]
    with pytest.raises(SystemExit):
        main(args)
    assert not target.exists()


def test_launcher_uses_fixed_loopback_and_never_registers_main_runtime(tmp_path, monkeypatch):
    calls = []
    target = tmp_path / "fixture.sqlite"
    monkeypatch.setenv("MAINTENANCE_REFERENCE_ENCRYPTION_KEY", encryption_key())
    monkeypatch.setenv("MAINTENANCE_REFERENCE_SIGNING_KEY", secrets.token_hex(32))
    monkeypatch.setattr(
        "scripts.maintenance.serve_maintenance_reference.uvicorn.run",
        lambda app, **kwargs: calls.append(kwargs),
    )
    main(
        [
            "--database",
            str(target),
            "--organization-id",
            str(uuid4()),
            "--environment",
            "test",
            "--port",
            "9087",
        ]
    )
    assert calls == [
        {"host": "127.0.0.1", "port": 9087, "log_level": "warning", "access_log": False}
    ]
    assert target.exists()

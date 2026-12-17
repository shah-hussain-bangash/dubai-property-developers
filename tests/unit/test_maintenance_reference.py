"""Reference contracts, encrypted receiver and signed HTTP fixtures; no live maintenance."""

import asyncio
import base64
import secrets
import sqlite3
from dataclasses import dataclass
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from apps.api.app.maintenance_reference import create_reference_receiver
from core.exceptions.errors import ConfigurationError, ConflictError
from core.security.webhooks import compute_hmac_sha256
from integrations.maintenance.client import ReferenceMaintenanceClient
from integrations.maintenance.contracts import (
    ReferenceOrder,
    ReferenceReceipt,
    canonical_document,
    decode_document,
    order_digest,
    signed_context,
    validate_receipt,
)
from integrations.maintenance.reference_store import ReferenceMaintenanceStore


def order(**changes):
    return ReferenceOrder(
        mode="reference",
        operational_dispatch=False,
        organization_id=uuid4(),
        source_reference=uuid4(),
        work_order_id=uuid4(),
        incident_id=uuid4(),
        incident_version=3,
        location_id=uuid4(),
        assignee_id=uuid4(),
        assignment_review_id=uuid4(),
        draft_proof="1" * 64,
        proposed_action="Fictional pipe inspection · معاينة تجريبية",
    ).model_copy(update=changes)


def encryption_key():
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()


def signed_headers(value, key, method, path, body, *, nonce=None, timestamp=None):
    nonce = nonce or str(uuid4())
    stamp = str(int(value if timestamp is None else timestamp))
    return {
        "X-Maintenance-Timestamp": stamp,
        "X-Maintenance-Nonce": nonce,
        "X-Maintenance-Signature": compute_hmac_sha256(
            key.get_secret_value(), stamp, signed_context(method, path, nonce, body)
        ),
    }


@dataclass
class Case:
    store: ReferenceMaintenanceStore
    key: SecretStr
    encryption: str
    item: ReferenceOrder
    now: list[float]
    app: object


@pytest.fixture
def receiver(tmp_path):
    item = order()
    now = [1797408000.0]
    encryption = encryption_key()
    key = SecretStr(secrets.token_hex(32))
    store = ReferenceMaintenanceStore(
        tmp_path / "receiver.sqlite", encryption, environment="test", clock=lambda: now[0]
    )
    app = create_reference_receiver(
        store=store, secrets={item.organization_id: key}, environment="test"
    )
    return Case(store, key, encryption, item, now, app)


def path(item):
    return f"/reference/v1/organizations/{item.organization_id}/orders/{item.source_reference}"


def client(case, transport=None):
    return ReferenceMaintenanceClient(
        base_url="http://127.0.0.1:9087",
        organization_id=case.item.organization_id,
        signing_key=case.key,
        environment="test",
        transport=transport or httpx.ASGITransport(app=case.app),
        clock=lambda: case.now[0],
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("mode", "live"),
        ("operational_dispatch", True),
        ("operational_dispatch", 0),
        ("incident_version", True),
        ("incident_version", 0),
        ("draft_proof", "invalid"),
        ("organization_id", UUID(int=0)),
        ("source_reference", UUID(int=0)),
        ("proposed_action", "  "),
        ("resident_email", "not-accepted@example.com"),
    ],
)
def test_reference_contract_rejects_live_claims_and_private_extra_data(field, value):
    with pytest.raises(ValidationError):
        ReferenceOrder.model_validate({**order().model_dump(), field: value})


@pytest.mark.parametrize("raw", [b'{"id":1,"id":2}', b'{"n":NaN}', b" " + b"x" * 16385, b"\xff"])
def test_protocol_rejects_ambiguous_or_unbounded_json(raw):
    with pytest.raises(ValueError):
        decode_document(raw)


def test_receiver_preserves_encrypted_receipt_across_explicit_reopen(receiver):
    c = receiver
    first = c.store.accept(c.item)
    assert first.status == "received_reference" and first.operational_dispatch is False
    assert c.store.accept(c.item) == first
    assert c.item.proposed_action.encode() not in c.store.path.read_bytes()
    assert str(first.external_order_id).encode() not in c.store.path.read_bytes()
    reopened = ReferenceMaintenanceStore(
        c.store.path, c.encryption, environment="test", reuse_existing=True, clock=lambda: c.now[0]
    )
    assert reopened.lookup(c.item.organization_id, c.item.source_reference) == first
    assert reopened.accept(c.item) == first
    assert reopened.lookup(uuid4(), c.item.source_reference) is None
    with pytest.raises(ConflictError):
        reopened.accept(
            order(**{**c.item.model_dump(), "proposed_action": "Different fictional action"})
        )
    validate_receipt(c.item, first)


def test_receiver_wrong_key_unknown_file_and_missing_file_fail_closed(receiver, tmp_path):
    c = receiver
    c.store.accept(c.item)
    with pytest.raises(ConfigurationError):
        ReferenceMaintenanceStore(
            c.store.path, encryption_key(), environment="test", reuse_existing=True
        )
    with pytest.raises(ValueError):
        ReferenceMaintenanceStore(c.store.path, c.encryption, environment="test")
    unknown = tmp_path / "unrelated.sqlite"
    with sqlite3.connect(unknown) as db:
        db.execute("CREATE TABLE sentinel (value TEXT)")
    before = unknown.read_bytes()
    with pytest.raises(ConfigurationError):
        ReferenceMaintenanceStore(unknown, c.encryption, environment="test", reuse_existing=True)
    assert unknown.read_bytes() == before
    absent = tmp_path / "absent.sqlite"
    with pytest.raises(ValueError):
        ReferenceMaintenanceStore(absent, c.encryption, environment="test", reuse_existing=True)
    assert not absent.exists()


def test_corrupt_receipt_cannot_be_confirmed_or_overwritten(receiver):
    c = receiver
    c.store.accept(c.item)
    with sqlite3.connect(c.store.path) as db:
        db.execute("UPDATE reference_orders SET receipt=?", (b"corrupted",))
    with pytest.raises(ConfigurationError):
        c.store.lookup(c.item.organization_id, c.item.source_reference)
    with pytest.raises(ConfigurationError):
        c.store.accept(c.item)


@pytest.mark.asyncio
async def test_concurrent_reference_retries_create_one_receipt(receiver):
    c = receiver
    results = await asyncio.gather(*(asyncio.to_thread(c.store.accept, c.item) for _ in range(6)))
    assert len({item.external_order_id for item in results}) == 1
    with sqlite3.connect(c.store.path) as db:
        assert db.execute("SELECT count(*) FROM reference_orders").fetchone()[0] == 1


@pytest.mark.asyncio
async def test_signed_receiver_requires_auth_binds_method_path_and_replays_across_restart(receiver):
    c = receiver
    body = canonical_document(c.item)
    url = path(c.item)
    headers = {
        **signed_headers(c.now[0], c.key, "POST", url, body),
        "Content-Type": "application/json",
        "Idempotency-Key": str(c.item.source_reference),
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=c.app), base_url="http://127.0.0.1:9087"
    ) as http:
        assert (
            await http.post(url, content=body, headers={"Content-Type": "application/json"})
        ).status_code == 400
        result = await http.post(url, content=body, headers=headers)
        assert result.status_code == 200, result.text
        assert result.headers["cache-control"] == "no-store"
        assert (await http.post(url, content=body, headers=headers)).status_code == 403
        assert (await http.get(url, headers=headers)).status_code == 403
    reopened = ReferenceMaintenanceStore(
        c.store.path, c.encryption, environment="test", reuse_existing=True, clock=lambda: c.now[0]
    )
    app = create_reference_receiver(
        store=reopened, secrets={c.item.organization_id: c.key}, environment="test"
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:9087"
    ) as http:
        assert (await http.post(url, content=body, headers=headers)).status_code == 403
        fresh = signed_headers(c.now[0], c.key, "GET", url, b"")
        assert (await http.get(url, headers=fresh)).json() == result.json()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind",
    ["stale", "wrong_key", "changed_nonce", "duplicate_nonce", "query", "body", "public_peer"],
)
async def test_receiver_rejects_invalid_authenticated_reads(receiver, kind):
    c = receiver
    url = path(c.item)
    headers = signed_headers(c.now[0], c.key, "GET", url, b"")
    kwargs = {}
    expected = 403
    if kind == "stale":
        headers = signed_headers(c.now[0], c.key, "GET", url, b"", timestamp=c.now[0] - 301)
    elif kind == "wrong_key":
        headers = signed_headers(c.now[0], SecretStr(secrets.token_hex(32)), "GET", url, b"")
    elif kind == "changed_nonce":
        headers["X-Maintenance-Nonce"] = str(uuid4())
    elif kind == "duplicate_nonce":
        headers = [*headers.items(), ("X-Maintenance-Nonce", str(uuid4()))]
    elif kind == "query":
        url += "?organization_id=foreign"
        expected = 400
    elif kind == "body":
        kwargs["content"] = b"{}"
        expected = 400
    peer = ("203.0.113.10", 1234) if kind == "public_peer" else ("127.0.0.1", 1234)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=c.app, client=peer), base_url="http://127.0.0.1:9087"
    ) as http:
        result = await http.request("GET", url, headers=headers, **kwargs)
        assert result.status_code == expected, result.text
    assert c.store.lookup(c.item.organization_id, c.item.source_reference) is None


@pytest.mark.asyncio
async def test_sender_first_reads_then_sends_once_and_reconciles_without_repeated_write(receiver):
    c = receiver
    events = []
    inner = httpx.ASGITransport(app=c.app)

    async def wire(request):
        events.append(request.method)
        response = await inner.handle_async_request(request)
        if request.method == "POST":
            await response.aread()
            raise httpx.ReadError("Synthetic lost response after reference commit")
        return response

    sender = client(c, httpx.MockTransport(wire))
    try:
        result = await sender.deliver(c.item)
        assert (
            result.state == "confirmed_reference" and result.receipt.operational_dispatch is False
        )
        assert events == ["GET", "POST", "GET"]
        again = await sender.deliver(c.item)
        assert again == result and events == ["GET", "POST", "GET", "GET"]
        assert (await sender.reconcile(c.item)) == result and events[-1] == "GET"
    finally:
        await sender.aclose()


@pytest.mark.asyncio
async def test_uncertain_post_is_not_repeated_when_reconciliation_is_absent(receiver):
    c = receiver
    events = []

    async def wire(request):
        events.append(request.method)
        if request.method == "GET":
            return httpx.Response(404)
        raise httpx.ReadError("Synthetic unavailable response")

    sender = client(c, httpx.MockTransport(wire))
    try:
        assert (await sender.deliver(c.item)).state == "uncertain"
        assert events == ["GET", "POST", "GET"]
    finally:
        await sender.aclose()


@pytest.mark.asyncio
async def test_unavailable_reads_are_bounded_and_never_authorize_a_write(receiver):
    events = []

    def wire(request):
        events.append(request.method)
        return httpx.Response(503)

    sender = client(receiver, httpx.MockTransport(wire))
    try:
        assert (await sender.deliver(receiver.item)).state == "uncertain"
        assert events == ["GET", "GET"]
    finally:
        await sender.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind",
    ["foreign_receipt", "live_claim", "duplicate_json", "redirect", "oversized", "wrong_type"],
)
async def test_sender_never_confirms_invalid_or_redirected_receipts(receiver, kind):
    c = receiver
    receipt = c.store.accept(c.item)
    calls = []

    def wire(request):
        calls.append(str(request.url))
        if kind == "redirect":
            return httpx.Response(302, headers={"Location": "https://example.com/private"})
        if kind == "oversized":
            return httpx.Response(
                200, content=b"x" * 16385, headers={"Content-Type": "application/json"}
            )
        if kind == "duplicate_json":
            return httpx.Response(
                200,
                content=b'{"mode":"reference","mode":"live"}',
                headers={"Content-Type": "application/json"},
            )
        if kind == "wrong_type":
            return httpx.Response(200, content=b"{}", headers={"Content-Type": "text/plain"})
        data = receipt.model_dump(mode="json")
        if kind == "foreign_receipt":
            data["organization_id"] = str(uuid4())
        else:
            data["operational_dispatch"] = True
        return httpx.Response(200, json=data)

    sender = client(c, httpx.MockTransport(wire))
    try:
        assert (await sender.deliver(c.item)).state == (
            "conflict" if kind == "foreign_receipt" else "uncertain"
        )
        assert len(calls) == 1 and all(url.startswith("http://127.0.0.1:9087/") for url in calls)
    finally:
        await sender.aclose()


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/",
        "http://localhost:9087/",
        "http://203.0.113.10:9087/",
        "http://127.0.0.1/",
        "http://user:private@127.0.0.1:9087/",
        "http://127.0.0.1:9087/?x=1",
    ],
)
def test_sender_rejects_non_reference_destinations_before_network(receiver, url):
    with pytest.raises(ValueError):
        ReferenceMaintenanceClient(
            base_url=url,
            organization_id=receiver.item.organization_id,
            signing_key=receiver.key,
            environment="test",
        )


def test_production_activation_is_not_supported(receiver, tmp_path):
    with pytest.raises(ValueError):
        create_reference_receiver(
            store=receiver.store,
            secrets={receiver.item.organization_id: receiver.key},
            environment="production",
        )
    with pytest.raises(ValueError):
        ReferenceMaintenanceStore(
            tmp_path / "live.sqlite", receiver.encryption, environment="production"
        )
    assert not (tmp_path / "live.sqlite").exists()


def test_receipt_cannot_claim_completion_or_operational_dispatch(receiver):
    body = receiver.store.accept(receiver.item).model_dump()
    with pytest.raises(ValidationError):
        ReferenceReceipt.model_validate({**body, "status": "completed"})
    with pytest.raises(ValidationError):
        ReferenceReceipt.model_validate({**body, "operational_dispatch": 0})
    assert order_digest(receiver.item) == body["request_digest"]

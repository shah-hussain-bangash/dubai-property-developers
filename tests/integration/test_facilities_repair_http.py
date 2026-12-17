"""Connected fictional repair HTTP journey with actual sessions, grants and PostgreSQL."""

import os
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa

from database.models.facilities_repair import FacilitiesRepair
from database.repositories.facilities_repairs import FacilitiesRepairs
from tests.integration.test_facilities_assignment import assignment_case as assignment_case
from tests.integration.test_facilities_http import ORIGIN, PREFIX, private
from tests.integration.test_facilities_http import http_case as http_case
from tests.integration.test_facilities_intake import facilities_case as facilities_case
from tests.integration.test_facilities_provisioning import provision_case as provision_case
from tests.integration.test_facilities_reference_delivery import delivery_case as delivery_case
from tests.integration.test_facilities_reference_intents import intent_case as intent_case
from tests.integration.test_facilities_reference_tracking import application
from tests.integration.test_facilities_repairs import repair_case as repair_case
from tests.integration.test_facilities_work_orders import draft_case as draft_case
from tests.integration.test_membership_sessions import session_case as session_case
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


async def authenticate(client, org, token):
    client.cookies.clear()
    client.cookies.set(
        "__Host-dpd_member_" + org.hex, token, domain="facilities.example.com", path="/"
    )
    response = await client.get(PREFIX + "/session/csrf")
    assert response.status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


@pytest.fixture
async def repair_http_case(repair_case):
    c = repair_case
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application(c.d, repairs=True)), base_url=ORIGIN
    ) as wire:
        headers = await authenticate(wire, c.worker.organization_id, c.d.c.a.d.p.token.token)
        yield SimpleNamespace(
            c=c,
            wire=wire,
            headers=headers,
            url=PREFIX + "/facilities/incidents/" + str(c.incident),
            body=c.command.model_dump(mode="json"),
        )


async def test_worker_submission_supervisor_rejection_resubmission_and_verification_http(
    repair_http_case,
):
    h = repair_http_case
    r = await h.wire.get(h.url + "/repair-view")
    assert r.status_code == 200, r.text
    private(r)
    assert r.json()["view"]["may_submit"] is True and r.json()["view"]["may_verify"] is False
    assert r.json()["actor_id"] == str(h.c.worker.user_id)
    first = await h.wire.post(h.url + "/repair-submissions", headers=h.headers, json=h.body)
    assert first.status_code == 200, first.text
    saved = first.json()["submission"]
    assert saved["status"] == "submitted" and "input_digest" not in first.text
    # A work grant does not grant the existing staff intake read path.
    assert (await h.wire.get(h.url)).status_code == 403
    review_headers = await authenticate(
        h.wire, h.c.reviewer.organization_id, h.c.d.c.f.issued.token
    )
    data = (await h.wire.get(h.url + "/repair-view")).json()["view"]
    assert data["may_verify"] is True and data["may_submit"] is False
    binding = {
        key: h.body[key]
        for key in ["work_order_id", "receipt_id", "version", "reference_only_confirmed"]
    }
    verdict = {
        **binding,
        "submission_id": saved["id"],
        "decision": "rejected",
        "reason": "Fictional missing evidence",
    }
    rejected = await h.wire.post(h.url + "/repair-verdicts", headers=review_headers, json=verdict)
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["submission"]["status"] == "rejected"
    worker_headers = await authenticate(
        h.wire, h.c.worker.organization_id, h.c.d.c.a.d.p.token.token
    )
    assert (await h.wire.get(h.url + "/repair-view")).json()["view"]["may_submit"] is True
    second = await h.wire.post(
        h.url + "/repair-submissions",
        headers=worker_headers,
        json={**h.body, "request_id": str(uuid4()), "notes": "Fictional new evidence added"},
    )
    assert second.status_code == 200, second.text
    assert second.json()["submission"]["sequence"] == 2
    review_headers = await authenticate(
        h.wire, h.c.reviewer.organization_id, h.c.d.c.f.issued.token
    )
    verdict.update(submission_id=second.json()["submission"]["id"], decision="verified")
    verified = await h.wire.post(h.url + "/repair-verdicts", headers=review_headers, json=verdict)
    assert verified.status_code == 200, verified.text
    private(verified)
    assert (
        verified.json()["incident_closed"] is False
        and verified.json()["operational_dispatch"] is False
    )
    assert (await h.wire.get(h.url + "/repair-view")).json()["view"]["may_verify"] is False
    assert h.c.d.methods == ["GET", "POST"]


@pytest.mark.parametrize(
    "kind",
    ["csrf", "origin", "actor_body", "receipt", "other_worker", "revoked", "query", "read_body"],
)
async def test_repair_transport_access_and_shape_fail_closed(repair_http_case, kind):
    h = repair_http_case
    body, headers = dict(h.body), dict(h.headers)
    if kind == "csrf":
        headers.pop("X-CSRF-Token")
    elif kind == "origin":
        headers["Origin"] = "https://wrong.example.com"
    elif kind == "actor_body":
        body["submitted_by"] = str(h.c.reviewer.user_id)
    elif kind == "receipt":
        body["receipt_id"] = str(uuid4())
    elif kind == "other_worker":
        headers = await authenticate(h.wire, h.c.reviewer.organization_id, h.c.d.c.f.issued.token)
    elif kind == "revoked":
        org = h.c.worker.organization_id
        await h.c.d.c.f.s.store.revoke(h.c.d.c.a.d.p.token.token, organization_id=org)
    if kind in {"query", "read_body"}:
        response = await h.wire.request(
            "GET",
            h.url + "/repair-view" + ("?send=1" if kind == "query" else ""),
            content=b"{}" if kind == "read_body" else None,
        )
        assert response.status_code == 400
    else:
        response = await h.wire.post(h.url + "/repair-submissions", headers=headers, json=body)
        assert response.status_code in (
            {401}
            if kind == "revoked"
            else {409}
            if kind == "receipt"
            else {422}
            if kind == "actor_body"
            else {403}
        ), response.text
    private(response)
    async with h.c.d.c.f.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(FacilitiesRepair)
                .where(FacilitiesRepair.organization_id == h.c.worker.organization_id)
            )
            == 0
        )


async def test_lost_submission_response_is_recovered_by_saved_read_and_exact_replay(
    repair_http_case, monkeypatch
):
    h = repair_http_case
    original = FacilitiesRepairs.submit
    calls = []

    async def once(self, actor, incident_id, command):
        saved = await original(self, actor, incident_id, command)
        calls.append(saved.id)
        if len(calls) == 1:
            raise RuntimeError("Synthetic acknowledgement loss after commit")
        return saved

    monkeypatch.setattr(FacilitiesRepairs, "submit", once)
    assert (
        await h.wire.post(h.url + "/repair-submissions", headers=h.headers, json=h.body)
    ).status_code == 503
    read = await h.wire.get(h.url + "/repair-view")
    assert read.status_code == 200 and read.json()["view"]["latest"]["id"] == str(calls[0])
    replay = await h.wire.post(h.url + "/repair-submissions", headers=h.headers, json=h.body)
    assert replay.status_code == 200 and replay.json()["submission"]["id"] == str(calls[0])
    assert calls[0] == calls[1] and h.c.d.methods == ["GET", "POST"]

"""Connected fictional repair HTTP journey with actual sessions, grants and PostgreSQL."""

import os
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
import sqlalchemy as sa

from database.models.facilities import (
    FacilitiesGrant,
    FacilitiesIncident,
    FacilitiesLocation,
    FacilitiesWorkOrder,
)
from database.models.facilities_repair import FacilitiesRepair
from database.models.governance import ApprovalRequestRecord
from database.repositories.facilities_repairs import FacilitiesRepairs
from integrations.maintenance.delivery import deliver_reference
from schemas.facilities.reference_delivery import PrepareReferenceIntent
from schemas.facilities.repairs import SubmitRepair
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


async def test_assigned_repairs_are_minimal_read_only_and_openable(repair_http_case):
    h = repair_http_case
    response = await h.wire.get(PREFIX + "/facilities/repairs/assigned")
    assert response.status_code == 200, response.text
    private(response)
    data = response.json()
    assert data["actor_id"] == str(h.c.worker.user_id) and data["page"]["next_after"] is None
    assert data["page"]["items"] == [
        {
            "incident_id": str(h.c.incident),
            "current_version": 1,
            "work_order_id": h.body["work_order_id"],
            "repair_state": "not_submitted",
            "may_submit": True,
        }
    ]
    assert all(
        key not in response.text
        for key in ["notes", "evidence_note", "receipt_id", "reason", "input_digest", "description"]
    )
    before = list(h.c.d.methods)
    assert (await h.wire.get(h.url + "/repair-view")).status_code == 200
    assert (
        await h.wire.get(PREFIX + "/facilities/repairs/assigned?after=" + h.body["work_order_id"])
    ).json()["page"]["items"] == []
    await authenticate(h.wire, h.c.reviewer.organization_id, h.c.d.c.f.issued.token)
    assert (await h.wire.get(PREFIX + "/facilities/repairs/assigned")).json()["page"]["items"] == []
    assert h.c.d.methods == before
    assert (await h.c.repository().assigned(h.c.d.c.f.other)).items == []


async def second_assignment(h, second_receipt):
    headers = await authenticate(h.wire, h.c.reviewer.organization_id, h.c.d.c.f.issued.token)
    root = PREFIX + "/facilities/incidents"

    async def post(path, body):
        response = await h.wire.post(path, headers=headers, json=body)
        assert response.status_code == 200, response.text
        return response.json()

    async with h.c.d.c.f.c.factory() as session:
        incident = await session.get(FacilitiesIncident, h.c.incident)
        location = incident.location_id
    row = (
        await post(
            root,
            {
                "request_id": str(uuid4()),
                "report": {
                    "location_id": str(location),
                    "description": "Fictional second assignment",
                    "reported_urgent": False,
                },
            },
        )
    )["incident"]
    url = root + "/" + row["id"]
    await post(
        url + "/assessment",
        {
            "version": 1,
            "assessment": {
                "findings": "Fictional fixture",
                "proposed_action": "Fictional inspection",
                "urgency": "routine",
            },
        },
    )
    approval = (
        await post(
            url + "/decision",
            {"version": 1, "decision": {"decision": "approved", "reason": "Fictional fixture"}},
        )
    )["decision_review"]["decision"]
    draft = (
        await post(
            url + "/work-order",
            {**h.c.d.c.a.d.body, "request_id": str(uuid4()), "approval_id": approval["id"]},
        )
    )["draft_review"]["work_order"]
    review = (
        await post(
            url + "/assignment-review",
            {**h.c.d.c.a.body, "work_order_id": draft["id"], "draft_proof": draft["draft_proof"]},
        )
    )["assignment_view"]["assignment_review"]
    if second_receipt:
        command = PrepareReferenceIntent(
            work_order_id=draft["id"],
            assignment_review_id=review["id"],
            version=1,
            draft_proof=draft["draft_proof"],
            reference_only_confirmed=True,
        )
        sender = h.c.d.client()
        try:
            outcome = await deliver_reference(
                h.c.d.c.f.store()
                .reference_delivery(cipher=h.c.d.c.cipher)
                .attempts(h.c.reviewer, UUID(row["id"]), command),
                sender,
            )
            assert outcome.state == "confirmed_reference"
        finally:
            await sender.aclose()
    return row, draft


@pytest.mark.parametrize("second_receipt", [True, False])
async def test_real_assigned_pagination_preserves_jobs_and_skips_unreceived_drafts(
    repair_http_case, second_receipt
):
    h = repair_http_case
    row, _ = await second_assignment(h, second_receipt)
    await authenticate(h.wire, h.c.worker.organization_id, h.c.d.c.a.d.p.token.token)
    methods = list(h.c.d.methods)
    after, seen, pages = None, [], 0
    while True:
        response = await h.wire.get(
            PREFIX + "/facilities/repairs/assigned?limit=1" + ("&after=" + after if after else "")
        )
        assert response.status_code == 200, response.text
        page = response.json()["page"]
        seen.extend(item["incident_id"] for item in page["items"])
        after = page["next_after"]
        pages += 1
        assert pages <= 2
        if after is None:
            break
    assert pages == 2 and len(seen) == len(set(seen))
    assert set(seen) == ({str(h.c.incident), row["id"]} if second_receipt else {str(h.c.incident)})
    assert h.c.d.methods == methods


async def test_supervisor_review_list_is_minimal_current_and_excludes_self(repair_http_case):
    h = repair_http_case
    path = PREFIX + "/facilities/repairs/pending-reviews"
    saved = await h.c.repository().submit(h.c.worker, h.c.incident, h.c.command)
    assert (await h.wire.get(path)).json()["page"]["items"] == []
    await authenticate(h.wire, h.c.reviewer.organization_id, h.c.d.c.f.issued.token)
    response = await h.wire.get(path)
    assert response.status_code == 200, response.text
    private(response)
    assert response.json()["page"] == {
        "organization_id": str(h.c.reviewer.organization_id),
        "items": [
            {
                "incident_id": str(h.c.incident),
                "current_version": 1,
                "work_order_id": str(saved.work_order_id),
                "submission_id": str(saved.id),
                "sequence": 1,
            }
        ],
        "next_after": None,
    }
    assert all(
        key not in response.text
        for key in ["notes", "evidence_note", "receipt_id", "reason", "submitted_by", "description"]
    )
    assert (await h.c.repository().pending_reviews(h.c.d.c.f.other)).items == []
    assert h.c.d.methods == ["GET", "POST"]


@pytest.mark.parametrize(
    "kind",
    [
        "revoked_review",
        "inactive_location",
        "expired_assignment",
        "revoked_work",
        "changed_report",
        "already_verified",
        "rejected",
    ],
)
async def test_review_list_excludes_noncurrent_or_decided_submissions(repair_http_case, kind):
    h = repair_http_case
    saved = await h.c.repository().submit(h.c.worker, h.c.incident, h.c.command)
    if kind in {"already_verified", "rejected"}:
        from tests.integration.test_facilities_repairs import verdict

        await h.c.repository().verify(
            h.c.reviewer,
            h.c.incident,
            verdict(h.c, saved, "verified" if kind == "already_verified" else "rejected"),
        )
    else:
        async with h.c.d.c.f.c.factory() as session, session.begin():
            if kind in {"revoked_review", "revoked_work"}:
                await session.execute(
                    sa.update(FacilitiesGrant)
                    .where(
                        FacilitiesGrant.organization_id == h.c.worker.organization_id,
                        FacilitiesGrant.permission
                        == ("review" if kind == "revoked_review" else "work"),
                    )
                    .values(active=False, version=2)
                )
            elif kind == "expired_assignment":
                approval = await session.get(
                    ApprovalRequestRecord, h.c.d.c.command.assignment_review_id
                )
                approval.expires_at = approval.decided_at - timedelta(seconds=1)
            elif kind == "changed_report":
                incident = await session.get(FacilitiesIncident, h.c.incident)
                incident.version += 1
            else:
                incident = await session.get(FacilitiesIncident, h.c.incident)
                location = await session.get(FacilitiesLocation, incident.location_id)
                location.active = False
    await authenticate(h.wire, h.c.reviewer.organization_id, h.c.d.c.f.issued.token)
    response = await h.wire.get(PREFIX + "/facilities/repairs/pending-reviews")
    assert response.status_code == 200, response.text
    assert response.json()["page"]["items"] == []


async def test_supervisor_two_record_pagination_and_verdict_removal(repair_http_case):
    h = repair_http_case
    row, draft = await second_assignment(h, True)
    first = await h.c.repository().submit(h.c.worker, h.c.incident, h.c.command)
    view = await h.c.repository().workspace_view(h.c.worker, UUID(row["id"]))
    second = await h.c.repository().submit(
        h.c.worker,
        UUID(row["id"]),
        SubmitRepair(
            **{
                **h.c.command.model_dump(),
                "work_order_id": UUID(draft["id"]),
                "receipt_id": view.receipt_id,
                "request_id": uuid4(),
            }
        ),
    )
    path = PREFIX + "/facilities/repairs/pending-reviews"
    after, found = None, []
    for _ in range(2):
        response = await h.wire.get(path + "?limit=1" + ("&after=" + after if after else ""))
        assert response.status_code == 200, response.text
        page = response.json()["page"]
        found.extend(item["submission_id"] for item in page["items"])
        after = page["next_after"]
    assert after is None and set(found) == {str(first.id), str(second.id)} and len(found) == 2
    from tests.integration.test_facilities_repairs import verdict

    await h.c.repository().verify(h.c.reviewer, h.c.incident, verdict(h.c, first))
    assert [item["submission_id"] for item in (await h.wire.get(path)).json()["page"]["items"]] == [
        str(second.id)
    ]


@pytest.mark.parametrize(
    "suffix,body,expected",
    [
        ("?limit=11", None, 422),
        ("?limit=1&limit=2", None, 400),
        ("?after=bad", None, 422),
        ("?actor=other", None, 400),
        ("", b"{}", 400),
    ],
)
async def test_review_list_rejects_unreviewed_query_and_body(
    repair_http_case, suffix, body, expected
):
    response = await repair_http_case.wire.request(
        "GET", PREFIX + "/facilities/repairs/pending-reviews" + suffix, content=body
    )
    assert response.status_code == expected, response.text
    private(response)


@pytest.mark.parametrize(
    "kind",
    [
        "revoked_grant",
        "changed_grant_version",
        "inactive_location",
        "changed_membership_snapshot",
        "changed_report_version",
    ],
)
async def test_assigned_repairs_exclude_outdated_scope(repair_http_case, kind):
    h = repair_http_case
    async with h.c.d.c.f.c.factory() as session, session.begin():
        order = await session.get(FacilitiesWorkOrder, h.c.command.work_order_id)
        if kind in {"revoked_grant", "changed_grant_version"}:
            grant = await session.get(FacilitiesGrant, order.work_grant_id)
            grant.version += 1
            if kind == "revoked_grant":
                grant.active = False
        elif kind == "inactive_location":
            incident = await session.get(FacilitiesIncident, h.c.incident)
            location = await session.get(FacilitiesLocation, incident.location_id)
            location.active = False
        elif kind == "changed_membership_snapshot":
            order.assignee_membership_version += 1
        else:
            incident = await session.get(FacilitiesIncident, h.c.incident)
            incident.version += 1
    response = await h.wire.get(PREFIX + "/facilities/repairs/assigned")
    assert response.status_code == 200, response.text
    assert response.json()["page"] == {
        "organization_id": str(h.c.worker.organization_id),
        "items": [],
        "next_after": None,
    }


@pytest.mark.parametrize(
    "suffix,body,expected",
    [
        ("?limit=11", None, 422),
        ("?limit=1&limit=2", None, 400),
        ("?after=bad", None, 422),
        ("?actor=other", None, 400),
        ("", b"{}", 400),
    ],
)
async def test_assigned_page_rejects_unreviewed_input(repair_http_case, suffix, body, expected):
    h = repair_http_case
    response = await h.wire.request(
        "GET", PREFIX + "/facilities/repairs/assigned" + suffix, content=body
    )
    assert response.status_code == expected, response.text
    private(response)

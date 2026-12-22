"""Real member-session/CSRF HTTP boundary for private fictional text evidence."""

import base64
import json
import os
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa

from database.models.facilities import FacilitiesGrant
from database.models.facilities_repair_evidence import FacilitiesRepairEvidence
from database.repositories.facilities_repair_evidence import FacilitiesRepairEvidenceStore
from tests.integration.test_facilities_http import ORIGIN, PREFIX, private
from tests.integration.test_facilities_reference_tracking import application
from tests.integration.test_facilities_repair_evidence import (
    assignment_case as assignment_case,
)
from tests.integration.test_facilities_repair_evidence import (
    delivery_case as delivery_case,
)
from tests.integration.test_facilities_repair_evidence import (
    draft_case as draft_case,
)
from tests.integration.test_facilities_repair_evidence import (
    evidence_case as evidence_case,
)
from tests.integration.test_facilities_repair_evidence import (
    facilities_case as facilities_case,
)
from tests.integration.test_facilities_repair_evidence import (
    http_case as http_case,
)
from tests.integration.test_facilities_repair_evidence import (
    intent_case as intent_case,
)
from tests.integration.test_facilities_repair_evidence import (
    provision_case as provision_case,
)
from tests.integration.test_facilities_repair_evidence import (
    repair_case as repair_case,
)
from tests.integration.test_facilities_repair_evidence import (
    session_case as session_case,
)
from tests.integration.test_facilities_repair_evidence import (
    setup_case as setup_case,
)
from tests.integration.test_facilities_repair_http import authenticate

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


@pytest.fixture
async def evidence_http_case(evidence_case):
    e = evidence_case
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application(e.c.d, repairs=True, evidence=True)),
        base_url=ORIGIN,
    ) as wire:
        headers = await authenticate(wire, e.c.worker.organization_id, e.c.d.c.a.d.p.token.token)
        yield SimpleNamespace(
            e=e,
            wire=wire,
            headers=headers,
            url=PREFIX
            + f"/facilities/incidents/{e.c.incident}/repair-submissions/{e.saved.id}/files",
            body=e.item.model_dump(mode="json"),
        )


async def count_files(h):
    async with h.e.c.d.c.f.c.factory() as session:
        return await session.scalar(
            sa.select(sa.func.count())
            .select_from(FacilitiesRepairEvidence)
            .where(FacilitiesRepairEvidence.organization_id == h.e.c.worker.organization_id)
        )


async def upload(h):
    saved = await h.wire.post(h.url, headers=h.headers, json=h.body)
    assert saved.status_code == 200, saved.text
    return saved


async def test_private_text_http_roundtrip_is_json_and_unseen_verdict_stays_blocked(
    evidence_http_case,
):
    h = evidence_http_case
    page = await h.wire.get(PREFIX + "/facilities/repairs/workspace")
    assert page.status_code == 200 and 'id="repair-file-input"' in page.text
    saved = await upload(h)
    file = saved.json()["file"]
    replay = await upload(h)
    assert replay.json()["file"]["id"] == file["id"] and await count_files(h) == 1
    listed = await h.wire.get(h.url)
    assert listed.status_code == 200 and listed.json()["files"] == [file]
    assert all(
        k not in listed.text for k in ("content_base64", "ciphertext", "input_digest", "key_id")
    )
    read = await h.wire.get(h.url + "/" + file["id"])
    assert read.json()["text"] == base64.b64decode(h.body["content_base64"]).decode()
    headers = await authenticate(h.wire, h.e.c.reviewer.organization_id, h.e.c.d.c.f.issued.token)
    reviewer_read = await h.wire.get(h.url + "/" + file["id"])
    assert reviewer_read.json()["text"] == read.json()["text"]
    assert reviewer_read.json()["actor_id"] == str(h.e.c.reviewer.user_id)
    for response in (saved, listed, read, reviewer_read):
        private(response)
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["content-type"] == "application/json"
        assert response.json()["incident_closed"] is False
    incident_url = PREFIX + "/facilities/incidents/" + str(h.e.c.incident)
    assert (await h.wire.get(incident_url + "/repair-view")).json()["view"]["may_verify"] is False
    verdict = {
        k: h.body[k]
        for k in (
            "work_order_id",
            "receipt_id",
            "version",
            "reference_only_confirmed",
            "submission_id",
        )
    }
    verdict.update(decision="verified", reason="Fictional files must be reviewed")
    denied = await h.wire.post(incident_url + "/repair-verdicts", headers=headers, json=verdict)
    assert denied.status_code == 409
    assert await count_files(h) == 1 and h.e.c.d.methods == ["GET", "POST"]


@pytest.mark.parametrize(
    "kind",
    [
        "csrf",
        "origin",
        "actor_body",
        "path_submission",
        "receipt",
        "query",
        "encoding",
        "content_type",
        "oversize",
        "base64",
        "utf8",
        "filename",
        "unknown",
        "duplicate_json",
        "zero_id",
    ],
)
async def test_private_text_upload_rejects_invalid_authority_or_payload(evidence_http_case, kind):
    h = evidence_http_case
    body, headers, url = dict(h.body), dict(h.headers), h.url
    if kind == "csrf":
        headers.pop("X-CSRF-Token")
    elif kind == "origin":
        headers["Origin"] = "https://wrong.example.com"
    elif kind == "actor_body":
        body["uploaded_by"] = str(h.e.c.worker.user_id)
    elif kind == "path_submission":
        url = url.replace(str(h.e.saved.id), str(uuid4()))
    elif kind == "receipt":
        body["receipt_id"] = str(uuid4())
    elif kind == "query":
        url += "?send=1"
    elif kind == "encoding":
        headers["Content-Encoding"] = "gzip"
    elif kind == "content_type":
        headers["Content-Type"] = "text/plain"
    elif kind == "base64":
        body["content_base64"] = "%%%%"
    elif kind == "utf8":
        body["content_base64"] = base64.b64encode(b"\xff").decode()
    elif kind == "filename":
        body["filename"] = "../fixture.txt"
    elif kind == "unknown":
        body["url"] = "https://example.com/fixture.txt"
    elif kind == "zero_id":
        body["request_id"] = "00000000-0000-0000-0000-000000000000"
    if kind in {"duplicate_json", "oversize"}:
        headers["Content-Type"] = "application/json"
        content = (
            json.dumps(body)[:-1] + ',"filename":"other.txt"}'
            if kind == "duplicate_json"
            else " " * 8193
        )
        denied = await h.wire.post(url, headers=headers, content=content)
    else:
        denied = await h.wire.post(url, headers=headers, json=body)
    expected = (
        403
        if kind in {"csrf", "origin"}
        else 409
        if kind == "receipt"
        else 400
        if kind in {"query", "encoding", "content_type"}
        else 422
    )
    assert denied.status_code == expected, denied.text
    private(denied)
    assert h.body["filename"] not in denied.text and h.body["content_base64"] not in denied.text
    assert await count_files(h) == 0


async def test_supervisor_cannot_upload_a_technicians_private_file(evidence_http_case):
    h = evidence_http_case
    headers = await authenticate(h.wire, h.e.c.reviewer.organization_id, h.e.c.d.c.f.issued.token)
    denied = await h.wire.post(h.url, headers=headers, json=h.body)
    assert denied.status_code == 403 and await count_files(h) == 0
    private(denied)


@pytest.mark.parametrize(
    "kind",
    [
        "revoked_session",
        "revoked_worker",
        "revoked_review",
        "missing_session",
        "unknown_file",
        "query",
        "body",
        "wrong_org",
    ],
)
async def test_private_text_reads_recheck_scope_and_never_echo_private_errors(
    evidence_http_case, kind
):
    h = evidence_http_case
    file = (await upload(h)).json()["file"]
    url = h.url + "/" + file["id"]
    if kind == "revoked_session":
        await h.e.c.d.c.f.s.store.revoke(
            h.e.c.d.c.a.d.p.token.token, organization_id=h.e.c.worker.organization_id
        )
    elif kind in {"revoked_worker", "revoked_review"}:
        user = h.e.c.worker if kind == "revoked_worker" else h.e.c.reviewer
        if kind == "revoked_review":
            await authenticate(h.wire, user.organization_id, h.e.c.d.c.f.issued.token)
        async with h.e.c.d.c.f.c.factory() as session, session.begin():
            await session.execute(
                sa.update(FacilitiesGrant)
                .where(
                    FacilitiesGrant.organization_id == user.organization_id,
                    FacilitiesGrant.user_id == user.user_id,
                    FacilitiesGrant.permission
                    == ("work" if kind == "revoked_worker" else "review"),
                )
                .values(active=False, version=2)
            )
    elif kind == "missing_session":
        h.wire.cookies.clear()
    elif kind == "wrong_org":
        h.wire.cookies.clear()
        h.wire.cookies.set(
            "__Host-dpd_member_" + h.e.c.d.c.f.other.organization_id.hex,
            h.e.c.d.c.a.d.p.token.token,
            domain="facilities.example.com",
            path="/",
        )
    elif kind == "unknown_file":
        url = h.url + "/" + str(uuid4())
    elif kind == "query":
        url += "?download=1"
    denied = await h.wire.request("GET", url, content=b"{}" if kind == "body" else None)
    expected = (
        401
        if kind in {"revoked_session", "missing_session", "wrong_org"}
        else 403
        if kind in {"revoked_worker", "revoked_review"}
        else 404
        if kind == "unknown_file"
        else 400
    )
    assert denied.status_code == expected, denied.text
    private(denied)
    assert h.body["filename"] not in denied.text and "text" not in denied.json()
    assert await count_files(h) == 1


async def test_private_attachment_acknowledgement_loss_recovers_without_second_file(
    evidence_http_case, monkeypatch
):
    h = evidence_http_case
    original = FacilitiesRepairEvidenceStore.attach
    called = []

    async def once(self, actor, incident_id, command):
        saved = await original(self, actor, incident_id, command)
        called.append(saved.id)
        if len(called) == 1:
            raise RuntimeError("Fictional acknowledgement lost after commit")
        return saved

    monkeypatch.setattr(FacilitiesRepairEvidenceStore, "attach", once)
    lost = await h.wire.post(h.url, headers=h.headers, json=h.body)
    assert lost.status_code == 503
    private(lost)
    listed = await h.wire.get(h.url)
    assert listed.status_code == 200 and len(listed.json()["files"]) == 1
    replay = await upload(h)
    assert replay.json()["file"]["id"] == str(called[0]) and called[0] == called[1]
    changed = await h.wire.post(
        h.url, headers=h.headers, json={**h.body, "filename": "changed.txt"}
    )
    assert changed.status_code == 409 and await count_files(h) == 1


async def test_private_file_routes_stay_absent_without_separate_opt_in(evidence_case):
    e = evidence_case
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application(e.c.d, repairs=True)), base_url=ORIGIN
    ) as wire:
        headers = await authenticate(wire, e.c.worker.organization_id, e.c.d.c.a.d.p.token.token)
        url = PREFIX + f"/facilities/incidents/{e.c.incident}/repair-submissions/{e.saved.id}/files"
        page = await wire.get(PREFIX + "/facilities/repairs/workspace")
        assert page.status_code == 200 and 'id="repair-file-input"' not in page.text
        assert (await wire.get(url)).status_code == 404
        assert (
            await wire.post(url, headers=headers, json=e.item.model_dump(mode="json"))
        ).status_code == 404
    assert await e.repository().list_files(e.c.worker, e.c.incident, e.saved.id) == []

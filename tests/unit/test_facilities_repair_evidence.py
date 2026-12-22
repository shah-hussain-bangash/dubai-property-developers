"""Private fictional text evidence validation, replay and encrypted payload binding."""

import base64
import os
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from core.exceptions.errors import ConflictError
from core.security.job_encryption import JobEnvelopeCipher
from database.models.facilities_repair_evidence import FacilitiesRepairEvidence
from database.repositories.facilities_repair_evidence import FacilitiesRepairEvidenceStore
from schemas.facilities.repair_evidence import AttachRepairText, text_bytes
from tests.unit.test_facilities_repairs import repairs as repairs
from tests.unit.test_facilities_repairs import review


def command(**changes):
    return AttachRepairText(
        **{
            **dict(
                work_order_id=uuid4(),
                receipt_id=uuid4(),
                version=1,
                reference_only_confirmed=True,
                submission_id=uuid4(),
                request_id=uuid4(),
                filename="fictional-inspection.txt",
                content_base64=base64.b64encode("Fictional observation · ملاحظة".encode()).decode(),
            ),
            **changes,
        }
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"filename": "../private.txt"},
        {"filename": "folder/file.txt"},
        {"filename": "file.html"},
        {"filename": "file.TXT"},
        {"filename": "x" * 80 + ".txt"},
        {"filename": "file\x00.txt"},
        {"content_base64": ""},
        {"content_base64": "%%%%"},
        {"content_base64": "YQ==="},
        {"content_base64": base64.b64encode(b"x" * 4097).decode()},
        {"content_base64": base64.b64encode(b"\xff").decode()},
        {"content_base64": base64.b64encode(b"bad\x00text").decode()},
        {"content_base64": base64.b64encode(b"bad\x1btext").decode()},
        {"work_order_id": UUID(int=0)},
        {"receipt_id": UUID(int=0)},
        {"submission_id": UUID(int=0)},
        {"request_id": UUID(int=0)},
        {"reference_only_confirmed": False},
        {"remote_url": "https://example.com/evidence.txt"},
    ],
)
def test_private_text_command_rejects_unreviewed_file_inputs(changes):
    with pytest.raises(ValidationError):
        command(**changes)


def test_private_text_is_bounded_utf8_and_redacted_from_repr():
    item = command()
    assert "ملاحظة" in text_bytes(item.content_base64).decode()
    assert item.content_base64 not in repr(item)
    assert (
        text_bytes(command(content_base64=base64.b64encode(b"x" * 4096).decode()).content_base64)
        == b"x" * 4096
    )
    with pytest.raises(ValidationError):
        item.filename = "changed.txt"


@pytest.fixture
def evidence(repairs):
    c = repairs
    store = FacilitiesRepairEvidenceStore(
        Mock(),
        environment="test",
        session_authority=AsyncMock(),
        cipher=JobEnvelopeCipher({"test": os.urandom(32)}, "test"),
    )
    store._transaction = c.repo._transaction
    parent = SimpleNamespace(
        id=uuid4(),
        organization_id=c.worker.organization_id,
        work_order_id=c.order.id,
        incident_version=1,
        receipt_id=c.tracking.receipt_id,
        submitted_by=c.worker.user_id,
        status="submitted",
    )
    store._file_submission = AsyncMock(return_value=parent)
    store._files = AsyncMock(return_value=[])
    store._slug = AsyncMock(return_value="fictional")
    store._decision_now = AsyncMock(return_value=datetime.now(UTC))
    item = command(
        work_order_id=parent.work_order_id, receipt_id=parent.receipt_id, submission_id=parent.id
    )
    return SimpleNamespace(c=c, store=store, parent=parent, item=item)


@pytest.mark.asyncio
async def test_private_file_roundtrip_replay_and_changed_content(evidence):
    e = evidence
    result = await e.store.attach(e.c.worker, e.c.incident, e.item)
    row = next(
        call.args[0]
        for call in e.c.session.add.call_args_list
        if isinstance(call.args[0], FacilitiesRepairEvidence)
    )
    assert text_bytes(e.item.content_base64) not in row.ciphertext
    e.c.session.scalar.return_value = row
    assert await e.store.attach(e.c.worker, e.c.incident, e.item) == result
    with pytest.raises(ConflictError):
        await e.store.attach(
            e.c.worker,
            e.c.incident,
            command(**{**e.item.model_dump(), "filename": "different.txt"}),
        )
    read = await e.store.read(e.c.reviewer, e.c.incident, e.parent.id, result.id)
    assert read.content == text_bytes(e.item.content_base64)
    assert e.item.filename not in repr(read) and "Fictional observation" not in repr(read)
    e.store._files.return_value = [row]
    assert await e.store.list_files(e.c.reviewer, e.c.incident, e.parent.id) == [result]
    assert not hasattr(result, "ciphertext")


@pytest.mark.parametrize("kind", ["filename", "ciphertext", "purpose"])
@pytest.mark.asyncio
async def test_changed_private_storage_fails_closed(evidence, kind):
    e = evidence
    await e.store.attach(e.c.worker, e.c.incident, e.item)
    row = next(
        call.args[0]
        for call in e.c.session.add.call_args_list
        if isinstance(call.args[0], FacilitiesRepairEvidence)
    )
    if kind == "filename":
        row.filename = "changed.txt"
    elif kind == "ciphertext":
        row.ciphertext = b"invalid stored evidence"
    else:
        from apps.worker.jobs.envelope import JobEnvelope

        row.ciphertext, row.key_id = e.store._file_cipher.encrypt(
            JobEnvelope(
                job_id=str(row.id), tenant_id="fictional", job_type="wrong-purpose", payload={}
            )
        )
    e.c.session.scalar.return_value = row
    with pytest.raises((ValueError, ConflictError)):
        await e.store.read(e.c.reviewer, e.c.incident, e.parent.id, row.id)


@pytest.mark.parametrize("kind", ["full", "decided", "wrong_worker", "binding"])
@pytest.mark.asyncio
async def test_new_evidence_cannot_exceed_bounds_or_change_binding(evidence, kind):
    e = evidence
    actor = e.c.worker
    item = e.item
    if kind == "full":
        e.store._files.return_value = [SimpleNamespace(ordinal=i) for i in range(1, 6)]
    elif kind == "decided":
        e.parent.status = "verified"
    elif kind == "wrong_worker":
        actor = e.c.reviewer
    else:
        item = command(**{**item.model_dump(), "receipt_id": uuid4()})
    with pytest.raises(ConflictError):
        await e.store.attach(actor, e.c.incident, item)
    e.c.session.add.assert_not_called()


@pytest.mark.asyncio
async def test_existing_forms_cannot_verify_an_attached_submission(repairs):
    c = repairs
    saved = await c.repo.submit(c.worker, c.incident, c.command)
    row = next(
        call.args[0] for call in c.session.add.call_args_list if hasattr(call.args[0], "notes")
    )
    c.session.scalar.return_value = row
    c.repo._latest_repair.return_value = row
    c.repo._has_private_evidence.return_value = True
    c.repo._incident = AsyncMock(return_value=SimpleNamespace(status="reported"))
    assert (await c.repo.workspace_view(c.reviewer, c.incident)).may_verify is False
    with pytest.raises(ConflictError, match="not connected"):
        await c.repo.verify(c.reviewer, c.incident, review(c, saved.id))


@pytest.mark.parametrize("ordinals", [[2], [1, 2, 3, 4, 5, 6]])
@pytest.mark.asyncio
async def test_evidence_lists_reject_unbounded_or_noncontiguous_storage(evidence, ordinals):
    e = evidence
    e.c.session.scalars = AsyncMock(
        return_value=Mock(all=Mock(return_value=[SimpleNamespace(ordinal=i) for i in ordinals]))
    )
    with pytest.raises(ConflictError):
        await FacilitiesRepairEvidenceStore._files(e.c.session, e.parent)

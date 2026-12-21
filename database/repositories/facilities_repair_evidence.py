"""Private fictional text evidence foundation; no HTTP/static file exposure."""

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from apps.worker.jobs.envelope import JobEnvelope
from core.exceptions.errors import ConflictError, NotFoundError
from core.security.account_contracts import SessionFactory
from core.security.job_encryption import JobEnvelopeCipher
from core.security.organization_membership import SessionMembershipActor, valid_id
from database.models.facilities_repair import FacilitiesRepair
from database.models.facilities_repair_evidence import FacilitiesRepairEvidence
from database.models.governance import AuditLog
from database.models.identity import Organization
from database.repositories.facilities_intake import SessionAuthority
from database.repositories.facilities_repairs import FacilitiesRepairs
from schemas.facilities.repair_evidence import AttachRepairText, text_bytes


@dataclass(frozen=True, slots=True)
class RepairFile:
    id: UUID
    organization_id: UUID
    submission_id: UUID
    ordinal: int
    filename: str = field(repr=False)
    byte_count: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PrivateRepairText:
    file: RepairFile
    content: bytes = field(repr=False)


class FacilitiesRepairEvidenceStore(FacilitiesRepairs):
    def __init__(
        self,
        factory: SessionFactory,
        *,
        environment: str,
        session_authority: SessionAuthority,
        cipher: JobEnvelopeCipher,
    ):
        if not isinstance(cipher, JobEnvelopeCipher):
            raise ValueError("Existing private evidence/receipt cipher required")
        super().__init__(
            factory, environment=environment, session_authority=session_authority, cipher=cipher
        )
        self._file_cipher = cipher

    @staticmethod
    def _file_view(row: FacilitiesRepairEvidence) -> RepairFile:
        return RepairFile(
            row.id,
            row.organization_id,
            row.submission_id,
            row.ordinal,
            row.filename,
            row.byte_count,
            row.created_at,
        )

    async def _file_submission(
        self,
        session: AsyncSession,
        actor: SessionMembershipActor,
        incident_id: UUID,
        submission_id: UUID,
        *,
        write: bool,
    ) -> FacilitiesRepair:
        valid_id(submission_id)
        order, tracking = await self._repair_context(
            session, actor, incident_id, worker=True if write else None, write=write
        )
        saved = await self._latest_repair(session, actor.organization_id, order.id)
        if (
            saved is None
            or saved.id != submission_id
            or saved.incident_version != order.incident_version
            or saved.receipt_id != tracking.receipt_id
        ):
            raise ConflictError("Current receipt-bound repair submission required")
        return saved

    @staticmethod
    async def _files(
        session: AsyncSession, parent: FacilitiesRepair
    ) -> list[FacilitiesRepairEvidence]:
        rows = list(
            (
                await session.scalars(
                    sa.select(FacilitiesRepairEvidence)
                    .where(
                        FacilitiesRepairEvidence.organization_id == parent.organization_id,
                        FacilitiesRepairEvidence.submission_id == parent.id,
                    )
                    .order_by(FacilitiesRepairEvidence.ordinal)
                    .limit(6)
                )
            ).all()
        )
        if len(rows) > 5 or [r.ordinal for r in rows] != list(range(1, len(rows) + 1)):
            raise ConflictError("Private repair evidence sequence unavailable")
        return rows

    @staticmethod
    async def _slug(session: AsyncSession, org: UUID) -> str:
        slug = await session.scalar(sa.select(Organization.slug).where(Organization.id == org))
        if not slug:
            raise ConflictError("Evidence organization unavailable")
        return slug

    def _decode(self, row: FacilitiesRepairEvidence, parent: FacilitiesRepair, slug: str) -> bytes:
        job = self._file_cipher.decrypt(
            row.ciphertext, row.key_id, tenant_id=slug, job_id=str(row.id)
        )
        payload = job.payload
        if job.job_type != "facilities.reference_repair_text.v1" or set(payload) != {
            "submission_id",
            "ordinal",
            "filename",
            "byte_count",
            "uploaded_by",
            "content_base64",
        }:
            raise ConflictError("Private evidence purpose unavailable")
        command = AttachRepairText(
            work_order_id=parent.work_order_id,
            version=parent.incident_version,
            receipt_id=parent.receipt_id,
            reference_only_confirmed=True,
            submission_id=parent.id,
            request_id=row.request_id,
            filename=payload["filename"],
            content_base64=payload["content_base64"],
        )
        data = text_bytes(command.content_base64)
        if (
            row.organization_id != parent.organization_id
            or row.submission_id != parent.id
            or row.uploaded_by != parent.submitted_by
            or payload["submission_id"] != str(parent.id)
            or payload["ordinal"] != row.ordinal
            or payload["uploaded_by"] != str(row.uploaded_by)
            or command.filename != row.filename
            or len(data) != row.byte_count
            or payload["byte_count"] != len(data)
            or sha256(command.model_dump_json(exclude={"request_id"}).encode()).hexdigest()
            != row.input_digest
        ):
            raise ConflictError("Private evidence binding unavailable")
        return data

    @staticmethod
    def _file_audit(
        session: AsyncSession,
        actor: SessionMembershipActor,
        incident_id: UUID,
        row: FacilitiesRepairEvidence,
    ) -> None:
        session.add(
            AuditLog(
                organization_id=actor.organization_id,
                actor=str(actor.user_id),
                action="facilities.reference_repair_evidence_added",
                resource_type="facilities_incident",
                resource_id=str(incident_id),
                outcome="stored",
                details={
                    "submission_id": str(row.submission_id),
                    "evidence_id": str(row.id),
                    "ordinal": row.ordinal,
                    "operational_dispatch": False,
                    "incident_closed": False,
                },
            )
        )

    async def attach(
        self, actor: SessionMembershipActor, incident_id: UUID, command: AttachRepairText
    ) -> RepairFile:
        if not isinstance(command, AttachRepairText):
            raise ValueError("Validated fictional text evidence required")
        command = AttachRepairText.model_validate(command.model_dump())
        data = text_bytes(command.content_base64)
        digest = sha256(command.model_dump_json(exclude={"request_id"}).encode()).hexdigest()
        async with self._transaction(actor) as session:
            parent = await self._file_submission(
                session, actor, incident_id, command.submission_id, write=True
            )
            if (
                command.work_order_id != parent.work_order_id
                or command.version != parent.incident_version
                or command.receipt_id != parent.receipt_id
            ):
                raise ConflictError("Evidence work-order, version or receipt changed")
            existing = await session.scalar(
                sa.select(FacilitiesRepairEvidence).where(
                    FacilitiesRepairEvidence.organization_id == actor.organization_id,
                    FacilitiesRepairEvidence.uploaded_by == actor.user_id,
                    FacilitiesRepairEvidence.request_id == command.request_id,
                )
            )
            if existing is not None:
                if existing.submission_id != parent.id or existing.input_digest != digest:
                    raise ConflictError("Evidence request reference has different content")
                return self._file_view(existing)
            files = await self._files(session, parent)
            if (
                parent.status != "submitted"
                or parent.submitted_by != actor.user_id
                or len(files) >= 5
            ):
                raise ConflictError(
                    "Only an assigned pending submission may accept up to five files"
                )
            id_ = uuid4()
            now = await self._decision_now(session)
            payload = {
                "submission_id": str(parent.id),
                "ordinal": len(files) + 1,
                "filename": command.filename,
                "byte_count": len(data),
                "uploaded_by": str(actor.user_id),
                "content_base64": command.content_base64,
            }
            encrypted, key_id = self._file_cipher.encrypt(
                JobEnvelope(
                    job_id=str(id_),
                    tenant_id=await self._slug(session, actor.organization_id),
                    job_type="facilities.reference_repair_text.v1",
                    payload=payload,
                    max_attempts=1,
                    enqueued_at=now,
                    correlation_id=str(incident_id),
                )
            )
            row = FacilitiesRepairEvidence(
                id=id_,
                organization_id=actor.organization_id,
                submission_id=parent.id,
                uploaded_by=actor.user_id,
                request_id=command.request_id,
                ordinal=len(files) + 1,
                filename=command.filename,
                byte_count=len(data),
                input_digest=digest,
                key_id=key_id,
                ciphertext=encrypted,
                created_at=now,
            )
            session.add(row)
            self._file_audit(session, actor, incident_id, row)
            await session.flush()
            return self._file_view(row)

    async def list_files(
        self, actor: SessionMembershipActor, incident_id: UUID, submission_id: UUID
    ) -> list[RepairFile]:
        async with self._transaction(actor) as session:
            parent = await self._file_submission(
                session, actor, incident_id, submission_id, write=False
            )
            return [self._file_view(row) for row in await self._files(session, parent)]

    async def read(
        self,
        actor: SessionMembershipActor,
        incident_id: UUID,
        submission_id: UUID,
        evidence_id: UUID,
    ) -> PrivateRepairText:
        valid_id(evidence_id)
        async with self._transaction(actor) as session:
            parent = await self._file_submission(
                session, actor, incident_id, submission_id, write=False
            )
            row = await session.scalar(
                sa.select(FacilitiesRepairEvidence).where(
                    FacilitiesRepairEvidence.organization_id == actor.organization_id,
                    FacilitiesRepairEvidence.submission_id == parent.id,
                    FacilitiesRepairEvidence.id == evidence_id,
                )
            )
            if row is None:
                raise NotFoundError("Private repair evidence unavailable")
            data = self._decode(row, parent, await self._slug(session, actor.organization_id))
            return PrivateRepairText(self._file_view(row), data)

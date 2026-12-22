"""Staged local facilities intake; no default HTTP registration or dispatch.

Trusted composition must reuse the membership session service's transaction-bound
require_request_actor callback. Grants are provisioned only in synthetic fixtures
or explicit local FacilitiesProvisioning; legacy account/role policies are untouched.
"""

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthorizationError, ConflictError, NotFoundError
from core.policies.approvals import ApprovalRequest, ApprovalStatus
from core.security.account_contracts import SessionFactory
from core.security.organization_membership import SessionMembershipActor, valid_id, valid_version
from database.models.facilities import (
    FacilitiesAssessment,
    FacilitiesGrant,
    FacilitiesIncident,
    FacilitiesIncidentRevision,
    FacilitiesLocation,
)
from database.models.governance import ApprovalRequestRecord, AuditLog
from database.models.identity import Organization
from schemas.facilities.models import (
    DetailsRequest,
    ManualAssessment,
    ReviewDecision,
    WaterLeakReport,
)

if TYPE_CHECKING:
    from core.security.job_encryption import JobEnvelopeCipher
    from database.repositories.facilities_reference_delivery import FacilitiesReferenceDelivery
    from database.repositories.facilities_reference_tracking import FacilitiesReferenceTracking
    from database.repositories.facilities_repair_evidence import FacilitiesRepairEvidenceStore
    from database.repositories.facilities_repairs import FacilitiesRepairs
    from database.repositories.facilities_work_orders import FacilitiesWorkOrders

SessionAuthority = Callable[[AsyncSession, SessionMembershipActor], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class IncidentSnapshot:
    id: UUID
    organization_id: UUID
    location_id: UUID
    reporter_id: UUID
    version: int
    status: str
    description: str = field(repr=False)
    reported_urgent: bool
    question: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class IncidentRevision:
    version: int
    actor_id: UUID
    description: str = field(repr=False)
    reported_urgent: bool
    question: str = field(repr=False)
    created_at: datetime


@dataclass(frozen=True, slots=True)
class IncidentHistory:
    incident_id: UUID
    organization_id: UUID
    current_version: int
    items: list[IncidentRevision]
    next_before: int | None


@dataclass(frozen=True, slots=True)
class AssessmentSnapshot:
    incident_id: UUID
    organization_id: UUID
    location_id: UUID
    version: int
    actor_id: UUID
    findings: str = field(repr=False)
    proposed_action: str = field(repr=False)
    urgency: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class AssessmentView:
    incident_id: UUID
    organization_id: UUID
    current_version: int
    assessment: AssessmentSnapshot | None


@dataclass(frozen=True, slots=True)
class DecisionSnapshot:
    id: UUID
    incident_id: UUID
    organization_id: UUID
    location_id: UUID
    version: int
    actor_id: UUID
    status: str
    reason: str = field(repr=False)
    proposed_action: str = field(repr=False)
    decided_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class DecisionView:
    incident_id: UUID
    organization_id: UUID
    current_version: int
    decision: DecisionSnapshot | None


class FacilitiesIntake:
    def __init__(
        self, factory: SessionFactory, *, environment: str, session_authority: SessionAuthority
    ) -> None:
        if environment not in {"test", "development"} or not callable(session_authority):
            raise ValueError("Explicit local session authority is required")
        self._environment = environment
        self._factory = factory
        self._authority = session_authority

    def work_orders(self) -> "FacilitiesWorkOrders":
        from database.repositories.facilities_work_orders import FacilitiesWorkOrders

        return FacilitiesWorkOrders(
            self._factory, environment=self._environment, session_authority=self._authority
        )

    def reference_tracking(
        self, *, cipher: "JobEnvelopeCipher | None" = None
    ) -> "FacilitiesReferenceTracking":
        from database.repositories.facilities_reference_tracking import FacilitiesReferenceTracking

        return FacilitiesReferenceTracking(
            self._factory,
            environment=self._environment,
            session_authority=self._authority,
            cipher=cipher,
        )

    def reference_delivery(self, *, cipher: "JobEnvelopeCipher") -> "FacilitiesReferenceDelivery":
        from database.repositories.facilities_reference_delivery import FacilitiesReferenceDelivery

        return FacilitiesReferenceDelivery(
            self._factory,
            environment=self._environment,
            session_authority=self._authority,
            cipher=cipher,
        )

    def repairs(self, *, cipher: "JobEnvelopeCipher") -> "FacilitiesRepairs":
        from database.repositories.facilities_repairs import FacilitiesRepairs

        return FacilitiesRepairs(
            self._factory,
            environment=self._environment,
            session_authority=self._authority,
            cipher=cipher,
        )

    def repair_evidence(self, *, cipher: "JobEnvelopeCipher") -> "FacilitiesRepairEvidenceStore":
        from database.repositories.facilities_repair_evidence import FacilitiesRepairEvidenceStore

        return FacilitiesRepairEvidenceStore(
            self._factory,
            environment=self._environment,
            session_authority=self._authority,
            cipher=cipher,
        )

    @asynccontextmanager
    async def _transaction(self, actor: SessionMembershipActor) -> AsyncIterator[AsyncSession]:
        if not isinstance(actor, SessionMembershipActor):
            raise AuthorizationError("Current membership session required")
        try:
            async with self._factory() as session, session.begin():
                # Existing coarse organization lock serializes intake retries and edits.
                org = await session.scalar(
                    sa.select(Organization.id)
                    .where(
                        Organization.id == actor.organization_id, Organization.is_active.is_(True)
                    )
                    .with_for_update()
                )
                if org is None:
                    raise AuthorizationError("Facilities access unavailable")
                await self._authority(session, actor)
                yield session
                # Expiry, suspension, membership version and identity are rechecked before commit.
                await self._authority(session, actor)
        except IntegrityError:
            raise ConflictError("Facilities record changed; reload before retrying") from None

    async def _scope(
        self,
        session: AsyncSession,
        actor: SessionMembershipActor,
        location_id: UUID,
        permission: str,
    ) -> None:
        await self._location_grants(
            session, actor.organization_id, actor.user_id, location_id, permission
        )

    async def _location_grants(
        self,
        session: AsyncSession,
        organization_id: UUID,
        user_id: UUID,
        location_id: UUID,
        permission: str,
    ) -> list[FacilitiesGrant]:
        """Canonical bounded location policy; caller must hold current request authority."""
        for value in (organization_id, user_id, location_id):
            valid_id(value)
        if permission not in {"report", "review", "work"}:
            raise ValueError("Known Facilities permission required")
        chain = await self._location_chain(session, organization_id, location_id)
        grants = list(
            (
                await session.scalars(
                    sa.select(FacilitiesGrant)
                    .where(
                        FacilitiesGrant.organization_id == organization_id,
                        FacilitiesGrant.user_id == user_id,
                        FacilitiesGrant.location_id.in_(chain),
                        FacilitiesGrant.permission == permission,
                        FacilitiesGrant.active.is_(True),
                    )
                    .order_by(FacilitiesGrant.location_id)
                    .with_for_update()
                )
            ).all()
        )
        if not grants:
            raise AuthorizationError("Explicit facilities permission required")
        return grants

    @staticmethod
    async def _location_chain(
        session: AsyncSession, organization_id: UUID, location_id: UUID
    ) -> list[UUID]:
        valid_id(organization_id)
        valid_id(location_id)
        chain: list[UUID] = []
        kinds: list[str] = []
        current: UUID | None = location_id
        while current is not None and len(chain) < 3:
            if current in chain:
                raise AuthorizationError("Facilities location unavailable")
            row = await session.scalar(
                sa.select(FacilitiesLocation)
                .where(
                    FacilitiesLocation.id == current,
                    FacilitiesLocation.organization_id == organization_id,
                    FacilitiesLocation.active.is_(True),
                )
                .with_for_update()
            )
            if row is None:
                raise AuthorizationError("Facilities location unavailable")
            chain.append(row.id)
            kinds.append(row.kind)
            current = row.parent_id
        if current is not None or kinds not in (
            ["building"],
            ["unit", "building"],
            ["asset", "building"],
            ["asset", "unit", "building"],
        ):
            raise AuthorizationError("Facilities location unavailable")
        return chain

    @staticmethod
    async def _incident(
        session: AsyncSession, actor: SessionMembershipActor, incident_id: UUID
    ) -> FacilitiesIncident:
        valid_id(incident_id)
        row = await session.scalar(
            sa.select(FacilitiesIncident).where(
                FacilitiesIncident.id == incident_id,
                FacilitiesIncident.organization_id == actor.organization_id,
            )
        )
        if row is None:
            raise NotFoundError("Facilities incident unavailable")
        return row

    @staticmethod
    async def _snapshot(session: AsyncSession, row: FacilitiesIncident) -> IncidentSnapshot:
        revision = await session.scalar(
            sa.select(FacilitiesIncidentRevision).where(
                FacilitiesIncidentRevision.organization_id == row.organization_id,
                FacilitiesIncidentRevision.incident_id == row.id,
                FacilitiesIncidentRevision.version == row.version,
            )
        )
        if revision is None:
            raise ConflictError("Facilities revision unavailable")
        return IncidentSnapshot(
            row.id,
            row.organization_id,
            row.location_id,
            row.reporter_id,
            row.version,
            row.status,
            revision.description,
            revision.reported_urgent,
            revision.question,
        )

    @staticmethod
    def _audit(
        session: AsyncSession,
        actor: SessionMembershipActor,
        row: FacilitiesIncident,
        action: str,
        urgent: bool,
    ) -> None:
        session.add(
            AuditLog(
                organization_id=actor.organization_id,
                actor=str(actor.user_id),
                action="facilities." + action,
                resource_type="facilities_incident",
                resource_id=str(row.id),
                outcome="success",
                details={
                    "location_id": str(row.location_id),
                    "version": row.version,
                    "status": row.status,
                    "reported_urgent": urgent,
                },
            )
        )
        if urgent and action in {"reported", "revised"}:
            # Durable flag only: not a notification, acknowledgement or safety assessment.
            session.add(
                AuditLog(
                    organization_id=actor.organization_id,
                    actor=str(actor.user_id),
                    action="facilities.urgent_flagged",
                    resource_type="facilities_incident",
                    resource_id=str(row.id),
                    outcome="recorded",
                    details={"version": row.version, "notification": "not_connected"},
                )
            )

    async def report(
        self, actor: SessionMembershipActor, request_id: UUID, report: WaterLeakReport
    ) -> IncidentSnapshot:
        valid_id(request_id)
        if not isinstance(report, WaterLeakReport):
            raise ValueError("Validated water-leak report required")
        report = WaterLeakReport.model_validate(report.model_dump())
        fingerprint = sha256(
            json.dumps(
                report.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        async with self._transaction(actor) as session:
            await self._scope(session, actor, report.location_id, "report")
            existing = await session.scalar(
                sa.select(FacilitiesIncident).where(
                    FacilitiesIncident.organization_id == actor.organization_id,
                    FacilitiesIncident.reporter_id == actor.user_id,
                    FacilitiesIncident.request_id == request_id,
                )
            )
            if existing is not None:
                if existing.input_digest != fingerprint:
                    raise ConflictError(
                        "The intake request was already used for a different report"
                    )
                return await self._snapshot(session, existing)
            row = FacilitiesIncident(
                id=uuid4(),
                organization_id=actor.organization_id,
                location_id=report.location_id,
                reporter_id=actor.user_id,
                request_id=request_id,
                input_digest=fingerprint,
                version=1,
                status="reported",
            )
            session.add(row)
            await session.flush()
            session.add(
                FacilitiesIncidentRevision(
                    organization_id=actor.organization_id,
                    incident_id=row.id,
                    version=1,
                    actor_id=actor.user_id,
                    description=report.description,
                    reported_urgent=report.reported_urgent,
                    question="",
                )
            )
            self._audit(session, actor, row, "reported", report.reported_urgent)
            await session.flush()
            return await self._snapshot(session, row)

    async def get(self, actor: SessionMembershipActor, incident_id: UUID) -> IncidentSnapshot:
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(
                session,
                actor,
                row.location_id,
                "report" if row.reporter_id == actor.user_id else "review",
            )
            return await self._snapshot(session, row)

    async def history(
        self,
        actor: SessionMembershipActor,
        incident_id: UUID,
        *,
        limit: int = 25,
        before: int | None = None,
    ) -> IncidentHistory:
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("History page limit must be between 1 and 50")
        if before is not None:
            valid_version(before)
            if before > 2147483647:
                raise ValueError("History cursor exceeds the stored version range")
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(
                session,
                actor,
                row.location_id,
                "report" if row.reporter_id == actor.user_id else "review",
            )
            query = sa.select(FacilitiesIncidentRevision).where(
                FacilitiesIncidentRevision.organization_id == row.organization_id,
                FacilitiesIncidentRevision.incident_id == row.id,
            )
            if before is not None:
                query = query.where(FacilitiesIncidentRevision.version < before)
            revisions = list(
                (
                    await session.scalars(
                        query.order_by(FacilitiesIncidentRevision.version.desc()).limit(limit + 1)
                    )
                ).all()
            )
            items = [
                IncidentRevision(
                    revision.version,
                    revision.actor_id,
                    revision.description,
                    revision.reported_urgent,
                    revision.question,
                    revision.created_at,
                )
                for revision in revisions[:limit]
            ]
            return IncidentHistory(
                row.id,
                row.organization_id,
                row.version,
                items,
                items[-1].version if len(revisions) > limit else None,
            )

    @staticmethod
    def _assessment(row: FacilitiesAssessment, location_id: UUID) -> AssessmentSnapshot:
        return AssessmentSnapshot(
            row.incident_id,
            row.organization_id,
            location_id,
            row.version,
            row.actor_id,
            row.findings,
            row.proposed_action,
            row.urgency,
            row.created_at,
        )

    async def assessment(self, actor: SessionMembershipActor, incident_id: UUID) -> AssessmentView:
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(
                session,
                actor,
                row.location_id,
                "report" if row.reporter_id == actor.user_id else "review",
            )
            saved = await session.get(
                FacilitiesAssessment, (row.organization_id, row.id, row.version)
            )
            return AssessmentView(
                row.id,
                row.organization_id,
                row.version,
                self._assessment(saved, row.location_id) if saved is not None else None,
            )

    async def assess(
        self,
        actor: SessionMembershipActor,
        incident_id: UUID,
        version: int,
        assessment: ManualAssessment,
    ) -> AssessmentSnapshot:
        valid_version(version)
        if not isinstance(assessment, ManualAssessment):
            raise ValueError("Validated manual assessment required")
        assessment = ManualAssessment.model_validate(assessment.model_dump())
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(session, actor, row.location_id, "review")
            if row.version != version or row.status != "reported":
                raise ConflictError("Reload the reported version before assessment")
            saved = await session.get(FacilitiesAssessment, (row.organization_id, row.id, version))
            if saved is not None:
                if saved.actor_id != actor.user_id or (
                    saved.findings,
                    saved.proposed_action,
                    saved.urgency,
                ) != (assessment.findings, assessment.proposed_action, assessment.urgency):
                    raise ConflictError("This version already has an immutable manual assessment")
                return self._assessment(saved, row.location_id)
            saved = FacilitiesAssessment(
                organization_id=row.organization_id,
                incident_id=row.id,
                version=version,
                actor_id=actor.user_id,
                **assessment.model_dump(),
            )
            session.add(saved)
            session.add(
                AuditLog(
                    organization_id=row.organization_id,
                    actor=str(actor.user_id),
                    action="facilities.assessed",
                    resource_type="facilities_incident",
                    resource_id=str(row.id),
                    outcome="recorded",
                    details={
                        "version": version,
                        "location_id": str(row.location_id),
                        "urgency": assessment.urgency,
                        "approval": "not_granted",
                        "dispatch": "not_connected",
                    },
                )
            )
            await session.flush()
            return self._assessment(saved, row.location_id)

    @staticmethod
    async def _decision_now(session: AsyncSession) -> datetime:
        now = await session.scalar(sa.select(sa.func.clock_timestamp()))
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise ConflictError("Database decision time unavailable")
        return now

    @staticmethod
    def _decision_key(row: FacilitiesIncident) -> str:
        return f"facilities:decision:{row.organization_id.hex}:{row.id.hex}:{row.version}"

    @staticmethod
    def _decision_binding(
        row: FacilitiesIncident, review: FacilitiesAssessment
    ) -> dict[str, object]:
        digest = sha256(
            json.dumps(
                {
                    "actor_id": str(review.actor_id),
                    "findings": review.findings,
                    "proposed_action": review.proposed_action,
                    "urgency": review.urgency,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        return {
            "incident_id": str(row.id),
            "version": row.version,
            "location_id": str(row.location_id),
            "assessment_digest": digest,
        }

    def _decision(
        self,
        saved: ApprovalRequestRecord,
        row: FacilitiesIncident,
        review: FacilitiesAssessment,
        now: datetime,
    ) -> DecisionSnapshot:
        if (
            saved.tool_name != "facilities.manual_review"
            or saved.action_category != "facilities"
            or saved.organization_id != row.organization_id
            or saved.idempotency_key != self._decision_key(row)
            or saved.payload != self._decision_binding(row, review)
            or saved.requested_by != str(review.actor_id)
            or saved.status not in {ApprovalStatus.APPROVED, ApprovalStatus.REJECTED}
            or saved.decided_by_user_id is None
            or saved.decided_at is None
            or not saved.decision_note
        ):
            raise ConflictError("Saved Facilities decision binding is unavailable")
        status = (
            ApprovalStatus.EXPIRED
            if saved.status == ApprovalStatus.APPROVED and saved.expires_at <= now
            else saved.status
        )
        return DecisionSnapshot(
            saved.id,
            row.id,
            row.organization_id,
            row.location_id,
            row.version,
            saved.decided_by_user_id,
            status,
            saved.decision_note,
            review.proposed_action,
            saved.decided_at,
            saved.expires_at,
        )

    async def decision(self, actor: SessionMembershipActor, incident_id: UUID) -> DecisionView:
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(
                session,
                actor,
                row.location_id,
                "report" if row.reporter_id == actor.user_id else "review",
            )
            saved = await session.scalar(
                sa.select(ApprovalRequestRecord).where(
                    ApprovalRequestRecord.organization_id == row.organization_id,
                    ApprovalRequestRecord.idempotency_key == self._decision_key(row),
                )
            )
            review = await session.get(
                FacilitiesAssessment, (row.organization_id, row.id, row.version)
            )
            if saved is not None and review is None:
                raise ConflictError("Assessment binding unavailable")
            now = await self._decision_now(session)
            return DecisionView(
                row.id,
                row.organization_id,
                row.version,
                self._decision(saved, row, review, now)
                if saved is not None and review is not None
                else None,
            )

    async def decide(
        self,
        actor: SessionMembershipActor,
        incident_id: UUID,
        version: int,
        decision: ReviewDecision,
    ) -> DecisionSnapshot:
        valid_version(version)
        if not isinstance(decision, ReviewDecision):
            raise ValueError("Validated Facilities decision required")
        decision = ReviewDecision.model_validate(decision.model_dump())
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(session, actor, row.location_id, "review")
            if row.version != version or row.status != "reported":
                raise ConflictError("Reload the current reported version before deciding")
            review = await session.get(FacilitiesAssessment, (row.organization_id, row.id, version))
            if review is None:
                raise ConflictError("A saved manual assessment is required")
            now = await self._decision_now(session)
            saved = await session.scalar(
                sa.select(ApprovalRequestRecord).where(
                    ApprovalRequestRecord.organization_id == row.organization_id,
                    ApprovalRequestRecord.idempotency_key == self._decision_key(row),
                )
            )
            if saved is not None:
                snapshot = self._decision(saved, row, review, now)
                if (
                    snapshot.actor_id != actor.user_id
                    or snapshot.status != decision.decision
                    or snapshot.reason != decision.reason
                ):
                    raise ConflictError("This version already has an immutable or expired decision")
                return snapshot
            request = ApprovalRequest(
                tenant_id=str(row.organization_id),
                tool_name="facilities.manual_review",
                action_category="facilities",
                requested_by=str(review.actor_id),
                reason="Manual Facilities assessment decision",
                payload=self._decision_binding(row, review),
                idempotency_key=self._decision_key(row),
                correlation_id=str(row.id),
                status=ApprovalStatus(decision.decision),
                created_at=now,
                expires_at=now + timedelta(hours=48),
                decided_by=str(actor.user_id),
                decided_at=now,
                decision_note=decision.reason,
            )
            saved = ApprovalRequestRecord(
                id=UUID(request.approval_id),
                organization_id=row.organization_id,
                tool_name=request.tool_name,
                action_category=request.action_category,
                requested_by=request.requested_by,
                requested_by_agent=None,
                reason=request.reason,
                payload=request.payload,
                idempotency_key=request.idempotency_key,
                correlation_id=request.correlation_id,
                status=request.status,
                expires_at=request.expires_at,
                decided_by_user_id=actor.user_id,
                decided_at=now,
                decision_note=decision.reason,
            )
            session.add(saved)
            session.add(
                AuditLog(
                    organization_id=row.organization_id,
                    actor=str(actor.user_id),
                    action="facilities.decision_recorded",
                    resource_type="facilities_incident",
                    resource_id=str(row.id),
                    outcome=decision.decision,
                    details={
                        "version": version,
                        "location_id": str(row.location_id),
                        "approval_id": str(saved.id),
                        "dispatch_authorized": False,
                    },
                )
            )
            await session.flush()
            return self._decision(saved, row, review, now)

    async def _revise(
        self,
        actor: SessionMembershipActor,
        incident_id: UUID,
        version: int,
        report: WaterLeakReport | None,
        question: DetailsRequest | None,
    ) -> IncidentSnapshot:
        valid_version(version)
        async with self._transaction(actor) as session:
            row = await self._incident(session, actor, incident_id)
            await self._scope(session, actor, row.location_id, "report" if report else "review")
            if report and (
                row.reporter_id != actor.user_id or report.location_id != row.location_id
            ):
                raise AuthorizationError("Only the reporter can revise this report at its location")
            if row.version != version:
                raise ConflictError("Facilities incident changed; reload before retrying")
            before = await self._snapshot(session, row)
            row.version += 1
            row.status = "reported" if report else "needs_details"
            urgent = report.reported_urgent if report else before.reported_urgent
            session.add(
                FacilitiesIncidentRevision(
                    organization_id=actor.organization_id,
                    incident_id=row.id,
                    version=row.version,
                    actor_id=actor.user_id,
                    description=report.description if report else before.description,
                    reported_urgent=urgent,
                    question=question.question if question else "",
                )
            )
            self._audit(session, actor, row, "revised" if report else "details_requested", urgent)
            await session.flush()
            return await self._snapshot(session, row)

    async def revise(
        self,
        actor: SessionMembershipActor,
        incident_id: UUID,
        version: int,
        report: WaterLeakReport,
    ) -> IncidentSnapshot:
        if not isinstance(report, WaterLeakReport):
            raise ValueError("Validated water-leak report required")
        report = WaterLeakReport.model_validate(report.model_dump())
        return await self._revise(actor, incident_id, version, report, None)

    async def request_details(
        self,
        actor: SessionMembershipActor,
        incident_id: UUID,
        version: int,
        request: DetailsRequest,
    ) -> IncidentSnapshot:
        if not isinstance(request, DetailsRequest):
            raise ValueError("Validated details request required")
        request = DetailsRequest.model_validate(request.model_dump())
        return await self._revise(actor, incident_id, version, None, request)

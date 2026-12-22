"""Bounded, reviewed invitation outcome reads; only inspection audits are appended."""

import asyncio
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthenticationError, AuthorizationError
from core.security.account_contracts import SessionFactory
from core.security.invitation_redemption import ReviewedInvitationRedemption
from core.security.organization_setup import VerifiedSetupOperator, aware
from core.security.recipient_flow import MockRecipientFlow
from database.models.governance import AuditLog
from database.models.organization_membership import OrganizationInvitation as Invite
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.account_registration import identities
from database.repositories.invitation_redemption import ACTION as REDEMPTION_ACTION
from database.repositories.recipient_intents import PURPOSE, intents

ACTION = "invitation.outcome_inspected"
STATUSES = frozenset({"pending", "ready", "accepting", "accepted", "failed"})
OUTCOMES = frozenset({"accepted_recorded", "pending", "revoked", "expired", "unconfirmed"})


def summarize(
    plan: ReviewedInvitationRedemption,
    provider_fingerprint: str,
    invitation: Mapping[str, Any] | None,
    member: Mapping[str, Any] | None,
    link: Mapping[str, Any] | None,
    receipts: list[Mapping[str, Any]],
    rows: list[Mapping[str, Any]],
    now: datetime,
) -> dict[str, Any]:
    """No authority comes from browser outcome alone. Output is an explicit projection."""
    target = plan.enrollment.user_id
    limited = len(rows) > 50
    sample = rows[:50]
    bad = (
        limited
        or invitation is None
        or any(
            row["purpose"] != PURPOSE
            or row["review_fingerprint"] != plan.fingerprint()
            or row["provider_fingerprint"] != provider_fingerprint
            or row["invitation_id"] != plan.invitation_id
            or row["status"] not in STATUSES
            for row in sample
        )
    )
    safe_link = link if link is not None and link["user_id"] == target else None
    if link is not None and safe_link is None:
        bad = True
    counts = dict(
        sorted(Counter(row["status"] for row in sample if row["status"] in STATUSES).items())
    )
    receipt = receipts[0] if len(receipts) == 1 else None
    details = receipt["details"] if receipt is not None else None
    agreement = (
        invitation is not None
        and invitation["status"] == "accepted"
        and invitation["accepted_by"] == target
        and member is not None
        and safe_link is not None
        and isinstance(details, dict)
        and details.get("fingerprint") == plan.fingerprint()
        and details.get("user_id") == str(target)
        and details.get("invitation_id") == str(plan.invitation_id)
        and details.get("identity_id") == str(safe_link["id"])
    )
    if bad:
        outcome = "unconfirmed"
    elif agreement:
        outcome = "accepted_recorded"
    elif (
        member is not None
        or link is not None
        or receipts
        or invitation is None
        or invitation["status"] == "accepted"
    ) or any(row["status"] in {"accepting", "accepted"} for row in sample):
        outcome = "unconfirmed"
    elif invitation["status"] == "revoked":
        outcome = "revoked"
    elif invitation["expires_at"] <= now:
        outcome = "expired"
    else:
        outcome = "pending"
    return {
        "mode": "mock",
        "review_id": str(plan.enrollment.review_id),
        "organization_id": str(plan.enrollment.organization_id),
        "invitation_id": str(plan.invitation_id),
        "target_user_id": str(target),
        "outcome": outcome,
        "invitation_status": invitation["status"] if invitation else None,
        "membership_status": member["status"] if member else None,
        "membership_role": member["role"] if member else None,
        "membership_version": member["version"] if member else None,
        "identity_id": str(safe_link["id"]) if safe_link else None,
        "redemption_audit_id": str(receipt["id"]) if agreement and not bad and receipt else None,
        "intent_counts": counts,
        "intent_sample_limited": limited,
        "observed_intents": len(sample),
        "inspected_at": now.isoformat(),
        "acceptance_retry_allowed": False,
        "member_session_created": False,
    }


class InvitationOutcomeReview:
    def __init__(
        self,
        factory: SessionFactory,
        *,
        flow: MockRecipientFlow,
        review_ids: Mapping[UUID, frozenset[UUID]],
        clock: Callable[[], datetime] | None = None,
    ):
        if not callable(factory) or not isinstance(flow, MockRecipientFlow) or not review_ids:
            raise ValueError("Explicit reviewed flow and durable storage required")
        plans = {}
        for org, ids in review_ids.items():
            if not isinstance(ids, frozenset) or not 1 <= len(ids) <= 25:
                raise ValueError("Bounded immutable review allowlist required")
            provider = flow.store.providers.get(org)
            if provider is None:
                raise ValueError("Reviewed recipient provider required")
            for review_id in ids:
                plan = flow.redemption.review(org, review_id)
                if (
                    plan.client_id != provider.client_id
                    or plan.enrollment.issuer != provider.issuer
                ):
                    raise ValueError("Review/provider profile mismatch")
                plans[(org, review_id)] = plan
        self.flow = flow
        self.organizations = frozenset(review_ids)
        self._plans = MappingProxyType(plans)
        self._factory = factory
        self._clock = clock or (lambda: datetime.now(UTC))

    def now(self) -> datetime:
        return aware(self._clock())

    def plan(
        self, org: UUID, review_id: UUID, operator: VerifiedSetupOperator
    ) -> ReviewedInvitationRedemption:
        plan = self._plans.get((org, review_id))
        if plan is None:
            raise AuthorizationError("Reviewed outcome unavailable")
        current = self.flow.redemption.review(org, review_id)
        if current.fingerprint() != plan.fingerprint():
            raise AuthorizationError("Reviewed outcome configuration changed")
        self.flow.redemption.authorize_operator(plan, operator)
        return plan

    async def authorize(self, org: UUID, review_id: UUID, operator: VerifiedSetupOperator) -> None:
        self.plan(org, review_id, operator)
        try:
            async with asyncio.timeout(3), self._factory() as session, session.begin():
                await self.flow.redemption.authorize_inspection(session, org, review_id, operator)
        except (SQLAlchemyError, TimeoutError):
            raise AuthenticationError("Outcome review unavailable") from None

    @staticmethod
    def _audit(
        session: AsyncSession,
        plan: ReviewedInvitationRedemption,
        result: dict[str, Any],
        audit_id: UUID,
    ) -> None:
        session.add(
            AuditLog(
                id=audit_id,
                organization_id=plan.enrollment.organization_id,
                actor=str(plan.enrollment.operator_id),
                action=ACTION,
                resource_type="invitation_redemption_review",
                resource_id=str(plan.enrollment.review_id),
                outcome="success",
                details={
                    "fingerprint": plan.fingerprint(),
                    "recorded_outcome": result["outcome"],
                    "invitation_id": str(plan.invitation_id),
                    "target_user_id": str(plan.enrollment.user_id),
                    "redemption_audit_id": result["redemption_audit_id"],
                    "observed_intents": result["observed_intents"],
                    "intent_sample_limited": result["intent_sample_limited"],
                },
            )
        )

    async def inspect(
        self, org: UUID, review_id: UUID, operator: VerifiedSetupOperator
    ) -> dict[str, Any]:
        plan = self.plan(org, review_id, operator)
        try:
            async with asyncio.timeout(3), self._factory() as session, session.begin():
                await self.flow.redemption.authorize_inspection(session, org, review_id, operator)
                invitation = (
                    (
                        await session.execute(
                            sa.select(
                                Invite.id, Invite.status, Invite.accepted_by, Invite.expires_at
                            ).where(Invite.organization_id == org, Invite.id == plan.invitation_id)
                        )
                    )
                    .mappings()
                    .first()
                )
                member = (
                    (
                        await session.execute(
                            sa.select(Member.id, Member.role, Member.status, Member.version).where(
                                Member.organization_id == org,
                                Member.user_id == plan.enrollment.user_id,
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                link = (
                    (
                        await session.execute(
                            sa.select(identities.c.id, identities.c.user_id).where(
                                identities.c.organization_id == org,
                                identities.c.issuer == plan.enrollment.issuer,
                                identities.c.subject == plan.enrollment.subject,
                            )
                        )
                    )
                    .mappings()
                    .first()
                )
                receipts = (
                    (
                        await session.execute(
                            sa.select(AuditLog.id, AuditLog.details)
                            .where(
                                AuditLog.organization_id == org,
                                AuditLog.action == REDEMPTION_ACTION,
                                AuditLog.resource_type == "invitation_redemption_review",
                                AuditLog.resource_id == str(review_id),
                                AuditLog.outcome == "success",
                            )
                            .limit(2)
                        )
                    )
                    .mappings()
                    .all()
                )
                rows = (
                    (
                        await session.execute(
                            sa.select(
                                intents.c.id,
                                intents.c.purpose,
                                intents.c.provider_fingerprint,
                                intents.c.review_fingerprint,
                                intents.c.invitation_id,
                                intents.c.status,
                            )
                            .where(
                                intents.c.organization_id == org, intents.c.review_id == review_id
                            )
                            .order_by(intents.c.created_at.desc(), intents.c.id.desc())
                            .limit(51)
                        )
                    )
                    .mappings()
                    .all()
                )
                result = summarize(
                    plan,
                    self.flow.store.providers[org].fingerprint(),
                    dict(invitation) if invitation else None,
                    dict(member) if member else None,
                    dict(link) if link else None,
                    [dict(row) for row in receipts],
                    [dict(row) for row in rows],
                    aware(self._clock()),
                )
                self.flow.redemption.authorize_operator(plan, operator)
                audit_id = uuid4()
                self._audit(session, plan, result, audit_id)
                await session.flush()
                self.flow.redemption.authorize_operator(plan, operator)
                result["inspection_audit_id"] = str(audit_id)
            return result
        except (SQLAlchemyError, TimeoutError):
            raise AuthenticationError("Outcome review unavailable") from None

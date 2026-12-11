"""Durable local operator-session and audit transactions against disposable PostgreSQL."""

import asyncio
import os
import secrets
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from fastapi import Depends, FastAPI
from sqlalchemy.exc import SQLAlchemyError

from apps.api.app.dependencies.operator_authentication import operator_authentication_dependency
from apps.api.app.membership_http import PrivateMockAuthRoute
from core.exceptions.errors import AuthenticationError
from core.security.operator_session_review import ReviewedOperatorAccess
from core.security.organization_setup import VerifiedSetupOperator
from database.models.governance import AuditLog
from database.models.identity import Organization
from database.repositories.account_registration import users
from database.repositories.operator_session_recovery import receipts
from database.repositories.operator_sessions import ReviewedOperatorSessions, sessions
from tests.integration.test_organization_setup import setup_case as setup_case

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def operator_db_case(setup_case):
    c = setup_case
    plan = ReviewedOperatorAccess(
        uuid4(),
        c.operator,
        c.platform,
        c.existing.organization_id,
        c.clock[0],
        c.clock[0] + timedelta(hours=1),
    )

    def store(review=plan, **kwargs):
        return ReviewedOperatorSessions(
            c.factory, environment="test", plans=[review], clock=lambda: c.clock[0], **kwargs
        )

    r = SimpleNamespace(c=c, plan=plan, store=store)
    try:
        yield r
    finally:
        async with c.factory() as session, session.begin():
            await session.execute(receipts.delete().where(receipts.c.organization_id.in_(c.orgs)))
            await session.execute(sessions.delete().where(sessions.c.organization_id.in_(c.orgs)))


async def records(r):
    async with r.c.factory() as session:
        rows = (
            (
                await session.execute(
                    sa.select(sessions).where(sessions.c.organization_id == r.plan.organization_id)
                )
            )
            .mappings()
            .all()
        )
        audits = list(
            (
                await session.scalars(
                    sa.select(AuditLog).where(
                        AuditLog.organization_id == r.plan.organization_id,
                        AuditLog.resource_type == "operator_session",
                    )
                )
            ).all()
        )
        return [dict(row) for row in rows], audits


async def test_session_and_issue_audit_survive_independent_repository_restart(operator_db_case):
    r = operator_db_case
    issued = await r.store().issue(r.c.actor, r.plan.review_id)
    assert issued.token not in repr(issued)
    assert await r.store().verify(issued.token, organization_id=r.plan.organization_id) == r.c.actor
    rows, audits = await records(r)
    assert len(rows) == len(audits) == 1 and rows[0]["id"] == issued.session_id
    assert (
        rows[0]["purpose"] == "operator-inspection-v1"
        and rows[0]["review_fingerprint"] == r.plan.fingerprint()
    )
    assert audits[0].action == "operator_session.issued" and audits[0].resource_id == str(
        issued.session_id
    )
    assert issued.token not in str(rows) + str(audits[0].details)
    assert "token_digest" not in audits[0].details


async def test_concurrent_scoped_revocation_is_audited_once_and_persists(operator_db_case):
    r = operator_db_case
    first = await r.store().issue(r.c.actor, r.plan.review_id)
    second = await r.store().issue(r.c.actor, r.plan.review_id)
    await r.store().revoke(first.token, organization_id=uuid4(), operator=r.c.actor)
    assert await r.store().verify(first.token, organization_id=r.plan.organization_id) == r.c.actor
    await asyncio.gather(
        *[
            r.store().revoke(
                first.token, organization_id=r.plan.organization_id, operator=r.c.actor
            )
            for _ in range(2)
        ]
    )
    with pytest.raises(AuthenticationError):
        await r.store().verify(first.token, organization_id=r.plan.organization_id)
    assert await r.store().verify(second.token, organization_id=r.plan.organization_id) == r.c.actor
    _, audits = await records(r)
    assert sum(a.action == "operator_session.revoked" for a in audits) == 1


@pytest.mark.parametrize(
    "failure",
    ["expiry", "future", "review_changed", "review_expired", "wrong_org", "unknown_token"],
)
async def test_persisted_sessions_never_override_time_review_or_scope(operator_db_case, failure):
    r = operator_db_case
    store = r.store()
    issued = await store.issue(r.c.actor, r.plan.review_id)
    token, org = issued.token, r.plan.organization_id
    if failure == "expiry":
        r.c.clock[0] = issued.expires_at
    elif failure == "future":
        r.c.clock[0] -= timedelta(seconds=1)
    elif failure == "review_changed":
        store = r.store(replace(r.plan, expires_at=r.plan.expires_at + timedelta(seconds=1)))
    elif failure == "review_expired":
        r.c.clock[0] = r.plan.expires_at
    elif failure == "wrong_org":
        org = uuid4()
    else:
        token = secrets.token_urlsafe(32)
    with pytest.raises(AuthenticationError):
        await store.verify(token, organization_id=org)
    rows, audits = await records(r)
    assert len(rows) == len(audits) == 1


@pytest.mark.parametrize(
    "change", ["operator_inactive", "approval_withdrawn", "platform_inactive", "target_inactive"]
)
async def test_current_database_authority_blocks_existing_and_new_sessions(
    operator_db_case, change
):
    r = operator_db_case
    issued = await r.store().issue(r.c.actor, r.plan.review_id)
    async with r.c.factory() as session, session.begin():
        if change == "operator_inactive":
            await session.execute(
                users.update().where(users.c.id == r.c.operator).values(is_active=False)
            )
        elif change == "approval_withdrawn":
            await session.execute(
                users.update()
                .where(users.c.id == r.c.operator)
                .values(
                    approval_status="pending", approval_decided_by=None, approval_decided_at=None
                )
            )
        else:
            org = r.c.platform if change == "platform_inactive" else r.plan.organization_id
            await session.execute(
                sa.update(Organization).where(Organization.id == org).values(is_active=False)
            )
    with pytest.raises(AuthenticationError):
        await r.store().verify(issued.token, organization_id=r.plan.organization_id)
    with pytest.raises(AuthenticationError):
        await r.store().issue(r.c.actor, r.plan.review_id)
    rows, audits = await records(r)
    assert len(rows) == len(audits) == 1


@pytest.mark.parametrize("operation", ["issue", "revoke"])
async def test_audit_failure_rolls_back_session_mutation(operator_db_case, operation):
    r = operator_db_case
    store = r.store()
    issued = await store.issue(r.c.actor, r.plan.review_id) if operation == "revoke" else None
    with (
        patch.object(
            ReviewedOperatorSessions, "_audit", side_effect=SQLAlchemyError("private audit failure")
        ),
        pytest.raises(AuthenticationError, match="Reviewed operator session unavailable"),
    ):
        if issued:
            await store.revoke(
                issued.token, organization_id=r.plan.organization_id, operator=r.c.actor
            )
        else:
            await store.issue(r.c.actor, r.plan.review_id)
    rows, audits = await records(r)
    assert len(rows) == len(audits) == (1 if issued else 0)
    if issued:
        assert (
            await r.store().verify(issued.token, organization_id=r.plan.organization_id)
            == r.c.actor
        )


async def test_revocation_requires_reviewed_fresh_operator(operator_db_case):
    r = operator_db_case
    issued = await r.store().issue(r.c.actor, r.plan.review_id)
    with pytest.raises(AuthenticationError):
        await r.store().revoke(
            issued.token,
            organization_id=r.plan.organization_id,
            operator=VerifiedSetupOperator(uuid4(), r.c.clock[0]),
        )
    assert await r.store().verify(issued.token, organization_id=r.plan.organization_id) == r.c.actor


async def test_real_durable_verifier_drives_existing_http_contract(operator_db_case):
    r = operator_db_case
    issued = await r.store().issue(r.c.actor, r.plan.review_id)
    dependency = operator_authentication_dependency(
        r.store(),
        get_organization=lambda: r.plan.organization_id,
        trusted_origins={r.plan.organization_id: "https://operator.example.com"},
    )
    app = FastAPI()
    app.router.route_class = PrivateMockAuthRoute

    @app.get("/test-reviewed-operator")
    async def protected(actor=Depends(dependency)):
        return {"operator_id": str(actor.user_id)}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://operator.example.com"
    ) as client:
        client.cookies.set("__Host-dpd_operator_" + r.plan.organization_id.hex, issued.token)
        response = await client.get("/test-reviewed-operator")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        await r.store().revoke(
            issued.token, organization_id=r.plan.organization_id, operator=r.c.actor
        )
        response = await client.get("/test-reviewed-operator")
        assert response.status_code == 401 and issued.token not in response.text

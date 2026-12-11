"""Controlled signed-proof redemption in disposable PostgreSQL; no public endpoint.

Platform/owner MFA is an explicit synthetic fixture, not real provider MFA evidence.
"""

import asyncio
import os
import secrets
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from apps.api.app.membership_application import PREFIX
from core.exceptions.errors import AuthorizationError, ConflictError
from core.security.identity_enrollment import ReviewedIdentityEnrollment
from core.security.invitation_redemption import ReviewedInvitationRedemption
from core.security.oidc_verification import OIDCIDTokenVerifier
from database.models.governance import AuditLog
from database.models.identity import User
from database.models.organization_membership import OrganizationInvitation as Invite
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.account_registration import identities
from database.repositories.invitation_redemption import ACTION, ControlledInvitationRedemption
from database.repositories.organization_setup import approval_users
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_membership_management import staff_session
from tests.integration.test_oidc_attempts import attempt_case as attempt_case
from tests.integration.test_oidc_callback import callback_db_case as callback_db_case
from tests.integration.test_organization_setup import setup_case as setup_case
from tests.oidc_test_support import sign, signing_key

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def redemption_case(callback_db_case):
    d = callback_db_case
    plans, tokens, targets = {}, {}, {}
    for index, org in enumerate(d.c.orgs):
        _owner_token, auth = await staff_session(d, org)
        response = await d.clients[org].post(
            PREFIX + "/invitations",
            headers=auth,
            json={"email": "recipient@example.com", "role": "agent" if index == 0 else "auditor"},
        )
        assert response.status_code == 201
        user_id = uuid4()
        async with d.c.e.c.factory() as session, session.begin():
            session.add(
                User(
                    id=user_id,
                    organization_id=org,
                    email="recipient@example.com",
                    full_name="Fictional recipient",
                    is_active=True,
                )
            )
            await session.flush()
            await session.execute(
                sa.update(approval_users)
                .where(approval_users.c.id == user_id)
                .values(
                    approval_status="approved",
                    approval_decided_by=d.c.e.c.operator,
                    approval_decided_at=d.c.e.c.clock[0],
                )
            )
        enrollment = ReviewedIdentityEnrollment(
            uuid4(),
            d.c.e.c.operator,
            org,
            user_id,
            1,
            d.c.providers[org].issuer,
            "fictional-recipient-subject",
            d.c.e.c.clock[0],
            d.c.e.c.clock[0] + timedelta(hours=1),
        )
        plans[org] = ReviewedInvitationRedemption(
            enrollment, UUID(response.json()["id"]), d.c.providers[org].client_id
        )
        tokens[org], targets[org] = response.json()["token"], user_id
    private, jwk = signing_key()

    def service(plans_override=None):
        return ControlledInvitationRedemption(
            d.c.e.c.factory,
            plans=list((plans_override or plans).values()),
            trusted_issuers=d.c.e.allowed,
            clock=lambda: d.c.e.c.clock[0],
        )

    async def proof(org, *, email="recipient@example.com", subject="fictional-recipient-subject"):
        store = d.c.store()
        browser = secrets.token_urlsafe(32)
        started = await store.start(org, browser)
        claimed = await store.claim(org, started.state, browser)
        provider, now = d.c.providers[org], d.c.e.c.clock[0]
        verifier = OIDCIDTokenVerifier(
            issuer=provider.issuer,
            client_id=provider.client_id,
            jwks={"keys": [jwk]},
            keys_fetched_at=now,
            keys_expires_at=now + timedelta(minutes=30),
            nonce_consumer=store.nonce_consumer(org, claimed.exchange_receipt),
            clock=lambda: d.c.e.c.clock[0],
        )
        token = sign(
            private,
            jwk,
            {
                "iss": provider.issuer,
                "aud": provider.client_id,
                "sub": subject,
                "iat": int(now.timestamp()),
                "auth_time": int(now.timestamp()),
                "exp": int((now + timedelta(seconds=120)).timestamp()),
                "nonce": started.nonce,
                "email": email,
                "email_verified": True,
            },
        )
        return await verifier.verify_recipient(
            token, attempt_id=started.state, browser_binding=browser
        )

    return SimpleNamespace(
        d=d, plans=plans, tokens=tokens, targets=targets, service=service, proof=proof
    )


async def counts(c, org):
    async with c.d.c.e.c.factory() as session:
        members = await session.scalar(
            sa.select(sa.func.count())
            .select_from(Member)
            .where(Member.organization_id == org, Member.user_id == c.targets[org])
        )
        links = await session.scalar(
            sa.select(sa.func.count())
            .select_from(identities)
            .where(identities.c.organization_id == org, identities.c.user_id == c.targets[org])
        )
        invite = await session.get(Invite, c.plans[org].invitation_id)
        receipts = await session.scalar(
            sa.select(sa.func.count())
            .select_from(AuditLog)
            .where(AuditLog.organization_id == org, AuditLog.action == ACTION)
        )
        return members, links, invite.status, receipts


async def test_two_reviewed_recipients_atomically_gain_owned_membership_identity_and_session(
    redemption_case,
):
    c, result_ids = redemption_case, []
    for org in c.d.c.orgs:
        proof = await c.proof(org)
        result = await c.service().redeem(
            c.d.c.e.c.actor, c.plans[org].enrollment.review_id, proof, c.tokens[org]
        )
        assert (
            result.membership.user_id == c.targets[org] and result.membership.organization_id == org
        )
        assert result.membership.role == ("agent" if org == c.d.c.orgs[0] else "auditor")
        issued = await c.d.member_sessions.issue(org, proof.identity)
        verified = await c.d.member_sessions.verify(issued.token, organization_id=org)
        assert verified.membership.user_id == c.targets[org]
        response = await c.d.clients[org].get(
            PREFIX + "/session/me",
            headers={"Cookie": "__Host-dpd_member_" + org.hex + "=" + issued.token},
        )
        assert response.status_code == 200 and response.json()["user_id"] == str(c.targets[org])
        assert await counts(c, org) == (1, 1, "accepted", 1)
        result_ids.append(result.identity_id)
    assert len(set(result_ids)) == 2


@pytest.mark.parametrize(
    "mismatch", ["organization", "client", "subject", "email", "invitation", "review"]
)
async def test_mismatched_recipient_or_review_cannot_create_partial_access(
    redemption_case, mismatch
):
    c = redemption_case
    org, other = c.d.c.orgs
    proof = await c.proof(
        other if mismatch == "organization" else org,
        email="wrong@example.com" if mismatch == "email" else "recipient@example.com",
        subject="wrong-subject" if mismatch == "subject" else "fictional-recipient-subject",
    )
    if mismatch == "client":
        proof = replace(proof, client_id="unapproved-client")
    plans = (
        {**c.plans, org: replace(c.plans[org], invitation_id=uuid4())}
        if mismatch == "review"
        else c.plans
    )
    with pytest.raises(AuthorizationError):
        await c.service(plans).redeem(
            c.d.c.e.c.actor,
            c.plans[org].enrollment.review_id,
            proof,
            c.tokens[other] if mismatch == "invitation" else c.tokens[org],
        )
    assert await counts(c, org) == (0, 0, "pending", 0)


@pytest.mark.parametrize("role", ["owner", "manager"])
async def test_privileged_recipient_roles_are_not_activated_by_email_proof(redemption_case, role):
    c, org = redemption_case, redemption_case.d.c.orgs[0]
    async with c.d.c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Invite).where(Invite.id == c.plans[org].invitation_id).values(role=role)
        )
    with pytest.raises(AuthorizationError):
        await c.service().redeem(
            c.d.c.e.c.actor, c.plans[org].enrollment.review_id, await c.proof(org), c.tokens[org]
        )
    assert await counts(c, org) == (0, 0, "pending", 0)


async def test_concurrent_acceptance_has_one_member_mapping_and_receipt(redemption_case):
    c, org = redemption_case, redemption_case.d.c.orgs[0]
    one, two = await c.proof(org), await c.proof(org)
    results = await asyncio.gather(
        *(
            c.service().redeem(
                c.d.c.e.c.actor, c.plans[org].enrollment.review_id, proof, c.tokens[org]
            )
            for proof in (one, two)
        ),
        return_exceptions=True,
    )
    assert sum(not isinstance(result, Exception) for result in results) == 1
    assert any(isinstance(result, ConflictError) for result in results)
    assert await counts(c, org) == (1, 1, "accepted", 1)


@pytest.mark.parametrize("failure", ["audit", "expiry", "identity_conflict"])
async def test_mid_composition_failure_rolls_back_invitation_member_identity_and_receipts(
    redemption_case, failure
):
    c, org = redemption_case, redemption_case.d.c.orgs[0]
    proof, service = await c.proof(org), c.service()
    if failure == "identity_conflict":
        async with c.d.c.e.c.factory() as session, session.begin():
            await session.execute(
                sa.insert(identities).values(
                    id=uuid4(),
                    organization_id=org,
                    user_id=c.targets[org],
                    issuer=c.plans[org].enrollment.issuer,
                    subject="existing-unreviewed-subject",
                )
            )
        with pytest.raises(ConflictError):
            await service.redeem(
                c.d.c.e.c.actor, c.plans[org].enrollment.review_id, proof, c.tokens[org]
            )
        assert await counts(c, org) == (0, 1, "pending", 0)
        return
    audit = service._audit

    def interrupted(*args):
        audit(*args)
        if failure == "audit":
            raise RuntimeError("synthetic audit failure")
        c.d.c.e.c.clock[0] += timedelta(seconds=120)

    with (
        patch.object(service, "_audit", side_effect=interrupted),
        pytest.raises(RuntimeError if failure == "audit" else AuthorizationError),
    ):
        await service.redeem(
            c.d.c.e.c.actor, c.plans[org].enrollment.review_id, proof, c.tokens[org]
        )
    assert await counts(c, org) == (0, 0, "pending", 0)


@pytest.mark.parametrize("account", ["recipient", "operator", "inviter"])
async def test_current_account_approval_remains_required(redemption_case, account):
    c, org = redemption_case, redemption_case.d.c.orgs[0]
    user = (
        c.targets[org]
        if account == "recipient"
        else c.d.c.e.c.operator
        if account == "operator"
        else c.d.c.e.reviews[0].user_id
    )
    async with c.d.c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(approval_users)
            .where(approval_users.c.id == user)
            .values(
                approval_status="rejected",
                approval_decided_by=c.d.c.e.c.operator,
                approval_decided_at=c.d.c.e.c.clock[0],
            )
        )
    with pytest.raises(AuthorizationError):
        await c.service().redeem(
            c.d.c.e.c.actor, c.plans[org].enrollment.review_id, await c.proof(org), c.tokens[org]
        )
    assert await counts(c, org) == (0, 0, "pending", 0)

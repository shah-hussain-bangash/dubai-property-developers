"""Local-key signed-token integration; not Google/Keycloak or browser acceptance."""

import os
import secrets
from datetime import timedelta

import pytest
import sqlalchemy as sa

from core.exceptions.errors import AuthenticationError
from core.security.oidc_verification import OIDCIDTokenVerifier
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.account_registration import identities
from database.repositories.membership_sessions import MembershipSessions
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_organization_setup import setup_case as setup_case
from tests.oidc_test_support import MemoryNonceConsumer, sign, signing_key

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture(scope="module")
def local_keys():
    return signing_key()


def verifier_case(e, local_keys):
    private, jwk = local_keys
    issuer, client = e.reviews[0].issuer, "fictional-portfolio-client"
    consumer = MemoryNonceConsumer(e.c.clock)
    verifier = OIDCIDTokenVerifier(
        issuer=issuer,
        client_id=client,
        jwks={"keys": [jwk]},
        keys_fetched_at=e.c.clock[0] - timedelta(seconds=1),
        keys_expires_at=e.c.clock[0] + timedelta(minutes=10),
        nonce_consumer=consumer,
        clock=lambda: e.c.clock[0],
    )
    nonce = secrets.token_urlsafe(32)
    attempt, binding = consumer.add(issuer, client, nonce)
    stamp = int(e.c.clock[0].timestamp())
    claims = {
        "iss": issuer,
        "aud": client,
        "sub": e.reviews[0].subject,
        "iat": stamp,
        "exp": stamp + 120,
        "auth_time": stamp,
        "nonce": nonce,
    }
    return verifier, sign(private, jwk, claims), attempt, binding


async def test_signed_local_tokens_enroll_two_agents_and_mint_distinct_sessions(
    enrollment_case, local_keys
):
    e = enrollment_case
    # Fixture role seed only: the Google-shaped token does not establish MFA,
    # so this signed flow must never claim privileged owner login acceptance.
    async with e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member)
            .where(Member.user_id.in_([r.user_id for r in e.reviews]))
            .values(role="agent")
        )
    enrollment = e.store(*e.reviews)
    boundary = MembershipSessions(
        e.c.factory, trusted_issuers=e.allowed, clock=lambda: e.c.clock[0]
    )
    checked = []
    for review in e.reviews:
        verifier, token, attempt, binding = verifier_case(e, local_keys)
        proof = await verifier.verify(token, attempt_id=attempt, browser_binding=binding)
        assert proof.mfa_verified_at is None
        enrolled = await enrollment.enroll(e.c.actor, review.review_id, proof)
        issued = await boundary.issue(review.organization_id, proof)
        current = await boundary.verify(issued.token)
        assert current.membership.user_id == enrolled.user_id == review.user_id
        assert current.membership.organization_id == review.organization_id
        assert current.membership.role == "agent"
        checked.append(current)
        with pytest.raises(AuthenticationError):
            await verifier.verify(token, attempt_id=attempt, browser_binding=binding)
    assert checked[0].membership.user_id != checked[1].membership.user_id


async def test_invalid_signature_cannot_reach_enrollment_or_create_a_link(
    enrollment_case, local_keys
):
    e = enrollment_case
    verifier, token, attempt, binding = verifier_case(e, local_keys)
    prefix, signature = token.rsplit(".", 1)
    token = prefix + "." + ("A" if signature[0] != "A" else "B") + signature[1:]
    with pytest.raises(AuthenticationError):
        proof = await verifier.verify(token, attempt_id=attempt, browser_binding=binding)
        await e.store(e.reviews[0]).enroll(e.c.actor, e.reviews[0].review_id, proof)
    async with e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(identities.c.id).where(
                    identities.c.organization_id.in_([r.organization_id for r in e.reviews])
                )
            )
            is None
        )

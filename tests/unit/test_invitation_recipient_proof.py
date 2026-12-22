"""Signed synthetic recipient claims, reviewed plan contracts and no provider calls."""

from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.errors import AuthenticationError, AuthorizationError
from core.security.identity_enrollment import ReviewedIdentityEnrollment
from core.security.invitation_redemption import ReviewedInvitationRedemption
from core.security.membership_sessions import (
    VerifiedInvitationIdentity,
    VerifiedOrganizationIdentity,
)
from core.security.oidc_verification import OIDCIDTokenVerifier
from database.repositories.invitation_redemption import ControlledInvitationRedemption
from tests.oidc_test_support import sign
from tests.unit.test_oidc_verification import h as h
from tests.unit.test_oidc_verification import keys as keys


@pytest.fixture(autouse=True)
def scoped_attempt(h):
    h.organization_id = uuid4()
    for key, context in h.consumer.items.items():
        h.consumer.items[key] = replace(context, organization_id=h.organization_id)


async def recipient(h, **changes):
    claims = {**h.claims, "email": "Fictional@EXAMPLE.com", "email_verified": True, **changes}
    return await OIDCIDTokenVerifier(**h.config).verify_recipient(
        sign(h.private, h.jwk, claims), attempt_id=h.attempt, browser_binding=h.binding
    )


async def test_recipient_email_is_from_verified_signature_and_one_use_browser_state(h):
    proof = await recipient(h)
    assert proof.email == "Fictional@example.com" and proof.identity.subject == "fictional-subject"
    assert proof.expires_at == h.clock[0] + timedelta(seconds=120)
    assert proof.email not in repr(proof) and proof.identity.subject not in repr(proof)
    with pytest.raises(AuthenticationError):
        await recipient(h)


@pytest.mark.parametrize("verified", [False, "true", 1, None, [], {}])
async def test_unverified_or_nonboolean_email_flag_is_not_recipient_proof(h, verified):
    with pytest.raises(AuthenticationError):
        await recipient(h, email_verified=verified)
    assert h.consumer.calls == 0


@pytest.mark.parametrize(
    "email", [None, "", "not-an-email", "a" * 255, 123, {"email": "fictional@example.com"}]
)
async def test_missing_malformed_or_unbounded_email_is_not_proof(h, email):
    with pytest.raises(AuthenticationError):
        await recipient(h, email=email)
    assert h.consumer.calls == 0


async def test_normal_identity_verification_does_not_require_or_promote_email_claim(h):
    proof = await OIDCIDTokenVerifier(**h.config).verify(
        sign(
            h.private,
            h.jwk,
            {**h.claims, "email": "untrusted@example.com", "email_verified": False},
        ),
        attempt_id=h.attempt,
        browser_binding=h.binding,
    )
    assert isinstance(proof, VerifiedOrganizationIdentity) and not hasattr(proof, "email")


@pytest.mark.parametrize("change", ["issuer", "audience", "signature", "binding"])
async def test_recipient_claims_never_bypass_signature_provider_or_browser_context(h, change):
    claims = {**h.claims, "email": "fictional@example.com", "email_verified": True}
    if change == "issuer":
        claims["iss"] = "https://evil.example.com"
    if change == "audience":
        claims["aud"] = "other-client"
    token = sign(h.private, h.jwk, claims)
    if change == "signature":
        token = token[:-10] + "A" * 10
    with pytest.raises(AuthenticationError):
        await OIDCIDTokenVerifier(**h.config).verify_recipient(
            token,
            attempt_id=h.attempt,
            browser_binding="A" * 43 if change == "binding" else h.binding,
        )


async def test_key_snapshot_deadline_caps_recipient_proof(h):
    config = {**h.config, "keys_expires_at": h.clock[0] + timedelta(seconds=30)}
    proof = await OIDCIDTokenVerifier(**config).verify_recipient(
        sign(
            h.private, h.jwk, {**h.claims, "email": "fictional@example.com", "email_verified": True}
        ),
        attempt_id=h.attempt,
        browser_binding=h.binding,
    )
    assert proof.expires_at == h.clock[0] + timedelta(seconds=30)


@pytest.mark.parametrize("seconds", [0, -1, 301])
def test_recipient_value_requires_bounded_freshness(h, seconds):
    identity = VerifiedOrganizationIdentity(h.claims["iss"], h.claims["sub"], h.clock[0])
    with pytest.raises(ValueError):
        VerifiedInvitationIdentity(
            h.organization_id,
            h.claims["aud"],
            identity,
            "fictional@example.com",
            h.clock[0] + timedelta(seconds=seconds),
        )


def test_redemption_review_pins_invitation_initial_account_and_subject(h):
    plan = ReviewedIdentityEnrollment(
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        1,
        "https://accounts.google.com",
        "fictional-reviewed-subject",
        h.clock[0],
        h.clock[0] + timedelta(hours=1),
    )
    review = ReviewedInvitationRedemption(plan, uuid4(), h.claims["aud"])
    assert review.fingerprint() != replace(review, invitation_id=uuid4()).fingerprint()
    with pytest.raises(ValueError):
        ReviewedInvitationRedemption(replace(plan, membership_version=2), uuid4(), h.claims["aud"])


async def test_recipient_proof_requires_consumed_server_organization_context(h):
    for key, context in h.consumer.items.items():
        h.consumer.items[key] = replace(context, organization_id=None)
    with pytest.raises(AuthenticationError):
        await recipient(h)


async def test_inviter_approval_query_has_real_tenant_columns_and_scoped_parameters():
    session = MagicMock(spec=AsyncSession)
    org, user = uuid4(), uuid4()
    session.scalar = AsyncMock(return_value=user)
    await ControlledInvitationRedemption._require_inviter(session, org, user)
    query = session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert set(query.params.values()) == {org, user, "approved"}
    assert "users.organization_id" in str(query) and "FOR UPDATE" in str(query)
    session.scalar.return_value = None
    with pytest.raises(AuthorizationError):
        await ControlledInvitationRedemption._require_inviter(session, org, user)

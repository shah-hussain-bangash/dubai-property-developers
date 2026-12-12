"""Durable synthetic OIDC attempt tests; no callback HTTP or provider code exchange."""

import asyncio
import os
import secrets
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Update

from core.config.settings import Settings
from core.exceptions.errors import AuthenticationError
from core.security.oidc_attempts import OIDCProviderConfig, PKCECipher, pkce_challenge
from core.security.oidc_verification import OIDCIDTokenVerifier, nonce_digest
from database.models.identity import Organization
from database.models.organization_membership import OrganizationMembership as Member
from database.repositories.membership_sessions import MembershipSessions
from database.repositories.oidc_attempts import PostgreSQLOIDCAttempts, attempts
from database.sessions.engine import create_engine, create_session_factory
from tests.integration.test_identity_enrollment import enrollment_case as enrollment_case
from tests.integration.test_organization_setup import setup_case as setup_case
from tests.oidc_test_support import sign, signing_key

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


@pytest.fixture
async def attempt_case(enrollment_case):
    e = enrollment_case
    orgs = [r.organization_id for r in e.reviews]
    providers = {
        org: OIDCProviderConfig(
            uuid4(),
            e.reviews[0].issuer,
            "fictional-client",
            "https://portal.example.com/" + org.hex + "/callback",
        )
        for org in orgs
    }
    key = os.urandom(32)
    cipher = PKCECipher({"fixture-key": key}, "fixture-key")

    def store(**overrides):
        return PostgreSQLOIDCAttempts(
            overrides.pop("factory", e.c.factory),
            providers=overrides.pop("providers", providers),
            cipher=overrides.pop("cipher", cipher),
            clock=lambda: e.c.clock[0],
            **overrides,
        )

    try:
        yield SimpleNamespace(
            e=e,
            orgs=orgs,
            providers=providers,
            cipher=cipher,
            key=key,
            store=store,
            browser=secrets.token_urlsafe(32),
        )
    finally:
        async with e.c.factory() as session, session.begin():
            await session.execute(
                sa.delete(attempts).where(attempts.c.organization_id.in_(e.c.orgs))
            )


async def consumer_call(case, consumer, started, **overrides):
    return await consumer.consume(
        issuer=overrides.get("issuer", started.provider.issuer),
        client_id=overrides.get("client_id", started.provider.client_id),
        attempt_id=started.state,
        browser_binding=overrides.get("browser_binding", case.browser),
    )


async def test_raw_state_browser_nonce_and_pkce_are_not_stored(attempt_case):
    c, org = attempt_case, attempt_case.orgs[0]
    store = c.store()
    started = await store.start(org, c.browser)
    assert started.code_challenge_method == "S256"
    async with c.e.c.factory() as session:
        row = (
            (await session.execute(sa.select(attempts).where(attempts.c.organization_id == org)))
            .mappings()
            .one()
        )
        assert row["state_hash"] == nonce_digest(started.state)
        assert row["browser_hash"] == nonce_digest(c.browser)
        assert row["nonce_hash"] == nonce_digest(started.nonce)
        assert row["status"] == "pending" and len(row["pkce_ciphertext"]) == 75
        for raw in (started.state, started.nonce, c.browser):
            assert raw not in str(dict(row))
    claimed = await store.claim(org, started.state, c.browser)
    assert pkce_challenge(claimed.code_verifier) == started.code_challenge
    assert claimed.code_verifier not in repr(claimed) and claimed.exchange_receipt not in repr(
        claimed
    )
    async with c.e.c.factory() as session:
        row = (
            (await session.execute(sa.select(attempts).where(attempts.c.organization_id == org)))
            .mappings()
            .one()
        )
        assert row["pkce_ciphertext"] is None and row["pkce_key_id"] is None
        assert row["receipt_hash"] == nonce_digest(claimed.exchange_receipt)
        assert claimed.code_verifier not in str(dict(row)) and claimed.exchange_receipt not in str(
            dict(row)
        )


async def test_new_engine_and_rotated_keyring_can_recover_pending_attempt(attempt_case):
    c, org = attempt_case, attempt_case.orgs[0]
    started = await c.store().start(org, c.browser)
    engine = create_engine(Settings())
    try:
        other = c.store(
            factory=create_session_factory(engine),
            cipher=PKCECipher({"fixture-key": c.key, "next-key": os.urandom(32)}, "next-key"),
        )
        claimed = await other.claim(org, started.state, c.browser)
        assert pkce_challenge(claimed.code_verifier) == started.code_challenge
        context = await consumer_call(
            c, other.nonce_consumer(org, claimed.exchange_receipt), started
        )
        assert context.nonce_hash == nonce_digest(started.nonce)
    finally:
        await engine.dispose()


async def test_competing_claims_and_consumers_each_have_one_winner(attempt_case):
    c, org = attempt_case, attempt_case.orgs[0]
    one, two = c.store(), c.store()
    started = await one.start(org, c.browser)
    claims = await asyncio.gather(
        one.claim(org, started.state, c.browser), two.claim(org, started.state, c.browser)
    )
    assert sum(r is not None for r in claims) == 1
    claimed = next(r for r in claims if r is not None)
    contexts = await asyncio.gather(
        consumer_call(c, one.nonce_consumer(org, claimed.exchange_receipt), started),
        consumer_call(c, two.nonce_consumer(org, claimed.exchange_receipt), started),
    )
    assert sum(r is not None for r in contexts) == 1
    assert await one.claim(org, started.state, c.browser) is None


@pytest.mark.parametrize("kind", ["browser", "organization", "state"])
async def test_wrong_claim_context_does_not_burn_the_correct_attempt(attempt_case, kind):
    c, org = attempt_case, attempt_case.orgs[0]
    store = c.store()
    started = await store.start(org, c.browser)
    assert (
        await store.claim(
            c.orgs[1] if kind == "organization" else org,
            secrets.token_urlsafe(32) if kind == "state" else started.state,
            secrets.token_urlsafe(32) if kind == "browser" else c.browser,
        )
        is None
    )
    assert await store.claim(org, started.state, c.browser) is not None


@pytest.mark.parametrize("kind", ["receipt", "issuer", "client", "browser", "organization"])
async def test_receipt_consumer_is_bound_to_all_exchange_context(attempt_case, kind):
    c, org = attempt_case, attempt_case.orgs[0]
    store = c.store()
    started = await store.start(org, c.browser)
    claimed = await store.claim(org, started.state, c.browser)
    wrong = store.nonce_consumer(
        c.orgs[1] if kind == "organization" else org,
        secrets.token_urlsafe(32) if kind == "receipt" else claimed.exchange_receipt,
    )
    overrides = (
        {"issuer": "https://other.example.com"}
        if kind == "issuer"
        else {"client_id": "other-client"}
        if kind == "client"
        else {"browser_binding": secrets.token_urlsafe(32)}
        if kind == "browser"
        else {}
    )
    assert await consumer_call(c, wrong, started, **overrides) is None
    assert (
        await consumer_call(c, store.nonce_consumer(org, claimed.exchange_receipt), started)
        is not None
    )


async def test_pending_nonce_cannot_be_consumed_without_claim_receipt(attempt_case):
    c, org = attempt_case, attempt_case.orgs[0]
    store = c.store()
    started = await store.start(org, c.browser)
    assert (
        await consumer_call(c, store.nonce_consumer(org, secrets.token_urlsafe(32)), started)
        is None
    )
    assert await store.claim(org, started.state, c.browser) is not None


async def test_failed_or_lost_exchange_does_not_release_pkce_again(attempt_case):
    c, org = attempt_case, attempt_case.orgs[0]
    store = c.store()
    started = await store.start(org, c.browser)
    claimed = await store.claim(org, started.state, c.browser)
    assert (
        await c.store().claim(org, started.state, c.browser) is None
    )  # Simulated lost response/restart.
    assert await store.fail(org, started.state, c.browser, claimed.exchange_receipt)
    assert not await store.fail(org, started.state, c.browser, claimed.exchange_receipt)
    assert (
        await consumer_call(c, store.nonce_consumer(org, claimed.exchange_receipt), started) is None
    )


@pytest.mark.parametrize("kind", ["expired_claim", "expired_consume", "suspended", "config_epoch"])
async def test_expiry_current_organization_and_provider_epoch_are_enforced(attempt_case, kind):
    c, org = attempt_case, attempt_case.orgs[0]
    store = c.store()
    started = await store.start(org, c.browser)
    claimed = None if kind == "expired_claim" else await store.claim(org, started.state, c.browser)
    if kind.startswith("expired"):
        c.e.c.clock[0] = started.expires_at
    elif kind == "suspended":
        async with c.e.c.factory() as session, session.begin():
            await session.execute(
                sa.update(Organization).where(Organization.id == org).values(is_active=False)
            )
    else:
        store = c.store(
            providers={**c.providers, org: replace(c.providers[org], configuration_id=uuid4())}
        )
    if claimed is None:
        assert await store.claim(org, started.state, c.browser) is None
    else:
        assert (
            await consumer_call(c, store.nonce_consumer(org, claimed.exchange_receipt), started)
            is None
        )


async def test_browser_cap_and_targeted_bounded_cleanup(attempt_case):
    c, org = attempt_case, attempt_case.orgs[0]
    store = c.store(max_active_per_browser=2)
    for tenant in c.orgs:
        await store.start(tenant, c.browser)
        await store.start(tenant, c.browser)
    with pytest.raises(AuthenticationError, match="limit"):
        await store.start(org, c.browser)
    c.e.c.clock[0] += timedelta(minutes=5)
    assert await store.prune_expired(org, limit=1) == 1
    async with c.e.c.factory() as session:
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(attempts)
                .where(attempts.c.organization_id == org)
            )
            == 1
        )
        assert (
            await session.scalar(
                sa.select(sa.func.count())
                .select_from(attempts)
                .where(attempts.c.organization_id == c.orgs[1])
            )
            == 2
        )
    assert await store.start(org, c.browser) is not None


async def test_ciphertext_swap_between_attempts_is_rejected(attempt_case):
    c, org = attempt_case, attempt_case.orgs[0]
    store = c.store()
    first, second = await store.start(org, c.browser), await store.start(org, c.browser)
    async with c.e.c.factory() as session, session.begin():
        cipher = await session.scalar(
            sa.select(attempts.c.pkce_ciphertext).where(
                attempts.c.state_hash == nonce_digest(first.state)
            )
        )
        await session.execute(
            sa.update(attempts)
            .where(attempts.c.state_hash == nonce_digest(second.state))
            .values(pkce_ciphertext=cipher)
        )
    with pytest.raises(AuthenticationError):
        await store.claim(org, second.state, c.browser)
    assert await store.claim(org, first.state, c.browser) is not None


@pytest.mark.parametrize("operation", ["claim", "consume"])
async def test_expiry_during_security_transition_rolls_back(attempt_case, operation):
    c, org = attempt_case, attempt_case.orgs[0]
    store = c.store()
    started = await store.start(org, c.browser)
    claimed = await store.claim(org, started.state, c.browser) if operation == "consume" else None
    original = AsyncSession.execute

    async def delayed(session, statement, *args, **kwargs):
        result = await original(session, statement, *args, **kwargs)
        if isinstance(statement, Update) and statement.table.name == "oidc_login_attempts":
            c.e.c.clock[0] = started.expires_at
        return result

    with patch.object(AsyncSession, "execute", delayed), pytest.raises(AuthenticationError):
        if claimed is None:
            await store.claim(org, started.state, c.browser)
        else:
            await consumer_call(c, store.nonce_consumer(org, claimed.exchange_receipt), started)
    async with c.e.c.factory() as session:
        row = (
            (
                await session.execute(
                    sa.select(attempts).where(attempts.c.state_hash == nonce_digest(started.state))
                )
            )
            .mappings()
            .one()
        )
        assert row["status"] == ("pending" if operation == "claim" else "exchanging")


@pytest.fixture(scope="module")
def local_signing_keys():
    return signing_key()


@pytest.mark.parametrize(
    "kind",
    ["missing_cipher", "wrong_cipher_size", "missing_claim", "late_consumption", "long_lifetime"],
)
async def test_database_lifecycle_constraints_fail_closed(attempt_case, kind):
    c, org = attempt_case, attempt_case.orgs[0]
    started = await c.store().start(org, c.browser)
    async with c.e.c.factory() as session:
        row = dict(
            (
                await session.execute(
                    sa.select(attempts).where(attempts.c.state_hash == nonce_digest(started.state))
                )
            )
            .mappings()
            .one()
        )
    row.update(id=uuid4(), state_hash=nonce_digest(secrets.token_urlsafe(32)))
    if kind == "missing_cipher":
        row["pkce_ciphertext"] = None
    elif kind == "wrong_cipher_size":
        row["pkce_ciphertext"] = b"invalid-size"
    elif kind == "missing_claim":
        row.update(
            status="exchanging", pkce_ciphertext=None, pkce_key_id=None, receipt_hash="a" * 64
        )
    elif kind == "late_consumption":
        row.update(
            status="consumed",
            pkce_ciphertext=None,
            pkce_key_id=None,
            receipt_hash="a" * 64,
            claimed_at=row["created_at"],
            finished_at=row["expires_at"],
        )
    else:
        row["expires_at"] = row["created_at"] + timedelta(minutes=6)
    with pytest.raises(sa.exc.IntegrityError):
        async with c.e.c.factory() as session, session.begin():
            await session.execute(sa.insert(attempts).values(**row))


async def test_durable_attempts_feed_signed_verification_enrollment_and_two_agent_sessions(
    attempt_case, local_signing_keys
):
    c = attempt_case
    private, jwk = local_signing_keys
    async with c.e.c.factory() as session, session.begin():
        await session.execute(
            sa.update(Member)
            .where(Member.user_id.in_([r.user_id for r in c.e.reviews]))
            .values(role="agent")
        )
    enrollment = c.e.store(*c.e.reviews)
    boundary = MembershipSessions(
        c.e.c.factory, trusted_issuers=c.e.allowed, clock=lambda: c.e.c.clock[0]
    )
    verified_users = []
    for review in c.e.reviews:
        store = c.store()
        started = await store.start(review.organization_id, c.browser)
        claimed = await c.store().claim(review.organization_id, started.state, c.browser)
        assert pkce_challenge(claimed.code_verifier) == started.code_challenge
        verifier = OIDCIDTokenVerifier(
            issuer=started.provider.issuer,
            client_id=started.provider.client_id,
            jwks={"keys": [jwk]},
            keys_fetched_at=c.e.c.clock[0] - timedelta(seconds=1),
            keys_expires_at=c.e.c.clock[0] + timedelta(minutes=10),
            nonce_consumer=store.nonce_consumer(review.organization_id, claimed.exchange_receipt),
            clock=lambda: c.e.c.clock[0],
        )
        stamp = int(c.e.c.clock[0].timestamp())
        token = sign(
            private,
            jwk,
            {
                "iss": review.issuer,
                "aud": started.provider.client_id,
                "sub": review.subject,
                "iat": stamp,
                "exp": stamp + 120,
                "auth_time": stamp,
                "nonce": started.nonce,
            },
        )
        proof = await verifier.verify(token, attempt_id=started.state, browser_binding=c.browser)
        enrolled = await enrollment.enroll(c.e.c.actor, review.review_id, proof)
        member = await boundary.verify((await boundary.issue(review.organization_id, proof)).token)
        assert member.membership.user_id == enrolled.user_id == review.user_id
        assert (
            member.membership.organization_id == review.organization_id
            and member.membership.role == "agent"
        )
        verified_users.append(member.membership.user_id)
        with pytest.raises(AuthenticationError):
            await verifier.verify(token, attempt_id=started.state, browser_binding=c.browser)
    assert len(set(verified_users)) == 2

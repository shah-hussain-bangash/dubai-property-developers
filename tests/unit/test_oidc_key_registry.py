"""Generated RSA keys, explicit mock HTTP and simulated clocks; no real provider."""

import asyncio
import secrets
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from core.exceptions.errors import AuthenticationError
from core.security.oidc_attempts import OIDCProviderConfig
from core.security.oidc_key_registry import MockOIDCKeyRegistry, MockOIDCKeySource
from tests.oidc_test_support import MemoryNonceConsumer, sign, signing_key


@pytest.fixture
def key_case():
    c = SimpleNamespace(
        clock=[datetime.now(UTC).replace(microsecond=0)],
        ticks=[100.0],
        orgs=[uuid4(), uuid4()],
        calls=[],
        failure=None,
    )
    c.signers = dict(
        zip(c.orgs, [signing_key("fictional-key-a"), signing_key("fictional-key-b")], strict=True)
    )
    c.providers = {
        org: OIDCProviderConfig(
            uuid4(),
            "https://accounts.google.com",
            "synthetic-" + org.hex,
            "https://" + org.hex + ".example.com/callback",
        )
        for org in c.orgs
    }
    c.sources = {
        org: MockOIDCKeySource(
            c.providers[org], "https://keys.example.com/" + org.hex, lifetime_seconds=60
        )
        for org in c.orgs
    }
    c.bodies = {org: {"keys": [c.signers[org][1]]} for org in c.orgs}

    def transport(request):
        c.calls.append(request)
        org = next(org for org in c.orgs if str(request.url) == c.sources[org].jwks_endpoint)
        assert request.method == "GET" and not request.content
        assert request.headers["accept"] == "application/json"
        assert "authorization" not in request.headers and "cookie" not in request.headers
        if c.failure:
            return c.failure(request)
        return httpx.Response(200, json=c.bodies[org])

    c.transport = httpx.MockTransport(transport)
    c.registry = MockOIDCKeyRegistry(
        c.sources, transport=c.transport, clock=lambda: c.clock[0], elapsed=lambda: c.ticks[0]
    )
    c.factory = c.registry.bind(c.providers)
    return c


def token_case(c, org, *, signer=None):
    consumer = MemoryNonceConsumer(c.clock)
    nonce = secrets.token_urlsafe(32)
    state, binding = consumer.add(c.providers[org].issuer, c.providers[org].client_id, nonce)
    private, jwk = signer or c.signers[org]
    claims = {
        "iss": c.providers[org].issuer,
        "aud": c.providers[org].client_id,
        "sub": "fictional-subject",
        "iat": int(c.clock[0].timestamp()),
        "exp": int((c.clock[0] + timedelta(minutes=5)).timestamp()),
        "auth_time": int(c.clock[0].timestamp()),
        "nonce": nonce,
    }
    return SimpleNamespace(
        consumer=consumer, token=sign(private, jwk, claims), state=state, binding=binding
    )


async def verify(c, org, t, *, verifier=None):
    return await (verifier or c.factory(org, t.consumer)).verify(
        t.token, attempt_id=t.state, browser_binding=t.binding
    )


async def refresh(c, org):
    return await c.registry.refresh(org, expected_generation=c.registry.status(org).generation)


async def test_initially_unavailable_then_exact_scoped_key_can_verify(key_case):
    c, org = key_case, key_case.orgs[0]
    assert not c.registry.status(org).available
    with pytest.raises(AuthenticationError):
        c.factory(org, MemoryNonceConsumer(c.clock))
    status = await refresh(c, org)
    assert status.generation == 1 and status.available
    assert status.expires_at == c.clock[0] + timedelta(seconds=60) and len(status.fingerprint) == 64
    proof = await verify(c, org, token_case(c, org))
    assert proof.subject == "fictional-subject" and proof.mfa_verified_at is None
    assert not c.registry.status(c.orgs[1]).available and len(c.calls) == 1


async def test_key_rotation_overlap_then_removal_and_no_token_triggered_refresh(key_case):
    c, org = key_case, key_case.orgs[0]
    await refresh(c, org)
    old = c.signers[org]
    new = signing_key("fictional-key-rotated")
    t = token_case(c, org, signer=new)
    with pytest.raises(AuthenticationError):
        await verify(c, org, t)
    assert len(c.calls) == 1 and t.consumer.calls == 0
    c.bodies[org] = {"keys": [old[1], new[1]]}
    await refresh(c, org)
    assert (await verify(c, org, t)).subject == "fictional-subject"
    assert (await verify(c, org, token_case(c, org, signer=old))).subject == "fictional-subject"
    old_verifier_token = token_case(c, org, signer=old)
    old_verifier = c.factory(org, old_verifier_token.consumer)
    c.bodies[org] = {"keys": [new[1]]}
    await refresh(c, org)
    for verifier in (None, old_verifier):
        with pytest.raises(AuthenticationError):
            await verify(c, org, old_verifier_token, verifier=verifier)
    assert old_verifier_token.consumer.calls == 0 and len(c.calls) == 3


async def test_two_organizations_do_not_borrow_signing_keys(key_case):
    c = key_case
    for org in c.orgs:
        await refresh(c, org)
    one, two = c.orgs
    invalid = token_case(c, two, signer=c.signers[one])
    with pytest.raises(AuthenticationError):
        await verify(c, two, invalid)
    assert invalid.consumer.calls == 0
    c.registry.invalidate(one)
    assert not c.registry.status(one).available and c.registry.status(two).available
    assert (await verify(c, two, token_case(c, two))).subject == "fictional-subject"


async def test_expired_snapshot_and_clock_rollback_refuse_verification(key_case):
    c, org = key_case, key_case.orgs[0]
    await refresh(c, org)
    t = token_case(c, org)
    verifier = c.factory(org, t.consumer)
    c.clock[0] += timedelta(seconds=60)
    assert not c.registry.status(org).available
    with pytest.raises(AuthenticationError):
        await verify(c, org, t, verifier=verifier)
    c.clock[0] -= timedelta(seconds=61)
    assert not c.registry.status(org).available
    with pytest.raises(AuthenticationError):
        c.factory(org, t.consumer)
    assert t.consumer.calls == 0 and len(c.calls) == 1


async def test_elapsed_lifetime_cannot_be_extended_by_wall_clock_rollback(key_case):
    c, org = key_case, key_case.orgs[0]
    await refresh(c, org)
    t = token_case(c, org)
    verifier = c.factory(org, t.consumer)
    c.ticks[0] += 60
    c.clock[0] += timedelta(seconds=10)
    assert not c.registry.status(org).available
    with pytest.raises(AuthenticationError):
        await verify(c, org, t, verifier=verifier)
    assert t.consumer.calls == 0


@pytest.mark.parametrize("expected", [-1, 0, True, "1", None])
async def test_stale_or_invalid_generation_never_fetches_or_evicts_valid_keys(key_case, expected):
    c, org = key_case, key_case.orgs[0]
    await refresh(c, org)
    with pytest.raises(AuthenticationError, match="refresh refused"):
        await c.registry.refresh(org, expected_generation=expected)
    assert c.registry.status(org).available and len(c.calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"keys": []},
        {"keys": "private-response"},
        {"keys": [{"kty": "RSA", "kid": "fictional", "d": "private-material"}]},
        {"keys": [{"kty": "RSA", "kid": "fictional", "x5u": "https://evil.example.com"}]},
    ],
)
async def test_untrusted_key_sets_fail_closed_without_retaining_old_keys(key_case, body):
    c, org = key_case, key_case.orgs[0]
    await refresh(c, org)
    c.bodies[org] = body
    with pytest.raises(AuthenticationError, match=r"^Mock provider key refresh failed$"):
        await refresh(c, org)
    assert not c.registry.status(org).available and c.registry.status(org).generation == 2
    assert len(c.calls) == 2


async def test_duplicate_ids_and_extra_top_level_material_are_refused(key_case):
    c, org = key_case, key_case.orgs[0]
    jwk = c.signers[org][1]
    for body in (
        {"keys": [jwk, jwk]},
        {"keys": [jwk], "private-response": "not-public-key-metadata"},
    ):
        c.bodies[org] = body
        with pytest.raises(AuthenticationError):
            await refresh(c, org)
        assert not c.registry.status(org).available


@pytest.mark.parametrize(
    "status,headers,body",
    [
        (302, {"location": "https://evil.example.com"}, b"private-response"),
        (503, {}, b"private-response"),
        (200, {"content-type": "text/html"}, b"private-response"),
        (200, {"content-type": "application/json", "content-length": "40000"}, b"{}"),
        (200, {"content-type": "application/json"}, b'{"keys":[],"keys":[]}'),
        (200, {"content-type": "application/json"}, b'{"keys":[],"other":NaN}'),
        (200, {"content-type": "application/json"}, b"[]"),
    ],
)
async def test_key_endpoint_failures_are_redacted_and_never_retried(
    key_case, status, headers, body
):
    c, org = key_case, key_case.orgs[0]
    c.failure = lambda request: httpx.Response(status, headers=headers, content=body)
    with pytest.raises(AuthenticationError, match=r"^Mock provider key refresh failed$"):
        await refresh(c, org)
    assert len(c.calls) == 1 and not c.registry.status(org).available


async def test_timeout_clears_prior_authority_and_requires_explicit_new_refresh(key_case):
    c, org = key_case, key_case.orgs[0]
    await refresh(c, org)

    def timeout(request):
        raise httpx.ReadTimeout("private provider details")

    c.failure = timeout
    with pytest.raises(AuthenticationError, match=r"^Mock provider key refresh failed$"):
        await refresh(c, org)
    assert len(c.calls) == 2 and not c.registry.status(org).available
    c.failure = None
    assert (await refresh(c, org)).available


async def test_refresh_cancellation_does_not_restore_old_keys_or_block_future_refresh(key_case):
    c, org = key_case, key_case.orgs[0]
    await refresh(c, org)
    entered = asyncio.Event()

    async def held(request):
        entered.set()
        await asyncio.Event().wait()
        return httpx.Response(200, json=c.bodies[org])

    c.registry._transport = httpx.MockTransport(held)
    task = asyncio.create_task(refresh(c, org))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not c.registry.status(org).available
    c.registry._transport = c.transport
    assert (await refresh(c, org)).available


async def test_concurrent_refresh_and_invalidation_cannot_install_late_response(key_case):
    c, org = key_case, key_case.orgs[0]
    entered, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def held(request):
        calls.append(request)
        entered.set()
        await release.wait()
        return httpx.Response(200, json=c.bodies[org])

    c.registry._transport = httpx.MockTransport(held)
    task = asyncio.create_task(refresh(c, org))
    await entered.wait()
    for generation in (0, c.registry.status(org).generation):
        with pytest.raises(AuthenticationError, match="refresh refused"):
            await c.registry.refresh(org, expected_generation=generation)
    c.registry.invalidate(org)
    release.set()
    with pytest.raises(AuthenticationError):
        await task
    assert not c.registry.status(org).available and len(calls) == 1


async def test_slow_response_cannot_extend_snapshot_lifetime(key_case):
    c, org = key_case, key_case.orgs[0]

    def delayed(request):
        c.clock[0] += timedelta(seconds=60)
        return httpx.Response(200, json=c.bodies[org])

    c.failure = delayed
    with pytest.raises(AuthenticationError):
        await refresh(c, org)
    assert not c.registry.status(org).available


async def test_invalidation_during_nonce_consume_burns_attempt_without_identity(key_case):
    c, org = key_case, key_case.orgs[0]
    await refresh(c, org)
    t = token_case(c, org)

    class Interrupted:
        async def consume(self, **kwargs):
            result = await t.consumer.consume(**kwargs)
            c.registry.invalidate(org)
            return result

    verifier = c.factory(org, Interrupted())
    with pytest.raises(AuthenticationError):
        await verify(c, org, t, verifier=verifier)
    assert t.consumer.calls == 1 and not t.consumer.items


async def test_registry_cannot_cross_event_loops(key_case):
    c, org = key_case, key_case.orgs[0]
    await refresh(c, org)

    def other_loop():
        return asyncio.run(refresh(c, org))

    with pytest.raises(ValueError, match="single event loop"):
        await asyncio.to_thread(other_loop)
    assert len(c.calls) == 1 and c.registry.status(org).available


def test_source_and_factory_contexts_are_exact_and_immutable(key_case):
    c, org = key_case, key_case.orgs[0]
    with pytest.raises(ValueError, match="match exactly"):
        c.registry.bind({**c.providers, org: replace(c.providers[org], configuration_id=uuid4())})
    with pytest.raises(ValueError, match="match exactly"):
        c.registry.bind({org: c.providers[org]})
    with pytest.raises(TypeError):
        c.registry.sources[org] = c.sources[org]
    with pytest.raises(AuthenticationError):
        c.registry.status(uuid4())
    with pytest.raises(ValueError, match="network is disabled"):
        MockOIDCKeyRegistry(c.sources, transport=None)


@pytest.mark.parametrize("lifetime", [True, 0, 29, 3601, "60", None])
def test_key_lifetime_is_bounded(key_case, lifetime):
    with pytest.raises(ValueError):
        replace(key_case.sources[key_case.orgs[0]], lifetime_seconds=lifetime)


async def test_bounded_stream_reader_refuses_oversize_without_length_header(key_case):
    class LargeStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(9):
                yield b" " * 4096

    c, org = key_case, key_case.orgs[0]
    c.failure = lambda request: httpx.Response(
        200, headers={"content-type": "application/json"}, stream=LargeStream()
    )
    with pytest.raises(AuthenticationError):
        await refresh(c, org)
    assert not c.registry.status(org).available and len(c.calls) == 1


async def test_clock_failure_cannot_retain_keys_or_permanently_hold_refresh(key_case, monkeypatch):
    c, org = key_case, key_case.orgs[0]
    await refresh(c, org)
    generation = c.registry.status(org).generation

    def invalid_clock():
        raise RuntimeError("private clock failure details")

    monkeypatch.setattr(c.registry, "_clock", invalid_clock)
    with pytest.raises(AuthenticationError, match=r"^Mock provider key refresh failed$"):
        await c.registry.refresh(org, expected_generation=generation)
    monkeypatch.setattr(c.registry, "_clock", lambda: c.clock[0])
    assert not c.registry.status(org).available
    assert (await refresh(c, org)).available

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from core.exceptions.errors import AuthenticationError
from core.security.membership_sessions import VerifiedOrganizationIdentity, identity_fingerprint
from database.repositories.membership_sessions import MembershipSessions, digest

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
ORG = UUID(int=1)
ISSUER = "https://accounts.google.com"


@pytest.mark.parametrize(
    "issuer,subject",
    [
        ("http://accounts.google.com", "s"),
        ("https://example.com?x=1", "s"),
        ("https://user:pass@example.com", "s"),
        ("https://example.com#x", "s"),
        ("https://", "s"),
        (ISSUER, ""),
        (ISSUER, " s"),
        (ISSUER, "a\nb"),
        (ISSUER, "s" * 256),
        (ISSUER, None),
    ],
)
def test_provider_identity_values_are_exact_bounded_and_not_normalized(issuer, subject):
    with pytest.raises(ValueError):
        VerifiedOrganizationIdentity(issuer, subject, NOW)


@pytest.mark.parametrize(
    "authenticated,mfa",
    [
        (NOW.replace(tzinfo=None), None),
        (NOW, NOW.replace(tzinfo=None)),
        (NOW, NOW + timedelta(seconds=1)),
    ],
)
def test_identity_assertion_requires_consistent_aware_authentication_times(authenticated, mfa):
    with pytest.raises(ValueError):
        VerifiedOrganizationIdentity(ISSUER, "subject", authenticated, mfa)


def test_provider_identifiers_are_hidden_and_fingerprint_is_unambiguous():
    identity = VerifiedOrganizationIdentity(ISSUER, "private-subject", NOW)
    assert "private-subject" not in repr(identity) and ISSUER not in repr(identity)
    assert identity_fingerprint(ISSUER, "Subject") != identity_fingerprint(ISSUER, "subject")
    assert identity_fingerprint("https://a", "bc") != identity_fingerprint("https://ab", "c")


@pytest.mark.parametrize("token", [None, "", "a" * 42, "a" * 44, "!" * 43, "a" * 42 + "b"])
def test_noncanonical_or_malformed_session_secrets_are_refused(token):
    with pytest.raises(AuthenticationError):
        digest(token)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"ttl_seconds": True},
        {"ttl_seconds": 59},
        {"ttl_seconds": 28801},
        {"privileged_mfa_seconds": 0},
        {"privileged_mfa_seconds": True},
        {"privileged_mfa_seconds": 3601},
    ],
)
def test_session_and_privileged_assurance_lifetimes_are_bounded(kwargs):
    with pytest.raises(ValueError):
        MembershipSessions(MagicMock(), trusted_issuers={}, **kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["no_issuer", "other_issuer", "expired", "future", "raw_body"])
async def test_untrusted_or_stale_assertion_never_opens_storage(kind):
    factory = MagicMock()
    store = MembershipSessions(
        factory,
        trusted_issuers={ORG: frozenset({ISSUER})} if kind != "no_issuer" else {},
        clock=lambda: NOW,
    )
    identity = VerifiedOrganizationIdentity(ISSUER, "subject", NOW)
    if kind == "other_issuer":
        identity = VerifiedOrganizationIdentity("https://untrusted.example.com", "subject", NOW)
    elif kind == "expired":
        identity = VerifiedOrganizationIdentity(ISSUER, "subject", NOW - timedelta(minutes=5))
    elif kind == "future":
        identity = VerifiedOrganizationIdentity(ISSUER, "subject", NOW + timedelta(seconds=1))
    elif kind == "raw_body":
        identity = {"issuer": ISSUER, "subject": "subject", "mfa": True}
    with pytest.raises((AuthenticationError, ValueError)):
        await store.issue(ORG, identity)
    factory.assert_not_called()


def test_trusted_issuer_configuration_is_copied_and_requires_canonical_org():
    allowed = {ORG: frozenset({ISSUER})}
    store = MembershipSessions(MagicMock(), trusted_issuers=allowed)
    allowed.clear()
    store._allowed(ORG, ISSUER)
    for invalid in ({UUID(int=0): frozenset({ISSUER})}, {ORG: {ISSUER}}):
        with pytest.raises(ValueError):
            MembershipSessions(MagicMock(), trusted_issuers=invalid)

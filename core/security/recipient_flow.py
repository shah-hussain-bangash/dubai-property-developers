"""Mock recipient code exchange only after explicit protected acceptance; no sessions minted."""

import asyncio
import hashlib
import hmac
import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, Protocol
from urllib.parse import urlencode
from uuid import UUID

from core.exceptions.errors import AuthenticationError
from core.security.invitation_redemption import ReviewedInvitationRedemption
from core.security.oidc_attempts import OIDCProviderConfig, PKCECipher, StartedOIDCAttempt
from core.security.oidc_callback import CallbackAttempts, MockOIDCCallbackFlow, MockOIDCCodeExchange
from core.security.oidc_verification import NonceConsumer, OIDCIDTokenVerifier
from core.security.organization_membership import invitation_digest
from core.security.organization_setup import VerifiedSetupOperator, aware
from database.repositories.invitation_redemption import ControlledInvitationRedemption


class RecipientIntentStore(Protocol):
    @property
    def providers(self) -> Mapping[UUID, OIDCProviderConfig]: ...
    @property
    def attempts(self) -> CallbackAttempts: ...

    async def begin(
        self, organization_id: UUID, browser: str, plan: ReviewedInvitationRedemption, token: str
    ) -> StartedOIDCAttempt: ...
    async def get(self, org: UUID, state: str, browser: str) -> dict[str, Any]: ...
    async def callback(
        self, org: UUID, state: str, browser: str, code_hash: str
    ) -> dict[str, Any]: ...
    async def claim(
        self, org: UUID, state: str, browser: str, expected_code_hash: str
    ) -> dict[str, Any]: ...
    async def finish(self, org: UUID, state: str, browser: str, *, accepted: bool) -> None: ...
    def context(self, row: Mapping[str, Any]) -> dict[str, str]: ...


class MockRecipientFlow:
    def __init__(
        self,
        *,
        store: RecipientIntentStore,
        redemption: ControlledInvitationRedemption,
        normal_flow: MockOIDCCallbackFlow,
        exchanges: Mapping[UUID, MockOIDCCodeExchange],
        verifier_factory: Callable[[UUID, NonceConsumer], OIDCIDTokenVerifier],
        code_cipher: PKCECipher,
        clock: Callable[[], datetime] | None = None,
    ):
        if (
            not isinstance(redemption, ControlledInvitationRedemption)
            or not isinstance(normal_flow, MockOIDCCallbackFlow)
            or not isinstance(code_cipher, PKCECipher)
            or not callable(verifier_factory)
        ):
            raise ValueError("Explicit reviewed mock recipient composition required")
        copied = dict(exchanges)
        if not copied or set(copied) != set(store.providers):
            raise ValueError("Every recipient organization requires exact exchange configuration")
        for org, exchange in copied.items():
            normal = normal_flow.exchanges.get(org)
            if (
                not isinstance(exchange, MockOIDCCodeExchange)
                or exchange.config.provider != store.providers[org]
                or normal is None
                or normal.config.provider.client_id == exchange.config.provider.client_id
                or normal.config.provider.redirect_uri == exchange.config.provider.redirect_uri
            ):
                raise ValueError(
                    "Recipient client and redirect must be separate from member sign-in"
                )
        self.store, self.redemption, self.normal_flow = store, redemption, normal_flow
        self.exchanges = MappingProxyType(copied)
        self._verifier_factory, self._cipher = verifier_factory, code_cipher
        self._clock = clock or (lambda: datetime.now(UTC))

    def _review(self, org: UUID, row: Mapping[str, Any]) -> ReviewedInvitationRedemption:
        plan = self.redemption.review(org, row["review_id"])
        if (
            row["review_fingerprint"] != plan.fingerprint()
            or row["invitation_id"] != plan.invitation_id
            or row["provider_fingerprint"] != self.exchanges[org].config.provider.fingerprint()
            or not plan.enrollment.reviewed_at
            <= aware(self._clock())
            < min(plan.enrollment.expires_at, row["expires_at"])
        ):
            raise AuthenticationError("Recipient review unavailable")
        return plan

    async def inspect(self, org: UUID, state: str, browser: str) -> dict[str, Any]:
        row = await self.store.get(org, state, browser)
        self._review(org, row)
        return row

    async def start(self, org: UUID, browser: str, review_id: UUID, token: str) -> tuple[str, str]:
        plan = self.redemption.review(org, review_id)
        started = await self.store.begin(org, browser, plan, token)
        exchange = self.exchanges[org]
        if started.organization_id != org or started.provider != exchange.config.provider:
            raise AuthenticationError("Recipient provider unavailable")
        url = (
            exchange.config.authorization_endpoint
            + "?"
            + urlencode(
                dict(
                    response_type="code",
                    response_mode="query",
                    scope="openid email",
                    client_id=started.provider.client_id,
                    redirect_uri=started.provider.redirect_uri,
                    state=started.state,
                    nonce=started.nonce,
                    code_challenge=started.code_challenge,
                    code_challenge_method="S256",
                    max_age="300",
                )
            )
        )
        return url, started.state

    async def receive(
        self, org: UUID, state: str, browser: str, issuer: str, code: str
    ) -> tuple[str, dict[str, Any]]:
        if issuer != self.exchanges[org].config.provider.issuer:
            raise AuthenticationError("Recipient issuer unavailable")
        PKCECipher._code(code)
        await self.inspect(org, state, browser)
        row = await self.store.callback(
            org, state, browser, hashlib.sha256(code.encode("ascii")).hexdigest()
        )
        self._review(org, row)
        return self._cipher.seal_code(code, self.store.context(row)), row

    async def accept(
        self,
        org: UUID,
        state: str,
        browser: str,
        sealed_code: str,
        token: str,
        operator: VerifiedSetupOperator,
    ) -> None:
        row = await self.inspect(org, state, browser)
        plan = self._review(org, row)
        self.redemption.authorize_operator(plan, operator)
        if row["status"] != "ready" or not hmac.compare_digest(
            invitation_digest(token), row["invitation_hash"]
        ):
            raise AuthenticationError("Recipient acceptance unavailable")
        code = self._cipher.open_code(sealed_code, self.store.context(row))
        code_hash = hashlib.sha256(code.encode("ascii")).hexdigest()
        if not hmac.compare_digest(code_hash, row["code_hash"]):
            raise AuthenticationError("Recipient code unavailable")
        await self.store.claim(org, state, browser, code_hash)
        claimed = None
        try:
            async with asyncio.timeout(10):
                claimed = await self.store.attempts.claim(org, state, browser)
                if (
                    claimed is None
                    or claimed.provider != self.exchanges[org].config.provider
                    or not aware(self._clock()) < row["expires_at"]
                ):
                    raise AuthenticationError("Recipient state unavailable")
                id_token = await self.exchanges[org].exchange(claimed, code)
                verifier = self._verifier_factory(
                    org, self.store.attempts.nonce_consumer(org, claimed.exchange_receipt)
                )
                if not isinstance(verifier, OIDCIDTokenVerifier):
                    raise ValueError("Trusted recipient verifier required")
                proof = await verifier.verify_recipient(
                    id_token, attempt_id=state, browser_binding=browser
                )
                await self.redemption.redeem(operator, plan.enrollment.review_id, proof, token)
                await self.store.finish(org, state, browser, accepted=True)
        except Exception:
            try:
                async with asyncio.timeout(2):
                    if claimed is not None:
                        await self.store.attempts.fail(
                            org, state, browser, claimed.exchange_receipt
                        )
                    await self.store.finish(org, state, browser, accepted=False)
            except Exception:
                logging.getLogger(__name__).warning(
                    "Recipient outcome requires review; no automatic retry"
                )
            raise AuthenticationError("Recipient acceptance failed or uncertain") from None
